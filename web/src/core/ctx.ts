import * as d3 from 'd3';
import type { Col, Def, Fields, Meta, Params } from './def';
import { pretty } from './def';
import { inkOn } from './color';
import type { Look } from './themes';

export const SERIF = '"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif', MONO = 'ui-monospace,"SF Mono",Menlo,Consolas,monospace';
export type Line = [string, string, string?];           // label, value, colour key
export interface Pick { col: string; op: string; value: any }
export interface Tipped { lines: Line[]; pick?: Pick | Pick[] }
type Sel = d3.Selection<any, any, any, any>;

let cv: CanvasRenderingContext2D | null = null;
export function measure(s: string, size: number, font = MONO, weight = 400) { cv ??= document.createElement('canvas').getContext('2d')!; cv.font = `${weight} ${size}px ${font}`; return cv.measureText(s).width; }

// ---- numbers and dates, written the way people read them
let exact = false;
/** Hover cards show the whole number; labels and axes shorten it. */
export const exactly = <V,>(f: () => V): V => { exact = true; try { return f(); } finally { exact = false; } };
export function fmt(v: any, digits?: number): string {
  if (v == null || (typeof v === 'number' && !isFinite(v))) return '—';
  if (typeof v !== 'number') return String(v);
  const a = Math.abs(v), s = v < 0 ? '−' : '';
  if (a >= 1e15) return s + a.toExponential(1);
  if (!exact && (a >= 1e6 || (a >= 1e4 && digits === undefined))) { const [d, u] = a >= 1e12 ? [1e12, 'T'] : a >= 1e9 ? [1e9, 'B'] : a >= 1e6 ? [1e6, 'M'] : [1e3, 'K']; return s + trim((a / d).toFixed(a / d >= 100 ? 0 : a / d >= 10 ? 1 : 2)) + u; }
  if (digits !== undefined) return s + a.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  if (a >= 1000) return s + Math.round(a).toLocaleString('en-US');
  if (a === 0) return '0';
  return s + trim(a >= 100 ? a.toFixed(1) : a >= 1 ? a.toFixed(2) : a >= 0.001 ? a.toPrecision(3) : a.toExponential(1));
}
const trim = (s: string) => (s.includes('.') && !s.includes('e') ? s.replace(/\.?0+$/, '') : s);
export const pct = (v: number, d = 0) => fmt(100 * v, v && Math.abs(v) < 0.01 && d === 0 ? 1 : d) + '%';
const u = d3.utcFormat;
export const DF: Record<string, (d: any) => string> = { minute: u('%b %-d, %H:%M'), hour: u('%b %-d, %H:%M'), day: u('%a %b %-d, %Y'), week: u('week of %b %-d, %Y'), month: u('%B %Y'), quarter: d => `Q${Math.floor(new Date(d).getUTCMonth() / 3) + 1} ${new Date(d).getUTCFullYear()}`, year: u('%Y') };
export const when = (ms: any, grain?: string | null) => (ms == null ? '—' : (DF[grain || ''] || ((ms % 864e5 === 0 ? DF.day : DF.hour)))(new Date(ms)));
export const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const hour = (h: number) => (h % 24 === 0 ? '12a' : h === 12 ? '12p' : (h % 12) + (h < 12 ? 'a' : 'p'));

export interface AxisOpt { label?: string; ticks?: number; fmt?: (v: any) => string; grid?: boolean; values?: any[]; line?: boolean; rotate?: boolean; at?: number; date?: boolean }

