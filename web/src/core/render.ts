import * as d3 from 'd3';
import { byId } from '../charts';
import { loadAtlas } from './atlas';
import { Ctx, filterText, fmt, when } from './ctx';
import { fill, pretty, type Meta, type Params, type Req } from './def';
import type { Look } from './themes';

export interface Chart { id: string; type: string; ds: string; fields: any; params: Params; title: string; note: string; marks: any[]; filter: any[]; spec?: any; trail?: any[] }
export const metaOf = (ds: any): Meta => ({ cols: Object.fromEntries(ds.columns.map((c: any) => [c.name, c])), rows: ds.rows, ds: ds.id, name: ds.name });

// ---- asking the engine: requests made in the same moment travel together, and answers are kept while the tab is open
const cache = new Map<string, Promise<any>>(); let queue: { key: string; req: any; ok: (v: any) => void }[] = [], timer: any = null, busy = 0;
export const forget = () => cache.clear();
function pump() { timer = null; while (queue.length && busy < 3) { const b = queue.splice(0, 6); busy++; fetch('/api/frames', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ frames: b.map(q => q.req) }) }).then(r => r.json()).then(r => b.forEach((q, i) => { const a = r.frames ? r.frames[i] : Array.isArray(r) ? r[i] : { error: r.error || 'Chart-MCP stopped answering.' }; if (a.error) cache.delete(q.key); q.ok(a); })).catch(() => b.forEach(q => { cache.delete(q.key); q.ok({ error: 'Chart-MCP isn’t running. Start it again, then reload.' }); })).finally(() => { busy--; pump(); }); } }
export function ask(req: any): Promise<any> { const key = JSON.stringify(req); let p = cache.get(key); if (!p) { p = new Promise(ok => queue.push({ key, req, ok })); cache.set(key, p); if (cache.size > 600) cache.delete(cache.keys().next().value!); timer ??= setTimeout(pump, 0); } return p; }

export async function framesFor(ch: Chart, meta: Meta, extra: any[] = []) {
  const def = byId[ch.type], p = { ...fill(def, ch.params), _spec: ch.spec }, reqs: Record<string, Req> = def.frame(ch.fields, p, meta), filter = [...(ch.filter || []), ...extra], ks = Object.keys(reqs);
  if (def.atlas) await Promise.all(def.atlas.map(loadAtlas));
  const got = await Promise.all(ks.map(k => ask({ ...reqs[k], ds: ch.ds, ...(filter.length ? { filter: [...(reqs[k].filter || []), ...filter] } : {}) })));
  return Object.fromEntries(ks.map((k, i) => [k, got[i]]));
}

export const heightFor = (type: string, params: Params, w: number, mini = false) => { const d = byId[type]; return Math.round(w * (mini ? .66 : params.tall > .25 ? params.tall : d.aspect || .5)); };

