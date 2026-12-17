---
name: find-patterns
description: Find real patterns in a data file with Chart-MCP, and have them tested on rows you never saw. Use when someone asks to find patterns, insights, trends, drivers or anything interesting in their data, asks "what's going on in this file", "what affects X", "is there an edge here", or wants an explanation behind numbers in a CSV, Excel, Parquet, JSON or SQLite file. Needs the chart-mcp tools (chart_hunt, chart_idea, chart_test).
---

# Find patterns

You look, Chart-MCP judges. It locks about 40% of the rows away, you explore the rest and write your ideas down, and it
tests them all on the locked rows, one time. This matters because anyone who searches long enough finds something, and
AI agents asked for a finding nearly always report one, even in data that's pure noise.

If the tools say Chart-MCP isn't running, ask the person to open it. Don't do this by hand without the lock.

## 1. Lock first

Call `chart_hunt` with the file's `path` **before reading any rows**. Don't open the file another way, now or later:
no shell, no Python, no `chart_open`. Reading the locked rows ruins the test, and nothing can undo that.

- `about`: what the person wants to know, in their words.
- `rows_belong_to`: set it when many rows come from one customer, patient, game or machine.
- If `careful` comes back, you'd already read some of this data. Carry on, and say so at the end.

## 2. Understand it

Read the column list as someone who knows the subject. What is one row? What does each column mean, in what units?
Which columns are results, and which were known beforehand? Which are made from each other (a total and its parts)?
If the file's meaning is unclear and the answer changes what's worth finding, ask the person one question. Otherwise
decide and say what you assumed.

Check for trouble before believing anything: repeated rows, missing values that aren't random, a placeholder like 0 or
999, a column that changes meaning partway, half-finished last days.

## 3. Look widely, on the open rows only

Explore as much as you like. Nothing here counts against you.

- `chart_patterns` for a quick automatic scan. Treat what it returns as leads.
- `chart_sql` for what the scan can't do. This is where you earn your place:
  - **Combinations**: does it only happen for some groups, or when two things are true together?
  - **Thresholds**: does something change past a point?
  - **Made columns**: ratios, differences, time since the last one, rank within the day, share of a total.
  - **Time**: weekday, hour, month, yesterday's value, the last few days' average.
  - **What people in this field already suspect**, and what would surprise them.
- `chart_make` and `chart_look` on anything promising. A picture shows the one wild day or lumpy group a number hides.

For each one, try to break it: is it one group, one week, or a few huge rows? Does it vanish when you compare like with
like? If something else could explain it, put that column in `within`.

## 4. Write ideas down

Call `chart_idea` for each one worth testing. Three to twelve is usual. If nothing stands out, one, two or none is right: stop the hunt and say so.

- **Each idea raises the bar for all the others.** Ten good ones beat thirty hopeful ones. `drop` the weak ones.
- **Say which way it goes and why it might be true.** Without a reason it's probably luck.
- **One idea, one claim.** Don't write down five versions of the same thing. Pick the clearest. Say only what the query checks: "rain slows bikes" is tested by bike rows alone, "only bikes" isn't.
- **Don't overfit.** Use round thresholds and few conditions. "Over 30" travels; "between 27.4 and 31.9" doesn't.
- **Only things that can happen again.** A one-off jump or a single odd day can't be tested. Mention it at the end as something you saw, not something confirmed.
- **No peeking ahead.** If the point is to predict, use only what was known at that moment.
- Give it a `chart` so the person can see it.

## 5. Test once

Call `chart_test`. It ends the hunt and tests everything written down. Don't reword a failed idea and start another hunt
to get it through: earlier ideas keep counting.

## 6. Say what you found

Lead with what held up, biggest and most useful first, in plain words with the size on the **locked** rows, since the open-row size is flattered. Then:

- **Sizes**: give them in the person's own units. After the test the locked rows are open again, so `chart_sql` can work them out.
- **Not sure**: say it would need more data.
- **Didn't hold**: say how many, in a line.
- **Saw but couldn't test**: one-off events, and anything you only noticed after the test. Call those questions, not findings, and don't go digging for more.
- If nothing held up, say exactly that. Don't dress up a miss.
- A pattern is a link, not a cause. Say what else could explain it.
- Holding up isn't the same as being worth acting on. With money involved, say what the test leaves out: fees, costs, whether you could really have acted in time.

Draw the best ones with `chart_make`, and look before you describe them. Offer a board if there are several.
