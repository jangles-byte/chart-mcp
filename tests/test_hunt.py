"""Claude's pattern hunts: the locked rows stay locked, and luck doesn't pass."""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_chart_mcp import write  # noqa: E402

from chart_mcp.data import DataError, Store  # noqa: E402
from chart_mcp.patterns.referee import judge  # noqa: E402
from chart_mcp.query import Engine  # noqa: E402
from chart_mcp.server import build  # noqa: E402
from chart_mcp.state import Session  # noqa: E402

N = 1000
DAYS = [dt.date(2022, 1, 3) + dt.timedelta(days=i) for i in range(N)]


def shop(path, seed=1, lift=1.5):
    g = np.random.default_rng(seed)
    wd = np.array([d.isoweekday() for d in DAYS])
    size = g.normal(size=N)
    return write(path, {"day": DAYS, "sales": 10 + lift * (wd >= 6) + .5 * size + g.normal(size=N), "size": size, "noise": g.normal(size=N), "team": g.choice(list("ABCD"), N)})


@pytest.fixture
def ses(tmp_path):
    s = Store()
    return Session(s, Engine(s))


def go(ses, step, who="Claude", **a):
    return ses.act({"do": "hunt", "step": step, **a}, who)


WEEKEND = {"idea": "Sales are higher on weekends", "sql": "SELECT day, sales, isodow(day) >= 6 AS weekend FROM shop_open_rows", "claim": "higher", "y": "sales", "when": "weekend"}


def test_a_real_idea_holds_and_a_made_up_one_does_not(ses, tmp_path):
    go(ses, "start", path=str(shop(tmp_path / "shop.csv")))
    assert ses.hunt.locked == 400 and ses.hunt.rows == 600
    assert "warning" not in go(ses, "idea", **WEEKEND, chart={"type": "bar", "columns": {"x": "team", "y": "sales"}})
    assert "warning" in go(ses, "idea", **{**WEEKEND, "idea": "Noise is higher on weekends", "sql": WEEKEND["sql"].replace("sales", "noise"), "y": "noise"})
    go(ses, "idea", idea="Bigger days sell more", sql="SELECT day, sales, size FROM shop_open_rows", claim="rises", y="sales", x="size")
    r = go(ses, "test")
    assert {f["text"]: f["verdict"] == "held up" for f in r["found"]} == {"Sales are higher on weekends": True, "Bigger days sell more": True, "Noise is higher on weekends": False}
    assert ses.hunt is None and list(ses.store.sets) == ["shop"] and r["tried"] == 3
    assert not [t for (t,) in ses.store.rows("SELECT table_name FROM information_schema.tables") if t.startswith("_held_")]
    # the same rows can't be tested again as if for the first time
    ses.reads("Claude", "shop")
    start = go(ses, "start", ds="shop")
    assert start["before"] == 3 and start["seen"]


def test_the_split_is_by_time_and_by_unit(ses, tmp_path):
    go(ses, "start", path=str(shop(tmp_path / "shop.csv")))
    h = ses.hunt
    last, first = ses.store.rows(f'SELECT (SELECT max(day) FROM "{h.open}"), (SELECT min(day) FROM "{h.held}")')[0]
    assert last < first
    go(ses, "stop")
    g = np.random.default_rng(0)
    go(ses, "start", path=str(write(tmp_path / "people.csv", {"person": np.repeat(np.arange(100), 10), "v": g.normal(size=1000)})), unit="person")
    h = ses.hunt
    assert not ses.store.rows(f'SELECT person FROM "{h.open}" INTERSECT SELECT person FROM "{h.held}"') and 250 < h.locked < 550


