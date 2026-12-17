import { byId, charts } from '../charts';
import { fill, type Def, type Params } from '../core/def';
import { forget, framesFor, metaOf, type Chart } from '../core/render';
import { buildLook, type Look, type LookChoice } from '../core/themes';

export interface Dataset { id: string; name: string; rows: number; columns: any[]; sampled?: number; order: number;[k: string]: any }
export interface State { charts: Record<string, Chart>; open: string | null; view: 'sheet' | 'chart' | 'board' | 'findings'; ds: string | null; board: { chart: string; w: number; h: number; text?: string }[]; board_title: string; board_note: string; filter: any[]; filter_from?: string; look: LookChoice; findings: any; hunt: any; rev: number; datasets: Dataset[]; activity: { who: string; text: string; at: number }[]; can_undo: boolean; can_redo: boolean }
const quiet = new URLSearchParams(location.search).has('quiet');

class App {
  s = $state.raw<State | null>(null);
  drafts = $state<Record<string, Params>>({});           // slider positions not yet confirmed by the server
  fits = $state.raw<Record<string, { fits: any[]; misses: any[] }>>({});
  toast = $state<{ text: string; bad?: boolean } | null>(null);
  busy = $state(''); browsing = $state(false); combining = $state(false); colours = $state(false); command = $state(false); exporting = $state(false); sharing = $state<'' | 'chart' | 'board'>('');
  offline = $state(false); ready = $state(false); all = $state(false); family = $state(''); claude = $state(0);
  look: Look = $derived(buildLook(this.s?.look ?? { ui: 'paper', chart: 'ledger', mode: 'light', custom: null }));
  ds = $derived(this.s?.datasets.find(d => d.id === this.s!.ds) ?? null);
  chart = $derived(this.s?.open ? this.s.charts[this.s.open] ?? null : null);

