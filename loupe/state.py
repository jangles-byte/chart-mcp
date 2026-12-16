"""The shared session: what's open, which charts exist, how they're set. The screen and Claude both change
this one object through `act`, so each always sees what the other did. Held in memory only."""
import copy
import json
import re
import threading
import time
from pathlib import Path

from .data import DataError

MANIFEST = Path(__file__).parent / "web" / "manifest.json"
UNDO_LIMIT = 200


def load_manifest():
    if not MANIFEST.exists():
        raise SystemExit("The screen hasn't been built. Run: cd web && npm install && npm run build")
    return json.loads(MANIFEST.read_text())


class Session:
    def __init__(self, store, engine):
        self.store, self.engine = store, engine
        m = load_manifest()
        self.charts_by_id = {c["id"]: c for c in m["charts"]}
        self.manifest = m
        self.rev = 0
        self.undo, self.redo = [], []
        self.s = {"charts": {}, "open": None, "view": "sheet", "ds": None, "board": [], "board_title": "Board", "filter": [],
                  "look": {"ui": m["themes"][0]["id"], "chart": m["palettes"][0]["id"], "mode": "light", "custom": None},
                  "findings": None, "n": 0}
        self.activity = []
        self.listeners = set()
        self.loop = None
        self.lock = threading.RLock()

    # ---- telling everyone ------------------------------------------------
    def public(self):
        return {**self.s, "rev": self.rev, "datasets": sorted(self.store.sets.values(), key=lambda d: d["order"]),
                "activity": self.activity[-30:], "can_undo": bool(self.undo), "can_redo": bool(self.redo)}

    def tell(self, event="state", data=None):
        msg = (event, data if data is not None else {"rev": self.rev})
        for qx in list(self.listeners):
            self.loop.call_soon_threadsafe(qx.put_nowait, msg)   # changes can come from worker threads

    def log(self, who, text, quiet=False):
        self.did = f"{who} {text}"
        if quiet:                    # every nudge of a slider by hand would drown the list
            return
        self.activity.append({"who": who, "text": text, "at": time.time()})
        del self.activity[:-60]

    # ---- picking columns for a chart -------------------------------------
    def fits(self, role, col):
        a, t = role["accept"], col["type"]
        if role.get("strict") and not any(w in col["name"].lower() for w in role["names"]):
            return False
        if role.get("signed") and not (col.get("min") is not None and col["min"] < 0 < col["max"]):
            return False
        if role.get("odds") and not (col.get("min") is not None and col["min"] >= 0 and col["max"] <= 100 and (col["max"] <= 1 or any(w in col["name"].lower() for w in role["names"])) and col["distinct"] > 5):
            return False
        if role.get("clock") and not col.get("clock"):
            return False
        if role.get("geo"):
            return col.get("geo") == role["geo"]
        if role.get("binary"):
            return col["distinct"] == 2
        if col.get("id") and not role.get("ids"):
            return False
        if t in a:
            if t == "category" and role.get("max") and col["distinct"] > role["max"] * 60:
                return False
            return True
        return bool("category" in a and t == "number" and col.get("groupable") and col["distinct"] >= 2)

    def rank(self, role, col, ds):
        """Higher = a better default for this role."""
        n, name, sc = ds["rows"], col["name"].lower(), 0.0
        if col["type"] == "number":
            if "number" in role["accept"]:
                sc += 4 if role.get("measure") else -5 if "category" in role["accept"] else 0
                sc += 2 if col["distinct"] > 20 else 0
                sc += 1.6 if any(w in name for w in ("revenue", "sales", "amount", "total", "value", "score", "price", "profit", "pnl", "close", "count", "volume", "points", "goals")) else 0
                sc -= 3 if col.get("geo") else 0
                sc -= 6 if re.search(r"(^|[_\s])id$|[a-z]I[dD]$", col["name"]) else 0
                sc -= 2.5 if any(name == w or name.endswith("_" + w) for w in ("year", "season", "month", "hour", "day", "id", "code")) else 0
                sc -= 1.5 if (col.get("sd") or 0) == 0 else 0
            else:
                sc -= 1
        if col["type"] in ("category", "text"):
            d = col["distinct"]
            sc -= 2.5 if col.get("geo") and not role.get("geo") else 0   # places usually repeat another column
            sc += 3 if 3 <= d <= 12 else 2 if 2 <= d <= 30 else .5 if d <= 200 else -2
        sc -= 3 * col["nulls"] / max(n, 1)
        for w in role.get("names", []):
            if w in name:
                sc += 5
        return sc

    def defaults(self, chart, ds, given=None):
        """Fill in every role of a chart from a dataset. Returns (fields, problem)."""
        fields, used = {}, set()
        given = {k: v for k, v in (given or {}).items() if v not in (None, "", [])}
        names = {c["name"]: c for c in ds["columns"]}
        for k, v in given.items():
            role = next((r for r in chart["roles"] if r["key"] == k), None)
            if not role:
                raise DataError(f"{chart['name']} has no {k!r}. It takes: {', '.join(r['key'] for r in chart['roles'])}.")
            vs = v if isinstance(v, list) else [v]
            for x in vs:
                if x not in names:
                    raise DataError(f"{ds['id']} has no column {x!r}. It has: {', '.join(list(names)[:60])}")
                if not self.fits({**role, "ids": True, "strict": False, "signed": False, "odds": False, "clock": False, "geo": None, "max": None}, names[x]) and not role.get("binary"):
                    raise DataError(f"{x!r} is a {names[x]['type']} column; {role['label']} needs {' or '.join(role['accept'])}.")
            fields[k] = vs if role.get("multi") else vs[0]
            used |= set(vs)
        for role in chart["roles"]:
            k = role["key"]
            if k in fields:
                continue
            ok = [c for c in ds["columns"] if self.fits(role, c) and (c["name"] not in used or role.get("reuse"))]
            ok.sort(key=lambda c: -self.rank(role, c, ds))
            if role.get("multi"):
                least, take = role.get("min", 1), role.get("take", 6)
                ok = [c for c in ok if not c.get("geo") or role.get("geo")] or ok
                if len(ok) < least:
                    return fields, None if role.get("optional") else f"needs {least} {kinds(role)} columns"
                if not (role.get("optional") and not role.get("auto")):
                    pick = {c["name"] for c in ok[:take]}
                    fields[k] = [c["name"] for c in ds["columns"] if c["name"] in pick]
                    used |= pick
            elif role.get("optional") and not role.get("auto"):
                continue
            elif not ok:
                if role.get("optional"):
                    continue
                return fields, "needs " + need_text(role)
            else:
                fields[k] = ok[0]["name"]
                used.add(ok[0]["name"])
        return fields, None

    def suggest(self, ds_id, family=None):
        """Every chart type against one dataset: what fits (best first), and why the rest don't."""
        ds = self.store.get(ds_id)
        has_date = any(c["type"] == "date" for c in ds["columns"])
        yes, no = [], []
        for c in self.manifest["charts"]:
            if family and c["family"] != family:
                continue
            f, problem = self.defaults(c, ds)
            if not problem and c.get("min_rows") and ds["rows"] < c["min_rows"]:
                problem = f"needs at least {c['min_rows']} rows"
            if problem:
                no.append({"type": c["id"], "why": problem})
                continue
            sc = c.get("weight", 5)
            for r in c["roles"]:
                v = f.get(r["key"])
                for x in (v if isinstance(v, list) else [v] if v else []):
                    col = next(k for k in ds["columns"] if k["name"] == x)
                    if "category" in r["accept"] and col["type"] == "category" and col["distinct"] > r.get("max", 40):
                        sc -= 3
                    if col["type"] == "date":
                        sc += 1.2
                    if col.get("geo") and r.get("geo"):
                        sc += 2
            if has_date and c["family"] == "Time":
                sc += .8
            yes.append({"type": c["id"], "fields": f, "score": round(sc, 2)})
        yes.sort(key=lambda d: -d["score"])
        return {"fits": yes, "misses": no}

    def params(self, chart, given):
        out, by = {}, {p["key"]: p for p in chart["params"]}
        for k, v in (given or {}).items():
            p = by.get(k)
            if not p:
                raise DataError(f"{chart['name']} has no control {k!r}. It has: {', '.join(by)}.")
            if p["type"] == "range":
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    raise DataError(f"{k} needs a number from {p['min']} to {p['max']}.")
                v = min(p["max"], max(p["min"], v))
                v = int(v) if float(v).is_integer() else v
            elif p["type"] == "select":
                if v not in p["options"]:
                    raise DataError(f"{k} must be one of: {', '.join(map(str, p['options']))}.")
            elif p["type"] == "toggle":
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
            elif p["type"] == "text":
                v = str(v)[:400]
            out[k] = v
        return out

    # ---- every change goes through here ----------------------------------
    def act(self, a, who="you"):
        with self.lock:
            return self._act(a, who)

    def _act(self, a, who):
        kind = a.get("do")
        fn = getattr(self, "do_" + str(kind), None)
        if not fn:
            raise DataError(f"Unknown action {kind!r}.")
        before, self.did = copy.deepcopy(self.s), None
        quiet = kind in ("view", "undo", "redo", "select")
        # dragging one slider is one undo step, not fifty
        merge = kind == "tweak" and self.undo and self.undo[-1][1] == (kind, a.get("chart"), tuple(sorted((a.get("params") or {})))) and time.time() - self.undo[-1][2] < 1.5
        out = fn(a, who) or {}
        if not quiet and self.s != before:
            if merge:
                self.undo[-1] = (*self.undo[-1][:2], time.time(), self.undo[-1][3])
            else:
                self.undo.append((before, (kind, a.get("chart"), tuple(sorted((a.get("params") or {})))), time.time(), self.did or f"{who} changed the view"))
                del self.undo[:-UNDO_LIMIT]
            self.redo.clear()
        self.rev += 1
        self.tell()
        return {"rev": self.rev, **out}

    def chart(self, cid):
        cid = cid or self.s["open"]
        if not cid or cid not in self.s["charts"]:
            raise DataError(f"No chart {cid!r}. Charts: {', '.join(self.s['charts']) or 'none yet'}.")
        return self.s["charts"][cid]

    def do_open(self, a, who):
        got = self.store.same(a["path"]) if not a.get("table") and not a.get("name") else []
        got = got or self.store.open(a["path"], a.get("table"), a.get("name"))
        self.s["ds"] = got[0]["id"]
        self.s["view"], self.s["open"], self.s["filter"] = "sheet", None, []
        self.log(who, "opened " + ", ".join(d["name"] for d in got))
        return {"datasets": [d["id"] for d in got]}

    def do_derive(self, a, who):
        d = self.store.derive(a["sql"], a.get("name") or "result")
        self.s["ds"] = d["id"]
        self.s["view"], self.s["open"], self.s["filter"] = "sheet", None, []
        self.log(who, "made the dataset " + d["name"])
        return {"datasets": [d["id"]]}

    def do_join(self, a, who):
        from .data import q
        l, r, kind = self.store.get(a["left"]), self.store.get(a["right"]), {"keep all left rows": "LEFT", "only matches": "INNER", "keep everything": "FULL"}.get(a.get("how"), "LEFT")
        on = a["on"]  # [[left col, right col], ...]
        for x, y in on:
            self.store.col(l["id"], x), self.store.col(r["id"], y)
        taken = {c["name"] for c in l["columns"]}
        rc = [f"r.{q(c['name'])} AS {q(c['name'] if c['name'] not in taken else c['name'] + ' (' + r['name'] + ')')}" for c in r["columns"] if c["name"] not in {y for _, y in on}]
        lc = [f"coalesce(l.{q(c['name'])}, r.{q(dict(on)[c['name']])}) AS {q(c['name'])}" if kind == "FULL" and c["name"] in dict(on) else f"l.{q(c['name'])}" for c in l["columns"]]
        sql = f"SELECT {', '.join(lc + rc)} FROM {q(l['id'])} l {kind} JOIN {q(r['id'])} r ON {' AND '.join(f'l.{q(x)} = r.{q(y)}' for x, y in on)}"
        n = self.store.rows(f"SELECT count(*) FROM {q(l['id'])} l {kind} JOIN {q(r['id'])} r ON {' AND '.join(f'l.{q(x)} = r.{q(y)}' for x, y in on)}")[0][0]
        if n > 20_000_000:
            raise DataError(f"That join would make {n:,} rows, so the matching column repeats on both sides. Pick a more specific one.")
        return self.do_derive({"sql": sql, "name": a.get("name") or f"{l['name']} + {r['name']}"}, who) | {"rows": n}

    def do_stack(self, a, who):
        from .data import lit, q
        sets = [self.store.get(i) for i in a["datasets"]]
        if len(sets) < 2:
            raise DataError("Pick at least two datasets to stack.")
        sql = " UNION ALL BY NAME ".join(f"SELECT *, {lit(d['name'])} AS {q('from file')} FROM {q(d['id'])}" for d in sets)
        return self.do_derive({"sql": sql, "name": a.get("name") or "stacked"}, who)

    def do_close(self, a, who):
        d = self.store.get(a["ds"])
        self.store.close(d["id"])
        self.engine.forget()
        for k in [k for k, c in self.s["charts"].items() if c["ds"] == d["id"]]:
            self._drop(k)
        # undo steps that point at data that's gone can't be restored
        self.undo.clear(), self.redo.clear()
        if self.s["ds"] == d["id"]:
            left = sorted(self.store.sets.values(), key=lambda x: x["order"])
            self.s["ds"], self.s["view"] = (left[-1]["id"] if left else None), "sheet"
        self.s["findings"] = None
        self.log(who, "closed " + d["name"])

    def _drop(self, cid):
        self.s["charts"].pop(cid, None)
        self.s["board"] = [b for b in self.s["board"] if b["chart"] != cid]
        if self.s["open"] == cid:
            self.s["open"], self.s["view"] = None, "sheet"

    def do_view(self, a, who):
        if a.get("ds"):
            self.store.get(a["ds"])
            if a["ds"] != self.s["ds"]:
                self.s["filter"] = []
            self.s["ds"] = a["ds"]
        if a.get("view") in ("sheet", "chart", "board", "findings"):
            self.s["view"] = a["view"]
        if a.get("chart"):
            self.s["open"], self.s["view"] = self.chart(a["chart"])["id"], "chart"
            self.s["ds"] = self.s["charts"][a["chart"]]["ds"]

    def do_make(self, a, who):
        t = self.charts_by_id.get(a["type"])
        if not t:
            near = [c for c in self.charts_by_id if any(w in c for w in str(a["type"]).lower().replace(" ", "-").split("-"))]
            raise DataError(f"No chart type {a['type']!r}." + (f" Close: {', '.join(near[:10])}." if near else ""))
        ds = self.store.get(a.get("ds") or self.s["ds"])
        fields, problem = self.defaults(t, ds, a.get("fields"))
        if problem:
            raise DataError(f"{t['name']} {problem}, and {ds['name']} doesn't have that.")
        self.s["n"] += 1
        cid = f"c{self.s['n']}"
        self.s["charts"][cid] = {"id": cid, "type": t["id"], "ds": ds["id"], "fields": fields, "params": self.params(t, a.get("params")),
                                 "title": a.get("title") or "", "note": a.get("note") or "", "marks": [], "filter": a.get("filter") or [], "spec": a.get("spec")}
        if a.get("filter"):
            self.engine.where(ds["id"], a["filter"])
        if a.get("board"):
            self.do_pin({"chart": cid}, who)
        if a.get("show", True):
            self.s["open"], self.s["view"], self.s["ds"] = cid, "chart", ds["id"]
        self.log(who, f"drew {t['name'].lower()} ({cid})")
        return {"chart": cid, "fields": fields}

    def do_tweak(self, a, who):
        c = self.chart(a.get("chart"))
        new = dict(c)
        if a.get("type") and a["type"] != c["type"]:
            if a["type"] not in self.charts_by_id:
                raise DataError(f"No chart type {a['type']!r}.")
            t = self.charts_by_id[a["type"]]
            keys = {r["key"]: r for r in t["roles"]}
            ds = self.store.get(c["ds"])
            names = {x["name"]: x for x in ds["columns"]}
            keep = {k: v for k, v in c["fields"].items() if k in keys and not isinstance(v, list) and not keys[k].get("multi") and self.fits(keys[k], names[v])}
            new["type"] = t["id"]
            new["fields"], problem = self.defaults(t, ds, keep)
            if problem:
                raise DataError(f"{t['name']} {problem}.")
            new["params"] = {k: v for k, v in c["params"].items() if k in {p["key"] for p in t["params"]} and k in self.manifest["shared"]}
        t = self.charts_by_id[new["type"]]
        if a.get("fields"):
            f = {**new["fields"]}
            for k, v in a["fields"].items():
                if v in (None, "", []):
                    role = next((r for r in t["roles"] if r["key"] == k), None)
                    if role and not role.get("optional"):
                        raise DataError(f"{t['name']} needs a column for {role['label']}.")
                    f.pop(k, None)
                else:
                    f[k] = v
            new["fields"] = self.defaults_only(t, self.store.get(c["ds"]), f)
        if a.get("params"):
            p = {**new["params"]}
            for k, v in a["params"].items():
                if v is None:
                    p.pop(k, None)
                else:
                    p.update(self.params(t, {k: v}))
            new["params"] = p
        if a.get("reset"):
            new["params"] = {}
        for k in ("title", "note", "spec"):
            if k in a:
                new[k] = a[k]
        if "marks" in a:
            new["marks"] = a["marks"] or []
        if "filter" in a:
            self.engine.where(c["ds"], a["filter"])
            new["filter"] = a["filter"] or []
        self.s["charts"][c["id"]] = new
        self.log(who, quiet=who == "you", text="changed " + ", ".join(list(a.get("params") or {}) + list(a.get("fields") or {}) + [k for k in ("type", "title", "note", "marks", "filter", "spec") if k in a]) or "changed a chart")
        return {"chart": c["id"]}

    def defaults_only(self, t, ds, f):
        got, problem = self.defaults(t, ds, f)
        if problem:
            raise DataError(f"{t['name']} {problem}.")
        auto = {r["key"] for r in t["roles"] if r.get("optional")}
        return {k: v for k, v in got.items() if k in f or k not in auto}

    def do_copy(self, a, who):
        c = self.chart(a.get("chart"))
        self.s["n"] += 1
        cid = f"c{self.s['n']}"
        self.s["charts"][cid] = {**copy.deepcopy(c), "id": cid}
        self.s["open"], self.s["view"] = cid, "chart"
        return {"chart": cid}

    def do_delete(self, a, who):
        self._drop(self.chart(a.get("chart"))["id"])
        self.log(who, "removed a chart")

    def do_pin(self, a, who):
        c = self.chart(a.get("chart"))
        if not any(b["chart"] == c["id"] for b in self.s["board"]):
            self.s["board"].append({"chart": c["id"], "w": int(a.get("w", 6)), "h": int(a.get("h", 6))})
            self.log(who, "put a chart on the board")

    def do_unpin(self, a, who):
        self.s["board"] = [b for b in self.s["board"] if b["chart"] != a["chart"]]

    def do_board(self, a, who):
        if "tiles" in a:
            out = []
            for b in a["tiles"]:
                self.chart(b["chart"])
                out.append({"chart": b["chart"], "w": max(2, min(12, int(b.get("w", 6)))), "h": max(2, min(16, int(b.get("h", 6))))})
            self.s["board"] = out
        if a.get("title") is not None:
            self.s["board_title"] = str(a["title"])[:120]
        if a.get("show"):
            self.s["view"] = "board"
        self.log(who, quiet=who == "you", text="arranged the board")

    def do_select(self, a, who):
        """A selection made in one chart; every other chart of the same dataset highlights those rows."""
        if a.get("filter"):
            self.engine.where(a.get("ds") or self.s["ds"], a["filter"])
        self.s["filter"] = a.get("filter") or []
        self.s["filter_from"] = a.get("chart")

    def do_look(self, a, who):
        l = {**self.s["look"]}
        ids = {"ui": [t["id"] for t in self.manifest["themes"]] + ["custom"], "chart": [p["id"] for p in self.manifest["palettes"]] + ["custom"], "mode": ["light", "dark"]}
        for k in ("ui", "chart", "mode"):
            if a.get(k) is not None:
                if a[k] not in ids[k]:
                    raise DataError(f"{k} must be one of: {', '.join(ids[k])}.")
                l[k] = a[k]
        if "custom" in a:
            l["custom"] = a["custom"]
        self.s["look"] = l
        self.log(who, quiet=who == "you", text="changed the colours")

    def do_undo(self, a, who):
        if not self.undo:
            raise DataError("Nothing to undo.")
        before, tag, _, what = self.undo.pop()
        self.redo.append((copy.deepcopy(self.s), tag, 0, what))
        self.s = before
        self._heal()
        self.log(who, f"undid: {what}")
        return {"undid": what}

    def do_redo(self, a, who):
        if not self.redo:
            raise DataError("Nothing to redo.")
        after, tag, _, what = self.redo.pop()
        self.undo.append((copy.deepcopy(self.s), tag, 0, what))
        self.s = after
        self._heal()
        self.log(who, f"put back: {what}")
        return {"put_back": what}

    def _heal(self):
        for k in [k for k, c in self.s["charts"].items() if c["ds"] not in self.store.sets]:
            self._drop(k)
        if self.s["ds"] not in self.store.sets:
            self.s["ds"] = next(iter(self.store.sets), None)


def kinds(role):
    a = role["accept"]
    return "number" if a == ["number"] else "group" if "category" in a and "number" not in a else "date" if a == ["date"] else " or ".join(a)


def need_text(role):
    if role.get("geo"):
        return {"lat": "latitude and longitude columns", "lon": "latitude and longitude columns", "country": "a column of country names", "state": "a column of US states", "county": "a column of county FIPS codes"}[role["geo"]]
    if role.get("strict"):
        return f"a column called something like {role['names'][0]!r}"
    if role.get("clock"):
        return "dates with a time of day"
    if role.get("odds"):
        return "a column of chances, from 0 to 1 or 0 to 100"
    if role.get("signed"):
        return "a number column that goes above and below zero"
    if role.get("binary"):
        return "a yes/no column"
    k = kinds(role)
    more = "another " if role.get("second") else "a "
    return f"{more}{k} column"
