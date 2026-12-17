# Chart-MCP

![Chart-MCP in use: the chart wall, 3D charts, a globe, flows, forecasts and a board built by Claude](https://github.com/user-attachments/assets/47132c2f-2757-4f6a-af0e-87fa7d29399c)

**Open your data and see it every way it can be drawn.** Chart-MCP reads files on your own computer, draws every chart they can make, finds patterns and checks them. AI agents can drive it over MCP and see the same pictures you do.

It runs on your machine. It uploads nothing, needs no account or key, and saves nothing unless you export it.

> **Free to use, not to sell.** Use it for yourself, for study, for hobby projects, or at a school or nonprofit. You can't sell it, build it into a product, or use it commercially. See [Licence](#licence).

![The sheet: every chart one file can make, best first](docs/sheet.png)

| One chart, with its sliders | Patterns, each checked on held-back rows |
|---|---|
| ![A line chart split by store, with its controls](docs/chart.png) | ![A list of patterns found in the data](docs/patterns.png) |

![A board with writing beside four charts](docs/board.png)

![Twelve of the 217 chart types](docs/kinds.png)

All data in the video and pictures is invented.

## Start

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run chart-mcp
```

On a Mac you can double-click `Chart-MCP.command` instead. Chart-MCP runs in that window, and closing the window stops it. To try it with invented data:

```bash
uv run python samples/make.py
uv run chart-mcp samples/out/*.csv
```

## What it does

- **The sheet.** Pick files (CSV, TSV, Parquet, JSON, Excel, SQLite) and every chart that data can make appears at once, best first. 217 kinds, in ten families: Compare, Time, Spread, Relationship, Parts, Flow, Maps, 3D, Pattern and Numbers.
- **Going in.** Click a bar, slice or place to keep it and break it down by something finer. Double-click does both at once. Drag across a stretch of time to zoom in. The trail above the chart takes you back out.
- **Moving things.** Pies, donuts, treemaps, maps and 3D blocks explode, all at once or one slice at a time. 3D charts turn when dragged. Races and moving bubbles play through time.
- **Controls.** Every chart has its own sliders. Double-click one to reset it. Undo covers everything, including what Claude did.
- **Boards.** Put charts side by side, with your own writing between them. Click a bar, slice or cell, and the others show only those rows.
- **Sharing.** Share a chart or a whole board, with a note if you want one. It makes a single page that opens in any browser or phone, even offline, and still shows the numbers on hover or tap. Nothing is uploaded: you send the file however you like. The page holds the numbers drawn in it, so anyone with the file can read those.
- **Build your own.** Stack bars, lines, bands, dots, cells and reference lines on one chart.
- **Join, stack, reshape.** Put files together, or write a query against them.
- **Colours.** One picker for the page and one for the charts, in light and dark. The built-in palettes pass a colour-blindness check. Your own are checked as you type.
- **Export.** PNG, SVG, or the numbers as CSV.

## Patterns

There are two ways to look.

**Ask Claude** (or another agent connected over MCP): "find patterns in this file". It reads your columns, works out what they mean, and tries things a fixed checklist can't: combinations, thresholds, yesterday's effect on today. Chart-MCP is the referee:

1. It locks about 40% of the rows away: the latest ones if there's a date, random ones if not. Chart-MCP's tools refuse to show them to the agent.
2. The agent explores the rest and writes each idea down, as a sentence and as a query Chart-MCP can check.
3. Chart-MCP runs those queries on the locked rows itself, all of them, once. The bar rises with the number of ideas, and earlier ideas on the same data keep counting until you close Chart-MCP.
4. You see what held up, what's unsure, and what didn't hold.

This matters because an agent asked for a finding nearly always reports one, even in noise.

**Press Quick scan** for a search without an agent. It looks for links between columns, trends, cycles, sudden shifts, odd points, groups that differ, one column moving before another, and natural groups. It also searches one part of the rows, checks each find on the rest, and raises the bar with the number of things tried.

Both count rows that depend on each other for less, so two lines that merely wander don't pass as linked. A pattern is a link, not a cause, and Chart-MCP can still be wrong. The lock covers Chart-MCP's own tools: an agent that can also read files on your computer could open the original, so the skill tells it not to.

## For agents

Chart-MCP is an MCP server with 24 tools. An agent can open files, draw and adjust any chart, look at the actual picture, search for patterns, and build a board with its own writing on it. The person watching sees every change live and can undo it.

**1. Start Chart-MCP and leave it open.** The MCP server talks to the running app at `127.0.0.1:8865`.

**2. Connect.**

Claude Code, from this folder:

```bash
claude mcp add chart-mcp -s user -- "$(pwd)/.venv/bin/python" -m chart_mcp.mcp
```

Any other MCP client (stdio):

```json
{
  "mcpServers": {
    "chart-mcp": {
      "command": "/path/to/Chart-MCP/.venv/bin/python",
      "args": ["-m", "chart_mcp.mcp"]
    }
  }
}
```

Start a new session afterwards, since most clients only load servers at the start.

**3. Add the skill.** It teaches Claude how to hunt for patterns without fooling itself. From this folder:

```bash
ln -s "$(pwd)/skills/find-patterns" ~/.claude/skills/find-patterns
```

**4. Work in this order.**

1. `chart_status` to see what's already open.
2. `chart_open` with file paths, then `chart_describe` to learn the columns.
3. `chart_suggest` to find what's worth drawing.
4. `chart_make` to draw it. A pattern's `chart_make` value can be passed straight in.
5. `chart_look` before saying anything about a chart. It returns the picture and the exact numbers behind it.
6. `chart_change` to adjust or `chart_dig` to go inside one part, then look again.
7. `chart_board` to lay out the findings with writing beside them, and `chart_export` to a `.html` file if the person wants to share it.

To look for patterns, start with `chart_hunt` instead, before reading any rows. Explore, write ideas down with `chart_idea`, then `chart_test` once.

| Tools | What they do |
|---|---|
| `chart_status` `chart_files` `chart_open` `chart_close` | See what's open, browse folders, open and close data |
| `chart_describe` `chart_sql` `chart_combine` | Read the columns, run a read-only query, join or stack files |
| `chart_suggest` `chart_types` | What this data can make, and every chart's columns and controls |
| `chart_make` `chart_change` `chart_remove` | Draw, adjust and delete charts |
| `chart_dig` | Go inside one part of a chart, list what it could be split by, step back out |
| `chart_look` `chart_numbers` | See the picture, read the rows behind it |
| `chart_hunt` `chart_idea` `chart_test` | Lock rows away, write ideas down, test them all once |
| `chart_patterns` | A quick automatic scan for leads, each marked held up or not |
| `chart_board` `chart_show` `chart_colours` | Arrange charts and writing, switch views, change colours |
| `chart_export` `chart_undo` | Save where the person asks, undo or redo |

**Good manners.**

- Repeat the caveats that come with a picture, such as a filter, a sample or a part-full week.
- A pattern is a link, not a cause. Say whether it held up.
- Export only when asked, and only where asked.
- Whatever an agent reads through Chart-MCP becomes part of its conversation with its provider. Chart-MCP itself sends nothing anywhere.

## Privacy

- Only this computer can reach it. Other websites are refused.
- Files are opened read-only. SQLite files are copied to memory first, so a database in use is never locked.
- Data lives in memory and is gone when Chart-MCP stops. Exports go only where you choose, never over an existing file, and never inside Chart-MCP's own folder.
- Key and password files never show in the browser and can't be opened. Columns that look like keys are dropped on load, and Chart-MCP tells you.
- Queries can only reach the data you have open.

Very large files are sampled on load, and any chart drawn from a sample says so. The limit is 900 MB of CSV; set `CHART_MCP_MAX_LOAD_MB` to change it.

## Working on it

```bash
uv run pytest
cd web && npm install && npm run build
git config core.hooksPath scripts/hooks
```

The last line turns on a check that stops any commit containing a key, an email address, a personal folder path or a data file. List words of your own to block, one per line, in `.git/private-words`.

Each chart is one definition in `web/src/charts/`: the columns it needs, its controls, the data it asks for, and how it draws. The sheet, the sliders and Claude's tools all read that same definition.

## Licence

[PolyForm Noncommercial 1.0.0](LICENSE). Copyright (c) 2026 jangles-byte.

- **You can** use Chart-MCP, change it and share it for any noncommercial purpose, as long as the licence and copyright notice go with it.
- **You can't** sell it, put it in a product or paid service, or use it commercially in any other way.

That's a summary; the licence itself is what counts. For commercial use, open an issue to ask. Bundled libraries keep their own licences, listed in [THIRD_PARTY.md](THIRD_PARTY.md).