export class Ctx {
  svg: Sel; g: Sel; t: Look; mini: boolean; W: number; H: number; m = { l: 0, r: 0, t: 0, b: 0 }; k: number;
  facts: string[] = []; axes: Record<string, any> = {}; scales: { x?: any; y?: any } = {}; top = 0; uid = Math.random().toString(36).slice(2, 8);
  near: { pts: [number, number, Tipped][]; r: number } | null = null;         // nearest-point hover for dense charts
  brush: { x?: string; y?: string } = {};                                       // columns a drag across the plot narrows
  boxed: { x: number; y: number; w: number; h: number } | null = null;
  cross: { xs: number[]; at: (i: number) => { lines: Line[]; title: string; dots?: [number, string][] } } | null = null; // crosshair hover for lines
  constructor(public node: SVGSVGElement, public def: Def, public f: Fields, public p: Params, public meta: Meta, look: Look, w: number, h: number, mini = false) {
    this.W = w; this.H = h; this.t = look; this.mini = mini; this.k = mini ? 0.8 : p.text;
    node.innerHTML = ''; node.setAttribute('viewBox', `0 0 ${w} ${h}`); node.setAttribute('width', String(w)); node.setAttribute('height', String(h)); node.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    this.svg = d3.select(node) as any; this.g = this.svg.append('g');
  }
  get u() { return this.t.ui; }
  get main() { return this.t.cat[(this.p.tint || 1) - 1]; }
  get iw() { return Math.max(1, this.W - this.m.l - this.m.r); }
  get ih() { return Math.max(1, this.H - this.m.t - this.m.b); }
  get lw() { return this.mini ? Math.max(1, 1.3 * this.p.ink) : 2 * this.p.ink; }
  fs(n = 11) { return n * this.k; }
  /** Set the drawing area. Call after legend(). Sizes are for full size; small previews keep only a sliver. */
  plot(l = 52, b = 40, r = 18, t = 10) {
    const q = this.mini ? { l: 5, b: 5, r: 5, t: 5 } : { l: l * Math.sqrt(this.k) + (this.p.room || 0), b: b * Math.sqrt(this.k), r: r + (this.p.room || 0) / 2, t: t + this.top };
    this.m = { l: q.l, r: q.r, t: q.t, b: q.b }; this.g = this.svg.append('g').attr('transform', `translate(${q.l},${q.t})`); return this;
  }
  /** Room a set of labels needs on the left. */
  room(labels: any[], size = 11, max = 190) { return Math.min(max, 14 + Math.max(0, ...labels.map(s => measure(String(s), size)))); }
  text(x: number, y: number, s: any, o: { size?: number; fill?: string; anchor?: string; serif?: boolean; weight?: number; max?: number; rotate?: number; halo?: boolean; parent?: Sel; mid?: boolean } = {}) {
    if (this.mini && !o.serif) return null as any as Sel;
    const z = this.fs(o.size || 11), ff = o.serif ? SERIF : MONO; let str = String(s);
    if (o.max && measure(str, z, ff, o.weight) > o.max) { while (str.length > 1 && measure(str + '…', z, ff, o.weight) > o.max) str = str.slice(0, -1); str += '…'; }
    const e = (o.parent || this.g).append('text').attr('x', x).attr('y', y).attr('font-size', z).attr('font-family', ff).attr('fill', o.fill || this.u.mid).attr('text-anchor', o.anchor || 'start').attr('pointer-events', 'none').text(str);
    if (o.mid) e.attr('dy', '.35em'); if (o.weight) e.attr('font-weight', o.weight); if (o.rotate) e.attr('transform', `rotate(${o.rotate},${x},${y})`);
    if (o.halo) e.attr('paint-order', 'stroke').attr('stroke', this.u.card).attr('stroke-width', 3.5).attr('stroke-linejoin', 'round');
    return e as any as Sel;
  }
  line(x1: number, y1: number, x2: number, y2: number, stroke = this.u.rule, w = 1, dash?: string) { const l = this.g.append('line').attr('x1', x1).attr('x2', x2).attr('y1', y1).attr('y2', y2).attr('stroke', stroke).attr('stroke-width', w); if (dash) l.attr('stroke-dasharray', dash); return l as any as Sel; }
  /** A named reference line: average, limit, target. */
  ref(dir: 'h' | 'v', at: number, label: string, color = this.u.mid) {
    if (dir === 'h') this.line(0, at, this.iw, at, color, 1.4, '6 4'); else this.line(at, 0, at, this.ih, color, 1.4, '6 4');
    if (dir === 'h') this.text(this.iw - 2, at - 6, label, { anchor: 'end', size: 10.5, halo: true, weight: 600, fill: this.u.ink }); else this.text(at + (at > this.iw * .8 ? -5 : 5), 10, label, { size: 10.5, halo: true, fill: this.u.ink, anchor: at > this.iw * .8 ? 'end' : 'start' });
  }
  /** Attach a hover card, and what a click on this mark means. */
  tip<S extends Sel>(sel: S, fn: (d: any, i: number) => Line[], pick?: (d: any, i: number) => Pick | Pick[] | undefined): S {
    if (!this.mini) sel.each(function (this: any, d: any, i: number) { this.__tip = () => exactly(() => ({ lines: fn(d, i), pick: pick?.(d, i) })); }).attr('data-tip', 1);
    return sel;
  }
  fact(s: string) { this.facts.push(s); }
  // ---- colour
  /** Colour follows the thing, not its rank, so filtering never repaints what's left. */
  colorOf(col?: string | null, shown?: any[]) {
    const c: Col | undefined = col ? this.meta.cols[col] : undefined; let order: string[] = [];
    if (c?.type === 'category' && c.top) order = c.top.map(t => t[0]);
    const extra = [...new Set((shown || []).map(String))].filter(s => s !== 'Other' && s !== 'all' && !order.includes(s)); if (c?.type === 'number') extra.sort((a, b) => +a - +b);
    order = [...order, ...extra]; const off = (this.p.tint || 1) - 1, vis = shown ? new Set(shown.map(String)) : null;
    // with more than 8 things, the ones actually on screen get the colours
    const use = order.length > 8 && vis ? order.filter(o => vis.has(o)) : order;
    return (v: any) => { const i = use.indexOf(String(v)); return String(v) === 'all' ? this.main : i < 0 || i > 7 ? this.u.dim : this.t.cat[(i + off) % 8]; };
  }
  legend(items: [string, string][], o: { shape?: 'box' | 'line' | 'dot' | 'ring' } = {}) {
    if (this.mini || !this.p.legend || items.length < 2) return; const z = this.fs(11), h = z * 1.7; let x = 0, y = this.top + z;
    const g = this.svg.append('g').attr('transform', 'translate(2,4)');
    for (const [name, col] of items.slice(0, 24)) { const s = name.length > 28 ? name.slice(0, 27) + '…' : name, w = measure(s, z) + z * 2.6; if (x && x + w > this.W - 8) { x = 0; y += h; }
      if (o.shape === 'line') g.append('line').attr('x1', x).attr('x2', x + z * 1.2).attr('y1', y - z * .35).attr('y2', y - z * .35).attr('stroke', col).attr('stroke-width', 2.5);
      else if (o.shape === 'ring') g.append('circle').attr('cx', x + z * .5).attr('cy', y - z * .35).attr('r', z * .4).attr('fill', 'none').attr('stroke', col).attr('stroke-width', 2);
      else if (o.shape === 'dot') g.append('circle').attr('cx', x + z * .5).attr('cy', y - z * .35).attr('r', z * .42).attr('fill', col);
      else g.append('rect').attr('x', x).attr('y', y - z * .85).attr('width', z).attr('height', z).attr('rx', 2).attr('fill', col);
      g.append('text').attr('x', x + z * 1.55).attr('y', y).attr('font-size', z).attr('font-family', MONO).attr('fill', this.u.mid).text(s); x += w; }
    this.top = y + z * .9;
  }
  /** A colour bar that says what dark and light mean. */
  ramp(lo: number, hi: number, label: string, color: (t: number) => string, f: (v: number) => string = fmt, mid?: string) {
    if (this.mini || !this.p.legend) return; const z = this.fs(10.5); let w = 130 * this.k; const id = 'r' + this.uid + Math.round(this.top), g = this.svg.append('g').attr('transform', `translate(2,${this.top + 4})`);
    const gr = this.svg.append('defs').append('linearGradient').attr('id', id); d3.range(0, 1.01, .125).forEach(t => gr.append('stop').attr('offset', t).attr('stop-color', color(t)));
    const put = (x: number, s: string, a = 'start', fill = this.u.mid) => g.append('text').attr('x', x).attr('y', z).attr('font-size', z).attr('font-family', MONO).attr('fill', fill).attr('text-anchor', a).text(s);
    const a = f(lo), hiT = f(hi) + (mid ? `   ${mid}` : ''), rest = measure(a, z) + measure(hiT, z) + 30; while (label.length > 4 && measure(label, z) + rest + 40 > this.W) label = label.slice(0, -2).trimEnd() + '…'; w = Math.max(24, Math.min(w, this.W - measure(label, z) - rest)); const x0 = measure(label, z) + 12, x1 = x0 + measure(a, z) + 7; put(0, label); put(x0, a, 'start', this.u.ink); g.append('rect').attr('x', x1).attr('y', z * .12).attr('width', w).attr('height', z * .85).attr('rx', 2).attr('fill', `url(#${id})`); put(x1 + w + 7, f(hi) + (mid ? `   ${mid}` : ''), 'start', this.u.ink);
    this.top += z * 2.1;
  }
  /** Which column an axis measures directly, if it does. Totals and averages don't count. */
  private raw(o: AxisOpt) { const vs = Object.values(this.f).flat().filter(Boolean) as string[]; return o.date ? vs.find(v => this.meta.cols[v]?.type === 'date') : o.label ? vs.find(v => this.meta.cols[v]?.type === 'number' && pretty(v) === o.label) : undefined; }
  /** How far a piece moves when the chart is exploded: everything by the slider, one by name. */
  out(name: any, full: number) { const a = String(this.p.pull || '').toLowerCase().split(',').map(s => s.trim()).filter(Boolean); return full * ((this.p.explode || 0) + (a.includes(String(name).toLowerCase()) ? .3 : 0)); }
  // ---- scales and axes
  linear(dom: [number, number], range: [number, number], nice = true) { let [a, b] = dom; if (!isFinite(a) || !isFinite(b)) [a, b] = [0, 1]; if (a === b) { const d = Math.abs(a) || 1; a -= d * .5; b += d * .5; } const s = d3.scaleLinear().domain([a, b]).range(range); return nice && !this.mini ? s.nice(6) : s; }
  time(dom: [number, number], range: [number, number]) { return d3.scaleUtc().domain(dom[0] === dom[1] ? [dom[0] - 864e5, dom[1] + 864e5] : dom).range(range); }
  xAxis(s: any, o: AxisOpt = {}) {
    this.scales.x = s; this.axes.x = { label: o.label, domain: s.domain?.() }; if (!s.bandwidth && s.invert) this.brush.x = this.raw(o); const y = o.at ?? this.ih; if (o.line !== false) this.line(0, y, this.iw, y, this.u.line, 1); if (this.mini) return;
    const z = this.fs(11);
    if (s.bandwidth) {
      const d: any[] = s.domain(), f = o.fmt || ((v: any) => String(v)), bw = s.step(), long = Math.max(...d.map(v => measure(f(v), z)), 0), tilt = long > bw - 6 && d.length <= 60 && typeof d[0] === 'string' && !o.fmt, every = tilt ? Math.ceil((z * 1.25) / bw) : Math.ceil((Math.min(long, 120) + 8) / bw);
      d.forEach((v, i) => { if (i % every) return; const x = s(v) + s.bandwidth() / 2; if (tilt) this.text(x + 3, y + z * 1.2, f(v), { anchor: 'end', rotate: -38, max: 120 * this.k }); else this.text(x, y + z * 1.6, f(v), { anchor: 'middle', max: bw * every - 4 }); });
    } else {
      const n = o.ticks || Math.max(2, Math.floor(this.iw / (86 * this.k))), tk: any[] = o.values || s.ticks(n), tf = o.fmt || (o.date || s.tickFormat?.(1)?.('') === 'NaN' ? null : axisFmt(tk)) || utcTick(tk); let last = -1e9;
      tk.forEach(v => { const x = s(v); if (x < -1 || x > this.iw + 1) return; if (o.grid && this.p.grid) this.line(x, 0, x, this.ih, this.u.rule, .8); const str = tf(v), w = measure(str, z); const an = x + w / 2 > this.iw + this.m.r - 2 ? 'end' : x - w / 2 < -this.m.l + 2 ? 'start' : 'middle', x0 = an === 'end' ? x - w : an === 'start' ? x : x - w / 2; if (x0 < last + 6) return; last = x0 + w; this.text(x, y + z * 1.6, str, { anchor: an }); });
    }
    if (o.label && this.p.axes) this.text(this.iw, this.ih + this.m.b - 5, o.label, { anchor: 'end', size: 10.5, fill: this.u.ink });
  }
  yAxis(s: any, o: AxisOpt = {}) {
    this.scales.y = s; this.axes.y = { label: o.label, domain: s.domain?.() }; if (!s.bandwidth && s.invert) this.brush.y = this.raw(o); const z = this.fs(11);
    if (s.bandwidth) { const d: any[] = s.domain(), every = Math.ceil((z * 1.15) / s.step()); if (!this.mini) d.forEach((v, i) => { if (i % every === 0) this.text(-8, s(v) + s.bandwidth() / 2, (o.fmt || String)(v), { anchor: 'end', mid: true, max: this.m.l - 12, fill: this.u.ink }); }); return; }
    const tk: any[] = o.values || s.ticks(this.mini ? 3 : o.ticks || Math.max(2, Math.floor(this.ih / (46 * this.k)))), tf = o.fmt || axisFmt(tk);
    tk.forEach(v => { const y = s(v); if (y < -1 || y > this.ih + 1) return; if (o.grid !== false && this.p.grid) this.line(0, y, this.iw, y, this.u.rule, this.mini ? .6 : .9); this.text(-8, y, tf(v), { anchor: 'end', mid: true }); });
    if (o.label && this.p.axes) this.text(-this.m.l + 2, -this.m.t + this.top - 8, o.label, { size: 10.5, fill: this.u.ink });
  }
  /** Space above the plot for the y-axis name. */
  head() { if (!this.mini && this.p.axes) this.top += this.fs(10.5) + 9; return this; }
  // ---- marks
  bar(x: number, y: number, w: number, h: number, fill: string, dir: 'up' | 'down' | 'right' | 'left' = 'up', parent = this.g, r0?: number) {
    const r = Math.min(r0 ?? (this.p.round ?? 3) * (this.mini ? .5 : 1), w / 2, h / 2); w = Math.max(0, w); h = Math.max(0, h);
    const q = (a: number, b: number, c: number, d: number) => `M${x + a},${y}H${x + w - b}${b ? `Q${x + w},${y} ${x + w},${y + b}` : ''}V${y + h - c}${c ? `Q${x + w},${y + h} ${x + w - c},${y + h}` : ''}H${x + d}${d ? `Q${x},${y + h} ${x},${y + h - d}` : ''}V${y + a}${a ? `Q${x},${y} ${x + a},${y}` : ''}Z`;
    return parent.append('path').attr('d', dir === 'up' ? q(r, r, 0, 0) : dir === 'down' ? q(0, 0, r, r) : dir === 'right' ? q(0, r, r, 0) : q(r, 0, 0, r)).attr('fill', fill).attr('opacity', this.p.fade) as any as Sel;
  }
  /** Many points: painted on a canvas and placed in the drawing as one picture, so exports and Claude's view stay exact. */
  dots(pts: { x: number; y: number; r: number; c: string; tip?: Tipped; ring?: boolean }[], alpha: number) {
    if (pts.length <= (this.mini ? 400 : 1500)) {
      const s = this.g.append('g').selectAll('circle').data(pts).join('circle').attr('cx', d => d.x).attr('cy', d => d.y).attr('r', d => d.r).attr('fill', d => (d.ring ? 'none' : d.c)).attr('opacity', alpha) as any as Sel;
      s.filter((d: any) => d.ring).attr('stroke', (d: any) => d.c).attr('stroke-width', 1.8); if (pts.length < 300 && !this.mini) s.filter((d: any) => !d.ring && d.r > 3).attr('stroke', this.u.card).attr('stroke-width', 1);
    } else this.raster(g => { for (const d of pts) { g.globalAlpha = alpha; g.beginPath(); g.arc(d.x, d.y, d.r, 0, 6.2832); if (d.ring) { g.strokeStyle = d.c; g.lineWidth = 1.8; g.stroke(); } else { g.fillStyle = d.c; g.fill(); } } });
    if (!this.mini) this.near = { pts: pts.filter(p => p.tip).map(p => [p.x, p.y, p.tip!]), r: 26 };
  }
  raster(paint: (g: CanvasRenderingContext2D) => void) {
    const s = this.mini ? 1 : 2, pad = 8, c = document.createElement('canvas'); c.width = (this.iw + pad * 2) * s; c.height = (this.ih + pad * 2) * s; const g = c.getContext('2d')!; g.scale(s, s); g.translate(pad, pad); paint(g);
    this.g.append('image').attr('x', -pad).attr('y', -pad).attr('width', this.iw + pad * 2).attr('height', this.ih + pad * 2).attr('href', c.toDataURL()).attr('pointer-events', 'none');
  }
  inkOn = inkOn;
  /** Names at the right-hand ends of lines, pushed apart so they don't collide. Returns false if there are too many. */
  ends(items: { y: number; name: string; color: string }[], x = this.iw) {
    if (this.mini || !this.p.labels) return; const z = this.fs(11) * 1.25, a = [...items].sort((p, q) => p.y - q.y).map(d => ({ ...d, at: d.y }));
    for (let k = 0; k < 40; k++) for (let i = 1; i < a.length; i++) { const o = a[i - 1].at + z - a[i].at; if (o > 0) { a[i - 1].at -= o / 2; a[i].at += o / 2; } }
    a.forEach(d => { if (Math.abs(d.at - d.y) > 4) this.line(x + 2, d.y, x + 10, d.at, this.u.line, 1); this.g.append('circle').attr('cx', x + 12).attr('cy', d.at).attr('r', 3).attr('fill', d.color); this.text(x + 19, d.at, d.name, { mid: true, fill: this.u.ink, max: this.m.r - 22 }); });
  }
  empty(msg: string) { if (this.mini) { this.line(this.W / 2 - 12, this.H / 2, this.W / 2 + 12, this.H / 2, this.u.rule, 2); return; } this.g = this.svg.append('g'); const words = msg.split(' '), lines: string[] = []; let cur = ''; for (const w of words) { if (measure(cur + ' ' + w, this.fs(19), SERIF) > this.W * .7) { lines.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w; } lines.push(cur); lines.forEach((l, i) => this.text(this.W / 2, this.H / 2 + (i - (lines.length - 1) / 2) * this.fs(26), l, { anchor: 'middle', serif: true, size: 19, fill: this.u.mid })); }
}
export function axisFmt(tk: number[]) { const st = tk.length > 1 ? Math.abs(tk[1] - tk[0]) : 1, mx = Math.max(...tk.map(Math.abs), 0); if (mx >= 1e4) { const [q, n] = mx >= 1e12 ? [1e12, 'T'] : mx >= 1e9 ? [1e9, 'B'] : mx >= 1e6 ? [1e6, 'M'] : [1e3, 'K'], k = Math.min(3, Math.max(0, Math.ceil(-Math.log10(st / q) - 1e-9))); return (v: number) => (+v ? fmt(+v / q, k).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') + n : '0'); } const d = st >= 1 && tk.every(t => Number.isInteger(+t)) ? 0 : Math.min(6, Math.max(0, Math.ceil(-Math.log10(st) + (String(+(st / 10 ** Math.floor(Math.log10(st))).toFixed(6)).length > 1 ? 1 : 0)))); return (v: number) => fmt(+v, d); }
export function utcTick(tk: any[]) { const sp = tk.length > 1 ? +tk[1] - +tk[0] : 864e5; const f = sp < 36e5 ? u('%H:%M') : sp < 864e5 ? u('%-I%p') : sp < 20e8 ? u('%b %-d') : sp < 31e9 ? u('%b') : u('%Y'); let y = -1; return (v: any) => { const d = new Date(+v); if (sp < 864e5 && d.getUTCHours() === 0 && d.getUTCMinutes() === 0) return u('%b %-d')(d); const s = f(d).replace('AM', 'a').replace('PM', 'p'), yy = d.getUTCFullYear(); if (sp >= 864e5 && sp < 31e9 && yy !== y) { const first = y === -1; y = yy; return s + (first || d.getUTCMonth() === 0 || sp < 20e8 ? ` ’${String(yy).slice(2)}` : ''); } return s; }; }
export const label = (f: Fields, k: string) => (f[k] ? pretty(f[k]) : '');
export const filterText = (f: any): string => (f.op === 'between' && Math.abs(f.value?.[0]) > 1e11 && f.value[0] % 864e5 === 0 && f.value[1] - f.value[0] === 864e5 - 1 ? `${String(f.col).replace(/_/g, ' ')} is ${when(f.value[0])}` : words(f));
const words = (f: any) => `${String(f.col).replace(/_/g, ' ')} ${({ '=': 'is', '!=': 'is not', '>': 'over', '<': 'under', '>=': 'at least', '<=': 'at most', between: 'from', contains: 'contains', missing: 'is missing', present: 'is filled in', in: 'is one of', 'not in': 'is not one of' } as any)[f.op] || f.op} ${f.value == null ? '' : Array.isArray(f.value) ? f.value.map((v: any) => (typeof v === 'number' ? (Math.abs(v) > 1e11 ? when(v - (v % 864e5 === 864e5 - 1 ? 864e5 - 1 : 0)) : +v.toPrecision(5)) : v)).join(f.op === 'between' ? ' to ' : ', ') : typeof f.value === 'number' && Math.abs(f.value) > 1e11 ? new Date(f.value).toISOString().slice(0, 10) : f.value}`.trim();
