"""The shared session: what's open, which charts exist, how they're set. The screen and Claude both change
this one object through `act`, so each always sees what the other did. Held in memory only."""
import copy
import json
import os
import re
import threading
import time
from pathlib import Path

from .data import SEALED, DataError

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
        self.s = {"charts": {}, "open": None, "view": "sheet", "ds": None, "board": [], "board_title": "Board", "board_note": "", "filter": [],
                  "look": {"ui": m["themes"][0]["id"], "chart": m["palettes"][0]["id"], "mode": "light", "custom": None},
                  "findings": None, "n": 0}
        self.hunt = None             # the pattern hunt that's running, if any (patterns/referee.py)
        self.tested, self.read = {}, set()      # ideas tried on each dataset so far, and which ones Claude has read rows from
        self.activity = []
        self.listeners = set()
        self.loop = None
        self.lock = threading.RLock()

    # ---- telling everyone ------------------------------------------------
    def public(self, who="you"):
        shut = self.sealed(who)
        sets = [{**{k: d[k] for k in ("id", "name", "rows", "order")}, "columns": [], "locked": True} if d["id"] in shut else d for d in self.store.sets.values()]
        found = self.s["findings"]
        return {**self.s, "findings": None if found and found["ds"] in shut else found, "rev": self.rev, "datasets": sorted(sets, key=lambda d: d["order"]),
                "hunt": self.hunt.public() if self.hunt else None, "activity": self.activity[-30:], "can_undo": bool(self.undo), "can_redo": bool(self.redo)}

    # ---- what Claude may read while a hunt is on --------------------------
    def mentions(self, d, ids):
        """Was this dataset made out of any of these?"""
        return bool(d.get("sql")) and any(re.search(rf'(?<![\w]){re.escape(i)}(?![\w])', d["sql"], re.I) for i in ids)

    def sealed(self, who):
        """Datasets holding the locked rows: the one being searched, the same file opened twice, and anything made from them."""
        if who != "Claude" or not self.hunt or self.hunt.ds not in self.store.sets:
            return set()
        path = self.store.sets[self.hunt.ds]["path"]
        out = {d["id"] for d in self.store.sets.values() if d["id"] == self.hunt.ds or path and d["path"] == path}
        for d in sorted(self.store.sets.values(), key=lambda d: d["order"]):      # a dataset is always newer than what it was made from
            if d["id"] != self.hunt.open and self.mentions(d, out):
                out.add(d["id"])
        return out

    def may(self, who, *ids):
        if self.sealed(who) & set(ids):
            raise DataError(SEALED)

    def roots(self, ds):
        """A dataset and everything it was made from, by id and by file."""
        out, d = {ds}, self.store.sets.get(ds)
        if not d or self.hunt and ds == self.hunt.open:
            return out
        if d["path"]:
            out.add(d["path"])
        for o in self.store.sets.values():
            if o["order"] < d["order"] and self.mentions(d, {o["id"]}):
                out |= self.roots(o["id"])
        return out

    def reads(self, who, *ids):
        """Claude is about to see rows of these. Refuse if they're locked; otherwise remember it."""
        self.may(who, *ids)
        if who == "Claude":
            for i in ids:
                self.read |= self.roots(i)

    def behind(self, want):
        """The datasets behind a picture or its numbers."""
        view = want.get("view")
        if view == "board":
            return [self.s["charts"][b["chart"]]["ds"] for b in self.s["board"] if b["chart"] in self.s["charts"]]
        if view and view != "chart":
            return [self.s["ds"]] if self.s["ds"] else []
        c = self.s["charts"].get(want.get("chart") or self.s["open"])
        return [c["ds"]] if c else []

    def check(self, a):
        """Stop Claude's own actions from reaching locked rows through a side door."""
        shut = self.sealed("Claude")
        if not shut or a.get("do") == "hunt":
            return
        ids = {a.get(k) for k in ("ds", "left", "right")} | set(a.get("datasets") or [])
        charts = [a.get("chart")] + [t.get("chart") for t in a.get("tiles") or []]
        if a.get("do") in ("tweak", "dig", "rise", "copy", "delete", "pin") and not a.get("chart"):
            charts.append(self.s["open"])
        ids |= {self.s["charts"][c]["ds"] for c in charts if c in self.s["charts"]}
        if a.get("do") in ("make", "select") and not a.get("ds"):
            ids.add(self.s["ds"])
        if a.get("sql"):
            self.store.check_sql(a["sql"], shut)
        if a.get("do") == "open" and os.path.realpath(os.path.expanduser(str(a.get("path")))) in {self.store.sets[i]["path"] for i in shut}:
            raise DataError(SEALED)
        if a.get("do") == "close":
            ids.add(a.get("ds") if a.get("ds") != self.hunt.open else self.hunt.ds)
        if ids & shut:
            raise DataError(SEALED)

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
        if who == "Claude":
            self.check(a)
        before, self.did = copy.deepcopy(self.s), None
        quiet = kind in ("view", "undo", "redo", "select", "hunt")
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

    # ---- pattern hunts -----------------------------------------------------
    def do_hunt(self, a, who):
        """One hunt: start (locks rows away), idea, drop, test (breaks the lock once), stop."""
        from .patterns.referee import Hunt
        step = a.get("step")
        if step == "start":
            if self.hunt:
                raise DataError("A hunt is already running. Test its ideas or stop it first.")
            if a.get("path"):
                got = self.store.same(a["path"]) or self.store.open(a["path"], a.get("table"))
                if len(got) > 1:
                    raise DataError("That file holds several tables. Name one with `table`: " + ", ".join(d["name"] for d in got))
                ds = got[0]
            else:
                ds = self.store.get(a.get("ds") or self.s["ds"])
            roots = self.roots(ds["id"])
            self.hunt = Hunt(self.store, ds, who, a.get("about"), a.get("unit"), a.get("split_by"), bool(roots & self.read), max((self.tested.get(r, 0) for r in roots), default=0))
            self.s.update(ds=self.hunt.open, open=None, view="findings", filter=[])
            self.log(who, f"started looking for patterns in {ds['name']}")
            return {"hunt": self.hunt.public(), "seen": self.hunt.seen, "before": self.hunt.before}
        h = self.hunt
        if not h:
            raise DataError("No hunt is running. Start one first.")
        if step == "idea":
            chart, wrong = None, None
            if a.get("chart"):
                try:
                    c, ds = a["chart"], self.store.get(h.open)
                    t = self.charts_by_id.get(c.get("type"))
                    if not t:
                        raise DataError(f"No chart type {c.get('type')!r}.")
                    fields = self.defaults_only(t, ds, c.get("columns") or {})
                    self.engine.where(ds["id"], c.get("filter"))
                    chart = {"type": t["id"], "fields": fields, "params": self.params(t, c.get("controls")), "marks": [], "filter": c.get("filter") or []}
                except DataError as e:          # a wrong picture is no reason to lose the idea
                    wrong = f"The idea is written down, without its chart: {e}"
            out = h.add(a, chart)
            if wrong:
                out["chart_problem"] = wrong
            self.log(who, f"wrote down an idea: {h.ideas[-1]['text']}")
            return out
        if step == "drop":
            if not any(i["id"] == a.get("id") for i in h.ideas):
                raise DataError(f"No idea {a.get('id')!r}.")
            h.ideas = [i for i in h.ideas if i["id"] != a["id"]]
            return {"written_down": len(h.ideas)}
        if step == "test":
            r = h.settle()
            for k in self.roots(h.ds):
                self.tested[k] = max(self.tested.get(k, 0), r["tried"])
            self._end_hunt()
            self.s["findings"], self.s["view"] = r, "findings"
            self.log(who, f"tested {len(r['found'])} ideas: {sum(f['held'] for f in r['found'])} held up")
            return r
        if step == "stop":
            self._end_hunt()
            self.log(who, "stopped looking for patterns")
            return {"stopped": True}
        raise DataError("A hunt takes the steps start, idea, drop, test and stop.")

    def _end_hunt(self):
        """Charts drawn from the open rows now show every row."""
        h, self.hunt = self.hunt, None
        h.drop()
        if h.ds in self.store.sets:
            for c in self.s["charts"].values():
                if c["ds"] == h.open:
                    c["ds"] = h.ds
        if h.open in self.store.sets:
            self.store.close(h.open)
        self.engine.forget()
        self.undo.clear(), self.redo.clear()
        if self.s["ds"] == h.open:
            self.s["ds"] = h.ds
        self._heal()

    def do_close(self, a, who):
        d = self.store.get(a["ds"])
        if self.hunt and d["id"] in (self.hunt.ds, self.hunt.open):
            self._end_hunt()
            if d["id"] not in self.store.sets:
                self.log(who, "stopped looking for patterns")
                return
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

    # ---- going inside one part of a chart --------------------------------
    def ways(self, cid, into=None):
        """Columns that split one part of a chart further, best first: ones that live inside it, then the rest."""
        from .data import q
        c = self.chart(cid)
        ds, into = self.store.get(c["ds"]), into or []
        flt = (c.get("filter") or []) + into
        fixed = {f["col"] for f in flt if f.get("op", "=") == "="}
        used = {x for v in c["fields"].values() for x in (v if isinstance(v, list) else [v])}
        role = {"accept": ["category"]}
        cats = [x for x in ds["columns"] if x["name"] not in fixed | (used - {f["col"] for f in into}) and self.fits(role, x) and not (x["type"] == "number" and x.get("geo")) and 2 <= x["distinct"] <= 3000]
        cats = sorted(cats, key=lambda x: -self.rank(role, x, ds))[:12]
        dates = [x for x in ds["columns"] if x["type"] == "date"][:2]
        if not cats and not dates:
            return []
        w = self.engine.where(ds["id"], flt)
        sel = [f"count(DISTINCT {q(x['name'])})" for x in cats + dates]
        got = self.store.rows(f"SELECT {', '.join(sel)} FROM {q(ds['id'])}{w}")[0]
        outer = next((f["col"] for f in reversed(into) if f.get("op", "=") == "="), None)
        pairs = self.store.rows("SELECT " + ", ".join(f"count(DISTINCT ({q(x['name'])}, {q(outer)}))" for x in cats) + f" FROM {q(ds['id'])} WHERE {q(outer)} IS NOT NULL")[0] if outer and cats else [0] * len(cats)
        out = [{"by": x["name"], "parts": int(n), "kind": "group", "number": x["type"] == "number", "inside": bool(outer) and int(p) == x["distinct"] and x["distinct"] > self.store.col(ds["id"], outer)["distinct"]}
               for x, n, p in zip(cats, got, pairs) if n >= 2]
        times = [{"by": x["name"], "parts": int(n), "kind": "time", "inside": False} for x, n in zip(dates, got[len(cats):]) if n >= 2]
        plain = [x for x in out if not x["number"] or x["parts"] <= 7 and x["inside"]]
        return sorted(plain, key=lambda x: not x["inside"]) + times + [x for x in out if x not in plain]

    def do_dig(self, a, who):
        """Keep one part of a chart and split it by something finer. The way back is kept on the chart."""
        c = self.chart(a.get("chart"))
        into = a.get("into") or []
        into = into if isinstance(into, list) else [into]
        ds, t = self.store.get(c["ds"]), self.charts_by_id[c["type"]]
        narrower = {f["col"] for f in into if f.get("op") == "between"}
        flt = [f for f in c.get("filter") or [] if not (f.get("op") == "between" and f["col"] in narrower)] + into
        n = self.store.rows(f'SELECT count(*) FROM "{ds["id"]}"{self.engine.where(ds["id"], flt)}')[0][0]
        if not n:
            raise DataError("There are no rows in that part.")
        eq = [f["col"] for f in into if f.get("op", "=") == "="]
        by, fields, kind, names = a.get("by"), {**c["fields"]}, t["id"], {x["name"]: x for x in ds["columns"]}
        if by and by not in names:
            raise DataError(f"{ds['id']} has no column {by!r}.")
        ways = [] if by else self.ways(c["id"], into)
        if not by and (eq or not into):
            if not ways:
                raise DataError("There's nothing left to break this down by.")
            by = ways[0]["by"]
        elif not by and len(into) == 1 and names[into[0]["col"]]["type"] == "date" and a.get("step"):
            from .data import q
            k = self.store.rows(f'SELECT count(DISTINCT {q(into[0]["col"])}) FROM {q(ds["id"])}{self.engine.where(ds["id"], flt)}')[0][0]
            by = None if k >= 4 else next((w["by"] for w in ways if w["kind"] == "group"), None)
        params = {**c["params"]}
        if by:
            col = names[by]
            value = next((fields[k] for k in ("y", "v", "col", "size", "value", "z", "x") if isinstance(fields.get(k), str) and names[fields[k]]["type"] == "number" and fields[k] != by), None)
            home = next((r for r in t["roles"] for e in reversed(eq) if e in (fields.get(r["key"]) if isinstance(fields.get(r["key"]), list) else [fields.get(r["key"])])), None)
            if home and home.get("multi") and self.fits(home, col):
                left = [x for x in fields[home["key"]] if x not in eq and x != by]
                more = [w["by"] for w in (ways or self.ways(c["id"], into)) if w["kind"] == "group" and not w["number"] and w["by"] not in left + [by]]
                cols = left + [by] if left and not a.get("by") else [by] + left
                cols += more[:max(0, home.get("min", 1) - len(cols))]
                fields = {**fields, home["key"]: cols} if len(cols) >= home.get("min", 1) else None
            elif home and self.fits(home, col):
                fields[home["key"]] = by
                for r in t["roles"]:
                    k = r["key"]
                    if k != home["key"] and fields.get(k) in [*eq, by]:
                        nxt = next((w["by"] for w in (ways or self.ways(c["id"], into)) if w["kind"] == "group" and w["by"] not in fields.values() and self.fits(r, names[w["by"]])), None)
                        if r.get("optional"):
                            fields.pop(k)
                        elif nxt:
                            fields[k] = nxt
                        else:
                            fields = None
                            break
            else:
                fields = None
            if fields is None:                                  # this kind of chart can't show that split, so use one that can
                kind = "line" if col["type"] == "date" else "bar" if col["type"] != "number" or col.get("groupable") else "histogram"
                fields = {"col": by} if kind == "histogram" else {"x": by, **({"y": value} if value else {})}
            t2 = self.charts_by_id[kind]
            fields = self.defaults_only(t2, ds, fields)
            if kind != c["type"]:
                ok = {p["key"] for p in t2["params"]}
                params = {k: v for k, v in params.items() if k in ok and (k in self.manifest["shared"] or k == "agg")}
        for f in into:                                          # a narrower stretch of time deserves finer steps
            if names[f["col"]]["type"] == "date" and params.get("grain"):
                params.pop("grain")
        from_here = {k: copy.deepcopy(c[k]) for k in ("type", "fields", "params", "title", "marks", "filter", "spec") if k in c}
        new = {**c, "type": kind, "fields": fields, "params": {k: v for k, v in params.items() if k != "pull"}, "filter": flt, "title": "" if by else c["title"], "trail": [*(c.get("trail") or []), {**from_here, "label": say(into, names)}]}
        self.s["charts"][c["id"]] = new
        self.log(who, f"went into {say(into, names) or 'a chart'}" + (f" by {by}" if by else ""))
        return {"chart": c["id"], "into": into, "by": by, "type": kind, "fields": fields, "rows": n, "depth": len(new["trail"])}

    def do_rise(self, a, who):
        """Step back out. `to` is how deep to end up (0 is the whole chart); left out, it's one step."""
        c = self.chart(a.get("chart"))
        trail = c.get("trail") or []
        if not trail:
            raise DataError("This chart already shows everything.")
        to = len(trail) - 1 if a.get("to") is None else max(0, min(len(trail) - 1, int(a["to"])))
        was = {k: v for k, v in trail[to].items() if k != "label"}
        self.s["charts"][c["id"]] = {**c, **copy.deepcopy(was), "trail": trail[:to]}
        self.log(who, "stepped back out")
        return {"chart": c["id"], "depth": to}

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
                size = {"w": max(2, min(12, int(b.get("w") or 6))), "h": max(2, min(16, int(b.get("h") or (3 if "text" in b else 6))))}
                if "text" in b:                                 # writing sits on the board like a chart does, and has an id like one
                    if not re.fullmatch(r"t\d+", str(b.get("chart") or "")):
                        self.s["n"] += 1
                        b = {**b, "chart": f"t{self.s['n']}"}
                    out.append({"chart": b["chart"], **size, "text": str(b["text"])[:6000]})
                else:
                    self.chart(b.get("chart"))
                    out.append({"chart": b["chart"], **size})
            if len({b["chart"] for b in out}) < len(out):
                raise DataError("The same chart is on the board twice. Duplicate it first if you want two.")
            self.s["board"] = out
        if a.get("title") is not None:
            self.s["board_title"] = str(a["title"])[:120]
        if a.get("note") is not None:
            self.s["board_note"] = str(a["note"])[:6000]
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


def say(into, names):
    """A part's name, short enough for the trail."""
    def one(v, col):
        if col["type"] == "date" and isinstance(v, (int, float)):
            t = time.gmtime(v / 1000)
            return time.strftime("%b ", t) + str(t.tm_mday) + time.strftime(", %Y" if v % 864e5 < 1 else " %H:%M", t)
        return f"{v:,.4g}" if isinstance(v, float) and abs(v) < 1e4 else f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)
    out = []
    for f in into:
        col, v = names[f["col"]], f.get("value")
        if f.get("op") == "between":
            a, b = one(v[0], col), one(v[1] - 1 if col["type"] == "date" and v[1] % 864e5 == 0 and v[1] - v[0] >= 864e5 else v[1], col)
            a, b = (a, one(v[1] - 1 - (v[1] - 1) % 864e5, col)) if col["type"] == "date" and v[0] % 864e5 == 0 and (v[1] + 1) % 864e5 == 0 else (a, b)
            out.append(a if a == b else f"{a} to {b}")
        else:
            out.append(one(v, col))
    return ", ".join(out)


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
