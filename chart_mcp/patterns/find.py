"""Search a dataset for patterns, in plain sentences.

Three guards against reporting luck:
1. Find on one part of the rows, check on the part kept back. Dated rows: find in the first 60% of time, check in the rest.
2. Every test counts towards `tried`, and the bar rises with it.
3. Rows that depend on their neighbours count for less. Two wandering lines that only look related don't pass."""
import datetime as dt
import math
import re
import time
from itertools import combinations

import numpy as np
from scipy import signal
from scipy import stats as st

from . import stats

ROWS, SURE, CHECK = 30000, .01, .01
WORD = {"minute": "minute", "hour": "hour", "day": "day", "week": "week", "month": "month", "quarter": "quarter", "year": "year"}


def say(name):
    return re.sub(r"[_\s]+", " ", str(name)).strip()


def called(col, v):
    """A yes/no value means nothing without its column."""
    return f"{say(col)} {v}" if str(v).lower() in ("true", "false", "yes", "no", "0", "1", "y", "n", "t", "f") else str(v)


def cap(t):
    return t[:1].upper() + t[1:]


def num(v):
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.3g}B"
    if a >= 1e6:
        return f"{v / 1e6:.3g}M"
    if a >= 1e4:
        return f"{v / 1e3:.3g}K"
    return f"{v:,.0f}" if a >= 100 else f"{v:.3g}"


def pct(a, b):
    return f"{abs(b - a) / abs(a):.0%}" if a and abs(b - a) / abs(a) < 10 else None


def day(ms, grain):
    d = dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=float(ms))
    if grain in ("minute", "hour"):
        return f"{d:%b} {d.day}, {d.year} {d:%H:%M}"
    return f"{d:%B} {d.year}" if grain in ("month", "quarter") else str(d.year) if grain == "year" else f"{d:%b} {d.day}, {d.year}"


def steps(n, grain):
    w = WORD.get(grain, "step")
    special = {("day", 7): "week", ("hour", 24): "day", ("hour", 168): "week", ("month", 12): "year", ("quarter", 4): "year", ("week", 52): "year", ("minute", 60): "hour", ("minute", 1440): "day"}.get((grain, n))
    return f"{n} {w}{'s' if n != 1 else ''}" + (f" (once a {special})" if special else "")