  async post(path: string, body: any): Promise<any> {
    const r = await fetch('/api/' + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }), j = await r.json().catch(() => ({ error: 'Chart-MCP gave an answer that couldn’t be read.' }));
    if (!r.ok || j?.error) throw Error(j?.error || 'That didn’t work.'); return j;
  }
  async act(body: any): Promise<any> { try { const r = await this.post('act', body); await this.pull(); return r; } catch (e: any) { this.say(e.message === 'Failed to fetch' ? 'Chart-MCP isn’t running.' : e.message, true); return null; } }
  #t: any; say(text: string, bad = false) { this.toast = { text, bad }; clearTimeout(this.#t); this.#t = setTimeout(() => (this.toast = null), bad ? 7000 : 3200); }
  #pulling: Promise<void> | null = null; #again = false;
  pull(): Promise<void> {
    if (this.#pulling) { this.#again = true; return this.#pulling; }
    this.#pulling = (async () => { do { this.#again = false; const s = await (await fetch('/api/state')).json(); if (this.s && s.rev < this.s.rev) forget(); const gone = this.s && this.s.datasets.some(d => !s.datasets.some((q: Dataset) => q.id === d.id)); if (gone) forget(); const a = s.activity[s.activity.length - 1], b = this.s?.activity[this.s.activity.length - 1]; if (a && a.who === 'Claude' && this.s && a.at !== b?.at) this.claude = Date.now(); this.s = s; this.settle(); } while (this.#again); })().finally(() => { this.#pulling = null; });
    return this.#pulling;
  }
  listen() { if (quiet) return; const es = new EventSource('/api/events'); let build = ''; es.addEventListener('hello', e => { const b = JSON.parse((e as MessageEvent).data).build; if (build && b !== build) location.reload(); build = b; }); es.addEventListener('state', () => { this.offline = false; this.pull(); }); es.addEventListener('busy', e => { this.busy = JSON.parse((e as MessageEvent).data).text; }); es.addEventListener('capture', async e => { const want = JSON.parse((e as MessageEvent).data); let out: any; try { out = await (window as any).chartCapture(want); } catch (x: any) { out = { error: x.message }; } this.post('captured', { id: want.id, ...out }).catch(() => { }); }); es.onerror = () => { this.offline = true; }; }

  // ---- charts
  def(c: Chart): Def { return byId[c.type]; }
  /** A chart as it should look right now, including sliders still being dragged. */
  live(c: Chart): Chart { const d = this.drafts[c.id], m = this.moving[c.id]; return d || m ? { ...c, params: { ...c.params, ...d, ...m } } : c; }
  moving = $state<Record<string, Params>>({});           // controls being animated; only the last frame is saved
  #runs: Record<string, number> = {};
  /** Slide one control from where it is to somewhere else, so people see what changes. */
  glide(c: Chart, key: string, to: number, ms = 520, steady = false): Promise<void> {
    cancelAnimationFrame(this.#runs[c.id]); const p = this.def(c).params.find(q => q.key === key)!, from = +(this.live(c).params[key] ?? p.def);
    if (matchMedia('(prefers-reduced-motion: reduce)').matches && !steady) { this.set(c, { [key]: to }); return Promise.resolve(); }
    return new Promise(ok => { const t0 = performance.now(), f = (t: number) => { const u = Math.min(1, (t - t0) / ms), e = steady ? u : 1 - (1 - u) ** 3; if (u < 1) { this.moving[c.id] = { [key]: from + (to - from) * e }; this.#runs[c.id] = requestAnimationFrame(f); } else { this.set(c, { [key]: to }); delete this.moving[c.id]; ok(); } }; this.#runs[c.id] = requestAnimationFrame(f); });
  }
  stop(c: Chart) { cancelAnimationFrame(this.#runs[c.id]); const m = this.moving[c.id]; if (m) { this.set(c, Object.fromEntries(Object.entries(m).map(([k, v]) => [k, +(+v).toFixed(3)]))); delete this.moving[c.id]; } }
  async ways(c: Chart, into: any[]): Promise<any[]> { try { return (await this.post('ways', { chart: c.id, into })).ways; } catch { return []; } }
  set(c: Chart, p: Params) { this.drafts[c.id] = { ...this.drafts[c.id], ...p }; this.push(c.id); }
  #timers: Record<string, any> = {}; #flying: Record<string, boolean> = {};
  push(id: string) { if (this.#timers[id] || this.#flying[id]) return; this.#timers[id] = setTimeout(async () => { delete this.#timers[id]; const p = { ...this.drafts[id] }; if (!Object.keys(p).length) return; this.#flying[id] = true; await this.act({ do: 'tweak', chart: id, params: p }); this.#flying[id] = false; this.settle(); if (this.drafts[id]) this.push(id); }, 140); }
  /** Drop drafts the server now agrees with. */
  settle() { for (const id of Object.keys(this.drafts)) { const c = this.s?.charts[id]; if (!c) { delete this.drafts[id]; continue; } const p = fill(this.def(c), c.params), left = Object.entries(this.drafts[id]).filter(([k, v]) => p[k] !== v); if (!left.length) delete this.drafts[id]; } }
  async suggest(id: string) { if (this.fits[id]) return; try { const r = await this.post('suggest', { ds: id }); this.fits = { ...this.fits, [id]: r }; } catch (e: any) { this.say(e.message, true); } }
  temp(type: string, fields: any, ds: string): Chart { return { id: 'temp', type, ds, fields, params: {}, title: '', note: '', marks: [], filter: [] }; }
  data(c: Chart, extra: any[] = []) { const d = this.s!.datasets.find(x => x.id === c.ds); if (!d) throw Error('That data is closed.'); const m = metaOf(d); return framesFor(c, m, extra).then(data => ({ data, meta: m, ds: d })); }
  /** What other charts of this data show once something is clicked on the board. */
  linked(c: Chart) { const s = this.s!; return s.filter.length && s.ds === c.ds && s.filter_from !== c.id ? s.filter : []; }
  make(type: string, fields: any = undefined, more: any = {}) { return this.act({ do: 'make', type, ds: this.s!.ds, fields, ...more }); }
  async find(target?: string) { this.busy = 'Looking for patterns'; try { await this.post('find', { ds: this.s!.ds, target }); await this.pull(); } catch (e: any) { this.say(e.message, true); } this.busy = ''; }
}
export const app = new App();
export { byId, charts, quiet };
export const size = (n: number) => (n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB' : n >= 1e3 ? Math.round(n / 1e3) + ' KB' : n + ' B');
export { filterText } from '../core/ctx';