def test_claude_cannot_reach_locked_rows(tmp_path):
    path = shop(tmp_path / "shop.csv")
    app = build(8865)
    web, ses = TestClient(app, base_url="http://127.0.0.1:8865"), app.state.session
    claude = {"x-chart-mcp-caller": "claude"}

    def post(to, body, who=claude):
        return web.post("/api/" + to, json=body, headers=who)
    for a in ({"do": "open", "path": str(path)}, {"do": "make", "type": "histogram", "fields": {"col": "sales"}}, {"do": "pin", "chart": "c1"},
              {"do": "derive", "sql": "SELECT * FROM shop", "name": "copy"}, {"do": "derive", "sql": "SELECT * FROM copy", "name": "copy of copy"}):
        assert post("act", a).status_code == 200
    ses.store.open(str(path), name="second look")
    assert post("act", {"do": "hunt", "step": "start", "ds": "shop"}).status_code == 200
    held = ses.hunt.held
    tries = [("sql", {"sql": q}) for q in ("SELECT * FROM shop", "SELECT * FROM SHOP", "SELECT max(sales) FROM copy", "SELECT * FROM copy_of_copy", "SELECT * FROM second_look", f"SELECT * FROM {held}",
                                          "WITH shop AS (SELECT 1) SELECT * FROM main.shop", f"WITH {held} AS (SELECT 1) SELECT * FROM main.{held}", "SELECT (SELECT max(sales) FROM shop) FROM shop_open_rows",
                                          "SELECT * FROM (SUMMARIZE shop)", "SELECT * FROM query_table('shop')")]
    tries += [("look", {"chart": "c1"}), ("look", {"view": "board"}), ("numbers", {"chart": "c1"}), ("find", {"ds": "shop"}), ("suggest", {"ds": "copy"}), ("ways", {"chart": "c1"}),
              ("export", {"path": str(tmp_path / "x.csv"), "chart": "c1"})]
    tries += [("act", a) for a in ({"do": "make", "type": "histogram", "ds": "shop"}, {"do": "derive", "sql": "SELECT * FROM copy", "name": "z"}, {"do": "stack", "datasets": ["shop", "shop_open_rows"]},
                                   {"do": "join", "left": "shop_open_rows", "right": "shop", "on": [["day", "day"]]}, {"do": "open", "path": str(path)}, {"do": "open", "path": str(path), "name": "other"},
                                   {"do": "close", "ds": "shop"}, {"do": "close", "ds": "shop_open_rows"}, {"do": "copy", "chart": "c1"}, {"do": "dig", "chart": "c1", "by": "team"})]
    for to, body in tries:
        r = post(to, body)
        assert r.status_code == 400 and "locked" in r.json()["error"] or "isn't allowed" in r.json()["error"], (to, body, r.text[:200])
    assert ses.hunt
    sets = {d["id"]: d for d in web.get("/api/state", headers=claude).json()["datasets"]}
    assert all(sets[i]["columns"] == [] for i in ("shop", "copy", "copy_of_copy", "second_look")) and sets["shop_open_rows"]["columns"]
    # the open rows work, and the person isn't locked out of their own data
    assert post("sql", {"sql": "SELECT count(*) FROM shop_open_rows"}).json()["rows"] == [[600]]
    assert post("sql", {"sql": "SELECT count(*) FROM shop"}, {}).json()["rows"] == [[1000]]
    assert post("act", {"do": "hunt", "step": "stop"}).status_code == 200
    assert post("sql", {"sql": "SELECT count(*) FROM shop"}).status_code == 200


@pytest.mark.parametrize("sql, why", [
    ("SELECT a.day, a.sales, true AS weekend FROM shop_open_rows a, shop_open_rows b", "join"), ("SELECT day, sales, true AS weekend FROM shop_open_rows UNION ALL SELECT day, sales, false FROM shop_open_rows", "union"),
    ("SELECT day, sales, random() > .5 AS weekend FROM shop_open_rows", "random"), ("SELECT day, sales, unnest([true, false]) AS weekend FROM shop_open_rows", "unnest"),
    ("SELECT sales, isodow(day) >= 6 AS weekend FROM shop_open_rows", "date"), ("SELECT day, sales, isodow(day) >= 6 AS weekend FROM main.shop_open_rows", "schema"),
    ("SELECT day, sales, sales > 10 AS weekend FROM shop_open_rows", "definition"), ("SELECT day, sales, day = '2022-05-01' AS weekend FROM shop_open_rows", "only"),
    ("SELECT day, sales, day BETWEEN '2022-05-01' AND '2022-07-01' AS weekend FROM shop_open_rows", "locked rows have"), ("SELECT 1 AS sales", "nothing else"), ("DROP TABLE shop", "SELECT")])
def test_an_idea_that_could_fool_the_test_is_refused(ses, tmp_path, sql, why):
    go(ses, "start", path=str(shop(tmp_path / "shop.csv")))
    with pytest.raises(DataError, match=why):
        go(ses, "idea", **{**WEEKEND, "sql": sql})