# ---- how many independent rows is this really worth? ----------------------
def echo(z, k=400):
    n = len(z)
    z = z - z.mean()
    v = (z * z).sum()
    return signal.correlate(z, z, "full", "fft")[n:n + min(k, n // 3)] / v if v > 0 else np.zeros(min(k, n // 3))


def fluke(s, i):
    """Chance that a step this far out turns up anyway, judging the tail from the other steps."""
    rest = np.sort(np.delete(s, i))[::-1]
    k = max(12, len(rest) // 12)
    edge = rest[k]
    if edge <= 0:
        return 0.0
    heavy = float(np.mean(np.log(rest[:k] / edge)))          # Hill: how slowly the tail dies away
    heavy *= 1 + 2 / math.sqrt(k)
    return float(min(1.0, k * (s[i] / edge) ** (-1 / max(heavy, .03))))


def worth(a, b):
    """Effective number of pairs, from how much each column echoes itself (Bartlett)."""
    n = len(a)
    if n < 12:
        return n
    p = echo(a) * echo(b)
    grow = np.cumsum(p)
    return float(np.clip(n / (1 + 2 * max(0.0, float(grow.max()) if len(grow) else 0)), 3, n))


def p_link(r, n):
    if n <= 4:
        return 1.0
    r = min(abs(r), .999999)
    return float(2 * st.t.sf(r * math.sqrt((n - 2) / (1 - r * r)), n - 2))


def rank(v):
    return st.rankdata(v)


def eta(y, g):
    """Share of the ups and downs in y that the groups account for, with a p-value."""
    n, k = len(y), g.max() + 1
    m = y.mean()
    c = np.bincount(g, minlength=k)
    s = np.bincount(g, y, minlength=k)
    used = c > 0
    tot = ((y - m) ** 2).sum()
    if tot <= 0 or used.sum() < 2:
        return 0.0
    return float((c[used] * (s[used] / c[used] - m) ** 2).sum() / tot)


def tame(v):
    """The values themselves, with the far tails pulled in."""
    return np.clip(v, *np.quantile(v, [.01, .99]))


def only_ranks(x, y, r):
    """True when two columns line up by rank but their averages don't move together, as with a yes/no result minus its odds."""
    def c(u, v):
        return float(np.corrcoef(u, v)[0, 1]) if np.ptp(u) > 0 and np.ptp(v) > 0 else r      # nothing left after trimming: can't judge
    return min(c(rank(x), tame(y)) * np.sign(r), c(tame(x), rank(y)) * np.sign(r)) < .25 * abs(r)


def fold(y, per):
    """Lay a line over itself every `per` steps: the usual shape of one cycle, and the share of the ups and downs it explains."""
    k = max(2, int(round(per)))
    g = np.minimum((np.arange(len(y)) % per) / per * k, k - 1).astype(int) if abs(per - k) > 1e-9 else np.arange(len(y)) % k
    wave = np.array([np.median(y[g == j]) if (g == j).any() else np.median(y) for j in range(k)])
    e, n = eta(tame(y) if np.ptp(tame(y)) > 0 else y, g), len(y)
    return wave, max(0.0, 1 - (1 - e) * (n - 1) / max(1, n - k))


def p_eta(e, k, n):
    if n <= k + 2 or k < 2:
        return 1.0
    return float(st.f.sf((e / (k - 1)) / max((1 - e) / (n - k), 1e-12), k - 1, n - k))


class Hunt:
    def __init__(self, e, ds, flt, target):
        self.e, self.ds, self.flt, self.target, self.tried, self.hits, self.cyc = e, ds, flt, target, 0, [], {}
        d = e.s.get(ds)
        usable = [c for c in d["columns"] if c["distinct"] > 1 and not c.get("id") and c["nulls"] < .7 * d["rows"]]
        usable = [c for c in usable if c["type"] != "number" or not re.search(r"(^|[_\s])id$|[a-z]I[dD]$", c["name"])]      # ids are names, not amounts
        self.info = {c["name"]: c for c in usable}
        self.dates = [c["name"] for c in usable if c["type"] == "date"]
        self.date = self.dates[0] if self.dates else None
        self.nums = [c["name"] for c in usable if c["type"] == "number" and c.get("geo") not in ("lat", "lon", "county")][:30]
        self.cats = [c["name"] for c in usable if c["type"] == "category" and c["distinct"] <= 40][:12]
        cols = self.nums + self.cats + ([self.date] if self.date else [])
        f = e.f_rows({"ds": ds, "cols": cols, "limit": ROWS, "filter": flt, "evenly": self.date, "order": self.date}) if cols else {"cols": {}, "n": 0, "meta": {"total": 0}}
        self.n, self.total = f["n"], f["meta"]["total"]
        self.x = {c: np.array([np.nan if v is None else v for v in f["cols"][c]], float) for c in self.nums}
        self.g = {}
        for c in self.cats:
            names, code = np.unique(["" if v is None else str(v) for v in f["cols"][c]], return_inverse=True)
            self.g[c] = (names, code)
        if self.date:
            t = np.array([np.nan if v is None else v for v in f["cols"][self.date]], float)
            self.a = t <= np.nanquantile(t, .6) if np.isfinite(t).any() else np.zeros(self.n, bool)
            self.b = np.isfinite(t) & ~self.a
            if self.b.sum() < .15 * self.n:
                self.a = None
        else:
            self.a = None
        self.split = "in the last 40% of the time covered" if self.a is not None else "on the half kept back"
        if self.a is None:
            self.a = np.random.default_rng(stats.RNG).random(self.n) < .5
            self.b = ~self.a
        self.t = t if self.date else None
        self.wander = self.wanderers()
        self.every = list(self.nums)
        self.keep_one()

    def wanderers(self):
        """Columns whose rows depend on the rows before them. A file that's merely sorted doesn't count."""
        out = set()
        v = {c: np.where(np.isfinite(x), x, np.nanmedian(x)) for c, x in self.x.items()}
        if not self.date:
            for x in v.values():
                d = np.diff(x)
                if len(d) > 5 and ((d >= 0).all() or (d <= 0).all()) and d.any() and not (d == d[0]).all():
                    return out
        for c, x in v.items():
            z = rank(x)
            if not self.date:      # rows listed group by group aren't a story over time
                for _, code in self.g.values():
                    k = np.bincount(code)
                    if len(k) < len(z) / 8:
                        z = min((z, z - (np.bincount(code, z) / np.maximum(1, k))[code]), key=np.var)
            if len(z) > 12 and np.ptp(z) > 0 and echo(z, 3).max(initial=0) > max(.15, 3 / math.sqrt(len(z))):
                out.add(c)
        return out

    def count(self, a, b, *cols):
        """Independent rows behind a test. Only a pair that both depend on their neighbours is marked down."""
        return worth(a, b) if self.date or all(c in self.wander for c in cols if c in self.x) else len(a)

    def who(self, y, hit, usual):
        """Which group, if any, is behind a change over time."""
        if y not in self.x or self.t is None:
            return ""
        v = self.x[y]
        for c in self.cats:
            names, code = self.g[c]
            if len(names) < 3 or len(names) > 25:
                continue
            ok = np.isfinite(v)
            a, b = (np.array([v[ok & m & (code == i)].sum() / max(1, (ok & m).sum()) for i in range(len(names))]) for m in (usual, hit))
            d = b - a
            i = int(np.abs(d).argmax())
            if abs(d.sum()) > 0 and .7 < d[i] / d.sum() < 1.6 and np.abs(np.delete(d, i)).max() < .3 * abs(d[i]):
                return f" It comes mostly from {names[i]}."
        return ""

    def keep_one(self):
        """Columns that are copies of each other get said once, not in every finding."""
        self.twins = []
        for group in (self.nums, self.cats):
            for a, b in combinations(list(group), 2):
                if a not in group or b not in group:
                    continue
                if group is self.nums:
                    ok = np.isfinite(self.x[a]) & np.isfinite(self.x[b])
                    same = ok.sum() > 20 and np.ptp(self.x[a][ok]) > 0 and np.ptp(self.x[b][ok]) > 0 and abs(np.corrcoef(self.x[a][ok], self.x[b][ok])[0, 1]) > .97
                else:
                    (na, ca), (nb, cb) = self.g[a], self.g[b]
                    same = len(na) == len(nb) and len(np.unique(ca * 1000 + cb)) == len(na)
                if same:
                    drop = a if b == self.target else b
                    group.remove(drop)
                    self.twins.append((a if drop == b else b, drop, group is self.nums))

    def wants(self, *cols):
        return not self.target or self.target in cols

    def add(self, kind, text, proof, p, size, held, chart, when=None):
        self.hits.append({"kind": kind, "text": text, "proof": proof, "p": p, "size": float(size), "when": when, "held": bool(held), "chart": {"params": {}, "marks": [], "filter": self.flt or [], **chart}})

    # ---- rows ------------------------------------------------------------
    def links(self):
        for a, b in combinations(self.nums, 2):
            if not self.wants(a, b):
                continue
            x, y = self.x[a], self.x[b]
            ok = np.isfinite(x) & np.isfinite(y)
            A, B = ok & self.a, ok & self.b
            if A.sum() < 11 or B.sum() < 8 or not all(np.ptp(v[m]) > 0 for v in (x, y) for m in (A, B)):
                continue
            self.tried += 1
            xa, ya, xb, yb = rank(x[A]), rank(y[A]), rank(x[B]), rank(y[B])
            r, r2 = np.corrcoef(xa, ya)[0, 1], np.corrcoef(xb, yb)[0, 1]
            na, nb = self.count(xa, ya, a, b), self.count(xb, yb, a, b)
            p = p_link(r, na)
            if self.target == a:
                a, b, = b, a
            if abs(r) >= .12 and p < .05:
                if only_ranks(x[A], y[A], r):
                    continue
                s = abs(r)
                how = "very strongly" if s > .8 else "strongly" if s > .5 else "somewhat" if s > .25 else "slightly"
                self.add("link", f"{cap(say(a))} and {say(b)} {how} {'rise together' if r > 0 else 'move in opposite directions'}.",
                         f"Link {r:+.2f} (1 is perfect), {r2:+.2f} {self.split}. {int(ok.sum()):,} rows.", p, s, r * r2 > 0 and abs(r2) > .4 * abs(r) and p_link(r2, nb) < CHECK,
                         {"type": "trend", "fields": {"x": a, "y": b}})
                continue
            # a bend the straight link can't see: best in the middle, or worst there
            q = np.unique(np.quantile(x[A], np.linspace(0, 1, 9)[1:-1]))
            if len(q) < 4:
                continue
            ga, gb = np.searchsorted(q, x[A], "right"), np.searchsorted(q, x[B], "right")
            ea, eb = eta(ya, ga), eta(yb, gb)
            pa = p_eta(ea, len(q) + 1, na)
            ma, mb = (np.bincount(g, v, len(q) + 1) / np.maximum(1, np.bincount(g, minlength=len(q) + 1)) for g, v in ((ga, ya), (gb, yb)))
            if ea > .05 and ea > 2.5 * r * r and pa < .05 and eta(tame(y[A]), ga) > .1 * ea:
                mid, ends = ma[len(ma) // 2], (ma[0] + ma[-1]) / 2
                self.add("link", f"{cap(say(b))} is {'highest' if mid > ends else 'lowest'} when {say(a)} is in the middle of its range.", f"The bend explains {ea:.0%} of the ups and downs, {eb:.0%} {self.split}. {int(ok.sum()):,} rows.", pa, math.sqrt(ea),
                         np.corrcoef(ma, mb)[0, 1] > .6 and p_eta(eb, len(q) + 1, nb) < CHECK, {"type": "trend", "fields": {"x": a, "y": b}, "params": {"how": "smooth"}})

    def groups(self):
        for c in self.cats:
            names, code = self.g[c]
            for y in self.nums:
                if not self.wants(c, y):
                    continue
                v = self.x[y]
                ok = np.isfinite(v) & (names[code] != "")
                A, B = ok & self.a, ok & self.b
                k = len(np.unique(code[ok]))
                big = np.bincount(code[A], minlength=len(names)) >= 10
                big &= np.bincount(code[B], minlength=len(names)) >= 5
                if big.sum() < 2:
                    continue
                A &= big[code]
                B &= big[code]
                self.tried += 1
                ra, rb = rank(v[A]), rank(v[B])
                ea, eb = eta(ra, code[A]), eta(rb, code[B])
                mean = lambda m: np.array([v[m & (code == i)].mean() if big[i] else np.nan for i in range(len(names))])
                ma, mb = mean(A), mean(B)
                top, low = int(np.nanargmax(ma)), int(np.nanargmin(ma))
                # how much the rows echo, judged on the group that stands out most
                far = max((top, low), key=lambda i: abs(ma[i] - np.nanmean(ma)))
                na, nb = self.count((code[A] == far) * 1.0, ra, y), self.count((code[B] == far) * 1.0, rb, y)
                p = p_eta(ea, k, na)
                if ea < .01 or ea > .995 or p > .05 or 0 < np.ptp(tame(v[A])) and eta(tame(v[A]), code[A]) < .1 * ea:
                    continue
                g = np.flatnonzero(big)
                same = (np.corrcoef(ma[g], mb[g])[0, 1] > .5 if len(g) > 2 else True) and (mb[top] > mb[low])
                al = mean(ok)
                gap = pct(al[low], al[top])
                self.add("groups", f"{cap(say(y))} differs by {say(c)}: highest for {names[top]} ({num(al[top])} on average), lowest for {names[low]} ({num(al[low])}).",
                         f"{cap(say(c))} explains {ea:.0%} of the ups and downs, {eb:.0%} {self.split}. {int(ok.sum()):,} rows{f', {gap} apart' if gap else ''}.", p, math.sqrt(ea),
                         same and p_eta(eb, k, nb) < CHECK, {"type": "bar", "fields": {"x": c, "y": y}, "params": {"agg": "mean"}})

    def pairs(self):
        for a, b in combinations(self.cats, 2):
            if not self.wants(a, b):
                continue
            (na, ca), (nb, cb) = self.g[a], self.g[b]

            def tab(m):
                return np.bincount(ca[m] * len(nb) + cb[m], minlength=len(na) * len(nb)).reshape(len(na), len(nb)).astype(float)
            T, U = tab(self.a), tab(self.b)
            r_, c_ = (T.sum(1) > 9) & (U.sum(1) > 4), (T.sum(0) > 9) & (U.sum(0) > 4)
            T, U, ra, rb = T[r_][:, c_], U[r_][:, c_], na[r_], nb[c_]
            if min(T.shape) < 2:
                continue
            self.tried += 1

            def strength(t):
                n, (h, w) = t.sum(), t.shape
                ex = t.sum(1, keepdims=True) * t.sum(0, keepdims=True) / n
                chi = ((t - ex) ** 2 / ex).sum()
                f2 = max(0, chi / n - (h - 1) * (w - 1) / (n - 1))
                return math.sqrt(f2 / max(1e-9, min(h - (h - 1) ** 2 / (n - 1), w - (w - 1) ** 2 / (n - 1)) - 1)), chi, ex
            v, chi, ex = strength(T)
            z = (T - ex) / np.sqrt(ex)
            i, j = np.unravel_index(np.argmax(z), z.shape)
            m = self.a
            keep = worth((na[ca[m]] == ra[i]) * 1.0, (nb[cb[m]] == rb[j]) * 1.0) / m.sum() if self.date else 1
            p = float(st.chi2.sf(chi * keep, (T.shape[0] - 1) * (T.shape[1] - 1)))
            if v < .06 or p > .05:
                continue
            v2, chi2, ex2 = strength(U)
            al = T + U
            here, over = al[i, j] / al[i].sum(), al[:, j].sum() / al.sum()
            self.add("pairs", f"{cap(called(b, rb[j]))} is {here / over:.1f} times as common as usual when {say(a)} is {ra[i]} ({here:.0%} against {over:.0%} overall).",
                     f"{cap(say(a))} and {say(b)} are linked: {min(v, 1):.2f} (1 is perfect), {min(v2, 1):.2f} {self.split}. {int(al.sum()):,} rows.", p, v,
                     U[i, j] > ex2[i, j] and float(st.chi2.sf(chi2 * keep, (T.shape[0] - 1) * (T.shape[1] - 1))) < CHECK, {"type": "heatmap", "fields": {"x": b, "y": a}})

    # ---- lines over time ---------------------------------------------------
    def lines(self):
        if not self.date:
            return
        got = {}
        for y in self.nums + [None]:
            if y and (self.info[y].get("geo") or self.clockwork(y)):
                continue
            agg = "mean" if y else "count"
            # the finest time step the data fills, so a four-day delay isn't lost inside a week
            for most in (3000, 400, 90):
                try:
                    xs, ys, meta = stats._ser(self.e, {"ds": self.ds, "t": self.date, "y": y, "agg": agg, "filter": self.flt, "grain": self.e.auto_grain(self.info[self.date], most)}, 30)
                except ValueError:
                    continue
                if meta.get("filled", 0) < .1 * len(ys):
                    break
            else:
                continue
            if np.ptp(ys) <= 0 or (not y and np.std(ys[1:-1]) < .02 * np.mean(ys)):
                continue
            # the first and last step are often part-full
            xs, ys = np.array(xs[1:-1], float), ys[1:-1]
            got[y] = (xs, ys, meta["grain"])
        rough = {}
        for y, (xs, ys, grain) in got.items():
            if not self.wants(y):
                continue
            nm = ("average " if self.n > 1.5 * len(ys) else "") + say(y) if y else "the number of rows"
            f = {"t": self.date, **({"y": y} if y else {})}
            par = {"agg": "mean"} if y else {}
            flat, cyc = self.cycle(nm, xs, ys, grain, f, par)
            flat = self.shift(nm, xs, flat, ys, grain, f, par)
            self.trend(nm, xs, flat, ys, grain, f, par)
            self.odd(nm, xs, ys, cyc, grain, f, par)
            rough[y] = flat
            self.faster(nm, y, grain, f, par, "mean" if y else "count")
        self.leads({y: (got[y][0], self.unseason(got[y][1], (self.cyc.get(say(y)) or self.cyc.get('average ' + say(y)))), got[y][2]) for y in got if y})


    def clockwork(self, y):
        """Is this column just the hour, weekday or month of the date? Then its cycle is the clock's, not the data's."""
        ok = np.isfinite(self.x[y]) & np.isfinite(self.t)
        v, t = self.x[y][ok], self.t[ok]
        if len(v) < 50 or (v != np.round(v)).any():
            return False
        month = t.astype("datetime64[ms]").astype("datetime64[M]").astype(int)
        for now, size in ((t // 6e4, 60), (t // 36e5, 24), (t // 864e5, 7), (month, 12)):
            now = now % size
            if len(np.unique(now)) > size / 2 and np.ptp(v) < size:
                _, c = np.unique((v - now) % size, return_counts=True)      # a time zone or clock change shifts it by a fixed amount
                if np.sort(c)[-3:].sum() > .99 * len(v) and len(np.unique(v)) > size / 2:
                    return True
        return False

    def faster(self, nm, y, grain, f, par, agg):
        """A long stretch of time gets wide steps, which would hide a daily beat. Look again one step finer, at the latest part."""
        finer = {"hour": "minute", "day": "hour", "week": "day", "month": "day"}.get(grain)
        if not finer or finer in ("minute", "hour") and not self.info[self.date].get("clock"):
            return
        c = self.info[self.date]
        if (c["max"] - c["min"]) / {"minute": 6e4, "hour": 36e5, "day": 864e5}[finer] > 90000:
            return
        try:
            xs, ys, meta = stats._ser(self.e, {"ds": self.ds, "t": self.date, "y": y, "agg": agg, "filter": self.flt, "grain": finer}, 60)
        except ValueError:
            return
        if meta.get("filled", 0) < .1 * len(ys) and np.ptp(ys) > 0:
            self.cycle(nm, np.array(xs[1:-1], float), ys[1:-1], finer, f, {**par, "grain": finer})

    @staticmethod
    def unseason(y, k):
        if not k:
            return y
        i = np.arange(len(y)) % k
        wave = np.array([np.median(y[i == j]) for j in range(k)])
        return y - wave[i] + np.median(wave)

    @staticmethod
    def peaks(y):
        """Power at each frequency, against the usual power of nearby frequencies."""
        z = signal.detrend(y)
        lim = np.median(np.abs(z - np.median(z))) * 1.4826 * 4 or np.ptp(z)
        p = np.abs(np.fft.rfft(np.clip(z, -lim, lim) - np.clip(z, -lim, lim).mean())) ** 2
        fr, n = np.fft.rfftfreq(len(z)), len(p)
        # a wandering line is all slow swings; level that out first, or its slowest ones look like cycles
        w1 = float(np.clip(echo(y, 2)[0], 0, 1))
        p = p * (1 + w1 * w1 - 2 * w1 * np.cos(2 * np.pi * fr))
        w = max(6, n // 24)
        usual = np.array([np.median(p[max(1, i - w):i + w + 1]) for i in range(n)]) / math.log(2)
        return fr, p / np.maximum(usual, 1e-300 + p.max() * 1e-9)

    def cycle(self, nm, xs, ys, grain, f, par):
        h = len(ys) // 2
        if h < 24:
            return ys, None
        fr, p = self.peaks(ys[:h])
        fr2, p2 = self.peaks(ys[h:])
        ok = np.flatnonzero((fr > 4.5 / h) & (fr <= .5))
        self.tried += len(ok)
        found = []
        for i in ok:
            if p[i] < 9 or p[i] < p[max(1, i - 1):i + 2].max():
                continue
            near = np.abs(fr2 - fr[i]) <= 1.6 / h
            found.append([1 / fr[i], float(p[i]), float(p2[near].max()), float(1 / fr2[near][p2[near].argmax()])])
        found.sort(key=lambda t: -t[1])
        if not found:
            return ys, None
        # whole-series length, then a common cycle for this time step if it's that close
        def tidy(per):
            full, q = self.peaks(ys)
            near = np.flatnonzero(np.abs(full - 1 / per) <= 1.2 / h)
            per = 1 / full[near[q[near].argmax()]] if len(near) else per
            for c in {"minute": [60, 1440], "hour": [24, 168], "day": [7, 365], "week": [52], "month": [12], "quarter": [4]}.get(grain, []):
                if abs(per - c) / c < max(.02, 1.2 * per / len(ys)):
                    return c
            return per
        told, real = [], []
        for per, pw, pw2, _ in found[:8]:
            c = tidy(per)
            # halves and thirds of a cycle come free with any cycle that isn't a perfect wave
            longer = [tidy(q[0]) for q in found if q[0] > 1.5 * per and abs(q[0] / per - round(q[0] / per)) < .08 and round(q[0] / per) <= 3 and q[1] > .1 * pw and q[2] > 9]
            if longer:
                c = max(longer)
            # so do smaller parts of a day or week: one quiet hour a week beats at every fraction of a week
            wave, share = fold(ys, c)
            usual = {"minute": [60, 1440], "hour": [24, 168], "day": [7]}.get(grain, [])
            for whole in usual:
                if c not in usual and whole > 1.5 * c and len(ys) >= 4 * whole and abs(len(ys) / c - round(whole / c) * len(ys) / whole) < 1.2:
                    w2, s2 = fold(ys, whole)
                    if s2 > 1.5 * share:
                        c, wave, share = whole, w2, s2
            if np.ptp(wave) < .1 * np.std(ys):          # a beat with no swing isn't worth a sentence
                continue
            if any(abs(t / c - round(t / c)) < .04 * t / c or abs(c / t - round(c / t)) < .04 for t in told):
                continue
            told.append(c)
            k = int(round(c))
            held = pw2 > 8
            if held and 2 <= k <= h:
                real.append(k)
            self.add("cycle", f"{cap(nm)} repeats every {steps(k, grain) if abs(c - k) < .25 else f'{c:.1f} {WORD.get(grain, 'step')}s'}, swinging about {num(np.ptp(wave))} from low to high.",
                     f"This beat is {pw:.0f} times stronger than the ones around it in the first half, {pw2:.0f} times in the second. {len(ys):,} time steps.",
                     float(math.exp(-pw)), min(1, .3 + pw / 200), held, {"type": "cycles", "fields": f, "params": par}, round(c, 1))
            if len(told) == 2:
                break
        if not real:
            return ys, None
        k = min(real)
        self.cyc = {**self.cyc, nm: k}
        return self.unseason(ys, k), k

    def shift(self, nm, xs, y, raw, grain, f, par):
        """Lasting jumps. Placed using every other time step, then measured on the steps in between."""
        n = len(y)
        if n < 40:
            return y
        self.tried += n
        lim = np.median(np.abs(y - np.median(y))) * 1.4826 * 6 or np.ptp(y)
        z = np.clip(y, np.median(y) - lim, np.median(y) + lim)
        try:
            at = [2 * c for c in stats.changes(z[::2], .8, 5)]
        except Exception:
            return y
        if not at or len(at) > 4:          # a line that shifts constantly is wandering, not shifting
            return y
        ed = [0] + at + [n]
        lev = np.concatenate([np.full(b - a, np.median(z[a:b])) for a, b in zip(ed, ed[1:])])
        rest = z - lev
        ec = echo(rest, 60)
        stop = np.flatnonzero(ec < 1.96 / math.sqrt(n))
        slow = 1 + 2 * float(np.clip(ec[:stop[0] if len(stop) else len(ec)], 0, 1).sum())
        # would a steady slope tell the same story more simply?
        t = np.arange(n)
        line = np.polyval(np.polyfit(t, z, 1), t)
        if ((z - line) ** 2).sum() < 1.15 * (rest ** 2).sum():
            return y
        told = []
        for i, c in enumerate(at):
            a, b = slice(ed[i], c), slice(c, ed[i + 2])
            na, nb = (c - ed[i]) / slow, (ed[i + 2] - c) / slow
            if min(na, nb) < 7:
                continue

            def gap(step):
                u, v = z[a][step::2], z[b][step::2]
                s = math.sqrt((u.var() * 2 / na + v.var() * 2 / nb)) or 1e-12
                return (v.mean() - u.mean()) / s, v.mean() - u.mean()
            (t1, d1), (t2, d2) = gap(0), gap(1)
            p = float(2 * st.t.sf(abs(t1), max(2, na / 2 + nb / 2 - 2))) * n
            if p > .05:
                continue
            u, v = float(raw[a].mean()), float(raw[b].mean())
            far = pct(u, v)
            told.append((abs(d1) / (np.std(rest) or 1e-12), p, t2 * t1 > 0 and abs(t2) > 3, c, u, v, far, xs[ed[i]], xs[min(n - 1, ed[i + 2])]))
        for size, p, held, c, u, v, far, far_start, far_end in sorted(told, key=lambda q: -q[0])[:2]:
            self.add("shift", f"{cap(nm)} {'jumped' if v > u else 'dropped'} {far + ' ' if far else ''}around {day(xs[c], grain)} and stayed there (from about {num(u)} to {num(v)}).{self.who(f.get('y'), (self.t >= xs[c]) & (self.t < far_end), (self.t >= far_start) & (self.t < xs[c]))}",
                     f"The move is {size:.1f} times the usual wobble, and the time steps not used to find it {'agree' if held else 'don’t agree'}. {n:,} time steps.", p / n, min(1, .3 + size / 8), held,
                     {"type": "shifts", "fields": f, "params": par}, float(xs[c]))
        return y - lev + np.median(z) if told else y

    def trend(self, nm, xs, y, raw, grain, f, par):
        n = len(y)
        if n < 24:
            return
        self.tried += 1
        c = int(n * .6)

        def slope(v):
            t = np.arange(len(v))
            s, lo, hi = (lambda q: (q[0], q[2], q[3]))(st.theilslopes(v[::max(1, len(v) // 800)], t[::max(1, len(v) // 800)]))
            rest = v - s * t
            r = float(np.clip(echo(rest, 2)[0], 0, .9999)) if len(v) > 8 else 0
            eff = max(3.0, len(v) * (1 - r) / (1 + r))
            tau = st.kendalltau(t, v)[0]
            sd = math.sqrt(2 * (2 * eff + 5) / (9 * eff * (eff - 1)))
            return s, tau, float(2 * st.norm.sf(abs(tau) / sd)) if eff > 6 else 1.0
        s, tau, p = slope(y[:c])
        s2, tau2, p2 = slope(y[c:])
        if p > .05 or abs(tau) < .1:
            return
        whole = slope(y)[0] * n
        if whole * s <= 0 or abs(whole) < .2 * np.std(raw):          # the whole stretch ends about where it began
            return
        base = float(np.median(raw[:max(5, n // 10)]))
        far = pct(base, base + whole)
        self.add("trend", f"{cap(nm)} has been {'climbing' if s > 0 else 'falling'}: about {far or num(abs(whole))} from {day(xs[0], grain)} to {day(xs[-1], grain)}.",
                 f"Steadiness {abs(tau):.2f} (1 never turns back), {abs(tau2):.2f} {'the same way' if s * s2 > 0 else 'the other way'} in the last 40%. {n:,} time steps.", p, abs(tau), s * s2 > 0 and p2 < .05,
                 {"type": "line", "fields": {"x": self.date, **({"y": f["y"]} if "y" in f else {})}, "params": {**par, "roll": max(1, min(30, n // 40))}})

    def odd(self, nm, xs, ys, k, grain, f, par):
        n = len(ys)
        if n < 30:
            return
        self.tried += n
        y = self.unseason(ys, k)
        z = np.diff(y, prepend=y[0]) if echo(y, 2)[0] > .9 else y        # for a wandering line, look at its steps
        mid, _, _ = stats.robust_band(z, 31 if n > 60 else 15, 1)
        d = z - mid
        w = np.median(np.abs(d)) * 1.4826 or np.std(d) or 1
        s = np.abs(d) / w
        i = int(s.argmax())
        near = np.abs(np.arange(n) - i) <= 1
        next_ = float(np.quantile(s[~near], .995))
        if s[i] < 7 or s[i] < 1.8 * next_:
            return
        p = fluke(s, i)
        if p > .01:
            return
        step = float(np.median(np.diff(xs)))
        usual = float(ys[i] - d[i]) if z is y else float(ys[i - 1])
        self.add("odd", f"{day(xs[i], grain)} stands out: {nm} was {num(ys[i])}, when about {num(usual)} was expected.{self.who(f.get('y'), (self.t >= xs[i]) & (self.t < xs[i] + step), (self.t < xs[i]) | (self.t >= xs[i] + step)) if self.t is not None else ''}", f"That's {s[i]:.0f} times the usual wobble. Only 1 in 200 of the other steps passes {next_:.1f}. {n:,} time steps.",
                 p * 1e-5, min(1, .3 + s[i] / 40), s[i] > 2 * next_, {"type": "oddones", "fields": f, "params": par}, float(xs[i]))

    def leads(self, L):
        for a, b in combinations(list(L)[:10], 2):
            if not self.wants(a, b) or L[a][2] != L[b][2]:
                continue
            da, db = dict(zip(*L[a][:2])), dict(zip(*L[b][:2]))
            ks = sorted(set(da) & set(db))
            if len(ks) < 60:
                continue
            x, y = (np.diff([q[k] for k in ks]) for q in (da, db))
            for v in (x, y):
                m = np.median(np.abs(v - np.median(v))) * 1.4826 * 4 or np.ptp(v) or 1
                np.clip(v, -m, m, out=v)
            c = int(len(x) * .6)
            K = min(20, c // 5)

            def at(u, v, k):
                u, v = (u[:len(u) - k], v[k:]) if k >= 0 else (u[-k:], v[:len(v) + k])
                return float(np.corrcoef(u, v)[0, 1]) if u.std() > 0 and v.std() > 0 else 0.0
            lag = [k for k in range(-K, K + 1)]
            r = [at(x[:c], y[:c], k) for k in lag]
            self.tried += len(lag)
            i = int(np.argmax(np.abs(r)))
            k = lag[i]
            if k == 0 or abs(r[i]) < 1.3 * abs(r[K]) or abs(r[i]) < .15:
                continue
            na, nb = worth(x[:c], y[:c]) - abs(k), worth(x[c:], y[c:]) - abs(k)
            p = p_link(r[i], na)
            if p > .01:
                continue
            r2 = at(x[c:], y[c:], k)
            first, then = (a, b) if k > 0 else (b, a)
            self.add("lead", f"{cap(say(first))} moves first: {say(then)} {'follows' if r[i] > 0 else 'goes the other way'} {steps(abs(k), L[a][2])} later.",
                     f"Link {r[i]:+.2f} at that delay against {r[K]:+.2f} with none; {r2:+.2f} at the same delay in the last 40%. {len(ks):,} time steps.", p, abs(r[i]), r2 * r[i] > 0 and abs(r2) > .4 * abs(r[i]) and p_link(r2, nb) < CHECK,
                     {"type": "leads", "fields": {"t": self.date, "a": first, "b": then}, "params": {"change": True}})

    # ---- natural groups ----------------------------------------------------
    def clumps(self):
        cols = [c for c in self.every if self.info[c]["distinct"] > 50 and c not in self.wander]
        if self.target and self.target not in cols or len(cols) < 2:
            return
        cols = cols[:12]
        X = np.column_stack([self.x[c] for c in cols])
        ok = np.isfinite(X).all(1)
        A, B = np.flatnonzero(ok & self.a), np.flatnonzero(ok & self.b)
        if min(len(A), len(B)) < 60:
            return
        from sklearn.cluster import KMeans
        rng = np.random.default_rng(stats.RNG)
        A, B = (rng.choice(v, min(len(v), 2500), replace=False) for v in (A, B))
        mid, sd = np.median(X[A], 0), np.subtract(*np.percentile(X[A], [90, 10], axis=0))
        sd[sd <= 0] = 1
        Za, Zb = (np.clip((X[v] - mid) / sd, -3, 3) for v in (A, B))
        best = None
        for k in range(2, 7):
            self.tried += 1
            m = KMeans(k, n_init=4, random_state=stats.RNG).fit(Za)

            def valley(Z):
                """Between any two groups, is there really an empty stretch? Returns the fullest one, against its smaller neighbour."""
                lab, worst = m.predict(Z), 0.0
                for i, j in combinations(range(k), 2):
                    S = Z[(lab == i) | (lab == j)]
                    ax = m.cluster_centers_[j] - m.cluster_centers_[i]
                    u = (S - m.cluster_centers_[i]) @ ax / (ax @ ax)
                    h, _ = np.histogram(u, bins=np.linspace(-.5, 1.5, 21))
                    h = np.convolve(h, [.25, .5, .25], "same")
                    lo, hi = h[:8].max(), h[12:].max()
                    worst = max(worst, h[7:13].min() / max(1, min(lo, hi)))
                return worst
            small = np.bincount(m.labels_).min() / len(Za)
            v = valley(Za)
            if small > .05 and v < (.35 if len(Za) > 400 else .2) and (best is None or v < best[1] - .05 or k > best[0] and v < .2):
                best = (k, v, valley(Zb), m)
        if not best:
            return
        # no p-value here: five shapes are tried and an empty stretch has to show on both sides, however many other things were tried
        k, v, v2, m = best
        lab = m.predict(np.clip((X[ok] - mid) / sd, -3, 3))
        c = int(np.argmax([np.ptp([np.median(X[ok][lab == i, j]) for i in range(k)]) / sd[j] for j in range(len(cols))]))
        lev = sorted(float(np.median(X[ok][lab == i, c])) for i in range(k))
        self.add("clumps", f"The rows fall into {k} natural groups, set apart mostly by {say(cols[c])} (around {', '.join(num(q) for q in lev[:-1])} and {num(lev[-1])}).",
                 f"The space between groups is {1 - v:.0%} empty, {max(0, 1 - v2):.0%} {self.split}. {int(ok.sum()):,} rows.", 0.0, 1 - v, v2 < .5, {"type": "groupsmap", "fields": {"cols": cols[:8]}, "params": {"k": k}})


def merge(hits):
    """One beat, jump or odd day that shows in several columns is one finding."""
    out, seen = [], {}
    for q in hits:
        key = q["kind"], q["held"], q.get("when")
        if q.get("when") is None or key not in seen:
            seen[key] = q
            out.append(q)
        else:
            seen[key].setdefault("also", []).append(say(q["chart"]["fields"].get("y", "the number of rows")))
    for q in out:
        al = q.pop("also", [])
        if al:
            q["text"] += f" The same shows in {', '.join(al[:-1]) + ' and ' if len(al) > 1 else ''}{al[-1]}."
        q.pop("when", None)
    return out


def find_patterns(e, ds, target=None, flt=None):
    t0 = time.time()
    if not ds:
        raise stats._err("Open some data first.")
    if target:
        e.s.col(ds, target)
    h = Hunt(e, ds, flt, target)
    for job in (h.links, h.groups, h.pairs, h.lines, h.clumps):
        if h.n >= 20:
            job()
    bar = SURE / max(1, h.tried)
    sure = [q for q in h.hits if q["p"] < bar]
    order = {"shift": .25, "odd": .25, "cycle": .25, "clumps": .2, "lead": .2, "trend": .15}
    sure.sort(key=lambda q: -(q["size"] + order.get(q["kind"], 0)))
    sure = merge(sure)
    # the strongest few of each kind, so one busy column doesn't crowd out the rest
    out, seen = [], {}
    used = {}
    for q in sure:
        # a column that tracks twenty others would fill the list by itself
        cols = [v for v in q["chart"]["fields"].values() if isinstance(v, str)] if q["kind"] in ("link", "groups") else []
        if not target and any(used.get((q["kind"], c), 0) >= (2 if q["kind"] == "link" else 3) for c in cols):
            continue
        for c in cols:
            used[q["kind"], c] = used.get((q["kind"], c), 0) + 1
        seen[q["kind"], q["held"]] = seen.get((q["kind"], q["held"]), 0) + 1
        if seen[q["kind"], q["held"]] <= (12 if target else 6):
            out.append({k: v for k, v in q.items() if k not in ("p", "size")})
    twins = [f"{cap(say(a))} and {say(b)} {'rise and fall as one' if n else 'always go together'}, so only {say(a)} was searched." for a, b, n in h.twins]
    return {"ds": ds, "target": target, "found": out, "more": len(sure) - len(out), "tried": h.tried, "rows": h.total, "read": h.n, "same": twins[:8], "seconds": round(time.time() - t0, 1)}
