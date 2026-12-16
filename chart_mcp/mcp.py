"""Chart-MCP for Claude: open data, draw charts, move every control, and see the picture.

This is a thin connection to the Chart-MCP that's already running on this computer. It holds no data and no keys, and
it never starts Chart-MCP itself. Whatever it changes shows up on screen straight away, and can be undone there."""
import datetime as dt
import http.client
import json
import os
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

PORT = int(os.environ.get("CHART_MCP_PORT", "8865"))
CLOSED = "Chart-MCP isn't running. Ask the person to open it (Chart-MCP.command), then try again."

GUIDE = """Chart-MCP draws and explores the person's local data files. The person sees everything you do, live.

Usual order: chart_status, chart_files to find a file, chart_open, chart_describe, then chart_make and ALWAYS chart_look.
chart_look is how you see: it returns the real picture plus the exact numbers behind it. Look after every change and before
saying anything about a chart. Never describe a chart you haven't looked at.
Every chart has its own columns and controls: chart_types(type=...) lists them with their ranges.
For patterns, use chart_patterns first. It checks each one on rows it held back. Say whether a pattern held up.
Filters are lists like [{"col": "state", "op": "=", "value": "Ohio"}]. Ops: = != > >= < <= in, not in, between, contains, missing, present.
To see what's inside one bar, slice or place, use chart_dig: it keeps that part and splits it by something finer, with a way back.
To share findings, build a board: chart_board puts charts next to your own writing, and a note under the title. Write what the
person asked about, plainly, using only numbers you saw in chart_look. Then chart_export to .html makes one page anyone can open.
Pies, donuts, treemaps, maps and several 3D charts have an `explode` control (0 to 1); charts with `at` play through time.
Chart-MCP keeps data in memory only. It saves nothing unless the person asks for an export, and then only where they say."""

app = MCPServer("chart-mcp", title="Chart-MCP", instructions=GUIDE)


def call(path, body=None, raw=False, timeout=90):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    try:
        c.request("POST" if body is not None else "GET", "/api/" + path, json.dumps(body) if body is not None else None,
                  {"content-type": "application/json", "x-chart-mcp-caller": "claude", "host": f"127.0.0.1:{PORT}"})
        r = c.getresponse()
        data = r.read()
    except (ConnectionError, OSError) as e:
        raise ToolError("Chart-MCP took too long to answer." if isinstance(e, TimeoutError) else CLOSED) from None
    finally:
        c.close()
    if r.status != 200:
        try:
            msg = json.loads(data).get("error")
        except ValueError:
            msg = None
        raise ToolError(msg or f"Chart-MCP couldn't do that ({r.status}).")
    return (data, json.loads(r.headers.get("x-chart-mcp-details") or "{}")) if raw else json.loads(data)


def act(do, **a):
    r = call("act", {"do": do, **{k: v for k, v in a.items() if v is not None}})
    r.pop("rev", None)
    return r or {"ok": True}


def short(o):
    return json.dumps(o, separators=(",", ":"), ensure_ascii=False)


def manifest():
    return {c["id"]: c for c in call("manifest")["charts"]}


def size(d):
    return {"id": d["id"], "name": d["name"], "rows": d["rows"], "columns": len(d["columns"])}


@app.tool()
def chart_status() -> str:
    """What's open right now: datasets, charts, the board, colours, and what was done recently."""
    s = call("state")
    return short({"datasets": [size(d) for d in s["datasets"]], "showing": {"view": s["view"], "dataset": s["ds"], "chart": s["open"]},
                  "charts": [{k: c[k] for k in ("id", "type", "ds", "fields", "title") if c[k]} for c in s["charts"].values()],
                  "board": s["board"], "board_filter": s["filter"], "colours": s["look"], "recently": [f"{a['who']} {a['text']}" for a in s["activity"][-8:]]})


@app.tool()
def chart_files(folder: str | None = None, search: str = "") -> str:
    """Look through folders for data files (CSV, TSV, Parquet, JSON, Excel, SQLite). Leave folder empty to start at the usual places. Key and password files never show."""
    return short(call("browse", {"path": folder, "query": search}))


