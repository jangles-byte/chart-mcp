import * as d3 from 'd3';
import { exactly, fmt, hour, MONTHS, WEEK, when, type Ctx, type Line, type Pick } from '../core/ctx';
import type { Col, Fields, Meta, Params } from '../core/def';
import { recs } from '../core/def';
export { d3, recs, fmt, when };
export interface KV { k: any; v: number; n: number }
/** One value per group, with "Other" always last. */
export function kv(f: any): KV[] { const a = recs(f).map(r => ({ k: r.g0, v: r.v0 == null ? 0 : +r.v0, n: r.n })); return [...a.filter(r => r.k !== 'Other'), ...a.filter(r => r.k === 'Other')]; }
export function band(names: any[], range: [number, number], gap = .3) { return d3.scaleBand<any>().domain(names).range(range).paddingInner(Math.min(.95, gap)).paddingOuter(gap / 2.2); }
/** Two groupings turned into a table: rows of the first, one entry per second. */
export function pivot(f: any, second?: boolean) {
  const rows = recs(f), ks: any[] = [...new Set(rows.map(r => r.g0))], ss: any[] = second === false ? ['all'] : [...new Set(rows.map(r => r.g1 ?? 'all'))], at = new Map<string, any>();
  rows.forEach(r => at.set(r.g0 + '\u0001' + (r.g1 ?? 'all'), r)); const last = (a: any[]) => [...a.filter(x => x !== 'Other'), ...a.filter(x => x === 'Other')];
  return { ks: last(ks), ss: last(ss), get: (k: any, s: any) => { const r = at.get(k + '\u0001' + s); return r ? (r.v0 == null ? 0 : +r.v0) : 0; }, n: (k: any, s: any) => at.get(k + '\u0001' + s)?.n ?? 0, has: (k: any, s: any) => at.has(k + '\u0001' + s) };
}
export const bySize = (pv: ReturnType<typeof pivot>) => [...pv.ss].sort((a, b) => (a === 'Other' ? 1 : b === 'Other' ? -1 : d3.sum(pv.ks, k => Math.abs(pv.get(k, b))) - d3.sum(pv.ks, k => Math.abs(pv.get(k, a)))));
/** Clicking a mark keeps just those rows on the rest of a board. */
export const pickOf = (c: Ctx, col: string | undefined, v: any): Pick | undefined => (!col || v === 'Other' || v === 'all' || v == null ? undefined : { col, op: '=', value: v });
/** How to write a group's name: dates, cycles and numbers included. */
export function namer(col: Col | undefined, grain?: string | null) {
  if (grain === 'hour of day') return (v: any) => hour(+v); if (grain === 'weekday') return (v: any) => WEEK[+v - 1] || String(v); if (grain === 'month of year') return (v: any) => MONTHS[+v - 1] || String(v); if (grain === 'quarter of year') return (v: any) => 'Q' + v;
  if (col?.type === 'date' && grain !== 'day of month') return (v: any) => when(+v, grain); return (v: any) => (typeof v === 'number' ? String(+v.toPrecision(10)) : String(v));
}
export const ext = (a: number[], zero = false): [number, number] => { const v = a.filter(x => x != null && isFinite(x)); let lo = d3.min(v) ?? 0, hi = d3.max(v) ?? 1; if (zero) { lo = Math.min(0, lo); hi = Math.max(0, hi); } return [lo, hi]; };
export const stepMs: Record<string, number> = { minute: 6e4, hour: 36e5, day: 864e5, week: 6048e5, month: 2629.8e6, quarter: 7889.4e6, year: 31557.6e6 };
export const curveOf = (s: string) => ({ straight: d3.curveLinear, smooth: d3.curveMonotoneX, steps: d3.curveStepAfter })[s] || d3.curveLinear;
/** Read every line at the pointer's position. */
export function crosshair(c: Ctx, xs: number[], title: (i: number) => string, rows: (i: number) => [string, number | null, string, number?][], f = fmt) {
  if (c.mini) return; c.cross = { xs, at: i => exactly(() => { const r = rows(i); return { title: title(i), lines: r.map(([n, v, col]) => [n, v == null ? '—' : f(v), col] as Line), dots: r.filter(q => q[3] != null && isFinite(q[3]!)).map(q => [q[3]!, q[2]] as [number, string]) }; }) };
}
export const M = (f: Fields, k: string, m: Meta): Col | undefined => (f[k] ? m.cols[f[k]] : undefined);
export const sum = (a: number[]) => d3.sum(a);
export const say = (c: Ctx, a: KV[], f: (v: any) => string, what: string) => { const s = [...a].sort((x, y) => y.v - x.v); if (s.length) c.fact(`${what}: highest ${f(s[0].k)} ${fmt(s[0].v)}, lowest ${f(s[s.length - 1].k)} ${fmt(s[s.length - 1].v)}, ${s.length} shown`); c.fact('values: ' + a.slice(0, 24).map(r => `${f(r.k)}=${fmt(r.v)}`).join(', ')); };
export type { Ctx, Fields, Params, Meta, Line };
