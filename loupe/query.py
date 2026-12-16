"""Turn a chart's data request into an answer.

Every chart asks for one or more *frames*. A frame is a small JSON request, so the same request works
from the screen, from Claude and from tests. Answers are columns of plain values plus `meta`, which
always says how many rows were used and whether anything was sampled, cut or folded away.
"""
import datetime as dt
import json
import math
from collections import OrderedDict

from .data import DataError, lit, plain, q
from .patterns import stats

AGGS = {
    "count": "count(*)", "sum": "sum({c})", "mean": "avg({c})", "median": "median({c})", "min": "min({c})",
    "max": "max({c})", "sd": "stddev_samp({c})", "distinct": "count(DISTINCT {c})",
    "p10": "quantile_cont({c},.1)", "p25": "quantile_cont({c},.25)", "p75": "quantile_cont({c},.75)", "p90": "quantile_cont({c},.9)",
    "first": "arg_min({c}, {o})", "last": "arg_max({c}, {o})",
}
AGGS.update({f"p{i}": f"quantile_cont({{c}},{i / 100})" for i in range(1, 100)})
GRAINS = ("minute", "hour", "day", "week", "month", "quarter", "year")
CYCLES = {"hour of day": "hour", "weekday": "isodow", "month of year": "month", "day of month": "day", "quarter of year": "quarter"}
OPS = {"=": "=", "!=": "<>", ">": ">", ">=": ">=", "<": "<", "<=": "<="}


