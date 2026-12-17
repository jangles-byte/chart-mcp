"""Datasets, held in memory only.

Two DuckDB connections. `loader` may read files. `main` has no disk or network access at all,
and every chart query and every SQL query runs there, so a query can never reach a file.
Nothing is written to disk: spilling is off, there is no cache, and closing Chart-MCP forgets everything.
"""
import json
import math
import os
import re
import sqlite3
import threading

import duckdb
import pyarrow as pa

from . import files
from .geo import COUNTRIES, STATES

MEM = os.environ.get("CHART_MCP_MEMORY", "2GB")
THREADS = int(os.environ.get("CHART_MCP_THREADS", "2"))
MAX_ROWS_BYTES = int(os.environ.get("CHART_MCP_MAX_LOAD_MB", "900")) * 1_000_000

SECRET_COL = re.compile(
    r"(passw|passwd|secret|api[_\- ]?key|private[_\- ]?key|access[_\- ]?key|auth[_\- ]?token|"
    r"access[_\- ]?token|refresh[_\- ]?token|bearer|credential|seed[_\- ]?phrase|mnemonic|^ssn$|social[_\- ]?security|"
    r"card[_\- ]?number|^cvv$)", re.I)
SECRET_VAL = re.compile(
    r"(-----BEGIN [A-Z ]*(PRIVATE KEY|CERTIFICATE)|\bsk-[A-Za-z0-9_\-]{16,}|\bAKIA[0-9A-Z]{16}\b|"
    r"\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{20,}|\bxox[abprs]-[\w-]{10,}|\bAIza[\w-]{30,}|"
    r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{5,})")


class DataError(ValueError):
    pass


SEALED = ("A pattern hunt is running on that data, and part of its rows are locked until the test. Use the open rows "
          "(chart_hunt says which dataset), or finish the hunt first.")


def q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v) if math.isfinite(v) else "NULL"
    return "'" + str(v).replace("'", "''") + "'"


def _lockdown(con):
    for s in ("SET temp_directory=''", "SET max_temp_directory_size='0KiB'",
              "SET autoinstall_known_extensions=false", "SET autoload_known_extensions=false",
              "SET TimeZone='UTC'", "SET preserve_insertion_order=true"):
        con.execute(s)


