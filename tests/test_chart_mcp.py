"""Run with: uv run pytest. Everything here uses invented data."""
import csv
import datetime as dt
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


make, clean = load(ROOT / "samples/make.py", "make"), load(ROOT / "scripts/check_clean.py", "check_clean")
from chart_mcp import files  # noqa: E402
from chart_mcp.data import DataError, Store  # noqa: E402
from chart_mcp.patterns.find import find_patterns  # noqa: E402
from chart_mcp.query import Engine  # noqa: E402
from chart_mcp.state import Session  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    make.main(d)
    return d


def engine(path):
    s = Store()
    e = Engine(s)
    return s, e, s.open(str(path))[0]["id"]


def write(path, cols):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(zip(*cols.values()))
    return path


# ---- the numbers are right ------------------------------------------------
def test_totals_match_a_separate_count(demo):
    s, e, ds = engine(demo / "coffee_shops.csv")
    rows = list(csv.DictReader(open(demo / "coffee_shops.csv")))
    want = {}
    for r in rows:
        want.setdefault(r["store"], []).append(float(r["revenue"]))
    for agg, fn in (("sum", sum), ("mean", lambda v: sum(v) / len(v)), ("max", max), ("count", len), ("median", np.median)):
        f = e.frame({"kind": "group", "ds": ds, "by": ["store"], "val": [{"col": "revenue", "agg": agg}]})
        assert dict(zip(f["cols"]["g0"], f["cols"]["v0"])) == pytest.approx({k: fn(v) for k, v in want.items()})


def test_folded_groups_still_add_up(demo):
    s, e, ds = engine(demo / "coffee_shops.csv")
    total = sum(float(r["revenue"]) for r in csv.DictReader(open(demo / "coffee_shops.csv")))
    f = e.frame({"kind": "group", "ds": ds, "by": ["item"], "val": [{"col": "revenue", "agg": "sum"}], "limits": [2]})
    assert "Other" in f["cols"]["g0"] and sum(f["cols"]["v0"]) == pytest.approx(total)


def test_filter(demo):
    s, e, ds = engine(demo / "coffee_shops.csv")
    f = e.frame({"kind": "value", "ds": ds, "val": [{"agg": "count"}], "filter": [{"col": "store", "op": "=", "value": "Harbor"}, {"col": "date", "op": ">=", "value": "2025-11-27"}]})
    n = sum(r["store"] == "Harbor" and r["date"] >= "2025-11-27" for r in csv.DictReader(open(demo / "coffee_shops.csv")))
    assert f["values"][0] == n


# ---- nothing private gets in, nothing gets changed --------------------------
@pytest.mark.parametrize("name", [".env", "api_key.csv", "my-secrets.json", "passwords.csv", "oauth.json", "club_private.csv", "id_rsa.txt", "server.pem", "notes.docx"])
def test_key_files_never_open_or_show(tmp_path, name):
    (tmp_path / name).write_text("a,b\n1,2\n")
    (tmp_path / "fine.csv").write_text("a,b\n1,2\n")
    with pytest.raises(files.FileRefused):
        files.check(str(tmp_path / name))
    assert [f["name"] for f in files.browse(str(tmp_path))["files"]] == ["fine.csv"]


def test_a_renamed_link_to_a_key_file_is_refused(tmp_path):
    (tmp_path / "secret.csv").write_text("a\n1\n")
    (tmp_path / "ok.csv").symlink_to(tmp_path / "secret.csv")
    with pytest.raises(files.FileRefused):
        files.check(str(tmp_path / "ok.csv"))


def test_key_columns_are_dropped(tmp_path):
    p = write(tmp_path / "t.csv", {"amount": [1, 2, 3], "api_key": ["aaaaaaaaaaaaaaaaaaaa"] * 3, "note": ["sk-" + "a1B2" * 8] * 3})
    s, e, ds = engine(p)
    assert [c["name"] for c in s.get(ds)["columns"]] == ["amount"]
    with pytest.raises(DataError):
        s.sql(f"SELECT api_key FROM {ds}")


@pytest.mark.parametrize("sql", ["SELECT * FROM read_csv('/etc/hosts')", "COPY t TO '/tmp/x.csv'", "DROP TABLE t", "ATTACH '/tmp/x.db'", "SELECT getenv('HOME')", "SELECT 1; SELECT 2", "SELECT * FROM '/etc/hosts'", "INSTALL httpfs", "SET enable_external_access=true"])
def test_sql_cant_reach_out(tmp_path, sql):
    s, e, ds = engine(write(tmp_path / "t.csv", {"a": [1, 2]}))
    with pytest.raises(DataError):
        s.sql(sql)