@app.tool()
def chart_open(paths: list[str], table: str | None = None, name: str | None = None) -> str:
    """Open one or more data files, read-only. `table` picks a table or sheet when a file has several. Returns each dataset's id and columns."""
    ids, problems = [], []
    for p in paths:
        try:
            ids += act("open", path=p, table=table, name=name)["datasets"]
        except ToolError as e:
            problems.append(f"{os.path.basename(p)}: {e}")
    if not ids:
        raise ToolError(" ".join(problems) or "Nothing to open.")
    sets = {d["id"]: d for d in call("state")["datasets"]}
    return short({"opened": [columns(sets[i]) for i in ids], "problems": problems})


def columns(d):
    keep = ("name", "type", "distinct", "missing", "nulls", "min", "max", "mean", "median", "top", "geo", "grain")
    def col(c):
        out = {k: c[k] for k in keep if c.get(k) not in (None, "", []) and not (k == "nulls" and not c[k])}
        if c["type"] == "date":
            for k in ("min", "max"):
                if k in out:
                    out[k] = (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=out[k])).isoformat(" ", "minutes")
        return {k: float(f"{v:.6g}") if isinstance(v, float) else v for k, v in out.items()}
    return {**size(d), "columns": [col(c) for c in d["columns"]],
            **{k: d[k] for k in ("sampled", "dropped", "notes", "sql") if d.get(k) and d[k] != 1}}


@app.tool()
def chart_describe(dataset: str | None = None, sample_rows: int = 5) -> str:
    """One dataset's columns, types, ranges and a few rows. Uses the one on screen if you don't name one."""
    s = call("state")
    d = next((d for d in s["datasets"] if d["id"] == (dataset or s["ds"])), None)
    if not d:
        raise ToolError("No such dataset. Open: " + (", ".join(d["id"] for d in s["datasets"]) or "nothing yet") + ".")
    out = columns(d)
    if sample_rows:
        out["sample"] = call("sql", {"sql": 'SELECT * FROM "' + d["id"].replace('"', '""') + '"', "limit": min(sample_rows, 50)})
    return short(out)


@app.tool()
def chart_sql(sql: str, limit: int = 100, save_as: str | None = None) -> str:
    """Ask the open datasets a question in SQL (DuckDB, one SELECT; dataset ids are the table names). With `save_as`, the answer becomes a new dataset you can chart. Files on disk can't be reached or changed from here."""
    return short(act("derive", sql=sql, name=save_as) if save_as else call("sql", {"sql": sql, "limit": limit}))


@app.tool()
def chart_combine(how: str, datasets: list[str], on: list[list[str]] | None = None, keep: str = "keep all left rows", name: str | None = None) -> str:
    """Put datasets together. how="join" matches two datasets on `on`, a list of [left column, right column]; `keep` is "keep all left rows", "only matches" or "keep everything". how="stack" puts several on top of each other."""
    if how == "join":
        if len(datasets) != 2 or not on:
            raise ToolError("A join needs two datasets and `on`, like [[\"id\", \"customer_id\"]].")
        return short(act("join", left=datasets[0], right=datasets[1], on=on, how=keep, name=name))
    return short(act("stack", datasets=datasets, name=name))


@app.tool()
def chart_close(dataset: str) -> str:
    """Close a dataset and its charts. The file itself isn't touched."""
    return short(act("close", ds=dataset))


@app.tool()
def chart_suggest(dataset: str | None = None, family: str | None = None, limit: int = 30) -> str:
    """Which charts this data can make, best first, with the columns each would use. And why the others can't. Families: Compare, Time, Spread, Relationship, Parts, Flow, Maps, 3D, Pattern, Numbers."""
    r = call("suggest", {"ds": dataset or call("state")["ds"], "family": family})
    return short({"can": [{"type": f["type"], "columns": f["fields"]} for f in r["fits"][:limit]], "more": max(0, len(r["fits"]) - limit),
                  "cant": {m["type"]: m["why"] for m in r["misses"]}})


@app.tool()
def chart_types(type: str | None = None, search: str = "") -> str:
    """Every kind of chart Chart-MCP has. Name one `type` to get its columns and all its controls with their ranges and defaults."""
    m = manifest()
    if type:
        if type not in m:
            raise ToolError(f"No chart type {type!r}.")
        c = m[type]
        ctl = {p["key"]: {"what": p["label"], "default": p["def"], **({"from": p["min"], "to": p["max"]} if p["type"] == "range" else {"options": p["options"]} if p["type"] == "select" else {"options": [True, False]})} for p in c["params"]}
        extra = {"spec": LAYERS} if type == "layers" else {}
        return short({"type": type, "name": c["name"], "good_for": c["blurb"], "columns": [{"key": r["key"], "what": r["label"], "takes": r["accept"], **({"several": True} if r.get("multi") else {}), **({"optional": True} if r.get("optional") else {})} for r in c["roles"]], "controls": ctl, **extra})
    out: dict[str, Any] = {}
    for c in m.values():
        if search.lower() in (c["id"] + c["name"] + c["blurb"] + c["family"]).lower():
            out.setdefault(c["family"], {})[c["id"]] = f"{c['name']}: {c['blurb']}"
    return short(out)


