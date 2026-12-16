import type { Ctx } from './ctx';
export type ColType = 'number' | 'date' | 'category' | 'text';
export interface Col { name: string; type: ColType; distinct: number; nulls: number; min?: number; max?: number; mean?: number; sd?: number; q25?: number; median?: number; q75?: number; whole?: boolean; groupable?: boolean; clock?: boolean; geo?: string; top?: [string, number][]; spark?: number[]; bool?: boolean; id?: boolean }
export interface Role { key: string; label: string; accept: ColType[]; optional?: boolean; auto?: boolean; multi?: boolean; min?: number; max?: number; take?: number; geo?: string; binary?: boolean; names?: string[]; strict?: boolean; signed?: boolean; odds?: boolean; clock?: boolean; measure?: boolean; second?: boolean; ids?: boolean; reuse?: boolean }
export interface Param { key: string; label: string; type: 'range' | 'select' | 'toggle' | 'text'; min?: number; max?: number; step?: number; def: any; options?: any[]; main?: boolean; unit?: string }
export type Req = { kind: string;[k: string]: any };
export type Fields = Record<string, any>; export type Params = Record<string, any>;
export interface Meta { cols: Record<string, Col>; rows: number; ds: string; name: string }
export interface Def {
  id: string; name: string; family: Family; blurb: string; roles: Role[]; params: Param[]; weight?: number; min_rows?: number;
  aspect?: number; // height / width
  title?: (f: Fields) => string; // when the column names alone make a poor title
  atlas?: string[]; // map outlines it draws on
  frame(f: Fields, p: Params, m: Meta): Record<string, Req>;
  draw(c: Ctx, d: Record<string, any>, f: Fields, p: Params): void;
}
export type Family = 'Compare' | 'Time' | 'Spread' | 'Relationship' | 'Parts' | 'Flow' | 'Maps' | '3D' | 'Pattern' | 'Numbers';
export const FAMILIES: Family[] = ['Compare', 'Time', 'Spread', 'Relationship', 'Parts', 'Flow', 'Maps', '3D', 'Pattern', 'Numbers'];

// ---- roles
type RO = Partial<Role>;
export const num = (key: string, label: string, o: RO = {}): Role => ({ key, label, accept: ['number'], ...o });
export const cat = (key: string, label: string, o: RO = {}): Role => ({ key, label, accept: ['category'], ...o });
export const date = (key: string, label = 'Date', o: RO = {}): Role => ({ key, label, accept: ['date'], ...o });
export const any = (key: string, label: string, o: RO = {}): Role => ({ key, label, accept: ['category', 'number', 'date'], ...o });
// ---- controls
export const X = (key: string, label: string, def = '', main = true): Param => ({ key, label, type: 'text', def, main });
export const R = (key: string, label: string, min: number, max: number, step: number, def: number, main = true, unit = ''): Param => ({ key, label, type: 'range', min, max, step, def, main, unit });
export const S = (key: string, label: string, options: any[], def: any, main = true): Param => ({ key, label, type: 'select', options, def, main });
export const T = (key: string, label: string, def: boolean, main = true): Param => ({ key, label, type: 'toggle', def, main });
export const AGG = S('agg', 'Summarize by', ['auto', 'sum', 'mean', 'median', 'count', 'min', 'max', 'sd', 'p10', 'p90'], 'auto');
export const GRAIN = S('grain', 'Time step', ['auto', 'minute', 'hour', 'day', 'week', 'month', 'quarter', 'year'], 'auto');
/** Pull the pieces apart, and slide one out by name. */
export const BOOM = [R('explode', 'Explode', 0, 1, .02, 0), X('pull', 'Slide out (a name)', '', false)];
export const SORT = S('sort', 'Order', ['biggest first', 'smallest first', 'by name'], 'biggest first');
export const top = (def = 16, max = 60) => R('top', 'How many', 2, max, 1, def);
export const sortKey = (s: string) => ({ 'biggest first': 'value', 'smallest first': 'value up', 'by name': 'key' })[s] || 'value';

/** Controls every chart has. */
export const SHARED: Param[] = [
  R('tall', 'Height', 0.25, 1.4, 0.01, 0, false), R('text', 'Text size', 0.7, 1.8, 0.05, 1, false), R('ink', 'Line weight', 0.3, 3, 0.1, 1, false), R('fade', 'Solidness', 0.1, 1, 0.05, 1, false),
  R('tint', 'Main colour', 1, 8, 1, 1, false), T('grid', 'Gridlines', true, false), T('legend', 'Colour key', true, false), T('labels', 'Value labels', true, false), T('axes', 'Axis names', true, false), R('room', 'Side space', 0, 160, 2, 0, false, 'px'),
];

/** Which summary to use when nobody chose: add up things that add up, average everything else. The axis always says which. */
export function aggOf(p: Params, col?: Col): string {
  if (!col) return 'count';
  if (p.agg && p.agg !== 'auto') return p.agg;
  return /(^|[_\s])(revenue|sales|units?|count|amount|volume|visitors|visits|profit|pnl|quantity|qty|total|cost|spend|orders?|goals|points|shots|hits|saves|clicks|views|sold|deaths|cases|population|contracts)($|[_\s])/i.test(col.name) ? 'sum' : 'mean';
}
export const AGGWORD: Record<string, string> = { sum: 'total', mean: 'average', median: 'median', count: 'rows', min: 'lowest', max: 'highest', sd: 'spread (SD) of', p10: '10th percentile', p90: '90th percentile' };
export const measure = (p: Params, col?: Col) => { const a = aggOf(p, col); return a === 'count' ? 'number of rows' : `${AGGWORD[a] || a} ${pretty(col!.name)}`; };
export const pretty = (s: string) => String(s).replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2');
export const val = (p: Params, name?: string, m?: Meta) => { const c = name ? m!.cols[name] : undefined, a = aggOf(p, c); return a === 'count' ? { agg: 'count' } : { col: name, agg: a }; };
export function fill(def: Def, p: Params): Params { const o: Params = {}; for (const q of [...def.params, ...SHARED]) o[q.key] = q.def; return { ...o, ...p }; }
export const recs = (f: any): any[] => { if (!f?.cols) return []; const ks = Object.keys(f.cols); return Array.from({ length: f.n }, (_, i) => { const o: any = {}; for (const k of ks) o[k] = f.cols[k][i]; return o; }); };