def test_source_file_is_untouched(demo):
    p = demo / "coffee_shops.csv"
    before = p.read_bytes(), p.stat().st_mtime_ns
    s, e, ds = engine(p)
    find_patterns(e, ds)
    assert (p.read_bytes(), p.stat().st_mtime_ns) == before


def test_only_this_computers_own_page_gets_an_answer():
    from starlette.testclient import TestClient

    from chart_mcp.server import build
    web = TestClient(build(8865), base_url="http://127.0.0.1:8865")
    assert web.get("/api/state").status_code == 200
    assert web.get("/api/state", headers={"host": "evil.example.com"}).status_code == 403
    assert web.get("/api/state", headers={"origin": "https://evil.example.com"}).status_code == 403
    assert web.post("/api/sql", content="{}", headers={"content-type": "text/plain"}).status_code == 415
    r = web.post("/api/export", json={"path": str(ROOT / "leak.csv"), "chart": "c1"})
    assert r.status_code == 400 and not (ROOT / "leak.csv").exists()


def test_a_picture_still_comes_when_an_old_tab_cannot_draw_it():
    import asyncio

    from chart_mcp.look import Looker

    class Tab:
        listeners = {1}

        def tell(self, _, want):
            looker.deliver(want["id"], {"error": "old tab"})

    async def drawn(want):
        return b"picture", {}

    async def broken(want):
        raise RuntimeError("no browser")
    looker = Looker(Tab(), 0)
    looker.hidden = drawn
    assert asyncio.run(looker.shoot({"view": "sheet"}))[0] == b"picture"
    looker.hidden = broken
    with pytest.raises(RuntimeError, match="old tab"):
        asyncio.run(looker.shoot({"view": "sheet"}))


# ---- patterns ---------------------------------------------------------------
def test_finds_what_was_planted(demo):
    s, e, ds = engine(demo / "coffee_shops.csv")
    held = [f["text"] for f in find_patterns(e, ds)["found"] if f["held"]]
    assert any("every 7 days" in t for t in held)
    assert any("Jul 20, 2025" in t and "Station" in t for t in held)
    assert any("jumped" in t and "Harbor" in t and ("Nov 2" in t) for t in held)


def test_finds_a_delay_a_bend_and_groups(tmp_path):
    g, n = np.random.default_rng(3), 900
    days = [dt.date(2023, 1, 1) + dt.timedelta(days=i) for i in range(n)]
    a = g.normal(size=n)
    x = g.uniform(0, 10, n)
    _, e, ds = engine(write(tmp_path / "a.csv", {"day": days, "ads": a, "orders": np.roll(a, 4) * .7 + g.normal(size=n) * .6}))
    assert any("Ads moves first: orders follows 4 days later" in f["text"] and f["held"] for f in find_patterns(e, ds)["found"])
    _, e, ds = engine(write(tmp_path / "b.csv", {"dose": x, "effect": -(x - 5) ** 2 + g.normal(0, 4, n)}))
    assert any("highest when dose is in the middle" in f["text"] and f["held"] for f in find_patterns(e, ds)["found"])
    size = g.permutation(np.r_[g.normal(2, .3, 450), g.normal(6, .4, 450)])
    _, e, ds = engine(write(tmp_path / "c.csv", {"size": size, "weight": size * 2 + g.normal(0, .8, n)}))
    assert any("2 natural groups" in f["text"] and f["held"] for f in find_patterns(e, ds)["found"])


def test_says_nothing_about_noise(tmp_path):
    wrong = 0
    for seed in range(40):
        g, n = np.random.default_rng(seed), 400
        days = [dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(n)]
        _, e, ds = engine(write(tmp_path / f"n{seed}.csv", {"day": days, "plain": g.normal(size=n), "skewed": g.lognormal(size=n), "wander": g.normal(size=n).cumsum(),
                                                            "wander_too": g.normal(size=n).cumsum(), "team": g.choice(list("ABCD"), n), "shade": g.choice(["red", "blue"], n)}))
        wrong += any(f["held"] for f in find_patterns(e, ds)["found"])
    assert wrong <= 2


def test_fair_odds_are_not_a_pattern_but_unfair_ones_are(tmp_path):
    g, n = np.random.default_rng(5), 12000
    odds = g.uniform(2, 98, n)
    for name, chance in (("fair", odds), ("unfair", 50 + (odds - 50) * 1.6)):
        won = (g.uniform(0, 100, n) < chance) * 100.0
        _, e, ds = engine(write(tmp_path / f"{name}.csv", {"odds": odds.round(1), "beat_odds_by": (won - odds.round(1)).round(1), "band": [f"b{int(o // 20)}" for o in odds]}))
        said = [f["text"] for f in find_patterns(e, ds, "beat_odds_by")["found"] if f["kind"] in ("link", "groups")]
        assert bool(said) == (name == "unfair"), said


