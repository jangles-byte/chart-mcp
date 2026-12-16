# Chart-MCP: design

**Direction: the contact sheet.** A photographer prints every frame on one sheet, then goes over it with a loupe.
Chart-MCP does that to data: it prints every chart the data can make, numbered, on one page. You scan, then lean in.

**Voice.** Paper and ink. A text serif (Iowan Old Style, falling back to Palatino) carries titles and big numbers.
A monospace carries everything measured: labels, axes, counts. Those are the only two faces. Nothing is bold for decoration.

**Colour.** The page is one tinted neutral and one accent, and the accent only marks what you can act on or what is active.
Every other colour on screen is data. The page theme and the chart palette are picked separately, each with a light and a dark
version built as siblings rather than inversions. Built-in palettes pass colour-blind, separation and contrast checks;
a palette you make yourself is checked live and says what's wrong with it.

**Structure.** Hairlines, not boxes with shadows. Frames on the sheet share their edges, like film. Shadows appear only on things
that float: the hover card, menus, the command bar.

**Signature.** The sheet itself: numbered frames, best first, and below it the charts this data *can't* make, each with the reason.

**Plain words.** Controls are named for what they do ("Squash tall bars", not "sqrt scale"). Each chart says in a sentence what
it's good for. When only part of the data is drawn, the chart says so underneath.

**Motion.** Almost none. Frames fade in as they're drawn, menus take 120 ms, and all of it stops for people who ask for less motion.

**What it is not.** Not a dashboard template, not a grid of rounded cards, no gradients, no icons standing in for words, no glow.

## Numbers
| | |
|---|---|
| Type steps | 10.5 · 11.5 · 13 · 15 · 21 · 34 · 52 px |
| Space | 4 · 8 · 12 · 16 · 24 · 40 · 64 px |
| Corners | 3 px controls, 0 on frames |
| Rails | 272 px left, 300 px right, middle takes the rest |
| Lines | 1 px `rule` between things, 1 px `line` around things you can press |
| Text contrast | body at least 4.5:1, quiet text at least 4.5:1, marks at least 3:1 or labelled |
