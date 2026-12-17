"""The referee: Claude looks for patterns, and this decides which ones are real.

When a hunt starts, part of the rows is locked away where nothing Claude can call will read it. Claude explores the
rest, then writes its ideas down. Only then does Chart-MCP test them on the locked rows: all at once, one time each,
with a bar that rises with every idea ever tried on that data. Each idea is a small query plus a claim about its
result. Chart-MCP runs the query itself and does its own arithmetic, so a verdict never rests on Claude's word."""
import math
import re
import secrets

import duckdb
import numpy as np
from scipy import stats as st

from ..data import DataError, q
from .find import num, say

SURE, LOCKED, MOST = .05, .4, 40
HIDE = "_held_"                  # no query from outside may name a table starting like this
CLAIMS = {"higher": "y is higher on rows where `when` is true", "lower": "y is lower on rows where `when` is true",
          "rises": "y goes up as x goes up", "falls": "y goes down as x goes up",
          "above": "the average of y is above `value`", "below": "the average of y is below `value`"}
UP = {"higher": 1, "rises": 1, "above": 1, "lower": -1, "falls": -1, "below": -1}
CHANCY = re.compile(r"^(random|uuid|gen_random_uuid|uuidv\d|setseed|now|today|get_current_|current_|transaction_timestamp|unnest|generate_series|generate_subscripts|range|nextval|currval)", re.I)