def test_a_lopsided_link_still_counts(tmp_path):
    g = np.random.default_rng(6)
    x = g.normal(size=3000)
    _, e, ds = engine(write(tmp_path / "l.csv", {"size": x, "price": np.exp(2 * x + g.normal(size=3000))}))
    assert any("rise together" in f["text"] and f["held"] for f in find_patterns(e, ds)["found"])


def test_one_weekly_gap_is_one_weekly_cycle(tmp_path):
    g = np.random.default_rng(7)
    hours = [dt.datetime(2025, 1, 1) + dt.timedelta(hours=i) for i in range(24 * 7 * 12)]
    rows = [(h + dt.timedelta(minutes=15 * q), h.hour) for h in hours if not (h.weekday() == 3 and h.hour == 4) for q in range(4)]
    _, e, ds = engine(write(tmp_path / "w.csv", {"at": [r[0] for r in rows], "hour_et": [(r[1] - 5) % 24 for r in rows], "reading": g.normal(size=len(rows))}))
    beats = [f["text"] for f in find_patterns(e, ds)["found"] if f["kind"] == "cycle"]
    assert len(beats) == 1 and "168 hours (once a week)" in beats[0], beats


# ---- awkward data never breaks a chart's request --------------------------------
@pytest.mark.parametrize("cols", [{"a": []}, {"a": [1], "b": ["x"]}, {"a": [None] * 5, "b": [1] * 5}, {"a": [1e300, -1e300, 0], "b": ["x", None, "z"]},
                                  {"a": range(70), "b": [f"group {i}" for i in range(70)]}, {"it's \"odd\"": [1, 2, 3], "select": ["a", "b", "c"]}])
def test_awkward_files_open_and_suggest(tmp_path, cols):
    s = Store()
    e = Engine(s)
    ses = Session(s, e)
    try:
        ds = s.open(str(write(tmp_path / "x.csv", {k: list(v) for k, v in cols.items()})))[0]["id"]
    except DataError as err:
        assert str(err)
        return
    ses.suggest(ds)
    find_patterns(e, ds)


# ---- the commit guard -----------------------------------------------------------
def test_guard_catches_private_things():
    fake = "sk-" + "ant-" + "x9" * 20
    mail, path = "person" + "@" + "somewhere.com", "/Us" + "ers/somebody/Desktop/file"
    for bad in (f"k = '{fake}'", f"# by {mail}", f"open('{path}')", "-----BEGIN " + "RSA PRIVATE KEY-----", "password = '" + "hunter2hunter2'"):
        assert clean.check("a.py", bad.encode()), bad
    assert clean.check("data.csv", b"a,b") and clean.check("x/.env", b"")
    assert clean.check("a.py", b"made by Zed", ["zed"]) and not clean.check("a.py", b"size = 3")


def test_repo_is_clean():
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check_clean.py"), "--all"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_same_file_is_not_listed_twice(tmp_path):
    p = tmp_path / "a.csv"
    write(p, {"x": [1, 2, 3], "y": [4, 5, 6]})
    s = Store()
    ses = Session(s, Engine(s))
    for _ in range(2):
        ses.act({"do": "open", "path": str(p)}, "you")
    assert len(s.sets) == 1
    write(p, {"x": [1, 2, 3, 4], "y": [4, 5, 6, 7]})
    ses.act({"do": "open", "path": str(p)}, "you")
    assert sorted(d["rows"] for d in s.sets.values()) == [3, 4]


def test_shape_check_explains_a_flat_column(tmp_path):
    p = tmp_path / "flat.csv"
    write(p, {"x": [5] * 20, "y": range(20)})
    s, e, ds = engine(p)
    with pytest.raises(Exception, match="same"):
        e.frame({"kind": "stat", "fn": "qq", "ds": ds, "col": "x"})


def test_undo_says_what_it_undid(demo):
    s = Store()
    ses = Session(s, Engine(s))
    ses.act({"do": "open", "path": str(demo / "coffee_shops.csv")}, "you")
    c = ses.act({"do": "make", "type": "bar"}, "Claude")["chart"]
    ses.act({"do": "tweak", "chart": c, "params": {"sort": "smallest first"}}, "you")
    assert ses.act({"do": "undo"}, "Claude")["undid"] == "you changed sort"
    assert ses.act({"do": "undo"}, "Claude")["undid"].startswith("Claude drew bars")
    assert not ses.s["charts"]
    assert ses.act({"do": "redo"}, "you")["put_back"].startswith("Claude drew bars") and c in ses.s["charts"]


def test_numbers_in_quotes_become_numbers_but_codes_do_not(tmp_path):
    import json
    p = tmp_path / "q.jsonl"
    p.write_text("\n".join(json.dumps({"volume": f"{i}.50" if i else "", "area": f"0{i}12", "mixed": "HYPE" if i == 3 else "4.5", "zip": "90210"}) for i in range(30)))
    s = Store()
    t = {c["name"]: c["type"] for c in s.open(str(p))[0]["columns"]}
    assert t["volume"] == "number" and "number" not in (t["area"], t["mixed"], t["zip"])


