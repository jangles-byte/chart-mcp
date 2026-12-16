// Writes what Python needs to know about every chart, straight from the chart files, so the two can't drift apart.
import { build } from 'esbuild';
import { mkdirSync, writeFileSync } from 'node:fs';
const entry = `import { charts } from './src/charts'; import { SHARED, FAMILIES } from './src/core/def'; import { UI, PALETTES } from './src/core/themes'; import { MARKS } from './src/charts/custom';
export default { families: FAMILIES, shared: SHARED.map(s => s.key), marks: MARKS, themes: UI.map(u => ({ id: u.id, name: u.name })), palettes: PALETTES.map(p => ({ id: p.id, name: p.name, light: p.light, dark: p.dark })), charts: charts.map(({ id, name, family, blurb, roles, params, weight, min_rows, aspect }) => ({ id, name, family, blurb, roles, params: [...params, ...SHARED.filter(s => !params.some(p => p.key === s.key))], weight, min_rows, aspect })) };`;
const r = await build({ stdin: { contents: entry, resolveDir: process.cwd(), loader: 'ts' }, bundle: true, write: false, format: 'esm', platform: 'node', external: ['world-atlas/*', 'us-atlas/*'], logLevel: 'error' });
const m = (await import('data:text/javascript;base64,' + Buffer.from(r.outputFiles[0].text).toString('base64'))).default, seen = new Set();
for (const c of m.charts) { if (seen.has(c.id)) throw Error('two charts are called ' + c.id); seen.add(c.id); const k = new Set(); for (const p of c.params) { if (k.has(p.key)) throw Error(`${c.id} has two controls called ${p.key}`); k.add(p.key); if (p.type === 'select' && !p.options.includes(p.def)) throw Error(`${c.id}.${p.key} starts on something it doesn't offer`); } }
mkdirSync('../chart_mcp/web', { recursive: true }); writeFileSync('../chart_mcp/web/manifest.json', JSON.stringify(m));
console.log(`${m.charts.length} charts: ` + m.families.map(f => `${f} ${m.charts.filter(c => c.family === f).length}`).join(', '));
