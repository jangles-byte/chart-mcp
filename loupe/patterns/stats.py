"""Analyses behind the pattern charts. Each takes (engine, request) and returns plain lists plus meta."""
import math
import warnings

import numpy as np
from scipy import signal
from scipy import stats as st

warnings.filterwarnings("ignore")
RNG = 7


def _err(msg):
    from ..data import DataError
    return DataError(msg)


def clean(a):
    return [None if v is None or not math.isfinite(v) else float(v) for v in np.asarray(a, dtype=float).ravel()]


def pull(e, r, cols, limit=20000, order=None):
    f = e.f_rows({"ds": r["ds"], "cols": cols, "need": cols, "limit": limit, "filter": r.get("filter"), "order": order, "evenly": order})
    return f, [np.asarray(f["cols"][c], dtype=float) if e.s.col(r["ds"], c)["type"] in ("number", "date") else f["cols"][c] for c in cols]


def need(n, least, what="rows"):
    if n < least:
        raise _err(f"This needs at least {least} {what}; there are {n}.")


def bandwidth(v, k=1.0):
    sd, iqr = np.std(v), np.subtract(*np.percentile(v, [75, 25])) / 1.34
    s = min(x for x in (sd, iqr) if x > 0) if (sd > 0 or iqr > 0) else 1.0
    return max(1.06 * s * len(v) ** -0.2 * k, 1e-12)


