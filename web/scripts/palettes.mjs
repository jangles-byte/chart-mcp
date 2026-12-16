// Searches for chart palettes that keep a given character AND pass the readability checks in both modes. Writes palettes.json.
import { build } from 'esbuild'; import fs from 'node:fs';
await build({ entryPoints: ['src/core/color.ts'], bundle: true, format: 'esm', outfile: '/tmp/chart-mcp-color.mjs', logLevel: 'error' });
const C = await import('/tmp/chart-mcp-color.mjs?' + Date.now());
// hues in display order; c = [min,max] chroma; L = light-mode and dark-mode lightness ranges; seq = hue+chroma; div = cool/warm hues
const W = [
  { id: 'ledger', name: 'Ledger', hues: [250, 36, 180, 68, 325, 140, 285, 10], c: [.09, .17], seq: [250, .13], div: [250, 34] },
  { id: 'bright', name: 'Bright', hues: [255, 48, 168, 82, 355, 145, 285, 25], c: [.13, .21], seq: [255, .16], div: [255, 25] },
  { id: 'dusk', name: 'Dusk', hues: [295, 62, 255, 20, 200, 340, 95, 230], c: [.07, .15], seq: [300, .13], div: [285, 55] },
  { id: 'garden', name: 'Garden', hues: [148, 55, 205, 95, 20, 175, 300, 120], c: [.08, .15], seq: [150, .11], div: [160, 45] },
  { id: 'harbor', name: 'Harbor', hues: [228, 28, 190, 75, 265, 350, 155, 50], c: [.08, .16], seq: [225, .11], div: [215, 30] },
  { id: 'candy', name: 'Candy', hues: [352, 200, 300, 75, 250, 25, 165, 325], c: [.12, .22], seq: [352, .17], div: [250, 350] },
  { id: 'mineral', name: 'Mineral', hues: [235, 50, 160, 90, 310, 200, 20, 270], c: [.05, .1], seq: [235, .065], div: [225, 45] },
  { id: 'ember', name: 'Ember', hues: [38, 240, 85, 330, 180, 15, 280, 130], c: [.1, .19], seq: [45, .15], div: [235, 38] },
];
const S = { light: '#f9f7f2', dark: '#1b1916' }, B = { light: [.44, .74], dark: [.52, .76] };
let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
const score = (cols, surf) => {
  let s = 0; const r = C.checkPalette(cols, surf);
  s += Math.min(0, r.blind - 10.5) * 6 + Math.min(0, r.normal - 19) * 4 + Math.min(0, r.contrast - 2.7) * 25;
  for (let i = 0; i < 8; i++) for (let j = i + 1; j < 8; j++) { const n = C.gapNormal(cols[i], cols[j]), b = C.gapBlind(cols[i], cols[j]); s += Math.min(0, n - 11) * 1.2 + Math.min(0, b - 4) * .5; if (j < 3) s += Math.min(0, b - 11) * 5; }
  return s;
};
const out = [];
for (const w of W) { const res = { id: w.id, name: w.name }; let hs = null;
  for (const mode of ['light', 'dark']) { const [a, b] = B[mode]; let best = null, bs = -1e9;
    for (let t = 0; t < 14; t++) {
      let g = w.hues.map((h, i) => [a + rnd() * (b - a), w.c[0] + rnd() * (w.c[1] - w.c[0]), hs ? hs[i] : h + (rnd() - .5) * 14]), s = score(g.map(x => C.lch(...x)), S[mode]);
      for (let k = 0; k < 2600; k++) { const q = g.map(x => [...x]), i = Math.floor(rnd() * 8), T = 1 - k / 2600;
        q[i][0] = Math.min(b, Math.max(a, q[i][0] + (rnd() - .5) * .2 * T)); q[i][1] = Math.min(w.c[1], Math.max(w.c[0], q[i][1] + (rnd() - .5) * .07 * T)); q[i][2] = Math.min(w.hues[i] + 14, Math.max(w.hues[i] - 14, q[i][2] + (rnd() - .5) * 12 * T));
        const ns = score(q.map(x => C.lch(...x)), S[mode]); if (ns >= s) { g = q; s = ns; } }
      if (s > bs) { bs = s; best = g; } }
    hs ??= best.map(x => x[2]); res[mode] = best.map(x => C.lch(...x));
    const r = C.checkPalette(res[mode], S[mode]); console.log(w.id.padEnd(8), mode.padEnd(5), r.ok ? 'pass' : 'FAIL', 'blind', r.blind.toFixed(1), 'normal', r.normal.toFixed(1), 'contrast', r.contrast.toFixed(2), res[mode].join(' ')); }
  res.seq = w.seq; res.div = w.div; out.push(res); }
fs.writeFileSync('src/core/palettes.json', JSON.stringify(out, null, 1));