def test_cut_off_file_says_so(tmp_path):
    import gzip
    p = tmp_path / "cut.csv.gz"
    whole = gzip.compress("\n".join(["a,b"] + [f"{i},{i * 7 % 13}" for i in range(50000)]).encode())
    p.write_bytes(whole[: len(whole) // 2])
    with pytest.raises(DataError, match="cut off"):
        Store().open(str(p))


# ---- going inside a chart, and sharing it ---------------------------------
@pytest.fixture()
def shop(demo):
    s = Store()
    ses = Session(s, Engine(s))
    ses.act({"do": "open", "path": str(demo / "coffee_shops.csv")}, "you")
    return s, ses, s.rows("SELECT 1") and next(iter(s.sets))


def test_digging_narrows_and_rising_restores(shop):
    s, ses, ds = shop
    c = ses.act({"do": "make", "type": "bar", "fields": {"x": "store", "y": "revenue"}}, "you")["chart"]
    before = {k: ses.s["charts"][c][k] for k in ("type", "fields", "params", "filter")}
    part = [{"col": "store", "op": "=", "value": "Harbor"}]
    assert "item" in [w["by"] for w in ses.ways(c, part)]
    r = ses.act({"do": "dig", "chart": c, "into": part, "by": "item"}, "you")
    assert r["rows"] == s.rows(f"SELECT count(*) FROM \"{ds}\" WHERE store='Harbor'")[0][0]
    assert ses.s["charts"][c]["fields"]["x"] == "item" and len(ses.s["charts"][c]["trail"]) == 1
    ses.act({"do": "dig", "chart": c, "into": [{"col": "item", "op": "=", "value": "Tea"}]}, "you")
    ses.act({"do": "rise", "chart": c, "to": 0}, "you")
    assert {k: ses.s["charts"][c][k] for k in before} == before and not ses.s["charts"][c]["trail"]
    with pytest.raises(DataError):
        ses.act({"do": "dig", "chart": c, "into": [{"col": "store", "op": "=", "value": "Nowhere"}]}, "you")


def test_every_chart_survives_a_dig(shop):
    _, ses, ds = shop
    for f in ses.suggest(ds)["fits"]:
        cat = next((v for v in f["fields"].values() if v in ("store", "item")), None)
        if cat:
            c = ses.act({"do": "make", "type": f["type"], "fields": f["fields"]}, "you")["chart"]
            got = ses.act({"do": "dig", "chart": c, "into": [{"col": cat, "op": "=", "value": {"store": "Harbor", "item": "Tea"}[cat]}]}, "you")
            assert got["rows"] > 0, f["type"]


def test_writing_lives_on_the_board(shop):
    _, ses, _ = shop
    c = ses.act({"do": "make", "type": "bar"}, "you")["chart"]
    ses.act({"do": "board", "title": "Week one", "note": "Read me", "tiles": [{"text": "# Found\n- one", "w": 4}, {"chart": c, "w": 8, "h": 6}]}, "Claude")
    words, chart = ses.s["board"]
    assert words["text"].startswith("# Found") and words["chart"].startswith("t") and chart == {"chart": c, "w": 8, "h": 6}
    ses.act({"do": "board", "tiles": ses.s["board"][::-1]}, "you")
    assert [b["chart"] for b in ses.s["board"]] == [c, words["chart"]] and ses.s["board_note"] == "Read me"
    with pytest.raises(DataError):
        ses.act({"do": "board", "tiles": [{"chart": c}, {"chart": c}]}, "you")
    ses.act({"do": "undo"}, "you")
    assert [b["chart"] for b in ses.s["board"]][0] == words["chart"]


def test_return_visits_match_a_separate_count(demo):
    s, e, ds = engine(demo / "made_up_members.csv")
    got = e.frame({"kind": "stat", "fn": "cohort", "ds": ds, "who": "member_id", "t": "visited", "grain": "month"})
    cell = {(i, j): n for i, j, n in zip(got["i"], got["j"], got["n"])}
    rows = list(csv.DictReader(open(demo / "made_up_members.csv")))
    months = {}
    for r in rows:
        months.setdefault(r["member_id"], set()).add(r["visited"][:7])
    first = {m: min(v) for m, v in months.items()}
    for i, start in enumerate(sorted(set(first.values()))):
        y, mo = int(start[:4]), int(start[5:])
        nxt = f"{y + mo // 12}-{mo % 12 + 1:02d}"
        assert cell.get((i, 1), 0) == sum(nxt in months[m] for m in first if first[m] == start)
