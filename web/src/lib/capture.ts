import { app, byId } from './app.svelte';
import { measure, SERIF } from '../core/ctx';
import { esc, html, lines } from '../core/words';
import { caveats, details, heightFor, paint, titleOf, type Chart } from '../core/render';
import type { Look } from '../core/themes';

const NS = 'http://www.w3.org/2000/svg', MONO = 'ui-monospace,Menlo,monospace';
const el = (n: string, a: Record<string, any> = {}, t?: string) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, String(a[k])); if (t != null) e.textContent = t; return e; };
const blank = () => document.createElementNS(NS, 'svg') as SVGSVGElement;
const label = (x: number, y: number, t: string, z: number, fill: string, serif = false) => el('text', { x, y, 'font-size': z, 'font-family': serif ? SERIF : MONO, fill }, t);

const serif = (t: string, z: number) => measure(t, z, SERIF), prose = (t: string, w: number, z = 14) => lines(t, w, serif, z), tallOf = (ls: ReturnType<typeof prose>) => ls.reduce((a, l) => a + l.z * 1.45 + l.gap, 0);
const snip = (t: string, w: number) => { const n = Math.floor(w / 6.35); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
function write(out: SVGSVGElement, ls: ReturnType<typeof prose>, x: number, y: number, fill: string, stop = 1e9) { for (const l of ls) { y += l.gap; if (y > stop) return; out.append(label(x + l.dx, y + l.z * .35, l.t, l.z, fill, true)); y += l.z * 1.45; } }
/** One chart with its title, notes and caveats, as a single drawing. */
export async function drawing(c0: Chart, w = 1100, h?: number, look: Look = app.look, plain = false, fit = 0) {
  const c = app.live(c0), link = app.s!.view === 'board' ? app.linked(c) : [], { data, meta, ds } = await app.data(c, link), cav = caveats(data, ds, [...(c.filter ?? []), ...link]), pad = plain ? 4 : 24, top = plain ? 8 : 64, said = plain || !c.note ? [] : prose(c.note, w - 48), foot = (cav.length && !plain ? 24 : 0) + tallOf(said) + (said.length ? 12 : 0), H = fit ? Math.max(90, fit - top - foot - 22) : h || heightFor(c.type, c.params, w), g = blank(), ctx = paint(g, c, data, meta, look, w - pad * 2, H), full = H + top + foot + 22, out = blank();
  out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); out.append(el('rect', { width: w, height: full, fill: look.ui.card }));
  if (!plain) out.append(label(24, 38, titleOf(c, meta), 23, look.ui.ink, true)); g.setAttribute('x', String(pad)); g.setAttribute('y', String(top)); out.append(g); let y = H + top + 22; if (said.length) { write(out, said, 24, y, look.ui.ink); y += tallOf(said) + 12; } if (cav.length && !plain) out.append(label(24, y, snip(cav.join('. '), w - 48), 10.5, look.ui.mid));
  return { svg: out, inner: g, ctx, w, h: full, details: details(c, ctx, data, meta, ds, link), data, cav, title: titleOf(c, meta) };
}
export async function sheetDrawing(w = 1400, max = 60, look: Look = app.look, from = 0) {
  const ds = app.ds!; await app.suggest(ds.id); const all = app.fits[ds.id].fits, fits = all.slice(from, from + max), cols = Math.max(2, Math.round(w / 280)), cw = w / cols, ch = Math.round(cw * .66), row = ch + 34, rows = Math.ceil(fits.length / cols), out = blank(), full = rows * row + 54;
  out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); out.append(el('rect', { width: w, height: full, fill: look.ui.card }), label(14, 36, `${all.length} charts from ${ds.name}`, 23, look.ui.ink, true));
  const failed: string[] = [];
  await Promise.all(fits.map(async (f, i) => { const c = app.temp(f.type, f.fields, ds.id), { data, meta } = await app.data(c), g = blank(), k = paint(g, c, data, meta, look, cw - 24, ch - 16, true), x = (i % cols) * cw, y = Math.floor(i / cols) * row + 54; if (k.facts.some(q => /^(No chart|Drawing failed)/.test(q))) failed.push(`${f.type}: ${k.facts.find(q => /^(No chart|Drawing failed)/.test(q))}`); g.setAttribute('x', String(x + 12)); g.setAttribute('y', String(y + 8)); out.append(el('rect', { x, y, width: cw, height: row, fill: 'none', stroke: look.ui.rule }), g, label(x + 12, y + ch + 16, `${String(from + i + 1).padStart(2, '0')} ${byId[f.type].name} (${f.type})`, 11, look.ui.mid)); }));
  return { svg: out, w, h: full, details: { dataset: ds.name, charts: fits.map((f, i) => `${from + i + 1} ${f.type}`), couldnt_draw: failed, not_possible: app.fits[ds.id].misses.map(m => `${m.type}: ${m.why}`) } };
}
export async function boardDrawing(w = 1400, look: Look = app.look) {
  const s = app.s!, out = blank(), unit = w / 12, det: any[] = []; const intro = s.board_note ? prose(s.board_note, Math.min(w - 40, 900), 16) : []; let x = 0, y = 60 + (intro.length ? tallOf(intro) + 20 : 0), line = 0; out.append(el('rect', { width: '100%', height: '100%', fill: look.ui.page }), label(20, 40, s.board_title, 26, look.ui.ink, true)); write(out, intro, 20, 74, look.ui.ink); if (!s.board.length) throw Error('The board is empty.');
  for (const b of s.board) { const c = s.charts[b.chart]; if (x + b.w > 12) { x = 0; y += line; line = 0; } const W = b.w * unit - 12, H = b.h * 56 - 12; if (b.text != null) { const g = blank(); g.setAttribute('x', String(x * unit + 6)); g.setAttribute('y', String(y)); g.setAttribute('width', String(W)); g.setAttribute('height', String(H)); g.append(el('rect', { width: W, height: H, fill: look.ui.card })); write(g, prose(b.text, W - 40), 20, 30, look.ui.ink, H - 8); out.append(g); det.push({ writing: b.text }); x += b.w; line = Math.max(line, b.h * 56); continue; } const r = await drawing(c, W, undefined, look, false, H); r.svg.setAttribute('x', String(x * unit + 6)); r.svg.setAttribute('y', String(y)); r.svg.setAttribute('height', String(H)); out.append(r.svg); det.push(r.details); x += b.w; line = Math.max(line, b.h * 56); }
  const full = y + line + 10; out.setAttribute('viewBox', `0 0 ${w} ${full}`); out.setAttribute('width', String(w)); out.setAttribute('height', String(full)); out.setAttribute('xmlns', NS); return { svg: out, w, h: full, details: { board: s.board_title, note: s.board_note || undefined, showing_only: s.filter, charts: det } };
}
export const text = (svg: SVGSVGElement) => new XMLSerializer().serializeToString(svg);
export async function png(svg: SVGSVGElement, w: number, h: number, scale = 2): Promise<string> {
  const img = new Image(); await new Promise((ok, no) => { img.onload = ok; img.onerror = () => no(Error('The picture couldn’t be made.')); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text(svg)); }); const c = document.createElement('canvas'); c.width = w * scale; c.height = h * scale; const g = c.getContext('2d')!; g.scale(scale, scale); g.drawImage(img, 0, 0, w, h); return c.toDataURL('image/png');
}
/** What the MCP server calls to see. */
export async function capture(want: any) {
  await app.pull(); const s = app.s!, view = want.chart ? 'chart' : want.view || s.view, look = app.look, w = Math.min(2400, Math.max(320, +want.w || (view === 'chart' ? 1000 : 1400)));
  if (view === 'chart') { const id = want.chart || s.open, c = s.charts[id], as = want.as || 'png'; if (!c) throw Error('No chart is open.'); if (as === 'html') return { text: await chartPage(c, want) }; if (as === 'csv' || as === 'json') { const { data, meta } = await app.data(c), t = table(data, meta); return { text: as === 'csv' ? csv(t) : JSON.stringify({ columns: t.cols, rows: t.rows.slice(0, want.limit || 200), all: t.rows.length }) }; } if (as === 'svg') return { text: text((await drawing(c, w)).svg) }; const r = await drawing(c, w, want.h ? +want.h : undefined, look); return { png: await png(r.svg, r.w, r.h, w > 1400 ? 1 : 1.5), details: r.details }; }
  if (view === 'board' && want.as === 'html') return { text: await boardPage(want) };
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
// ---- pages to send to other people: one file, hover included, works on a phone, and never contacts anything
export interface Extras { numbers?: boolean; by?: string }
type Card = { chart: Chart; w: number } | { text: string; w: number };
export const chartPage = (c: Chart, x: Extras = {}) => app.data(app.live(c)).then(r => page(titleOf(c, r.meta), c.note, [{ chart: { ...c, note: '' }, w: 12 }], x));
export const boardPage = (x: Extras = {}) => { const s = app.s!; if (!s.board.length) throw Error('The board is empty.'); return page(s.board_title, s.board_note, s.board.map(b => (b.text != null ? { text: b.text, w: b.w } : { chart: s.charts[b.chart], w: b.w })), x); };
/** A drawing with what each part says on hover written into it, so the page needs nothing from Chart-MCP. */
async function still(c: Chart, w: number) {
  const r = await drawing(c, w, undefined, app.look, true), k = r.ctx, up = (n: number) => +n.toFixed(1); r.inner.querySelectorAll('[data-tip]').forEach((e: any) => { const t = e.__tip?.(); if (t) e.setAttribute('data-tip', JSON.stringify(t.lines)); });
  r.svg.removeAttribute('width'); r.svg.removeAttribute('height'); r.svg.setAttribute('role', 'img');
  const ids = new Map<string, string>(); r.svg.querySelectorAll('[id]').forEach(e => { const to = 'p' + (++serial); ids.set(e.id, to); e.id = to; }); let t = text(r.svg); for (const [a, b] of ids) t = t.replaceAll(`url(#${a})`, `url(#${b})`).replaceAll(`href="#${a}"`, `href="#${b}"`);     // two drawings on one page mustn't share names
  return { svg: t, cav: r.cav, near: k.near ? k.near.pts.slice(0, 3000).map(([x, y, q]) => [up(x + k.m.l), up(y + k.m.t), q.lines]) : [], cross: k.cross ? k.cross.xs.slice(0, 2000).map((x, i) => { const a = k.cross!.at(i); return [up(x + k.m.l), [['', a.title], ...a.lines.slice(0, 14)]]; }) : [] };
}
let serial = 0;
async function page(title: string, note: string, cards: Card[], x: Extras) {
  const u = app.look.ui, tips: any[] = [], out: string[] = [];
  for (const k of cards) {
    if ('text' in k) { out.push(`<section class="w" style="--w:${k.w}">${html(k.text)}</section>`); continue; }
    const c = k.chart, link = app.s!.view === 'board' ? app.linked(c) : [], { data, meta } = await app.data(c, link), wide = Math.max(420, Math.round(k.w / 12 * 1160)), draw = [await still(c, wide), await still(c, 420)], at = tips.length; draw.forEach(d => tips.push([d.near, d.cross]));
    let rows = ''; if (x.numbers) { const t = table(data, meta), n = t.rows.length; rows = `<details><summary>The numbers (${Math.min(n, 500).toLocaleString()}${n > 500 ? ` of ${n.toLocaleString()}` : ''} rows)</summary><div class="sc"><table><thead><tr>${t.cols.map(q => `<th>${esc(q)}</th>`).join('')}</tr></thead><tbody>${t.rows.slice(0, 500).map(r => `<tr>${r.map(v => `<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`; }
    out.push(`<section style="--w:${k.w}">${cards.length > 1 ? `<h3>${esc(titleOf(c, meta))}</h3>` : ''}<div class="big" data-n="${at}">${draw[0].svg}</div><div class="small" data-n="${at + 1}">${draw[1].svg}</div>${draw[0].cav.length ? `<p class="cap">${esc(draw[0].cav.join('. '))}.</p>` : ''}${c.note ? `<div class="say">${html(c.note)}</div>` : ''}${rows}</section>`);
  }
  const day = new Date().toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';img-src data:"><title>${esc(title)}</title><style>
:root{color-scheme:${app.look.mode}}*{box-sizing:border-box;margin:0}body{background:${u.page};color:${u.ink};font:15px/1.55 "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;padding:40px 24px 56px}main{max-width:1240px;margin:0 auto}h1{font-size:clamp(28px,5vw,40px);font-weight:500;line-height:1.15;overflow-wrap:anywhere}.by,.cap,footer,summary,td,th,#t{font:11.5px/1.5 ui-monospace,Menlo,Consolas,monospace}.by,.cap,footer{color:${u.mid};margin-top:8px}.in{max-width:70ch;font-size:17px;margin-top:20px}p+p,ul+p,p+ul,h2+p,h2+ul,p+h2,ul+h2{margin-top:.7em}h2{font-size:21px;font-weight:500}ul{padding-left:1.2em}
.g{display:grid;grid-template-columns:repeat(12,1fr);margin-top:28px;border:solid ${u.rule};border-width:1px 0 0 1px}section{grid-column:span var(--w);min-width:0;background:${u.card};border:solid ${u.rule};border-width:0 1px 1px 0;padding:16px}.w{padding:20px;background:none}h3{font-size:17px;font-weight:500;margin-bottom:4px}svg{display:block;width:100%;height:auto}.small{display:none}.say{margin-top:8px;max-width:75ch}details{margin-top:12px}summary{cursor:pointer;color:${u.mid}}.sc{overflow:auto;max-height:340px;margin-top:8px;border:1px solid ${u.rule}}table{border-collapse:collapse}th,td{text-align:left;padding:3px 10px;border-bottom:1px solid ${u.rule};white-space:nowrap}th{position:sticky;top:0;background:${u.card}}
#t{position:fixed;pointer-events:none;background:${u.card};border:1px solid ${u.line};padding:8px 10px;display:none;border-radius:3px;max-width:min(320px,90vw)}#t div{display:flex;gap:14px;justify-content:space-between}#t span{color:${u.mid}}#t b{font-weight:500}footer{margin-top:24px}@media(max-width:760px){body{padding:24px 12px 40px}section{grid-column:1/-1;padding:10px}.big{display:none}.small{display:block}}@media print{section{break-inside:avoid}}</style>
<main><h1>${esc(title)}</h1><p class="by">${[x.by ? esc(x.by) : '', day].filter(Boolean).join(', ')}</p>${note ? `<div class="in">${html(note)}</div>` : ''}<div class="g">${out.join('')}</div><footer>Made with Chart-MCP. Hover or tap a chart for its numbers.</footer></main><div id="t" role="status"></div>
<script>const D=${JSON.stringify(tips).replace(/</g, '\\u003c')},T=document.getElementById('t');function tip(e){const t=e.target,h=t.closest&&t.closest('[data-n]');let q=t.closest&&t.closest('[data-tip]'),L=null;try{if(q)L=JSON.parse(q.getAttribute('data-tip'))}catch{}if(!L&&h){const G=h.querySelector('svg>svg'),m=G.getScreenCTM().inverse(),p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m),[N,X]=D[h.dataset.n];let b=26;for(const a of N){const d=Math.hypot(a[0]-p.x,a[1]-p.y);if(d<b){b=d;L=a[2]}}if(!L&&X.length)L=X.reduce((a,c)=>Math.abs(c[0]-p.x)<Math.abs(a[0]-p.x)?c:a)[1]}if(!L){T.style.display='none';return}T.replaceChildren(...L.map(l=>{const d=document.createElement('div'),s=document.createElement('span'),v=document.createElement('b');s.textContent=l[0];v.textContent=l[1];d.append(s,v);return d}));T.style.display='block';T.style.left=Math.max(6,Math.min(innerWidth-T.offsetWidth-8,e.clientX+14))+'px';T.style.top=Math.max(6,Math.min(innerHeight-T.offsetHeight-8,e.clientY+14))+'px'}addEventListener('pointermove',tip);addEventListener('pointerdown',tip)</script></html>`;
}
