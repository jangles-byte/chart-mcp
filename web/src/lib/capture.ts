import { app, byId } from './app.svelte';
import { SERIF } from '../core/ctx';
import { caveats, details, heightFor, paint, titleOf, type Chart } from '../core/render';
import type { Look } from '../core/themes';

const NS = 'http://www.w3.org/2000/svg', MONO = 'ui-monospace,Menlo,monospace';
const el = (n: string, a: Record<string, any> = {}, t?: string) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, String(a[k])); if (t != null) e.textContent = t; return e; };
const blank = () => document.createElementNS(NS, 'svg') as SVGSVGElement;
const label = (x: number, y: number, t: string, z: number, fill: string, serif = false) => el('text', { x, y, 'font-size': z, 'font-family': serif ? SERIF : MONO, fill }, t);

/** One chart with its title, notes and caveats, as a single drawing. */
export async function drawing(c0: Chart, w = 1100, h?: number, look: Look = app.look, plain = false) {
  const c = app.live(c0), link = app.s!.view === 'board' ? app.linked(c) : [], { data, meta, ds } = await app.data(c, link), H = h || heightFor(c.type, c.params, w), g = blank(), ctx = paint(g, c, data, meta, look, w - 48, H), cav = caveats(data, ds, [...(c.filter ?? []), ...link]), top = plain ? 24 : 64, foot = (cav.length ? 24 : 0) + (c.note ? 24 : 0), full = H + top + foot + 22, out = blank();
  out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); out.append(el('rect', { width: w, height: full, fill: look.ui.card }));
  if (!plain) out.append(label(24, 38, titleOf(c, meta), 23, look.ui.ink, true)); g.setAttribute('x', '24'); g.setAttribute('y', String(top)); out.append(g); let y = H + top + 22; if (c.note) { out.append(label(24, y, c.note.slice(0, 150), 13, look.ui.ink, true)); y += 24; } if (cav.length) out.append(label(24, y, cav.join('. ').slice(0, 170), 10.5, look.ui.mid));
  return { svg: out, inner: g, ctx, w, h: full, details: details(c, ctx, data, meta, ds, link), data, title: titleOf(c, meta) };
}
export async function sheetDrawing(w = 1400, max = 60, look: Look = app.look, from = 0) {
  const ds = app.ds!; await app.suggest(ds.id); const all = app.fits[ds.id].fits, fits = all.slice(from, from + max), cols = Math.max(2, Math.round(w / 280)), cw = w / cols, ch = Math.round(cw * .66), row = ch + 34, rows = Math.ceil(fits.length / cols), out = blank(), full = rows * row + 54;
  out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); out.append(el('rect', { width: w, height: full, fill: look.ui.card }), label(14, 36, `${all.length} charts from ${ds.name}`, 23, look.ui.ink, true));
  const failed: string[] = [];
  await Promise.all(fits.map(async (f, i) => { const c = app.temp(f.type, f.fields, ds.id), { data, meta } = await app.data(c), g = blank(), k = paint(g, c, data, meta, look, cw - 24, ch - 16, true), x = (i % cols) * cw, y = Math.floor(i / cols) * row + 54; if (k.facts.some(q => /^(No chart|Drawing failed)/.test(q))) failed.push(`${f.type}: ${k.facts.find(q => /^(No chart|Drawing failed)/.test(q))}`); g.setAttribute('x', String(x + 12)); g.setAttribute('y', String(y + 8)); out.append(el('rect', { x, y, width: cw, height: row, fill: 'none', stroke: look.ui.rule }), g, label(x + 12, y + ch + 16, `${String(from + i + 1).padStart(2, '0')} ${byId[f.type].name} (${f.type})`, 11, look.ui.mid)); }));
  return { svg: out, w, h: full, details: { dataset: ds.name, charts: fits.map((f, i) => `${from + i + 1} ${f.type}`), couldnt_draw: failed, not_possible: app.fits[ds.id].misses.map(m => `${m.type}: ${m.why}`) } };
}
export async function boardDrawing(w = 1400, look: Look = app.look) {
  const s = app.s!, out = blank(), unit = w / 12, det: any[] = []; let x = 0, y = 60, line = 0; out.append(el('rect', { width: '100%', height: '100%', fill: look.ui.page }), label(20, 40, s.board_title, 26, look.ui.ink, true)); if (!s.board.length) throw Error('The board is empty.');
  for (const b of s.board) { const c = s.charts[b.chart]; if (x + b.w > 12) { x = 0; y += line; line = 0; } const W = b.w * unit - 12, H = b.h * 56 - 12, r = await drawing(c, W, H - 90); r.svg.setAttribute('x', String(x * unit + 6)); r.svg.setAttribute('y', String(y)); r.svg.setAttribute('height', String(H)); out.append(r.svg); det.push(r.details); x += b.w; line = Math.max(line, b.h * 56); }
  const full = y + line + 10; out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); return { svg: out, w, h: full, details: { board: s.board_title, showing_only: s.filter, charts: det } };
}
export const text = (svg: SVGSVGElement) => new XMLSerializer().serializeToString(svg);
export async function png(svg: SVGSVGElement, w: number, h: number, scale = 2): Promise<string> {
  const img = new Image(); await new Promise((ok, no) => { img.onload = ok; img.onerror = () => no(Error('The picture couldn’t be made.')); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text(svg)); }); const c = document.createElement('canvas'); c.width = w * scale; c.height = h * scale; const g = c.getContext('2d')!; g.scale(scale, scale); g.drawImage(img, 0, 0, w, h); return c.toDataURL('image/png');
}
/** What the MCP server calls to see. */
export async function capture(want: any) {
  await app.pull(); const s = app.s!, view = want.chart ? 'chart' : want.view || s.view, look = app.look, w = Math.min(2400, Math.max(320, +want.w || (view === 'chart' ? 1000 : 1400)));
  if (view === 'chart') { const id = want.chart || s.open, c = s.charts[id], as = want.as || 'png'; if (!c) throw Error('No chart is open.'); if (as === 'html') return { text: await page(c) }; if (as === 'csv' || as === 'json') { const { data, meta } = await app.data(c), t = table(data, meta); return { text: as === 'csv' ? csv(t) : JSON.stringify({ columns: t.cols, rows: t.rows.slice(0, want.limit || 200), all: t.rows.length }) }; } if (as === 'svg') return { text: text((await drawing(c, w)).svg) }; const r = await drawing(c, w, want.h ? +want.h : undefined, look); return { png: await png(r.svg, r.w, r.h, w > 1400 ? 1 : 1.5), details: r.details }; }
  if (view === 'board') { const r = await boardDrawing(w, look); if (want.as === 'svg') return { text: text(r.svg) }; return { png: await png(r.svg, r.w, r.h, 1.2), details: r.details }; }
  if (!app.ds) throw Error('No data is open yet.'); const r = await sheetDrawing(w, +want.max || 40, look, +want.from || 0); return { png: await png(r.svg, r.w, r.h, 1.2), details: r.details };
}
/** The numbers behind a chart, as rows. */
export function table(data: Record<string, any>, meta?: any): { cols: string[]; rows: any[][] } {
  const best = Object.values(data).filter(d => d && !d.error).map(d => flat(d, meta)).sort((a, b) => b.rows.length - a.rows.length)[0]; return best || { cols: [], rows: [] };
}
const tidy = (v: any, date: boolean) => (v == null ? v : date && isFinite(+v) ? new Date(+v).toISOString().replace('T', ' ').replace(/(:00)?\.000Z$/, '').replace(/ 00:00$/, '') : typeof v === 'number' ? +v.toPrecision(12) : v);
function flat(d: any, meta?: any): { cols: string[]; rows: any[][] } {
  if (d.cols && !Array.isArray(d.cols)) { const ks = Object.keys(d.cols).filter(k => k !== '_rid'), isD = ks.map(k => (d.meta?.names ? d.meta.dates.includes(k) : meta?.cols[k]?.type === 'date')); return { cols: ks.map(k => d.meta?.names?.[k] ?? k), rows: Array.from({ length: d.n }, (_, i) => ks.map((k, j) => tidy(d.cols[k][i], isD[j]))) }; }
  if (d.edges && d.counts) return { cols: ['from', 'to', ...d.groups.map(String)], rows: d.counts[0].map((_: any, i: number) => [d.edges[i], d.edges[i + 1], ...d.counts.map((c: any) => c[i])]) };
  if (Array.isArray(d.groups) && d.groups[0]?.x) return { cols: ['group', 'x', 'y'], rows: d.groups.flatMap((g: any) => g.x.map((x: any, i: number) => [g.name, x, g.y[i]])) };
  if (d.names && Array.isArray(d.r)) return { cols: ['', ...d.names], rows: d.names.map((n: string, i: number) => [n, ...d.r[i]]) };
  if (d.pts) return { cols: ['predicted', 'happened', 'rows', 'low', 'high'], rows: d.pts };
  if (d.values) return { cols: d.values.map((_: any, i: number) => 'value ' + (i + 1)), rows: [d.values] };
  const arr = Object.entries(d).filter(([, v]) => Array.isArray(v) && (v as any[]).length && typeof (v as any[])[0] !== 'object') as [string, any[]][], n = Math.max(0, ...arr.map(a => a[1].length)), k = arr.filter(a => a[1].length === n); return { cols: k.map(a => a[0]), rows: Array.from({ length: n }, (_, i) => k.map(a => a[1][i])) };
}
export const csv = (t: { cols: string[]; rows: any[][] }) => { const q = (v: any) => { const s = v == null ? '' : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; }; return [t.cols, ...t.rows].map(r => r.map(q).join(',')).join('\n'); };
/** A single web page that still works, hover included, with nothing else attached. */
export async function page(c: Chart) {
  const r = await drawing(c), esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;'), u = app.look.ui; r.inner.querySelectorAll('[data-tip]').forEach((e: any) => { const t = e.__tip?.(); if (t) e.setAttribute('data-tip', JSON.stringify(t.lines)); });
  const near = r.ctx.near ? JSON.stringify(r.ctx.near.pts.slice(0, 4000).map(([x, y, t]) => [+(x + r.ctx.m.l).toFixed(1), +(y + r.ctx.m.t).toFixed(1), t.lines])) : '[]', cross = r.ctx.cross ? JSON.stringify(r.ctx.cross.xs.slice(0, 3000).map((x, i) => { const a = r.ctx.cross!.at(i); return [+(x + r.ctx.m.l).toFixed(1), [['', a.title], ...a.lines]]; })) : '[]', safe = (s: string) => s.replace(/</g, '\\u003c');
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(r.title)}</title><style>body{margin:0;background:${u.page};display:grid;place-items:center;min-height:100vh}svg{max-width:100%;height:auto}#t{position:fixed;pointer-events:none;background:${u.card};color:${u.ink};border:1px solid ${u.line};padding:8px 10px;font:11.5px ui-monospace,Menlo,monospace;display:none;border-radius:3px;max-width:320px}#t div{display:flex;gap:14px;justify-content:space-between}#t span{color:${u.mid}}</style><main>${text(r.svg)}</main><div id="t"></div><script>const N=${safe(near)},X=${safe(cross)},T=document.getElementById('t'),S=document.querySelector('main>svg'),G=S.querySelector('svg');addEventListener('pointermove',e=>{let q=e.target.closest&&e.target.closest('[data-tip]'),L=null;try{if(q)L=JSON.parse(q.getAttribute('data-tip'))}catch{}if(!L){const m=G.getScreenCTM().inverse(),p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m);let b=26;for(const a of N){const d=Math.hypot(a[0]-p.x,a[1]-p.y);if(d<b){b=d;L=a[2]}}if(!L&&S.contains(e.target)&&X.length)L=X.reduce((a,c)=>Math.abs(c[0]-p.x)<Math.abs(a[0]-p.x)?c:a)[1]}if(!L){T.style.display='none';return}T.replaceChildren(...L.map(l=>{const d=document.createElement('div'),s=document.createElement('span'),v=document.createElement('b');s.textContent=l[0];v.textContent=l[1];d.append(s,v);return d}));T.style.display='block';T.style.left=Math.min(innerWidth-T.offsetWidth-8,e.clientX+14)+'px';T.style.top=Math.min(innerHeight-T.offsetHeight-8,e.clientY+14)+'px'})</script></html>`;
}