class Engine:
    def __init__(self, store):
        self.s = store
        self.cache: OrderedDict[str, dict] = OrderedDict()   # in memory only, small, cleared on close

    # ---- helpers ---------------------------------------------------------
    def num(self, ds, c):
        col = self.s.col(ds, c)
        if col["type"] == "date":
            return f"CAST(epoch_ms({q(c)}) AS DOUBLE)"
        if col["type"] != "number":
            if col.get("bool"):
                return f"CAST({q(c)} AS DOUBLE)"
            raise DataError(f"{c!r} isn't a number column.")
        return f"CASE WHEN isfinite(CAST({q(c)} AS DOUBLE)) THEN CAST({q(c)} AS DOUBLE) END"

    def where(self, ds, flt, extra=()):
        parts = list(extra)
        for f in flt or []:
            c, op, v = f["col"], f.get("op", "="), f.get("value")
            col, cq = self.s.col(ds, c), q(f["col"])
            if col["type"] == "date":
                def d(x):
                    if isinstance(x, (int, float)):
                        return f"epoch_ms(CAST({int(x)} AS BIGINT))"
                    return f"CAST({lit(x)} AS TIMESTAMP)"
            elif col["type"] == "number":
                def d(x):
                    try:
                        return lit(float(x))
                    except (TypeError, ValueError):
                        raise DataError(f"{c} needs a number, not {x!r}.")
            else:
                cq = f"CAST({cq} AS VARCHAR)"
                def d(x):
                    return lit(str(x))
            if op == "in":
                parts.append(f"{cq} IN ({', '.join(d(x) for x in v)})" if v else "FALSE")
            elif op == "not in":
                parts.append(f"{cq} NOT IN ({', '.join(d(x) for x in v)})" if v else "TRUE")
            elif op == "between":
                parts.append(f"{cq} BETWEEN {d(v[0])} AND {d(v[1])}")
            elif op == "contains":
                parts.append(f"contains(lower(CAST({q(c)} AS VARCHAR)), {lit(str(v).lower())})")
            elif op == "missing":
                parts.append(f"{q(c)} IS NULL")
            elif op == "present":
                parts.append(f"{q(c)} IS NOT NULL")
            elif op in OPS:
                parts.append(f"{cq} {OPS[op]} {d(v)}")
            else:
                raise DataError(f"Unknown filter {op!r}. Use: {', '.join(list(OPS) + ['in', 'not in', 'between', 'contains', 'missing', 'present'])}.")
        return " WHERE " + " AND ".join(parts) if parts else ""

    def within(self, ds, c, flt):
        """A column's range once filters on it are counted, so zooming in gets finer steps and bins."""
        col = self.s.col(ds, c)
        if col["type"] not in ("date", "number") or not any(f["col"] == c and f.get("op") in ("between", ">", ">=", "<", "<=") for f in flt or []):
            return col
        x = f"epoch_ms({q(c)})" if col["type"] == "date" else self.num(ds, c)
        lo, hi = self.s.rows(f"SELECT min({x}), max({x}) FROM {q(ds)}{self.where(ds, flt)}")[0]
        return col if lo is None else {**col, "min": lo, "max": hi}

    def dim(self, ds, d, flt=None):
        """A grouping: a plain column, a date cut to a grain, a repeating cycle, or numbers in bins."""
        if isinstance(d, str):
            d = {"col": d}
        c, cq, col = d["col"], q(d["col"]), self.within(ds, d["col"], flt)
        g = d.get("grain")
        if col["type"] == "date":
            if g in CYCLES:
                return f"CAST(date_part('{CYCLES[g]}', {cq}) AS INT)"
            if g and g != "auto":
                if g not in GRAINS:
                    raise DataError(f"Unknown time step {g!r}. Use: {', '.join(GRAINS + tuple(CYCLES))}.")
                return f"epoch_ms(date_trunc('{g}', {cq}))"
            if g == "auto":
                return f"epoch_ms(date_trunc('{self.auto_grain(col, d.get('steps', 90))}', {cq}))"
            return f"epoch_ms({cq})"
        if col["type"] == "number" and d.get("bins"):
            lo, hi = col["min"], col["max"]
            w = nice_step((hi - lo) / d["bins"]) if hi > lo else 1
            return f"floor(CAST({cq} AS DOUBLE) / {w!r}) * {w!r}"
        if col["type"] == "number":
            return cq
        return f"CAST({cq} AS VARCHAR)"

    def auto_grain(self, col, target=90):
        span = ((col["max"] or 0) - (col["min"] or 0)) / 1000
        for g, s in (("minute", 60), ("hour", 3600), ("day", 86400), ("week", 604800), ("month", 2629800), ("quarter", 7889400)):
            if span / s <= target * (2.2 if g == "day" else 1):
                return g
        return "year"

    # ---- dispatch --------------------------------------------------------
    def frame(self, req):
        key = json.dumps(req, sort_keys=True, default=str)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        fn = getattr(self, "f_" + str(req.get("kind")), None)
        if not fn:
            raise DataError(f"Unknown request {req.get('kind')!r}.")
        self.s.get(req["ds"])
        out = fn(req)
        out.setdefault("meta", {})["rows"] = self.s.get(req["ds"])["rows"]
        self.cache[key] = out
        while len(self.cache) > 240:
            self.cache.popitem(last=False)
        return out

    def forget(self, ds=None):
        self.cache.clear()

    # ---- frames ----------------------------------------------------------
    def f_rows(self, r):
        """Raw rows. Over `limit`, a fixed repeatable sample, and meta says so."""
        ds, cols = r["ds"], list(dict.fromkeys(r["cols"]))
        limit = min(int(r.get("limit", 4000)), 60000)
        sel = []
        for c in cols:
            t = self.s.col(ds, c)["type"]
            sel.append(f"epoch_ms({q(c)}) AS {q(c)}" if t == "date" else f"{self.num(ds, c)} AS {q(c)}" if t == "number" else f"CAST({q(c)} AS VARCHAR) AS {q(c)}")
        need = [f"{q(c)} IS NOT NULL" for c in r.get("need", [])]
        w = self.where(ds, r.get("filter"), need)
        total = self.s.rows(f"SELECT count(*) FROM {q(ds)}{w}")[0][0]
        inner = f"SELECT {', '.join(sel)}, rowid AS _rid FROM {q(ds)}{w}"
        if total > limit:
            # numbering every row of a huge file costs a lot of memory, and a random pick put in order looks the same
            even = r.get("evenly") and total <= 1_000_000
            if not even:
                inner += f"{' AND' if w else ' WHERE'} hash(rowid) % {max(1, total // (limit * 2))} = 0 ORDER BY hash(rowid, 7) LIMIT {limit}"
            else:
                o = self.num(ds, r["evenly"])
                inner = (f"SELECT * EXCLUDE (_k) FROM (SELECT {', '.join(sel)}, rowid AS _rid, row_number() OVER (ORDER BY {o}) _k "
                         f"FROM {q(ds)}{w}) WHERE (_k - 1) % {math.ceil(total / limit)} = 0")
        order = f" ORDER BY {q(r['order'])}{' DESC' if r.get('desc') else ''}" if r.get("order") else " ORDER BY _rid"
        rows = self.s.rows(f"SELECT * EXCLUDE (_rid) FROM ({inner}){order}")
        data = {c: [plain(x[i]) for x in rows] for i, c in enumerate(cols)}
        return {"cols": data, "n": len(rows), "meta": {"total": total, "used": len(rows), "sampled": len(rows) < total}}

    def f_group(self, r):
        """Group rows and summarize. by=[...], val=[{col, agg}], keeps the top `limit` of the first group and folds the rest."""
        ds = r["ds"]
        by = r["by"]
        dims = [self.dim(ds, d, r.get("filter")) for d in by]
        vals, order = [], q(r["order_col"]) if r.get("order_col") else "rowid"
        for i, v in enumerate(r.get("val") or [{"agg": "count"}]):
            a = v.get("agg", "sum")
            if a not in AGGS:
                raise DataError(f"Unknown summary {a!r}. Use: {', '.join(AGGS)}.")
            c = "1" if a == "count" else q(v["col"]) if a == "distinct" else self.num(ds, v["col"])
            vals.append(f"{AGGS[a].format(c=c, o=order)} AS v{i}")
        need = [f"{q(d['col'] if isinstance(d, dict) else d)} IS NOT NULL" for d in by]
        w = self.where(ds, r.get("filter"), need)
        names = [f"g{i}" for i in range(len(dims))]
        src = f"SELECT {', '.join(f'{d} AS g{i}' for i, d in enumerate(dims))}, rowid, * FROM {q(ds)}{w}"
        meta = {"total": self.s.rows(f"SELECT count(*) FROM {q(ds)}{w}")[0][0]}
        folds = (r.get("limits") or ([r["limit"]] if r.get("limit") else []))[:len(by)]
        first_v = vals[0].rsplit(" AS ", 1)[0]
        ctes, gsel = [f"src AS MATERIALIZED ({src})"], list(names)
        for i, lim in enumerate(folds):
            if not lim:
                continue
            rank = f"abs({first_v})" if r.get("rank", "value") == "value" else "count(*)"
            ctes.append(f"top{i} AS (SELECT g{i} k FROM src GROUP BY 1 ORDER BY {rank} DESC NULLS LAST, k LIMIT {int(lim)})")
            nd = self.s.rows(f"SELECT count(DISTINCT g{i}) FROM (SELECT {dims[i]} AS g{i} FROM {q(ds)}{w})")[0][0]
            if nd > int(lim):
                meta.setdefault("folded", {})[str(i)] = nd - int(lim)
                gsel[i] = f"CASE WHEN g{i} IN (SELECT k FROM top{i}) THEN CAST(g{i} AS VARCHAR) ELSE {'NULL' if r.get('drop_other') else lit('Other')} END"
        body = f"SELECT {', '.join(f'{g} AS {n}' for g, n in zip(gsel, names))}, {', '.join(vals)}, count(*) AS n FROM src GROUP BY {', '.join(str(i + 1) for i in range(len(names)))}"
        out = f"SELECT * FROM ({body})"
        if r.get("drop_other"):
            out += " WHERE " + " AND ".join(f"{n} IS NOT NULL" for n in names)
        sort = r.get("sort", "value" if len(names) == 1 and not (isinstance(by[0], dict) and (by[0].get("grain") or by[0].get("bins"))) else "key")
        out += {"value": " ORDER BY v0 DESC NULLS LAST, g0", "value up": " ORDER BY v0 NULLS LAST, g0", "key": f" ORDER BY {', '.join(names)}"}.get(sort, f" ORDER BY {', '.join(names)}")
        out += f" LIMIT {int(r.get('max', 20000))}"
        rows = self.s.rows(f"WITH {', '.join(ctes)} {out}")
        cols = names + [f"v{i}" for i in range(len(vals))] + ["n"]
        meta["used"] = meta["total"]
        if rows and len(rows) >= int(r.get("max", 20000)):
            meta["cut"] = True
        for i, d in enumerate(by):
            if isinstance(d, dict) and d.get("grain") == "auto" and self.s.col(ds, d["col"])["type"] == "date":
                meta["grain"] = self.auto_grain(self.within(ds, d["col"], r.get("filter")), d.get("steps", 90))
            if isinstance(d, dict) and d.get("bins") and self.s.col(ds, d["col"])["type"] == "number":
                c = self.within(ds, d["col"], r.get("filter"))
                meta.setdefault("step", {})[str(i)] = nice_step((c["max"] - c["min"]) / d["bins"]) if c["max"] > c["min"] else 1
        word = {"sum": "total", "mean": "average", "sd": "spread of", "distinct": "different"}
        col = lambda d: d["col"] if isinstance(d, dict) else d
        meta["names"] = {**{f"g{i}": col(d) for i, d in enumerate(by)}, **{f"v{i}": "rows" if v.get("agg") == "count" else f"{word.get(v.get('agg', 'sum'), v.get('agg'))} {v['col']}" for i, v in enumerate(r.get("val") or [{"agg": "count"}])}, "n": "rows used"}
        meta["dates"] = [f"g{i}" for i, d in enumerate(by) if self.s.col(ds, col(d))["type"] == "date" and not (isinstance(d, dict) and d.get("grain") in CYCLES)]
        rows = self._whole_steps(r, ds, by[0] if by else None, w, rows, meta)
        return {"cols": {c: [plain(x[i]) for x in rows] for i, c in enumerate(cols)}, "n": len(rows), "meta": meta}

    def _whole_steps(self, r, ds, d, w, rows, meta):
        """Totals for a half-finished first or last week look like a crash. Leave those steps out, and say so."""
        g = (meta.get("grain") or d.get("grain")) if isinstance(d, dict) else None
        if g not in GRAINS or len({x[0] for x in rows}) < 6 or not any(v.get("agg") in ("sum", "count") for v in r.get("val") or [{"agg": "count"}]):
            return rows
        lo, hi = self.s.rows(f"SELECT epoch_ms(min({q(d['col'])})), epoch_ms(max({q(d['col'])})) FROM {q(ds)}{w}")[0]
        a, b = min(x[0] for x in rows), max(x[0] for x in rows)
        ends = lambda x: self.s.rows(f"SELECT epoch_ms(date_trunc('{g}', make_timestamp({int(x)} * 1000)) + INTERVAL 1 {g})")[0][0]
        res = 864e5 if lo % 864e5 == 0 and hi % 864e5 == 0 else .03 * (ends(b) - b)
        bad = {x for x, part in ((a, lo - a > res * 1.01), (b, ends(b) - hi > res * 1.01)) if part}
        if bad:
            meta["part"] = {"step": g, "which": "first and last" if len(bad) > 1 else "first" if a in bad else "last"}
            rows = [x for x in rows if x[0] not in bad]
        return rows

    def _range(self, ds, x, w, r):
        lo, hi, n = self.s.rows(f"SELECT min(v), max(v), count(v) FROM (SELECT {x} v FROM {q(ds)}{w})")[0]
        if not n:
            raise DataError("There are no values to draw after filtering.")
        trim = float(r.get("trim", 0) or 0)
        if trim:
            lo, hi = self.s.rows(f"SELECT quantile_cont(v,{trim / 200}), quantile_cont(v,{1 - trim / 200}) FROM (SELECT {x} v FROM {q(ds)}{w})")[0]
        return float(lo), float(hi), n

    def f_hist(self, r):
        ds, k = r["ds"], max(2, int(r.get("bins", 30)))
        x, w = self.num(ds, r["col"]), self.where(ds, r.get("filter"), [f"{q(r['col'])} IS NOT NULL"])
        lo, hi, n = self._range(ds, x, w, r)
        if hi <= lo:
            lo, hi = lo - .5, hi + .5
        col = self.s.col(ds, r["col"])
        step = nice_step((hi - lo) / k) if r.get("nice", True) and col["type"] == "number" else (hi - lo) / k
        if col.get("whole") and r.get("nice", True):
            step = max(1, round(step))
        a = math.floor(lo / step) * step if r.get("nice", True) and col["type"] == "number" else lo
        nb = max(1, int(math.floor((hi - a) / step + 1e-9)) + 1)
        g = f"CAST({q(r['by'])} AS VARCHAR)" if r.get("by") else "'all'"
        rows = self.s.rows(f"SELECT CAST(floor(({x} - ({a!r})) / {step!r}) AS INT) b, {g} g, count(*) FROM {q(ds)}{w} GROUP BY 1,2")
        groups = {}
        shown = 0
        for b, gg, c in rows:
            if b is None or gg is None or b < 0 or b >= nb:
                continue
            groups.setdefault(gg, [0] * nb)[b] += c
            shown += c
        order = sorted(groups, key=lambda z: -sum(groups[z]))
        lim = int(r.get("groups", 8))
        meta = {"total": n, "used": shown, "outside": n - shown}
        if len(order) > lim:
            meta["folded"] = {"0": len(order) - lim}
            rest = [sum(groups[z][i] for z in order[lim - 1:]) for i in range(nb)]
            order = order[:lim - 1] + ["Other"]
            groups["Other"] = rest
        return {"edges": [a + i * step for i in range(nb + 1)], "groups": order, "counts": [groups[z] for z in order], "meta": meta}

    def f_grid(self, r):
        ds, nx, ny = r["ds"], int(r.get("nx", 40)), int(r.get("ny", 26))
        x, y = self.num(ds, r["x"]), self.num(ds, r["y"])
        w = self.where(ds, r.get("filter"), [f"{q(r['x'])} IS NOT NULL", f"{q(r['y'])} IS NOT NULL"])
        x0, x1, n = self._range(ds, x, w, r)
        y0, y1, _ = self._range(ds, y, w, r)
        x1, y1 = x1 if x1 > x0 else x0 + 1, y1 if y1 > y0 else y0 + 1
        v = AGGS[r.get("agg", "mean")].format(c=self.num(ds, r["z"]), o="rowid") if r.get("z") else "count(*)"
        rows = self.s.rows(f"SELECT least({nx - 1}, CAST(floor((x-({x0!r}))/{(x1 - x0)!r}*{nx}) AS INT)) i, least({ny - 1}, CAST(floor((y-({y0!r}))/{(y1 - y0)!r}*{ny}) AS INT)) j, {v.replace('count(*)', 'count(*)')} v, count(*) n "
                           f"FROM (SELECT {x} x, {y} y, * FROM {q(ds)}{w}) WHERE x BETWEEN {x0!r} AND {x1!r} AND y BETWEEN {y0!r} AND {y1!r} GROUP BY 1,2")
        return {"x": [x0, x1], "y": [y0, y1], "nx": nx, "ny": ny, "i": [a[0] for a in rows], "j": [a[1] for a in rows],
                "v": [plain(a[2]) for a in rows], "n": [a[3] for a in rows], "meta": {"total": n, "used": sum(a[3] for a in rows)}}

    def f_box(self, r):
        ds, x = r["ds"], self.num(r["ds"], r["col"])
        by = self.dim(ds, r["by"], r.get("filter")) if r.get("by") else "'all'"
        need = [f"{q(r['col'])} IS NOT NULL"] + ([f"{q(r['by']['col'] if isinstance(r['by'], dict) else r['by'])} IS NOT NULL"] if r.get("by") else [])
        w = self.where(ds, r.get("filter"), need)
        lim, sort = int(r.get("limit", 20)), {"median": "med DESC", "size": "n DESC", "name": "g"}.get(r.get("sort", "median"), "med DESC")
        k = float(r.get("whisker", 1.5))
        ng = self.s.rows(f"SELECT count(DISTINCT {by}) FROM {q(ds)}{w}")[0][0]
        rows = self.s.rows(f"""WITH s AS (SELECT {by} g, {x} v FROM {q(ds)}{w}), keep AS (SELECT g FROM s GROUP BY 1 ORDER BY count(*) DESC, g LIMIT {lim}),
          b AS (SELECT g, count(*) n, min(v) lo, quantile_cont(v,.05) p5, quantile_cont(v,.125) p12, quantile_cont(v,.25) q1, median(v) med, quantile_cont(v,.75) q3, quantile_cont(v,.875) p87, quantile_cont(v,.95) p95, max(v) hi, avg(v) mean, stddev_samp(v) sd FROM s WHERE g IN (SELECT g FROM keep) GROUP BY 1)
          SELECT b.*, (SELECT min(v) FROM s WHERE s.g=b.g AND v >= q1-{k}*(q3-q1)) wl, (SELECT max(v) FROM s WHERE s.g=b.g AND v <= q3+{k}*(q3-q1)) wh FROM b ORDER BY {sort}""")
        names = ["g", "n", "lo", "p5", "p12", "q1", "med", "q3", "p87", "p95", "hi", "mean", "sd", "wl", "wh"]
        cols = {c: [plain(a[i]) for a in rows] for i, c in enumerate(names)}
        out = self.s.rows(f"""WITH s AS (SELECT {by} g, {x} v FROM {q(ds)}{w}), b AS (SELECT g, quantile_cont(v,.25) q1, quantile_cont(v,.75) q3 FROM s GROUP BY 1)
          SELECT s.g, s.v FROM s JOIN b USING (g) WHERE (v < q1-{k}*(q3-q1) OR v > q3+{k}*(q3-q1)) ORDER BY hash(v) LIMIT 1500""")
        keep = set(cols["g"])
        meta = {"total": sum(cols["n"]), "used": sum(cols["n"])}
        if ng > lim:
            meta["folded"] = {"0": ng - lim}
        return {"cols": cols, "n": len(rows), "out": [[plain(a), plain(b)] for a, b in out if a in keep], "meta": meta}

    def f_value(self, r):
        """Single numbers, with an optional trend over time."""
        ds = r["ds"]
        w = self.where(ds, r.get("filter"))
        out = []
        for v in r["val"]:
            a = v.get("agg", "sum")
            c = "1" if a == "count" else q(v["col"]) if a == "distinct" else self.num(ds, v["col"])
            out.append(plain(self.s.rows(f"SELECT {AGGS[a].format(c=c, o='rowid')} FROM {q(ds)}{w}")[0][0]))
        n = self.s.rows(f"SELECT count(*) FROM {q(ds)}{w}")[0][0]
        return {"values": out, "meta": {"total": n, "used": n}}

    def f_stat(self, r):
        """Statistics that need more than SQL. Each one lives in patterns/stats.py."""
        fn = stats.FRAMES.get(r["fn"])
        if not fn:
            raise DataError(f"Unknown analysis {r['fn']!r}.")
        return fn(self, r)

    # ---- shared by the analyses ------------------------------------------
    def series(self, r, max_n=4000):
        """One evenly spaced series: value per time step (or per row order)."""
        ds, y, t = r["ds"], r.get("y"), r.get("t")
        agg = r.get("agg", "mean") if y else "count"
        if t and self.s.col(ds, t)["type"] == "date":
            g = r.get("grain", "auto")
            if g == "auto":
                g = self.auto_grain(self.within(ds, t, r.get("filter")), 400)
            f = self.f_group({"ds": ds, "by": [{"col": t, "grain": g}], "val": [{"col": y, "agg": agg}], "sort": "key", "filter": r.get("filter"), "max": 100000})
            xs, ys = f["cols"]["g0"], f["cols"]["v0"]
            xs, ys, filled = fill_gaps(xs, ys, g, 0.0 if agg in ("count", "sum") else None)
            return xs[-max_n:], ys[-max_n:], {"total": f["meta"]["total"], "used": f["meta"]["total"], "grain": g, "filled": filled, "cut": len(xs) > max_n}
        order = t or None
        f = self.f_rows({"ds": ds, "cols": [c for c in (t, y) if c], "need": [c for c in (t, y) if c], "limit": 60000, "order": order, "evenly": t, "filter": r.get("filter")})
        ys = f["cols"][y][:max_n] if y else []
        xs = f["cols"][t][:max_n] if t else list(range(len(ys)))
        return xs, ys, {**f["meta"], "grain": None, "cut": f["n"] > max_n}