# ---- the arithmetic --------------------------------------------------------
def swell(h):
    """How many times over the steps of a series repeat each other: 1 for independent steps, more when they echo."""
    n = len(h)
    z = h - h.mean()
    v = (z * z).sum()
    if n < 8 or v <= 0:
        return 1.0
    k = min(n // 3, 400)
    f = np.fft.rfft(z, 2 * n)
    ac = np.fft.irfft(f * f.conj())[1:k + 1] / v
    quiet = np.abs(ac) < 1.96 / math.sqrt(n)
    stop = next((i for i in range(len(ac) - 2) if quiet[i:i + 3].all()), len(ac))      # past here it's only noise
    return 1 + 2 * max(0.0, float(np.cumsum(ac[:stop]).max(initial=0)))


def p_mean(s, t=None, unit=None):
    """Chance of a mean this far above zero by luck alone, when rows sharing a moment or a unit may move together."""
    worst = 0.0
    n = len(s)
    if not np.any(s):
        return 1.0
    for key, ordered in ((t, True), (unit, False)):
        if key is None and not (key is t and unit is None):
            continue
        if key is None:
            h, size = s, np.ones(n)
        else:
            _, code = np.unique(key, return_inverse=True)
            h, size = np.bincount(code, s), np.bincount(code)
        g = len(h)
        if g < 5:
            return 1.0
        m = s.mean()
        off = h - m * size
        grow = swell(off) if ordered and key is not None else 1.0
        var = (off ** 2).sum() * g / (g - 1) * grow
        worst = max(worst, float(st.t.sf(m * n / math.sqrt(var), max(1.0, g / grow - 1))) if var > 0 else (0.0 if m > 0 else 1.0))
        if grow > 2:      # a drifting line hides how much it echoes. Ask a blunter question: do separate stretches of it agree?
            k = int(np.clip(g / grow / 3, 3, 12))
            part = np.arange(g) * k // g
            each = np.bincount(part, h) / np.bincount(part, size)
            sd = each.std(ddof=1)
            worst = max(worst, float(st.t.sf(each.mean() / (sd / math.sqrt(k)), k - 1)) if sd > 0 else 0.0)
    return worst


def tame(v):
    return np.clip(v, *np.quantile(v, [.01, .99])) if len(np.unique(v)) > 2 else v


def within(v, code):
    """What's left of v once each stratum's own average is taken out."""
    return v - (np.bincount(code, v) / np.maximum(1, np.bincount(code)))[code]


def judge(y, sign, x=None, value=None, t=None, unit=None, strata=None):
    """One-sided. Both the order of the values and their size must agree, so a few huge rows can't carry a claim."""
    if x is None:
        return p_mean(sign * (tame(y) - value), t, unit)
    worst = 0.0
    for a, b in ((st.rankdata(x), st.rankdata(y)), (tame(x), tame(y))):
        a, b = (within(v, strata) for v in (a, b)) if strata is not None else (a - a.mean(), b - b.mean())
        worst = max(worst, p_mean(sign * a * b, t, unit))
    return worst


def buckets(t):
    """Moments grouped into the coarsest clock step that still leaves plenty of steps, so one wild day counts once."""
    for ms in (864e5, 36e5, 6e4):
        k = np.floor(t / ms)
        if len(np.unique(k)) >= 40:
            return k
    return t


# ---- the hunt --------------------------------------------------------------
class Hunt:
    """One search over one dataset. `open` is the part Claude may read; `held` is the part it can't."""

    def __init__(self, store, ds, who, about="", unit=None, split_by=None, seen=False, before=0):
        self.s, self.ds, self.who, self.about, self.unit, self.seen, self.before = store, ds["id"], who, str(about or "")[:400], unit, seen, before
        self.name, self.ideas, self.n, self.held, self.open, self.notes = ds["name"], [], 0, None, None, []
        if ds["rows"] < 100:
            raise DataError("That's under 100 rows. Locking some away would leave too few to learn from or to test on.")
        if unit:
            store.col(self.ds, unit)
        dates = [c["name"] for c in ds["columns"] if c["type"] == "date"]
        if split_by and split_by != "random" and split_by not in dates:
            raise DataError(f"split_by takes a date column or \"random\". Dates here: {', '.join(dates) or 'none'}.")
        self.date = None if split_by == "random" else split_by or (dates[0] if dates else None)
        cut = store.rows(f"SELECT epoch_us(quantile_disc({q(self.date)}, {1 - LOCKED})) FROM {q(self.ds)}")[0][0] if self.date else None
        late = f"epoch_us({q(self.date)}) > {cut}" if cut is not None else None
        if late and store.rows(f"SELECT count(*) FILTER ({late}) FROM {q(self.ds)}")[0][0] < .15 * ds["rows"]:
            late = None
        if not late:
            self.date = None
            key = q(unit) if unit else "rowid"
            late = f"hash(CAST({key} AS VARCHAR) || 'held back') % 1000 < {int(LOCKED * 1000)}"
        held = HIDE + secrets.token_hex(6)
        with store.lock:
            try:
                store.main.execute(f"CREATE TABLE {q(held)} AS SELECT * FROM {q(self.ds)} WHERE coalesce({late}, false) ORDER BY rowid")
            except duckdb.OutOfMemoryException:
                raise DataError("There isn't enough memory to lock part of this data away. Close other datasets, or keep fewer columns.") from None
            self.held, self.locked = held, store.rows(f"SELECT count(*) FROM {q(held)}")[0][0]
            try:
                if self.locked < 40:
                    raise DataError("Too few rows would be locked away to test anything. Try split_by=\"random\", or more data.")
                d = store.derive(f"SELECT * FROM {q(self.ds)} WHERE NOT coalesce({late}, false) ORDER BY rowid", ds["name"] + " open rows")
            except Exception:
                self.drop()
                raise
        # rows with no date stay open: there's no telling which side of the line they belong on
        self.open, self.rows = d["id"], d["rows"]
        self.how = f"the last {self.locked / (self.locked + self.rows):.0%} of rows by {say(self.date)}" if self.date else f"every row of {LOCKED:.0%} of the {say(unit)} values, picked at random" if unit else "rows picked at random"

    def drop(self):
        if self.held:
            self.s.main.execute(f"DROP TABLE IF EXISTS {q(self.held)}")
            self.held = None

    def public(self):
        return {"ds": self.ds, "open": self.open, "name": self.name, "about": self.about, "rows": self.rows, "locked": self.locked, "how": self.how, "who": self.who,
                "ideas": [{k: i[k] for k in ("id", "text", "checks", "proof")} for i in self.ideas]}

    # ---- reading an idea ---------------------------------------------------
    def shape(self, sql):
        """An idea's query may reshape its rows, but never copy them, pick them by chance, or reach past its own data."""
        clean, tree, tables = self.s.parse(sql)
        if {t.lower() for t in tables} != {self.open.lower()}:
            raise DataError(f"An idea's query reads {self.open} and nothing else. Chart-MCP runs the same query on the locked rows.")

        def walk(o):
            if isinstance(o, dict):
                k, fn = o.get("type"), o.get("function_name") or ""
                if k == "BASE_TABLE" and (o.get("schema_name") or o.get("catalog_name")):
                    raise DataError(f"Write the table as {self.open}, without a schema in front.")
                if k in ("JOIN", "SET_OPERATION_NODE", "TABLE_FUNCTION", "RECURSIVE_CTE_NODE", "PIVOT", "SHOW_REF") or len(o.get("group_sets") or []) > 1:
                    raise DataError("An idea's query can filter, group and use window functions, but not join, union or expand rows: that could count a row twice.")
                if k == "COLUMN_REF" and len(o.get("column_names") or []) == 1 and CHANCY.match(o["column_names"][0]) and o["column_names"][0].lower() not in self.columns():
                    raise DataError(f"{o['column_names'][0]} isn't allowed in an idea: the answer would change from run to run.")
                if CHANCY.match(fn):
                    raise DataError(f"{fn} isn't allowed in an idea: it makes up rows or values.")
                if not self.date and re.match(r"WINDOW_(LAG|LEAD)", str(k)):
                    raise DataError("These rows were locked at random, so the row before isn't reliably there. Ideas about order need a date column.")
                if o.get("sample"):
                    raise DataError("An idea can't sample its rows.")
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(tree)
        return clean

    def columns(self):
        return {c["name"].lower() for c in self.s.get(self.open)["columns"]}

    def fetch(self, idea, table):
        """The idea's columns from one side of the split. Naming the table in a WITH makes the same query read either side."""
        sql = f"WITH {q(self.open)} AS (SELECT * FROM {q(table)}) SELECT * FROM ({idea['sql']})"
        try:
            with self.s.lock:
                kinds = {r[0]: r[1] for r in self.s.main.execute("DESCRIBE " + sql).fetchall()}
                need = [idea[k] for k in ("y", "x", "when", "unit") if idea.get(k)] + (idea.get("within") or [])
                for c in need:
                    if c not in kinds:
                        raise DataError(f"The query has no column {c!r}. It gives: {', '.join(kinds)}.")
                when = next((c for c, t in kinds.items() if t.startswith(("TIMESTAMP", "DATE"))), None) if self.date else None
                if self.date and not when:
                    raise DataError(f"Keep a date in the query's result (like {self.date}), so days that move together aren't counted as separate proof.")
                cols = []
                for k in ("y", "x"):
                    if idea.get(k):
                        c = q(idea[k])
                        if kinds[idea[k]].startswith(("TIMESTAMP", "DATE")):
                            c = f"epoch_ms(CAST({c} AS TIMESTAMP))"
                        elif not re.match(r"(U?(TINY|SMALL|BIG|HUGE)?INT|INTEGER|UINTEGER|DOUBLE|FLOAT|DECIMAL|BOOLEAN)", kinds[idea[k]]):
                            raise DataError(f"{idea[k]!r} has to be a number or true/false.")
                        cols.append(f"CAST({c} AS DOUBLE)")
                    else:
                        cols.append("NULL")
                if idea.get("when") and kinds[idea["when"]] != "BOOLEAN":
                    raise DataError(f"{idea['when']!r} has to be true or false, like (weekday >= 6) AS weekend.")
                cols.append(f"CAST({q(idea['when'])} AS DOUBLE)" if idea.get("when") else "NULL")
                cols.append(f"epoch_ms(CAST({q(when)} AS TIMESTAMP))" if when else "NULL")
                cols.append(f"CAST({q(idea['unit'])} AS VARCHAR)" if idea.get("unit") else "NULL")
                extra = [(f"CAST({q(c)} AS DOUBLE)" if not kinds[c].startswith(("VARCHAR", "TIMESTAMP", "DATE")) else f"CAST({q(c)} AS VARCHAR)") for c in idea.get("within") or []]
                rows = self.s.main.execute(f"WITH {q(self.open)} AS (SELECT * FROM {q(table)}) SELECT {', '.join(cols + extra)} FROM ({idea['sql']})").fetchall()
        except duckdb.Error as e:
            raise DataError(re.sub(HIDE + r"\w*", "the rows", str(e).splitlines()[0])[:300]) from None
        size = self.locked if table == self.held else self.rows
        if len(rows) > size:
            raise DataError("The query gives back more rows than it was given.")
        f = lambda i: np.array([np.nan if r[i] is None else r[i] for r in rows], float)
        y, x = f(0), f(2) if idea.get("when") else f(1) if idea.get("x") else None
        ok = np.isfinite(y) & (np.isfinite(x) if x is not None else True)
        t, unit, strata = f(3) if when else None, None, None
        if t is not None:
            ok &= np.isfinite(t)
        if idea.get("unit"):
            unit = np.array([str(r[4]) for r in rows], object)[ok]
        if idea.get("within"):
            strata = np.zeros(int(ok.sum()), int)
            for i in range(len(extra)):
                v = np.array([r[5 + i] for r, o in zip(rows, ok) if o], object)
                if len(v) and all(isinstance(a, (int, float)) or a is None for a in v) and len(set(v)) > 12:      # a number: compare like with like, in tenths
                    z = np.array([np.nan if a is None else a for a in v], float)
                    v = np.where(np.isfinite(z), np.searchsorted(np.unique(np.nanquantile(z, np.linspace(0, 1, 11)[1:-1])), z), -1)
                _, code = np.unique([str(a) for a in v], return_inverse=True)
                _, strata = np.unique(strata * (code.max(initial=0) + 1) + code, return_inverse=True)
        t = buckets(t[ok]) if t is not None and ok.any() else None
        return {"y": y[ok], "x": x[ok] if x is not None else None, "t": t, "unit": unit, "strata": strata}

    def enough(self, idea, d):
        n = len(d["y"])
        if n < 30:
            return f"only {n} usable rows"
        if idea.get("when"):
            k = int(d["x"].sum())
            if min(k, n - k) < 10:
                return f"only {min(k, n - k)} rows where {say(idea['when'])} is {'true' if k < n - k else 'false'}"
        for k, word in (("t", "separate moments"), ("unit", "separate " + say(idea.get("unit") or "units"))):
            if d[k] is not None and len(np.unique(d[k])) < 8:
                return f"only {len(np.unique(d[k]))} {word}"
        return None

    def measure(self, idea, d):
        """The size of the thing, in words and as one number to compare sides by."""
        y, x = d["y"], d["x"]
        if x is None:
            return float(y.mean() - idea["value"]), f"average {num(y.mean())}"
        if idea.get("when"):
            a, b = float(y[x > 0].mean()), float(y[x == 0].mean())
            if d["strata"] is not None:                       # the gap with each stratum's own level taken out
                xs, ys = within(x, d["strata"]), within(y, d["strata"])
                gap = float((xs * ys).sum() / max((xs * xs).sum(), 1e-12))
                return gap, f"{num(a)} against {num(b)}, a gap of {num(gap)} once {', '.join(say(c) for c in idea['within'])} is evened out"
            return a - b, f"{num(a)} against {num(b)}"
        a, b = st.rankdata(x), st.rankdata(y)
        if d["strata"] is not None:
            a, b = within(a, d["strata"]), within(b, d["strata"])
        r = float(np.corrcoef(a, b)[0, 1]) if np.ptp(a) > 0 and np.ptp(b) > 0 else 0.0
        xs, ys = (within(x, d["strata"]), within(y, d["strata"])) if d["strata"] is not None else (x - x.mean(), y - y.mean())
        tilt = float((xs * ys).sum() / max((xs * xs).sum(), 1e-300))
        step = np.ptp(x) < 1e10 and tilt * r > 0          # dates arrive as milliseconds, where "per one" means nothing
        return r, f"link {r:+.2f}" + (f", about {num(tilt)} for each step of 1 in {say(idea['x'])}" if step else "")

    def test(self, idea, d):
        return judge(d["y"], UP[idea["claim"]], d["x"], idea.get("value"), d["t"], d["unit"], d["strata"])

    def add(self, a, chart=None):
        """Write one idea down. It's tried on the open rows straight away, so a typo shows now and not at the test."""
        if len(self.ideas) >= MOST:
            raise DataError(f"That's {MOST} ideas, the most one hunt takes. Drop weak ones: every idea makes the bar higher for the rest.")
        claim, text = a.get("claim"), str(a.get("idea") or "").strip()
        if claim not in CLAIMS:
            raise DataError("claim must be one of: " + "; ".join(f"{k} ({v})" for k, v in CLAIMS.items()) + ".")
        if not text:
            raise DataError("Say the idea in one plain sentence (`idea`).")
        i = {"claim": claim, "text": text[:400], "sql": self.shape(a["sql"]), "y": a.get("y"), "unit": a.get("unit"), "chart": chart,
             "within": [a["within"]] if isinstance(a.get("within"), str) else list(a.get("within") or [])}
        if not i["y"]:
            raise DataError("Name the result column being claimed about (`y`).")
        want = "when" if claim in ("higher", "lower") else "x" if claim in ("rises", "falls") else "value"
        if a.get(want) is None:
            raise DataError(f"{claim!r} needs `{want}`: {CLAIMS[claim]}.")
        i[want] = float(a[want]) if want == "value" else a[want]
        seen = self.fetch(i, self.open)
        short = self.enough(i, seen)
        if short:
            raise DataError(f"Too little to go on in the open rows: {short}.")
        if seen["x"] is not None and np.ptp(seen["x"]) > 0 and np.ptp(seen["y"]) > 0:
            split = i.get("when") and (seen["y"][seen["x"] > 0].min() > seen["y"][seen["x"] == 0].max() or seen["y"][seen["x"] > 0].max() < seen["y"][seen["x"] == 0].min())
            if split or not i.get("when") and abs(np.corrcoef(st.rankdata(seen["x"]), st.rankdata(seen["y"]))[0, 1]) > .985:
                raise DataError("The two sides of this match almost perfectly, which means one is made out of the other. That's a definition, not a pattern.")
        # only counts are read here, never values: an idea about something that can't recur has to be told so before the test
        short = self.enough(i, self.fetch(i, self.held))
        if short:
            raise DataError(f"This can't be tested: the locked rows have {short}. Something that happened once can be pointed out, but not confirmed.")
        size, words = self.measure(i, seen)
        p = self.test(i, seen)
        self.n += 1
        c, y = claim, say(i["y"])
        i["checks"] = (f"Checked: {c} {y} when {say(i['when'])}" if want == "when" else f"Checked: {y} going {'up' if c == 'rises' else 'down'} as {say(i['x'])} goes up" if want == "x" else f"Checked: average {y} {c} {num(i['value'])}") \
            + (f", comparing rows with the same {' and '.join(say(w) for w in i['within'])}" if i["within"] else "") + "."
        i.update(id=f"i{self.n}", size=size, words=words, proof=f"Open rows: {words}.")
        self.ideas.append(i)
        out = {"id": i["id"], "checks": i["checks"], "open_rows": words, "luck": float(f"{p:.2g}"), "written_down": len(self.ideas)}
        if p > .05:
            out["warning"] = "This isn't clear even in the open rows, where it was found. Drop it unless you have a strong reason: it raises the bar for the others."
        return out

    def settle(self):
        """Break the lock once. Every idea is tested, whatever Claude now thinks of it."""
        if not self.ideas:
            raise DataError("Write at least one idea down first. If nothing looked real, stop the hunt and say so.")
        got = []
        for i in self.ideas:
            d = self.fetch(i, self.held)
            got.append((i, *self.measure(i, d), self.test(i, d), len(d["y"])))
        tried = self.before + len(got)
        bar = SURE / tried               # the same for every idea: sure ones passing must not make it easier for the last one
        out = []
        for i, size, words, p, n in got:
            verdict = "held up" if p <= bar else "not sure" if p < SURE else "didn't hold"
            faded = verdict == "held up" and abs(size) < .5 * abs(i["size"])
            proof = f"{i['checks']} Open rows: {i['words']}. Locked rows: {words}. Luck alone would do that well {luck(p)} ({n:,} rows)."
            if size * UP[i["claim"]] < 0:
                proof = f"{i['checks']} Open rows: {i['words']}. Locked rows: {words}, which is the other way round ({n:,} rows)."
            if faded:
                proof += " It's under half the size it first looked."
            if verdict == "not sure":
                proof += f" On its own that would pass, but not after trying {tried} ideas."
            chart = i["chart"] or None
            out.append({"kind": "idea", "id": i["id"], "text": i["text"], "proof": proof, "held": verdict == "held up", "verdict": verdict, "p": p, "sql": i["sql"], "chart": chart})
        out.sort(key=lambda f: (["held up", "not sure", "didn't hold"].index(f["verdict"]), f["p"]))
        for f in out:
            f["p"] = float(f"{f['p']:.2g}")
        notes = list(self.notes)
        if self.seen:
            notes.append("Claude had read from this data before the rows were locked, so treat these as less certain.")
        if self.before:
            notes.append(f"Rows from this data were tested before. Those {self.before} earlier ideas count towards the bar too.")
        return {"ds": self.ds, "by": self.who, "about": self.about, "found": out, "tried": tried, "rows": self.rows + self.locked, "locked": self.locked, "how": self.how, "notes": notes}


def luck(p):
    if p >= .01:
        return f"{p:.0%} of the time"
    return "less than once in a million" if p < 1e-6 else f"once in {int(float(f'{1 / p:.1g}')):,}"