/** Draw one chart into an svg element. Returns the context, which carries hover targets and the facts Claude reads. */
export function paint(node: SVGSVGElement, ch: Chart, data: Record<string, any>, meta: Meta, look: Look, w: number, h: number, mini = false): Ctx {
  const def = byId[ch.type], p = { ...fill(def, ch.params), _spec: ch.spec }, c = new Ctx(node, def, ch.fields, p, meta, look, w, h, mini);
  const bad = Object.values(data).find(d => d?.error);
  if (bad) { c.empty(bad.error); c.fact('No chart: ' + bad.error); return c; }
  try { def.draw(c, data, ch.fields, p); if (!mini) notes(c, ch); } catch (e: any) { node.innerHTML = ''; c.empty(/^!/.test(e.message) ? e.message.slice(1) : 'This chart can’t be drawn from that data.'); c.fact(/^!/.test(e.message) ? 'No chart: ' + e.message.slice(1) : 'Drawing failed: ' + e.message); if (!/^!/.test(e.message)) console.error(ch.type, e); }
  return c;
}
/** Lines and notes a person or Claude pinned onto the chart. */
function notes(c: Ctx, ch: Chart) {
  for (const m of ch.marks || []) { const s = m.axis === 'x' ? c.scales.x : c.scales.y; if (!s) continue; const at = s.bandwidth ? (s(m.at) ?? NaN) + s.bandwidth() / 2 : s(typeof m.at === 'string' && isNaN(+m.at) ? Date.parse(m.at) : +m.at); if (!isFinite(at) || at < -1 || at > (m.axis === 'x' ? c.iw : c.ih) + 1) continue; c.ref(m.axis === 'x' ? 'v' : 'h', at, m.label || '', c.u.ink); }
}
/** Anything the reader should know about which rows are drawn. */
export function caveats(data: Record<string, any>, ds: any, filter: any[] = []): string[] {
  const out = new Set<string>(filter.map(f => `Showing only rows where ${filterText(f)}`)); if (ds?.sampled > 1) out.add(`This file was too big to load whole: Chart-MCP loaded about 1 row in ${ds.sampled}`);
  for (const d of Object.values(data)) { const m = d?.meta; if (!m) continue; if (m.sampled) out.add(`Drawn from an even sample of ${m.used.toLocaleString()} of ${m.total.toLocaleString()} rows`); if (m.folded) for (const v of Object.values(m.folded)) out.add(`${v} smaller group${v === 1 ? ' is' : 's are'} folded or left out`); if (m.part) out.add(`The ${m.part.which} ${m.part.step} ${/and/.test(m.part.which) ? 'are' : 'is'} left out for being only part full`); if (m.cut) out.add('Only the most recent part is drawn'); if (m.outside) out.add(`${m.outside.toLocaleString()} rows fall outside the range shown`); if (m.filled) out.add(`${m.filled.toLocaleString()} empty time steps were filled in`); }
  return [...out];
}
export function titleOf(ch: Chart, meta: Meta): string {
  if (ch.title) return ch.title; const f = ch.fields, d = byId[ch.type]; if (d.title) return d.title(f); const one = (v: any) => (Array.isArray(v) ? (v.length > 3 ? `${v.length} columns` : v.map(pretty).join(v.length === 2 ? ' and ' : ', ')) : pretty(v));
  const isNum = (k: string) => { const v = f[k]; return v != null && (Array.isArray(v) ? v : [v]).every((q: any) => meta.cols[q]?.type === 'number'); }, has = d.roles.filter(r => f[r.key] != null && (f[r.key].length ?? 1));
  const two = isNum('x') && isNum('y') && d.family !== 'Compare', cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1); if (two) return cap(`${one(f.y)} against ${one(f.x)}${f.z ? ' and ' + one(f.z) : ''}`);
  const nums = has.filter(r => isNum(r.key) && !r.binary && !(r.accept.includes('category') && r.key === 'x') && !r.geo), rest = has.filter(r => !nums.includes(r) && !r.geo?.startsWith('l')), what = nums.length > 3 ? nums.slice(0, 3) : nums;
  const s = what.length ? what.map(r => one(f[r.key])).join(' and ') + (rest.length ? ' by ' + rest.slice(0, 2).map(r => one(f[r.key])).join(' and ') : '') : rest.length ? rest.slice(0, 3).map(r => one(f[r.key])).join(' by ') : d.name; return cap(s);
}
export function details(ch: Chart, c: Ctx, data: any, meta: Meta, ds: any, extra: any[] = []) {
  const all = [...(ch.filter ?? []), ...extra], ax = (a: any) => a && { label: a.label, range: a.domain && (a.domain.length > 12 ? [...a.domain.slice(0, 12), `…${a.domain.length} in all`] : a.domain).map((v: any) => (v instanceof Date ? when(+v) : typeof v === 'number' ? +v.toPrecision(6) : v)) };
  return { chart: ch.id, type: ch.type, title: titleOf(ch, meta), dataset: ds.name, fields: ch.fields, axes: { x: ax(c.axes.x), y: ax(c.axes.y) }, facts: c.facts.slice(0, 40), caveats: caveats(data, ds, all), filter: all.length ? all : undefined, inside: ch.trail?.length ? ['everything', ...ch.trail.map(t => t.label)] : undefined };
}
export { d3, fmt };