def kde_line(v, xs, h):
    # binned, so a million points cost the same as a thousand
    lo, hi = xs[0], xs[-1]
    n = 2048
    hist, _ = np.histogram(v, bins=n, range=(lo, hi))
    dx = (hi - lo) / n
    half = min(n // 2 - 1, int(4 * h / dx) + 1)
    ker = np.exp(-0.5 * ((np.arange(-half, half + 1) * dx) / h) ** 2)
    y = np.convolve(hist, ker, mode="same") / (len(v) * h * math.sqrt(2 * math.pi))
    return np.interp(xs, lo + (np.arange(n) + .5) * dx, y)


def f_density(e, r):
    by = r.get("by")
    f, got = pull(e, r, [r["col"]] + ([by] if by else []), 50000)
    v = got[0]
    need(len(v), 5)
    lo, hi = np.percentile(v, [r.get("trim", 0) / 2, 100 - r.get("trim", 0) / 2])
    pad = bandwidth(v, r.get("smooth", 1)) * 2
    if hi <= lo:
        lo, hi = lo - 1, hi + 1
    # Never draw a tail into values that can't exist, like revenue below zero.
    xs = np.linspace(max(lo - pad, 0) if v.min() >= 0 else lo - pad, hi + pad, 220)
    groups, g = [], np.asarray(got[1], dtype=object) if by else None
    names = ["all"]
    if by:
        u, c = np.unique(g.astype(str), return_counts=True)
        names = [str(n) for n in u[np.argsort(-c, kind="stable")] if (g.astype(str) == n).sum() >= 5][:int(r.get("groups", 8))]
        if len(u) > len(names):
            f["meta"]["folded"] = {"0": int(len(u) - len(names))}
    for n in names:
        s = v if not by else v[g.astype(str) == n]
        q = np.percentile(s, [5, 25, 50, 75, 95])
        groups.append({"name": n, "n": len(s), "y": clean(kde_line(s, xs, bandwidth(s, r.get("smooth", 1)))), "q": clean(q), "mean": float(s.mean())})
    if r.get("sort") == "median":
        groups.sort(key=lambda d: d["q"][2])
    elif r.get("sort") == "name":
        groups.sort(key=lambda d: d["name"])
    return {"x": clean(xs), "groups": groups, "meta": f["meta"]}


def f_density2d(e, r):
    f, (x, y) = pull(e, r, [r["x"], r["y"]], 30000)
    need(len(x), 10)
    k = 64
    t = r.get("trim", 1) / 2
    x0, x1 = np.percentile(x, [t, 100 - t])
    y0, y1 = np.percentile(y, [t, 100 - t])
    px, py = (x1 - x0) * .08 or 1, (y1 - y0) * .08 or 1
    x0, x1, y0, y1 = (max(x0 - px, 0) if x.min() >= 0 else x0 - px), x1 + px, (max(y0 - py, 0) if y.min() >= 0 else y0 - py), y1 + py
    h, _, _ = np.histogram2d(x, y, bins=k, range=[[x0, x1], [y0, y1]])
    s = r.get("smooth", 1)
    bx, by = bandwidth(x, s) / (x1 - x0) * k, bandwidth(y, s) / (y1 - y0) * k
    from scipy.ndimage import gaussian_filter
    z = gaussian_filter(h, [max(bx, .6), max(by, .6)], mode="nearest")
    return {"x": [x0, x1], "y": [y0, y1], "k": k, "z": clean(z.T), "meta": f["meta"]}


def f_corr(e, r):
    cols = r["cols"][:40]
    f = e.f_rows({"ds": r["ds"], "cols": cols, "limit": 30000, "filter": r.get("filter")})
    m = np.array([[np.nan if v is None else v for v in f["cols"][c]] for c in cols], dtype=float)
    k = len(cols)
    need(k, 2, "number columns")
    out, ns = np.full((k, k), np.nan), np.zeros((k, k), int)
    for i in range(k):
        for j in range(i, k):
            ok = np.isfinite(m[i]) & np.isfinite(m[j])
            ns[i, j] = ns[j, i] = ok.sum()
            if ok.sum() > 4 and np.ptp(m[i][ok]) > 0 and np.ptp(m[j][ok]) > 0:
                a, b = m[i][ok], m[j][ok]
                if r.get("method", "rank") == "rank":
                    a, b = st.rankdata(a), st.rankdata(b)
                out[i, j] = out[j, i] = np.corrcoef(a, b)[0, 1]
    order = list(range(k))
    if r.get("sort", True) and k > 2:
        from scipy.cluster.hierarchy import leaves_list, linkage
        from scipy.spatial.distance import squareform
        d = 1 - np.abs(np.nan_to_num(out))
        np.fill_diagonal(d, 0)
        order = [int(i) for i in leaves_list(linkage(squareform((d + d.T) / 2, checks=False), "average"))]
    return {"names": [cols[i] for i in order], "r": [clean(out[i][order]) for i in order], "n": ns[np.ix_(order, order)].tolist(), "meta": f["meta"]}


def local_line(x, y, xs, frac):
    """Local straight-line smoothing: each point of the curve is a line fitted to its nearest neighbours."""
    k = max(6, int(frac * len(x)))
    d = np.abs(x[None, :] - xs[:, None])
    h = np.maximum(np.partition(d, min(k, len(x) - 1), axis=1)[:, min(k, len(x) - 1)], 1e-12)[:, None] * 1.0001
    w = np.clip(1 - (d / h) ** 3, 0, 1) ** 3
    u = x[None, :] - xs[:, None]
    s0, s1, s2 = w.sum(1), (w * u).sum(1), (w * u * u).sum(1)
    t0, t1 = w @ y, (w * u) @ y
    den = s0 * s2 - s1 * s1
    return np.where(den > 1e-9 * s0 * s2 + 1e-300, (s2 * t0 - s1 * t1) / np.where(den == 0, 1, den), t0 / np.maximum(s0, 1e-300))


def f_fit(e, r):
    """Trend line with its uncertainty band: straight, curved, or local smoothing."""
    f, (x, y) = pull(e, r, [r["x"], r["y"]], 20000)
    need(len(x), 8)
    xs = np.linspace(x.min(), x.max(), 120)
    how, z = r.get("how", "straight"), float(st.norm.ppf(.5 + r.get("level", 95) / 200))
    if np.ptp(x) == 0:
        raise _err("Every x value is the same, so there is no line to draw.")
    if how == "smooth":
        frac = min(.9, max(.05, r.get("span", 40) / 100))
        rng = np.random.default_rng(RNG)
        pick = np.arange(len(x)) if len(x) <= 5000 else rng.choice(len(x), 5000, replace=False)
        ys = local_line(x[pick], y[pick], xs, frac)
        m = min(len(pick), 1500)
        boots = [local_line(x[b], y[b], xs, frac) for b in (rng.choice(pick, m) for _ in range(24))]
        sd = np.nanstd(boots, axis=0) * math.sqrt(m / len(x))
        fitted = np.interp(x, xs, ys)
    else:
        deg = {"straight": 1, "curve": 2, "cubic": 3}.get(how, 1)
        mu, s = x.mean(), x.std()
        X, XS = np.vander((x - mu) / s, deg + 1), np.vander((xs - mu) / s, deg + 1)
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        ys, fitted = XS @ b, X @ b
        s2 = ((y - fitted) ** 2).sum() / max(1, len(x) - deg - 1)
        sd = np.sqrt(np.maximum(0, (XS @ np.linalg.pinv(X.T @ X) * XS).sum(1) * s2))
    ss = ((y - y.mean()) ** 2).sum()
    slope = st.linregress(x, y)
    return {"x": clean(xs), "y": clean(ys), "lo": clean(ys - z * sd), "hi": clean(ys + z * sd), "r2": float(1 - ((y - fitted) ** 2).sum() / ss) if ss else None,
            "slope": float(slope.slope), "r": float(slope.rvalue), "rank": float(st.spearmanr(x, y)[0]), "n": len(x), "meta": f["meta"]}


def f_resid(e, r):
    f, (x, y) = pull(e, r, [r["x"], r["y"]], int(r.get("limit", 4000)))
    need(len(x), 8)
    lr = st.linregress(x, y)
    return {"x": clean(x), "y": clean(y - (lr.intercept + lr.slope * x)), "meta": f["meta"]}


def _ser(e, r, least=12):
    xs, ys, meta = e.series(r)
    pairs = [(a, b) for a, b in zip(xs, ys) if b is not None]
    need(len(pairs), least, "time steps")
    return [p[0] for p in pairs], np.array([p[1] for p in pairs], float), meta


def f_acf(e, r):
    xs, y, meta = _ser(e, r)
    k = min(int(r.get("lags", 60)), len(y) - 2)
    if r.get("detrend", True):
        y = signal.detrend(y)
    y = y - y.mean()
    d = (y * y).sum() or 1
    a = signal.correlate(y, y, "full", "fft")[len(y) - 1:][:k + 1] / d
    return {"lag": list(range(1, k + 1)), "r": clean(a[1:]), "band": 1.96 / math.sqrt(len(y)), "n": len(y), "meta": meta}


def spectrum(y):
    y = signal.detrend(y) * np.hanning(len(y))
    p = np.abs(np.fft.rfft(y, max(len(y), 256) * 2)) ** 2
    fr = np.fft.rfftfreq(max(len(y), 256) * 2)
    ok = fr > 1.5 / len(y)
    return 1 / fr[ok], p[ok] / (p[ok].sum() or 1)


def f_periods(e, r):
    xs, y, meta = _ser(e, r, 24)
    per, p = spectrum(y)
    keep = per >= 2
    per, p = per[keep], p[keep]
    pk, _ = signal.find_peaks(p, height=p.max() * .12, distance=3)
    top = sorted(pk, key=lambda i: -p[i])[:int(r.get("peaks", 4))]
    return {"period": clean(per), "power": clean(p), "peaks": [[float(per[i]), float(p[i])] for i in top], "n": len(y), "meta": meta}


def best_period(y, grain=None):
    """The natural cycle for the time step if the data shows it, otherwise the strongest one."""
    n = len(y)
    d = signal.detrend(y)
    d = d - d.mean()
    a = signal.correlate(d, d, "full", "fft")[n - 1:] / ((d * d).sum() or 1)
    nat = {"minute": [60, 1440], "hour": [24, 168], "day": [7, 365], "week": [52], "month": [12], "quarter": [4], "year": []}.get(grain, [])
    good = [(a[p], p) for p in nat if p * 2.5 < n and a[p] > max(.2, 2.5 / math.sqrt(n))]
    if good:
        return max(good)[1]
    per, p = spectrum(y)
    for i in np.argsort(-p)[:5]:
        k = int(round(per[i]))
        if 2 < k < n / 2.5 and a[k] > .2:
            return k
    return None


def f_split(e, r):
    """Split a series into trend, repeating season, and what's left."""
    from statsmodels.tsa.seasonal import STL
    xs, y, meta = _ser(e, r, 16)
    k = int(r.get("period") or 0) or best_period(y, meta.get("grain")) or 0
    if k < 2 or k * 2 > len(y):
        raise _err("No repeating cycle was found to split out. Set the cycle length yourself to force one.")
    s = STL(y, period=k, robust=bool(r.get("robust", True)), seasonal=int(r.get("seasonal", 13)) | 1).fit()
    vr = s.resid.var()
    return {"x": xs, "y": clean(y), "trend": clean(s.trend), "season": clean(s.seasonal), "rest": clean(s.resid), "period": k,
            "season_strength": float(max(0, 1 - vr / ((s.seasonal + s.resid).var() or 1))), "trend_strength": float(max(0, 1 - vr / ((s.trend + s.resid).var() or 1))), "meta": meta}


def changes(y, sens=1.0, min_size=5):
    import ruptures as rpt
    n = len(y)
    step = max(1, n // 1200)
    z = y[:n // step * step].reshape(-1, step).mean(1) if step > 1 else y
    sig = np.median(np.abs(np.diff(z))) / .6745 / math.sqrt(2) or z.std() or 1
    sig = max(sig, z.std() * .05)
    pen = 6 * math.log(len(z)) / max(sens, .05)
    cps = rpt.KernelCPD(kernel="linear", min_size=max(2, min_size // step)).fit((z / sig).reshape(-1, 1)).predict(pen=pen)
    return [c * step for c in cps[:-1]]


def f_changes(e, r):
    xs, y, meta = _ser(e, r)
    cps = changes(y, float(r.get("sensitivity", 1)), int(r.get("min_size", 5)))
    ed = [0] + cps + [len(y)]
    return {"x": xs, "y": clean(y), "at": [xs[c] for c in cps], "levels": [{"from": xs[a], "to": xs[min(b, len(xs) - 1)], "mean": float(y[a:b].mean()), "n": b - a} for a, b in zip(ed, ed[1:])], "meta": meta}


def robust_band(y, win, k):
    import pandas as pd
    s = pd.Series(y)
    med = s.rolling(win, center=True, min_periods=max(3, win // 3)).median()
    mad = (s - med).abs().rolling(win, center=True, min_periods=max(3, win // 3)).median() * 1.4826
    floor = (np.median(np.abs(y - np.median(y))) * 1.4826 or np.std(y) or 1) * .15
    w = np.maximum(mad.to_numpy(), floor) * k
    return med.to_numpy(), med.to_numpy() - w, med.to_numpy() + w


def f_odd(e, r):
    xs, y, meta = _ser(e, r)
    win = max(5, min(int(r.get("window", 21)), len(y))) | 1
    mid, lo, hi = robust_band(y, win, float(r.get("k", 4)))
    bad = (y < lo) | (y > hi)
    return {"x": xs, "y": clean(y), "mid": clean(mid), "lo": clean(lo), "hi": clean(hi), "odd": [int(i) for i in np.flatnonzero(bad)], "meta": meta}


def profile(y, m):
    """Matrix profile: for each window, how close its nearest look-alike is (z-normalized)."""
    n = len(y) - m + 1
    c = np.cumsum(np.insert(y, 0, 0))
    c2 = np.cumsum(np.insert(y * y, 0, 0))
    mu = (c[m:] - c[:-m]) / m
    sd = np.sqrt(np.maximum((c2[m:] - c2[:-m]) / m - mu ** 2, 1e-12))
    flat = sd < y.std() * .02
    best, idx, ex = np.full(n, np.inf), np.zeros(n, int), max(1, m // 2)
    W = np.lib.stride_tricks.sliding_window_view(y, m)
    Z = (W - mu[:, None]) / sd[:, None] / math.sqrt(m)
    for a in range(0, n, 400):
        cc = Z[a:a + 400] @ Z.T
        for i in range(cc.shape[0]):
            j = a + i
            cc[i, max(0, j - ex):j + ex + 1] = -2
        cc[:, flat] = -2
        k = cc.argmax(1)
        best[a:a + 400] = np.sqrt(np.maximum(0, 2 * (1 - cc[np.arange(cc.shape[0]), k])))
        idx[a:a + 400] = k
    best[flat] = np.inf
    return best, idx, Z


def f_shapes(e, r):
    xs, y, meta = _ser(e, {**r}, 24)
    y, xs = y[-3000:], xs[-3000:]
    m = max(4, min(int(r.get("length", 24)), len(y) // 3))
    best, idx, Z = profile(y, m)
    if not np.isfinite(best).any():
        raise _err("The line is too flat to have repeating shapes.")
    i = int(best.argmin())
    d = np.sqrt(np.maximum(0, 2 * (1 - Z @ Z[i])))
    hits, used = [], np.zeros(len(d), bool)
    for j in np.argsort(d):
        if len(hits) >= int(r.get("copies", 6)) or d[j] > float(r.get("loose", .5)):
            break
        if not used[j]:
            hits.append({"at": int(j), "from": xs[j], "to": xs[j + m - 1], "gap": float(d[j]), "y": clean(y[j:j + m])})
            used[max(0, j - m):j + m] = True
    fin = np.where(np.isfinite(best), best, -1)
    o = int(fin.argmax())
    return {"x": xs, "y": clean(y), "length": m, "hits": hits, "odd": {"from": xs[o], "to": xs[o + m - 1], "gap": float(fin[o])}, "meta": meta}


def f_clusters(e, r):
    cols = r["cols"][:30]
    f, got = pull(e, r, cols, min(int(r.get("limit", 2500)), 6000))
    X = np.column_stack(got)
    need(len(X), 20)
    from sklearn.cluster import HDBSCAN, KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import RobustScaler
    Z = np.clip(RobustScaler(quantile_range=(10, 90)).fit_transform(X), -4, 4)
    Z = Z[:, Z.std(0) > 0]
    need(Z.shape[1], 2, "columns that vary")
    k = int(r.get("k", 0))
    score = None
    if r.get("how", "auto") == "dense":
        lab = HDBSCAN(min_cluster_size=max(5, len(Z) // 40), copy=True).fit_predict(Z)
    else:
        tries = [k] if k >= 2 else range(2, 8)
        got_ = []
        for kk in tries:
            la = KMeans(kk, n_init=4, random_state=RNG).fit_predict(Z)
            got_.append((silhouette_score(Z, la, sample_size=min(1200, len(Z)), random_state=RNG) if len(set(la)) > 1 else -1, kk, la))
        score, _, lab = max(got_, key=lambda t: t[0])
    p = PCA(2, random_state=RNG).fit(Z)
    P = p.transform(Z)
    groups = []
    sd = X.std(0)
    for c in sorted(set(lab)):
        s = X[lab == c]
        dz = (s.mean(0) - X.mean(0)) / np.where(sd > 0, sd, 1)
        o = np.argsort(-np.abs(dz))[:3]
        groups.append({"id": int(c), "n": int(len(s)), "what": [[cols[i], float(dz[i]), float(s[:, i].mean())] for i in o]})
    return {"x": clean(P[:, 0]), "y": clean(P[:, 1]), "label": [int(v) for v in lab], "groups": groups, "explained": clean(p.explained_variance_ratio_),
            "load": [clean(p.components_[0]), clean(p.components_[1])] if Z.shape[1] == len(cols) else None, "cols": cols, "score": None if score is None else float(score), "meta": f["meta"]}


def f_leadlag(e, r):
    a = _ser(e, {**r, "y": r["a"]})
    b = _ser(e, {**r, "y": r["b"]})
    da, db = dict(zip(a[0], a[1])), dict(zip(b[0], b[1]))
    ks = sorted(set(da) & set(db))
    need(len(ks), 20, "shared time steps")
    x, y = np.array([da[k] for k in ks]), np.array([db[k] for k in ks])
    if r.get("change", True):
        x, y = np.diff(x), np.diff(y)
    L = min(int(r.get("lags", 30)), len(x) // 3)
    out = []
    for k in range(-L, L + 1):
        u, v = (x[:len(x) - k], y[k:]) if k >= 0 else (x[-k:], y[:len(y) + k])
        out.append(float(np.corrcoef(u, v)[0, 1]) if len(u) > 5 and u.std() > 0 and v.std() > 0 else 0.0)
    return {"lag": list(range(-L, L + 1)), "r": out, "band": 1.96 / math.sqrt(len(x)), "n": len(x), "meta": a[2]}


def f_qq(e, r):
    f, (v,) = pull(e, r, [r["col"]], 50000)
    need(len(v), 8)
    if np.ptp(v) == 0:
        raise ValueError("Every value is the same, so there's no shape to compare.")
    d = {"normal": st.norm, "long-tailed (t, 4)": st.t(4), "exponential": st.expon, "uniform": st.uniform}.get(r.get("dist", "normal"), st.norm)
    k = min(len(v), 400)
    p = (np.arange(k) + .5) / k
    s, t = np.quantile(v, p), d.ppf(p)
    m, b = np.polyfit(np.quantile(t, [.25, .75]), np.quantile(s, [.25, .75]), 1)
    return {"x": clean(t), "y": clean(s), "slope": float(m), "base": float(b), "skew": float(st.skew(v)), "tails": float(st.kurtosis(v)), "n": len(v), "meta": f["meta"]}


def f_survive(e, r):
    cols = [r["time"]] + ([r["event"]] if r.get("event") else []) + ([r["by"]] if r.get("by") else [])
    f, got = pull(e, r, cols, 50000)
    t = got[0]
    need(len(t), 5)
    ev = np.ones(len(t), bool)
    if r.get("event"):
        raw = got[1]
        ev = raw > 0 if isinstance(raw, np.ndarray) else np.array([str(v).lower() in ("1", "true", "yes", "y", "event", "dead", "lost", "churned") for v in raw])
    g = np.array([str(v) for v in got[-1]]) if r.get("by") else np.array(["all"] * len(t))
    u, c = np.unique(g, return_counts=True)
    out = []
    for name in u[np.argsort(-c, kind="stable")][:int(r.get("groups", 5))]:
        m = g == name
        tt, dd = t[m], ev[m]
        s, v, xs, ys, lo, hi = 1.0, 0.0, [float(min(0, tt.min()))], [1.0], [1.0], [1.0]
        uq = np.unique(tt[dd])
        for x in uq if len(uq) <= 600 else np.quantile(uq, np.linspace(0, 1, 600)):
            risk, died = (tt >= x).sum(), ((tt == x) & dd).sum() if len(uq) <= 600 else ((tt <= x) & (tt > xs[-1]) & dd).sum()
            if not risk:
                break
            s *= 1 - died / risk
            v += died / (risk * max(risk - died, 1))
            w = 1.96 * s * math.sqrt(v)
            xs.append(float(x)); ys.append(s); lo.append(max(0, s - w)); hi.append(min(1, s + w))
        out.append({"name": str(name), "n": int(m.sum()), "x": xs, "y": ys, "lo": lo, "hi": hi})
    return {"groups": out, "meta": f["meta"]}


def f_calib(e, r):
    f, got = pull(e, r, [r["p"], r["hit"]], 60000)
    p, h = got
    h = h if isinstance(h, np.ndarray) else np.array([1.0 if str(v).lower() in ("1", "true", "yes", "y", "won", "win") else 0.0 for v in h])
    if p.max() > 1.5:
        p = p / 100
    if p.min() < 0 or p.max() > 1.0001 or set(np.unique(h)) - {0.0, 1.0}:
        raise _err("This needs a probability column (0 to 1, or 0 to 100) and a yes/no result column.")
    k = int(r.get("bins", 10))
    ed = np.unique(np.quantile(p, np.linspace(0, 1, k + 1))) if r.get("even", False) else np.linspace(0, 1, k + 1)
    b = np.clip(np.searchsorted(ed, p, "right") - 1, 0, len(ed) - 2)
    out = []
    for i in range(len(ed) - 1):
        m = b == i
        n = int(m.sum())
        if n:
            w = st.binomtest(int(h[m].sum()), n).proportion_ci(.95, "wilson")
            out.append([float(p[m].mean()), float(h[m].mean()), n, float(w.low), float(w.high)])
    return {"pts": out, "brier": float(((p - h) ** 2).mean()), "base": float(h.mean()), "meta": f["meta"]}


def f_control(e, r):
    xs, y, meta = _ser(e, r, 8)
    mr = np.abs(np.diff(y)).mean() / 1.128 or y.std() or 1
    k, m = float(r.get("k", 3)), y.mean()
    side = np.sign(y - m)
    run, runs = 0, []
    for i, s in enumerate(side):
        run = run + 1 if i and s == side[i - 1] and s != 0 else 1
        if run >= 8:
            runs.append(i)
    return {"x": xs, "y": clean(y), "mean": float(m), "lo": float(m - k * mr), "hi": float(m + k * mr), "out": [int(i) for i in np.flatnonzero(np.abs(y - m) > k * mr)], "runs": runs, "meta": meta}


def f_tree(e, r):
    """Group averages, clustered by how alike they are (dendrogram, or ordered heatmap)."""
    from scipy.cluster.hierarchy import dendrogram, linkage
    cols = r["cols"][:30]
    g = e.f_group({"ds": r["ds"], "by": [r["by"]], "val": [{"col": c, "agg": "mean"} for c in cols], "limit": int(r.get("limit", 40)), "rank": "count", "drop_other": True, "filter": r.get("filter"), "sort": "key"})
    names = g["cols"]["g0"]
    M = np.array([[np.nan if v is None else v for v in g["cols"][f"v{i}"]] for i in range(len(cols))], float).T
    ok = np.isfinite(M).all(1)
    M, names = M[ok], [n for n, o in zip(names, ok) if o]
    need(len(M), 3, "groups with every number filled in")
    sd = M.std(0)
    Z = (M - M.mean(0)) / np.where(sd > 0, sd, 1)
    L = linkage(Z, r.get("link", "ward"))
    d = dendrogram(L, no_plot=True)
    co = dendrogram(linkage(Z.T, "average"), no_plot=True)["leaves"] if len(cols) > 2 else list(range(len(cols)))
    return {"names": [str(names[i]) for i in d["leaves"]], "ic": d["icoord"], "dc": d["dcoord"], "cols": [cols[i] for i in co], "z": [clean(Z[i][co]) for i in d["leaves"]], "raw": [clean(M[i][co]) for i in d["leaves"]], "meta": g["meta"]}


def f_ahead(e, r):
    """Forecast fan. Tested on the held-back end of the series, and that miss sets the width."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    xs, y, meta = _ser(e, r, 16)
    h = max(1, min(int(r.get("ahead", 24)), len(y)))
    k = best_period(y, meta.get("grain"))
    k = k if k and k * 2.5 < len(y) else None

    def fit(v, steps):
        m = ExponentialSmoothing(v, trend="add" if r.get("trend", True) else None, damped_trend=bool(r.get("trend", True)), seasonal="add" if k else None, seasonal_periods=k, initialization_method="estimated")
        res = m.fit()
        return np.asarray(res.forecast(steps)), np.asarray(res.resid)
    xs, y = xs[-500:], y[-500:]
    t = max(2, min(h, len(y) // 4))
    back, _ = fit(y[:-t], t)
    miss = y[-t:] - back
    naive = y[-t:] - (y[-t - k:-k][:t] if k and t <= k else y[-t - 1])
    f, res = fit(y, h)
    sd = max(float(np.std(res)), float(np.sqrt((miss ** 2).mean())) / math.sqrt(max(1, t / 2)))
    w = sd * np.sqrt(1 + np.arange(h) * (.08 if k else .35))
    step = (xs[-1] - xs[0]) / (len(xs) - 1)
    return {"x": xs, "y": clean(y), "fx": [xs[-1] + step * (i + 1) for i in range(h)], "fy": clean(f), "sd": clean(w), "period": k, "miss": float(np.abs(miss).mean()), "naive_miss": float(np.abs(naive).mean()), "tested": t, "meta": meta}


def f_drivers(e, r):
    """How much each column tells you about the target, from shared information (0 = nothing)."""
    y = r["y"]
    cols = [c for c in r["cols"] if c != y][:40]
    need(len(cols), 1, "other columns")
    f = e.f_rows({"ds": r["ds"], "cols": [y] + cols, "need": [y], "limit": 6000, "filter": r.get("filter")})
    need(f["n"], 40)

    def code(c):
        v = f["cols"][c]
        if e.s.col(r["ds"], c)["type"] in ("number", "date"):
            a = np.array([np.nan if x is None else x for x in v], float)
            u = np.unique(a[np.isfinite(a)])
            ed = np.unique(np.nanquantile(a, np.linspace(0, 1, 9)[1:-1])) if len(u) > 8 else u
            b = np.searchsorted(ed, a, "right")
            b[~np.isfinite(a)] = 99
            return b
        u, i = np.unique([str(x) for x in v], return_inverse=True)
        top = np.argsort(-np.bincount(i))[:12]
        return np.where(np.isin(i, top), i, -1)

    def share(a, b):
        from sklearn.metrics import mutual_info_score
        ent = mutual_info_score(b, b)
        return mutual_info_score(a, b) / ent if ent else 0
    ty, rng, out = code(y), np.random.default_rng(RNG), []
    for c in cols:
        x = code(c)
        luck = np.mean([share(rng.permutation(x), ty) for _ in range(6)])
        out.append([c, max(0.0, float(share(x, ty) - luck)), float(luck)])
    out.sort(key=lambda t: -t[1])
    return {"names": [o[0] for o in out], "score": [o[1] for o in out], "meta": f["meta"]}


FRAMES = {"density": f_density, "density2d": f_density2d, "corr": f_corr, "fit": f_fit, "resid": f_resid, "acf": f_acf, "periods": f_periods, "split": f_split,
          "changes": f_changes, "odd": f_odd, "shapes": f_shapes, "clusters": f_clusters, "leadlag": f_leadlag, "qq": f_qq, "survive": f_survive,
          "calib": f_calib, "control": f_control, "tree": f_tree, "ahead": f_ahead, "drivers": f_drivers}


def f_cohort(e, r):
    """People grouped by when they first appeared, and how many were seen again in each later step."""
    from ..data import q
    g = r.get("grain", "month")
    if g not in ("day", "week", "month", "quarter"):
        raise _err(f"Unknown time step {g!r}. Use: day, week, month, quarter.")
    ds, who, t = r["ds"], q(r["who"]), q(r["t"])
    w = e.where(ds, r.get("filter"), [f"{who} IS NOT NULL", f"{t} IS NOT NULL"])
    rows = e.s.rows(f"""WITH s AS (SELECT DISTINCT {who} w, date_trunc('{g}', {t}) d FROM {q(ds)}{w}), f AS (SELECT w, min(d) a FROM s GROUP BY 1)
      SELECT epoch_ms(a), date_diff('{g}', a, d) j, count(*) FROM s JOIN f USING (w) GROUP BY 1, 2 ORDER BY 1, 2""")
    keep = int(r.get("keep", 13))
    starts = sorted({x[0] for x in rows})
    need(len(starts), 2, f"{g}s in which someone first appeared")
    cut = starts[-max(keep, 24):]
    at = {s: i for i, s in enumerate(cut)}
    size = {x[0]: x[2] for x in rows if x[1] == 0}
    got = [(at[a], int(j), int(n)) for a, j, n in rows if a in at and j < keep]
    total = e.s.rows(f"SELECT count(*) FROM {q(ds)}{w}")[0][0]
    return {"starts": cut, "size": [size[s] for s in cut], "i": [x[0] for x in got], "j": [x[1] for x in got], "n": [x[2] for x in got],
            "meta": {"total": total, "used": total, "cut": len(cut) < len(starts)}}


FRAMES["cohort"] = f_cohort