LAYERS = ("spec={'layers':[...], 'y_label': text}. Each layer: mark (bar, line, area, dots, band, rule, cells, names), y (column, or leave out to count rows), "
          "agg (sum, mean, median, count, min, max, sd, p1..p99), color (a column to split by, or 1-8 for a palette colour), to + to_agg (the band's other edge), "
          "size (column, for dots), at (a fixed value, for rule), label, solid 0-1, width, dash, roll (rolling average), stack, curve (straight, smooth, steps), filter, raw (dots: every row).")


@app.tool()
def chart_make(type: str, columns: dict[str, Any] | None = None, controls: dict[str, Any] | None = None, dataset: str | None = None,
               title: str | None = None, note: str | None = None, filter: list[dict] | None = None, spec: dict | None = None, on_board: bool = False) -> str:
    """Draw a chart and show it on screen. Columns you leave out are picked for you. type="layers" with `spec` builds any custom chart. Then call chart_look."""
    return short(act("make", type=type, fields=columns, params=controls, ds=dataset, title=title, note=note, filter=filter, spec=spec, board=on_board))


@app.tool()
def chart_change(chart: str | None = None, type: str | None = None, columns: dict[str, Any] | None = None, controls: dict[str, Any] | None = None,
                 title: str | None = None, note: str | None = None, filter: list[dict] | None = None, lines: list[dict] | None = None, spec: dict | None = None, reset: bool = False) -> str:
    """Change a chart: move its sliders and switches (`controls`), swap columns, turn it into another type, filter it, retitle it. `lines` replaces its reference lines: [{"axis": "y", "at": 100, "label": "goal"}] (axis x takes a date or number). A column set to null is cleared; a control set to null goes back to its default. Uses the open chart if you don't name one."""
    return short(act("tweak", chart=chart, type=type, fields=columns, params=controls, title=title, note=note, filter=filter, marks=lines, spec=spec, reset=reset or None))


@app.tool()
def chart_look(what: str = "chart", chart: str | None = None, width: int = 1000, height: int | None = None, start: int = 0) -> list:
    """SEE it. Returns the actual picture the person sees, with the exact numbers: axis ranges, highs and lows, outliers, and anything sampled or left out. what="chart" (the open one, or name it), "board", or "sheet" (a contact sheet of every possible chart, 40 at a time from `start`)."""
    want = {"chart": chart, "w": width, "h": height} if what == "chart" else {"view": what, "w": width if width != 1000 else 1400, "from": start}
    if what == "chart" and not chart:
        want["chart"] = call("state")["open"]
        if not want["chart"]:
            raise ToolError("No chart is open. Make one with chart_make, or look at the sheet.")
    png, details = call("look", want, raw=True)
    return [Image(data=png, format="png"), short(details)]


@app.tool()
def chart_dig(into: list[dict] | None = None, by: str | None = None, chart: str | None = None, back: int | None = None, ways: bool = False) -> str:
    """Go inside one part of a chart. `into` is the part, like [{"col": "state", "op": "=", "value": "Ohio"}] or a stretch [{"col": "date", "op": "between", "value": ["2025-03-01", "2025-03-31"]}]; `by` is the column to split it by (best one picked if left out). `ways`=true only lists what that part could be split by. `back` steps out: 1 is one level, 0 is all the way to the whole chart. Then chart_look."""
    cid = chart or call("state")["open"]
    if ways:
        return short(call("ways", {"chart": cid, "into": into}))
    if back is not None:
        depth = len(call("state")["charts"].get(cid, {}).get("trail") or [])
        return short(act("rise", chart=cid, to=0 if back == 0 else max(0, depth - back)))
    return short(act("dig", chart=cid, into=into, by=by))