def test_ideas_about_order_need_dates(ses, tmp_path):
    g = np.random.default_rng(0)
    go(ses, "start", path=str(write(tmp_path / "shop.csv", {"a": g.normal(size=500), "b": g.normal(size=500)})))
    with pytest.raises(DataError, match="order"):
        go(ses, "idea", idea="x", sql="SELECT a, lag(b) OVER () AS p FROM shop_open_rows", claim="rises", y="a", x="p")
    assert go(ses, "idea", idea="x", sql="SELECT a, b FROM shop_open_rows", claim="rises", y="a", x="b")["id"] == "i1"


def test_searching_hard_through_noise_finds_nothing(tmp_path):
    """Pick the ten best-looking of 60 combinations in pure noise, which is what an eager searcher does."""
    wrong = 0
    for seed in range(60):
        g, s = np.random.default_rng(seed), Store()
        ses = Session(s, Engine(s))
        cols = {"day": DAYS[:600], **{f"v{i}": g.normal(size=600).cumsum() if i < 2 else g.normal(size=600) for i in range(6)}, "g": g.choice(list("abcdefghij"), 600)}
        go(ses, "start", path=str(write(tmp_path / f"n{seed}.csv", cols)))
        ds = ses.hunt.open
        ideas = [{"idea": f"{v} {c}", "sql": f"SELECT day, {v}, g = '{c}' AS w FROM {ds}", "y": v, "when": "w", "claim": d} for v in list(cols)[1:7] for c in "abcdefghij" for d in ("higher", "lower")]
        scored = []
        for a in ideas:
            i = go(ses, "idea", **a)
            scored.append((i["luck"], i["id"], a))
            go(ses, "drop", id=i["id"])
        for _, _, a in sorted(scored, key=lambda t: t[0])[:10]:
            go(ses, "idea", **a)
        wrong += any(f["held"] for f in go(ses, "test")["found"])
    assert wrong <= 6


def test_evening_out_a_third_column_removes_a_false_link():
    g = np.random.default_rng(4)
    c = g.integers(0, 6, 2000)
    x, y = c + g.normal(size=2000), c + g.normal(size=2000)
    assert judge(y, 1, x) < 1e-10 and judge(y, 1, x, strata=c) > .01


def test_undo_cannot_bring_a_hunt_back_or_end_one(ses, tmp_path):
    ses.act({"do": "open", "path": str(shop(tmp_path / "shop.csv"))}, "you")
    ses.act({"do": "make", "type": "histogram"}, "you")
    go(ses, "start", ds="shop")
    ses.act({"do": "undo"}, "Claude")
    assert ses.hunt and ses.sealed("Claude") == {"shop"}
    ses.act({"do": "close", "ds": "shop"}, "you")
    assert ses.hunt is None and not ses.store.sets


def test_sure_ideas_dont_make_it_easier_for_a_lucky_one(ses, tmp_path, monkeypatch):
    """Three real ideas pass. A fourth that luck would match 2 times in 100 must not slip through behind them."""
    from chart_mcp.patterns import referee
    go(ses, "start", path=str(shop(tmp_path / "shop.csv")))
    for k in range(4):
        go(ses, "idea", **{**WEEKEND, "idea": f"idea {k}"})
    odds = iter([1e-9, 1e-9, 1e-9, .022])
    monkeypatch.setattr(referee.Hunt, "test", lambda self, idea, d: next(odds))
    assert sorted(f["verdict"] for f in go(ses, "test")["found"]) == ["held up"] * 3 + ["not sure"]


def test_a_wrong_chart_doesnt_lose_the_idea(ses, tmp_path):
    go(ses, "start", path=str(shop(tmp_path / "shop.csv")))
    out = go(ses, "idea", **WEEKEND, chart={"type": "bar", "columns": {"nope": "team"}})
    assert out["written_down"] == 1 and "without its chart" in out["chart_problem"]


def test_rises_gives_a_size_in_real_units(ses, tmp_path):
    g = np.random.default_rng(5)
    km = g.gamma(3, 1.2, N)
    go(ses, "start", path=str(write(tmp_path / "trips.csv", {"day": DAYS, "km": km, "minutes": 18 + 2.2 * km + g.normal(size=N)})))
    out = go(ses, "idea", idea="Farther takes longer", sql="SELECT day, km, minutes FROM trips_open_rows", claim="rises", y="minutes", x="km")
    size = float(out["open_rows"].split("about ")[1].split()[0])
    assert abs(size - 2.2) < .1 and out["open_rows"].endswith("for each step of 1 in km")