def nice_step(x):
    if not x or not math.isfinite(x) or x <= 0:
        return 1.0
    p = 10 ** math.floor(math.log10(x))
    for m in (1, 2, 2.5, 5, 10):
        if x <= m * p * 1.0001:
            return float(f"{m * p:.12g}")
    return 10 * p


def fill_gaps(xs, ys, grain, value):
    """Make the time steps even. Missing steps become zero for counts and sums, or a straight line between neighbours."""
    if len(xs) < 3:
        return xs, ys, 0
    e = dt.datetime(1970, 1, 1)
    steps, cur, end = [], e + dt.timedelta(milliseconds=xs[0]), xs[-1]
    fixed = {"minute": 60e3, "hour": 36e5, "day": 864e5, "week": 6048e5}
    if grain in fixed:
        n = int((end - xs[0]) / fixed[grain]) + 1
        if n > 200000:
            return xs, ys, 0
        steps = [int(xs[0] + i * fixed[grain]) for i in range(n)]
    else:
        add = {"month": 1, "quarter": 3, "year": 12}[grain]
        while (ms := int((cur - e).total_seconds() * 1000)) <= end:
            steps.append(ms)
            m = cur.month - 1 + add
            cur = cur.replace(year=cur.year + m // 12, month=m % 12 + 1)
    have = dict(zip(xs, ys))
    out, last, miss = [], None, 0
    for i, s in enumerate(steps):
        v = have.get(s)
        if v is None:
            miss += 1
            v = value
        out.append(v)
    if value is None:  # straight line across gaps
        idx = [i for i, v in enumerate(out) if v is not None]
        for a, b in zip(idx, idx[1:]):
            for i in range(a + 1, b):
                out[i] = out[a] + (out[b] - out[a]) * (i - a) / (b - a)
    return steps, out, miss