@app.tool()
def chart_numbers(chart: str | None = None, limit: int = 200) -> str:
    """The rows behind a chart, exactly as drawn."""
    return short(call("numbers", {"chart": chart or call("state")["open"], "limit": limit}))


@app.tool()
def chart_patterns(dataset: str | None = None, about: str | None = None, filter: list[dict] | None = None) -> str:
    """Search the data for patterns: links between columns, trends, cycles, sudden shifts, odd points, groups that differ, one column leading another, clusters. Each comes with how strong it is, whether it held up on rows kept aside, and its chart. Nothing is drawn yet: pass a finding's `chart_make` straight to the chart_make tool to draw it, then chart_look. `about` narrows it to one column. Finding nothing is a real answer."""
    got = call("find", {"ds": dataset, "target": about, "filter": filter}, timeout=240)
    for f in got["found"]:
        c = f.pop("chart")
        f["chart_make"] = {k: v for k, v in (("type", c["type"]), ("columns", c["fields"]), ("controls", c.get("params")), ("filter", c.get("filter")), ("dataset", got["ds"])) if v}
    return short(got)


@app.tool()
def chart_board(add: list[str] | None = None, remove: list[str] | None = None, tiles: list[dict] | None = None, title: str | None = None, note: str | None = None, focus: list[dict] | None = None, show: bool = True) -> str:
    """Arrange charts and writing together. `tiles` sets the whole layout in reading order: [{"text": "# What changed\\nSales rose **35%** in December.", "w": 4, "h": 5}, {"chart": "c1", "w": 8, "h": 6}], w out of 12 across, h in rows of about 56 pixels. `note` goes under the title. Writing understands "# " headings, "- " lists and **bold**. Leaving a tile out takes it off the board. `focus` is a filter applied to every chart on the board; [] clears it."""
    for c in add or []:
        act("pin", chart=c)
    for c in remove or []:
        act("unpin", chart=c)
    if focus is not None:
        act("select", filter=focus)
    act("board", tiles=tiles, title=title, note=note, show=show)
    s = call("state")
    return short({"title": s["board_title"], "note": s["board_note"], "tiles": s["board"], "focus": s["filter"]})


@app.tool()
def chart_show(view: str | None = None, chart: str | None = None, dataset: str | None = None) -> str:
    """Put something on the person's screen: view "sheet", "chart", "board" or "findings", a chart, or a dataset."""
    return short(act("view", view=view, chart=chart, ds=dataset))


@app.tool()
def chart_colours(page: str | None = None, charts: str | None = None, mode: str | None = None, own: list[str] | None = None) -> str:
    """Change colours. Call with nothing to list them. `page` is the interface theme, `charts` the chart palette, `mode` "light" or "dark". `own` sets 2 to 8 hex colours for the charts."""
    m = call("manifest")
    if not any((page, charts, mode, own)):
        return short({"page": [t["id"] for t in m["themes"]], "charts": [p["id"] for p in m["palettes"]], "mode": ["light", "dark"], "now": call("state")["look"]})
    if own:
        cur = call("state")["look"].get("custom") or {}
        return short(act("look", ui=page, mode=mode, chart="custom", custom={**cur, "cat": own}))
    return short(act("look", ui=page, chart=charts, mode=mode))


@app.tool()
def chart_export(path: str, chart: str | None = None, board: bool = False, numbers: bool = False, by: str | None = None) -> str:
    """Save a chart, only when the person asks and only where they say. The ending picks the kind: .png, .svg, .csv (the numbers) or .html (one page to share: works on its own, on phones too, notes included). `numbers` adds a table of the drawn numbers to the page, `by` a name or team. The board saves as .png, .svg or .html. The file holds the numbers drawn, so say that before sharing it. Never replaces a file."""
    return short(call("export", {"path": path, "view": "board" if board else "chart", "chart": None if board else chart or call("state")["open"], "numbers": numbers, "by": by}))


@app.tool()
def chart_remove(chart: str) -> str:
    """Remove a chart. Undo brings it back."""
    return short(act("delete", chart=chart))


@app.tool()
def chart_undo(redo: bool = False) -> str:
    """Undo the last change, whoever made it, and say what it was. redo=true puts it back."""
    done = act("redo" if redo else "undo")
    s = call("state")
    return short({**done, "now_showing": {"view": s["view"], "chart": s["open"]}, "board": [t["chart"] for t in s["board"]]})


def main():
    app.run("stdio")


if __name__ == "__main__":
    main()