class Store:
    def __init__(self):
        self.main = duckdb.connect(":memory:", config={"memory_limit": MEM, "threads": THREADS})
        _lockdown(self.main)
        self.main.execute("SET python_enable_replacements=false")
        self.main.execute("SET enable_external_access=false")
        self.main.execute("SET lock_configuration=true")
        self.sets: dict[str, dict] = {}
        self.lock = threading.RLock()
        self.n = 0

    # ---- running queries -------------------------------------------------
    def rows(self, sql, params=None):
        with self.lock:
            try:
                return self.main.execute(sql, params or []).fetchall()
            except duckdb.OutOfMemoryException:
                raise DataError("That needs more memory than Chart-MCP's limit. Filter it, or load fewer columns.")

    def table(self, sql):
        with self.lock:
            try:
                return self.main.execute(sql).to_arrow_table()
            except duckdb.OutOfMemoryException:
                raise DataError("That needs more memory than Chart-MCP's limit. Filter it, or load fewer columns.")

    def get(self, ds_id):
        if ds_id not in self.sets:
            raise DataError(f"No open dataset called {ds_id!r}. Open ones: {', '.join(self.sets) or 'none'}.")
        return self.sets[ds_id]

    def col(self, ds_id, name):
        for c in self.get(ds_id)["columns"]:
            if c["name"] == name:
                return c
        raise DataError(f"{ds_id} has no column {name!r}. It has: "
                        + ", ".join(c["name"] for c in self.get(ds_id)["columns"][:60]))

    # ---- opening files ---------------------------------------------------
    def same(self, path):
        """The dataset already open from this exact file, if the file hasn't changed since."""
        real = files.check(path)
        if files.kind_of(real) in ("sqlite", "excel"):
            return []
        return [d for d in self.sets.values() if d["path"] == real and d["stamp"] == os.stat(real).st_mtime_ns][:1]

    def open(self, path, table=None, name=None):
        real = files.check(path)
        kind = files.kind_of(real)
        size = os.path.getsize(real)
        base = name or re.sub(r"\.(csv|tsv|txt|psv|parquet|pq|json|jsonl|ndjson|xlsx|xlsm|db|sqlite3?|gz)$", "",
                              re.sub(r"\.gz$", "", os.path.basename(real), flags=re.I), flags=re.I)
        if kind == "sqlite":
            return self._open_sqlite(real, base, table, size)
        if kind == "excel":
            return self._open_excel(real, base, table)
        loader = duckdb.connect(":memory:", config={"memory_limit": MEM, "threads": THREADS})
        try:
            _lockdown(loader)
            p = lit(real)
            if kind == "csv":
                src = f"read_csv({p}, sample_size=50000, ignore_errors=true, nullstr=['','NA','N/A','NaN','nan','null','NULL','None'])"
                est = size * (6 if real.endswith(".gz") else 1)
            elif kind == "parquet":
                src = f"read_parquet({p})"
                est = loader.execute(f"SELECT coalesce(sum(total_uncompressed_size),0) FROM parquet_metadata({p})").fetchone()[0]
            else:
                src = f"read_json_auto({p}, maximum_object_size=200000000, sample_size=20000)"
                est = size * (8 if real.endswith(".gz") else 1)
            every = max(1, math.ceil(est / MAX_ROWS_BYTES))
            sel = f"SELECT * FROM {src}"
            if every > 1:
                sel += f" USING SAMPLE {100 / every:.4f} PERCENT (bernoulli, 7)"
            try:
                desc = loader.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()
                reader = loader.sql(sel).to_arrow_reader(60_000)
                return [self._take(base, reader, desc, path=real, kind=kind, sampled=every)]
            except duckdb.Error as e:
                if "end of GZIP" in str(e):
                    raise DataError("That compressed file is cut off partway, so it can't be read. It was probably interrupted while being written.")
                raise DataError(f"Couldn't read that file: {str(e).splitlines()[0][:200]}")
        finally:
            loader.close()

    def _open_sqlite(self, real, base, table, size):
        # Read the bytes once into memory. The file is never opened as a database, so a program
        # that is writing to it can't be blocked by Chart-MCP.
        if size > 700_000_000:
            raise DataError("That SQLite file is over 700 MB. Export the table you want as Parquet or CSV.")
        with open(real, "rb") as f:
            raw = bytearray(f.read())
        if raw[:15] != b"SQLite format 3":
            raise DataError("That isn't a SQLite database.")
        raw[18:20] = b"\x01\x01"  # in our copy only: leave write-ahead mode
        con = sqlite3.connect(":memory:")
        try:
            con.deserialize(bytes(raw))
            del raw
            names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            names = [n for n in names if not files.is_secret(n)]
            if table:
                if table not in names:
                    raise DataError(f"No table {table!r}. It has: {', '.join(names)}")
                names = [table]
            out = []
            for n in names[:12]:
                cur = con.execute(f"SELECT * FROM {q(n)} LIMIT 3000000")
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                if rows:
                    out.append(self._from_rows(f"{base} {n}" if len(names) > 1 else base, cols, rows, real, "sqlite"))
            if not out:
                raise DataError("That database has no rows Chart-MCP can show.")
            return out
        except sqlite3.DatabaseError:
            raise DataError("That database was mid-write or is damaged. Try again in a moment.")
        finally:
            con.close()

    def _open_excel(self, real, base, table):
        import openpyxl
        wb = openpyxl.load_workbook(real, read_only=True, data_only=True)
        try:
            out = []
            for ws in wb.worksheets[:12]:
                if table and ws.title != table:
                    continue
                rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
                if len(rows) < 2:
                    continue
                # the header is the first row that is mostly filled in
                wide = max(sum(v is not None for v in r) for r in rows[:30])
                h = next((i for i, r in enumerate(rows[:30]) if sum(v is not None for v in r) >= wide * 0.6), 0)
                cols = [str(v) if v is not None else f"column {i + 1}" for i, v in enumerate(rows[h])]
                body = rows[h + 1:]
                if body:
                    out.append(self._from_rows(f"{base} {ws.title}" if len(wb.worksheets) > 1 else base, cols, body, real, "excel"))
            if not out:
                raise DataError("No sheet in that workbook has a header row and data.")
            return out
        finally:
            wb.close()

    def _from_rows(self, name, cols, rows, path, kind):
        seen, uniq = {}, []
        for c in cols:
            seen[c] = seen.get(c, 0) + 1
            uniq.append(c if seen[c] == 1 else f"{c} {seen[c]}")
        arrays = []
        for i in range(len(uniq)):
            vals = [r[i] if i < len(r) else None for r in rows]
            try:
                arrays.append(pa.array(vals))
            except (pa.ArrowInvalid, pa.ArrowTypeError):
                nums = [v for v in vals if v is not None]
                if nums and sum(isinstance(v, (int, float)) for v in nums) / len(nums) > 0.9:
                    arrays.append(pa.array([float(v) if isinstance(v, (int, float)) else None for v in vals]))
                else:
                    arrays.append(pa.array([None if v is None else v.decode("utf8", "replace") if isinstance(v, bytes) else str(v) for v in vals]))
        t = pa.table(arrays, names=uniq)
        return self._take(name, t, [(f.name, str(f.type)) for f in t.schema], path=path, kind=kind)

    # ---- taking rows in --------------------------------------------------
    def _new_id(self, name):
        s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "data"
        if s[0].isdigit():
            s = "d_" + s
        base, i = s, 2
        while s in self.sets:
            s, i = f"{base}_{i}", i + 1
        return s

    def _take(self, name, source, desc, path=None, kind="table", sampled=1, sql=None):
        with self.lock:
            ds_id = self._new_id(name)
            self.main.register("_incoming", source)
            try:
                self.main.execute(f"CREATE TABLE {q(ds_id)} AS SELECT * FROM _incoming")
            except duckdb.OutOfMemoryException:
                raise DataError("That file is too big for Chart-MCP's memory limit.")
            finally:
                self.main.unregister("_incoming")
            return self._finish(ds_id, name, path, kind, sampled, sql)

    def derive(self, sql, name):
        """Save the result of a read-only query as a new in-memory dataset."""
        clean = self.check_sql(sql)
        with self.lock:
            ds_id = self._new_id(name)
            try:
                self.main.execute(f"CREATE TABLE {q(ds_id)} AS {clean}")
            except duckdb.Error as e:
                raise DataError(str(e).splitlines()[0][:300])
            return self._finish(ds_id, name, None, "made here", 1, clean)

    def _finish(self, ds_id, name, path, kind, sampled, sql):
        dropped = self._drop_secrets(ds_id)
        self._fix_types(ds_id)
        n = self.rows(f"SELECT count(*) FROM {q(ds_id)}")[0][0]
        if not n:
            self.main.execute(f"DROP TABLE {q(ds_id)}")
            raise DataError("There are no rows in that.")
        self.n += 1
        ds = {"id": ds_id, "name": name, "path": path, "stamp": os.stat(path).st_mtime_ns if path else None, "kind": kind, "rows": n, "sampled": sampled,
              "dropped": dropped, "sql": sql, "order": self.n, "columns": self._profile(ds_id, n)}
        self.sets[ds_id] = ds
        return ds

    def close(self, ds_id):
        with self.lock:
            self.get(ds_id)
            self.main.execute(f"DROP TABLE {q(ds_id)}")
            del self.sets[ds_id]

    def _schema(self, ds_id):
        return [(r[0], r[1]) for r in self.rows(f"DESCRIBE {q(ds_id)}")]

    def _drop_secrets(self, ds_id):
        gone = []
        for c, t in self._schema(ds_id):
            bad = bool(SECRET_COL.search(c))
            if not bad and t == "VARCHAR":
                vals = self.rows(f"SELECT DISTINCT {q(c)} FROM (SELECT {q(c)} FROM {q(ds_id)} WHERE {q(c)} IS NOT NULL LIMIT 20000) LIMIT 2000")
                bad = any(SECRET_VAL.search(v[0]) for v in vals)
            if bad:
                gone.append(c)
        cols = self._schema(ds_id)
        if gone and len(gone) >= len(cols):
            self.main.execute(f"DROP TABLE {q(ds_id)}")
            raise DataError("Every column in that file looks like keys or passwords, so Chart-MCP won't load it.")
        for c in gone:
            self.main.execute(f"ALTER TABLE {q(ds_id)} DROP COLUMN {q(c)}")
        return gone

    def _fix_types(self, ds_id):
        """Turn epoch seconds, yyyymmdd and text dates into real dates, and nested values into text."""
        exprs, changed = [], False
        for c, t in self._schema(ds_id):
            e, cq = None, q(c)
            low = c.lower()
            timey = re.search(r"(^|[_\s])(ts|time|timestamp|date|day|at|created|updated|epoch|datetime)($|[_\s])|time$|date$|_at$", low)
            if t.startswith(("DECIMAL", "HUGEINT", "UBIGINT", "UHUGEINT")):
                e = f"CAST({cq} AS DOUBLE)"
            elif t == "DATE" or (t.startswith("TIMESTAMP") and t != "TIMESTAMP"):
                e = f"CAST({cq} AS TIMESTAMP)"
            elif t in ("BIGINT", "INTEGER", "DOUBLE", "FLOAT") and timey:
                lo, hi = self.rows(f"SELECT min({cq}), max({cq}) FROM {q(ds_id)}")[0]
                if lo is not None and 6e8 < lo and hi < 4.2e9:
                    e = f"CAST(to_timestamp({cq}) AS TIMESTAMP)"
                elif lo is not None and 6e11 < lo and hi < 4.2e12:
                    e = f"epoch_ms(CAST({cq} AS BIGINT))"
                elif lo is not None and 19000101 <= lo and hi <= 21001231:
                    e = f"CAST(try_strptime(CAST(CAST({cq} AS BIGINT) AS VARCHAR), '%Y%m%d') AS TIMESTAMP)"
                    if self.rows(f"SELECT count(*) FILTER ({e} IS NULL) FROM {q(ds_id)} WHERE {cq} IS NOT NULL")[0][0]:
                        e = None
            elif t == "VARCHAR" and timey:
                n, ok = self.rows(f"SELECT count({cq}), count(try_cast({cq} AS TIMESTAMP)) FROM {q(ds_id)}")[0]
                if n and ok / n > 0.95:
                    e = f"try_cast({cq} AS TIMESTAMP)"
            elif t == "VARCHAR" and not re.search(r"(^|[_\s])(id|zip|code|fips|phone)$|[a-z]I[dD]$", low if low == c else c):
                # numbers stored in quotes, unless any has a leading zero (a code) or too many digits to keep exactly
                v = f"nullif(trim({cq}), '')"
                n, ok = self.rows(f"SELECT count({v}), count(*) FILTER (isfinite(try_cast({v} AS DOUBLE)) AND NOT regexp_matches({v}, '^[-+]?0[0-9]|[0-9]{{16}}')) FROM {q(ds_id)}")[0]
                if n and ok == n:
                    e = f"try_cast({v} AS DOUBLE)"
            elif t.endswith("]") or t.startswith(("STRUCT", "MAP", "UNION", "JSON", "BLOB")):
                e = f"left(CAST({cq} AS VARCHAR), 400)"
            elif t in ("TIME", "INTERVAL", "UUID", "BIT") or t.startswith("ENUM"):
                e = f"CAST({cq} AS VARCHAR)"
            changed |= e is not None
            exprs.append(f"{e or cq} AS {cq}")
        if changed:
            self.main.execute(f"CREATE OR REPLACE TABLE {q(ds_id)} AS SELECT {', '.join(exprs)} FROM {q(ds_id)}")

    # ---- understanding columns -------------------------------------------
    def _profile(self, ds_id, n):
        out = []
        for c, t in self._schema(ds_id)[:400]:
            cq, tb = q(c), q(ds_id)
            nn, nd = self.rows(f"SELECT count({cq}), approx_count_distinct({cq}) FROM {tb}")[0]
            if nd < 3000:
                nd = self.rows(f"SELECT count(DISTINCT {cq}) FROM {tb}")[0][0]
            col = {"name": c, "nulls": n - nn, "distinct": min(nd, nn)}
            low = c.lower()
            if t.startswith("TIMESTAMP"):
                lo, hi = self.rows(f"SELECT epoch_ms(min({cq})), epoch_ms(max({cq})) FROM {tb}")[0]
                col.update(type="date", min=lo, max=hi, clock=bool(self.rows(f"SELECT 1 FROM {tb} WHERE {cq} <> date_trunc('day', {cq}) LIMIT 1")))
                col["spark"] = self._spark(tb, f"epoch_ms({cq})", lo, hi)
            elif t in ("DOUBLE", "FLOAT", "BIGINT", "INTEGER", "SMALLINT", "TINYINT", "UINTEGER", "USMALLINT", "UTINYINT"):
                x = f"CAST({cq} AS DOUBLE)"
                if t in ("DOUBLE", "FLOAT"):
                    x = f"CASE WHEN isfinite({cq}) THEN {x} END"
                lo, hi, mean, sd, q25, med, q75 = self.rows(
                    f"SELECT min(v),max(v),avg(v),stddev_samp(v),quantile_cont(v,.25),median(v),quantile_cont(v,.75) FROM (SELECT {x} v FROM {tb})")[0]
                whole = t not in ("DOUBLE", "FLOAT") or self.rows(f"SELECT count(*) FROM {tb} WHERE {x} <> round({x})")[0][0] == 0
                col.update(type="number", min=lo, max=hi, mean=mean, sd=sd, q25=q25, median=med, q75=q75, whole=whole)
                if lo is not None:
                    if re.search(r"(^|[_\s])lat(itude)?($|[_\s])", low) and lo >= -90 and hi <= 90:
                        col["geo"] = "lat"
                    if re.search(r"(^|[_\s])(lon|lng|long|longitude)($|[_\s])", low) and lo >= -180 and hi <= 180:
                        col["geo"] = "lon"
                    col["spark"] = self._spark(tb, x, lo, hi)
                    if "fips" in low and whole and lo >= 1000 and hi < 79000:
                        col["geo"] = "county"
                # few distinct whole numbers can also act as groups (hour, rating, year)
                col["groupable"] = bool(whole and nd <= 60)
                col["id"] = bool(whole and nn and nd >= 0.98 * nn and n > 20 and re.search(r"(^|[_\s])(id|index|row|key|no)($|[_\s])|id$", low))
            else:
                top = self.rows(f"SELECT CAST({cq} AS VARCHAR) v, count(*) k FROM {tb} WHERE {cq} IS NOT NULL GROUP BY 1 ORDER BY k DESC, v LIMIT 12")
                col["top"] = [[str(v)[:80], k] for v, k in top]
                col["spark"] = [k for _, k in top]
                few = nd <= 60 or (nd <= 5000 and nd <= 0.5 * max(nn, 1))
                col["type"] = "category" if few and nd else "text"
                if t == "BOOLEAN":
                    col["bool"] = True
                geo = self._geo(tb, cq, nd) if t == "VARCHAR" and 2 <= nd <= 400 else "county" if "fips" in low and top and all(re.fullmatch(r"\d{4,5}", v) for v, _ in top) else None
                if geo:
                    col["geo"], col["type"] = geo, "category"
            out.append(col)
        return out

    def _geo(self, tb, cq, nd):
        vals = [str(r[0]).strip().lower() for r in self.rows(f"SELECT DISTINCT {cq} FROM {tb} WHERE {cq} IS NOT NULL LIMIT 400")]
        if sum(v in STATES for v in vals) / len(vals) > 0.85:
            return "state"
        if sum(v in COUNTRIES for v in vals) / len(vals) > 0.7:
            return "country"
        return None

    def _spark(self, tb, x, lo, hi, k=16):
        if lo is None or hi is None or hi <= lo:
            return []
        r = dict(self.rows(f"SELECT least({k - 1}, CAST(floor(({x} - ({lit(float(lo))})) / {lit(float(hi) - float(lo))} * {k}) AS INT)) b, count(*) "
                           f"FROM {tb} WHERE {x} IS NOT NULL GROUP BY 1"))
        return [r.get(i, 0) for i in range(k)]

    # ---- SQL from people and from Claude ---------------------------------
    BAD_FN = re.compile(r"^(read_|glob$|getenv|parquet_|sniff_|which_secret|duckdb_|pragma_|query$|query_table$|sql_auto|current_setting|set_config)", re.I)

    def check_sql(self, sql: str, sealed=()) -> str:
        return self.parse(sql, sealed)[0]

    def parse(self, sql: str, sealed=()):
        """A query that's safe to run, its syntax tree, and the datasets it reads. `sealed` ones are off limits to this caller."""
        sql = sql.strip().rstrip(";").strip()
        try:
            tree = json.loads(self.rows("SELECT json_serialize_sql(?)", [sql])[0][0])
        except duckdb.Error as e:
            raise DataError(str(e).splitlines()[0][:300])
        if tree.get("error"):
            raise DataError("Only a single SELECT is allowed. " + str(tree.get("error_message", ""))[:200])
        if len(tree["statements"]) != 1:
            raise DataError("One SELECT at a time, please.")
        ctes, tables = set(), set()

        def walk(o):
            if isinstance(o, dict):
                if o.get("type") == "BASE_TABLE":
                    tables.add(o.get("table_name") or (o.get("qualified_name") or {}).get("path", [""])[-1])
                if isinstance(o.get("cte_map"), dict):
                    for m in o["cte_map"].get("map", []):
                        ctes.add(m["key"].lower())
                fn = o.get("function_name")
                if fn and self.BAD_FN.match(fn):
                    raise DataError(f"{fn} isn't allowed here. Queries can only use datasets that are open in Chart-MCP.")
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        walk(tree)
        known, shut = {k.lower() for k in self.sets} | ctes, {k.lower() for k in sealed}
        if any(t.lower().startswith("_held_") for t in tables | ctes) or shut & {t.lower() for t in tables}:
            raise DataError(SEALED)
        for t in tables:
            if t.lower() not in known:
                raise DataError(f"No open dataset called {t!r}. Open ones: {', '.join(self.sets) or 'none'}.")
        return sql, tree, tables - {t for t in tables if t.lower() in ctes}

    def sql(self, sql, limit=200, sealed=()):
        clean = self.check_sql(sql, sealed)
        with self.lock:
            try:
                cur = self.main.execute(f"SELECT * FROM ({clean}) LIMIT {int(limit) + 1}")
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
            except duckdb.Error as e:
                raise DataError(str(e).splitlines()[0][:300])
        return {"columns": cols, "rows": [[plain(v) for v in r] for r in rows[:limit]], "more": len(rows) > limit}


def plain(v):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)
