<script lang="ts">
  import { app, byId, filterText } from '../lib/app.svelte'; import { caveats, titleOf, type Chart } from '../core/render'; import { fmt, when, type Pick } from '../core/ctx'; import { pretty } from '../core/def';
  import * as cap from '../lib/capture'; import Plot from './Plot.svelte'; import Thumb from './Thumb.svelte';
  let { chart }: { chart: Chart } = $props(); let done = $state.raw<any>(null), ask = $state.raw<any>(null), rows = $state(false), editing = $state(false);
  const def = $derived(app.def(chart)), meta = $derived(done?.meta), title = $derived(meta ? titleOf(chart, meta) : def.name), notes = $derived(done ? caveats(done.data, done.ds, chart.filter) : []), pinned = $derived(app.s!.board.some(b => b.chart === chart.id)), tab = $derived(rows && done ? cap.table(done.data, done.meta) : null);
  $effect(() => { app.suggest(chart.ds); }); $effect(() => { chart.id; ask = null; rows = false; done = null; });
  const others = $derived.by(() => { const f = app.fits[chart.ds]?.fits ?? [], mine = new Set(Object.values(chart.fields).flat()); return f.filter(q => q.type !== chart.type).map(q => ({ ...q, s: Object.values(q.fields).flat().filter(v => mine.has(v)).length * 1.5 + (byId[q.type].family === def.family ? 2 : 0) + q.score * .4 })).sort((a, b) => b.s - a.s).slice(0, 12); });
  const keep = (p: Pick[], not = false) => { app.act({ do: 'tweak', chart: chart.id, filter: [...(chart.filter || []), ...p.map(q => ({ ...q, op: not ? '!=' : q.op }))] }); ask = null; };
  const name = () => title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'chart';
  const save = (data: string | Blob, ext: string, type: string) => { const b = typeof data === 'string' ? new Blob([data], { type }) : data, a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = `${name()}.${ext}`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); app.exporting = false; app.say(`Saved ${a.download} to your downloads`); };
  async function out(k: string) { try { if (k === 'csv') return save(cap.csv(cap.table(done.data, done.meta)), 'csv', 'text/csv'); if (k === 'html') return save(await cap.page(chart), 'html', 'text/html'); const r = await cap.drawing(chart); if (k === 'svg') return save(cap.text(r.svg), 'svg', 'image/svg+xml'); const p = await cap.png(r.svg, r.w, r.h, 2), b = await (async () => { const s = atob(p.split(',')[1]), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return new Blob([u], { type: 'image/png' }); })(); if (k === 'copy') { await navigator.clipboard.write([new ClipboardItem({ 'image/png': b })]); app.exporting = false; app.say('Picture copied'); } else save(b, 'png', 'image/png'); } catch (e: any) { app.say(e.message, true); } }
  const cell = (v: any, c: string) => (typeof v === 'number' ? (Math.abs(v) > 1e11 && /^(g0|x|fx|.*(date|time).*)$/i.test(c) ? when(v) : fmt(v)) : v ?? '');
</script>
<article>
  <header>
    {#if editing}<input class="ti" {@attach (n: HTMLInputElement) => { n.focus(); n.select(); }} value={chart.title || title} aria-label="Title" onblur={e => { editing = false; const v = e.currentTarget.value.trim(); if (v !== title) app.act({ do: 'tweak', chart: chart.id, title: v }); }} onkeydown={e => e.key === 'Enter' && e.currentTarget.blur()} />
    {:else}<h1><button onclick={() => (editing = true)} title="Rename">{title}</button></h1>{/if}
    <p>{def.name}. {def.blurb}</p>
  </header>
  <div class="bar">
    <button class="btn" class:on={pinned} onclick={() => app.act({ do: pinned ? 'unpin' : 'pin', chart: chart.id })}>{pinned ? 'On the board' : 'Add to board'}</button>
    <button class="btn" onclick={() => app.act({ do: 'copy', chart: chart.id })}>Duplicate</button>
    <button class="btn" class:on={rows} onclick={() => (rows = !rows)}>Numbers</button>
    <div class="ex"><button class="btn" class:on={app.exporting} aria-expanded={app.exporting} onclick={() => (app.exporting = !app.exporting)}>Export</button>{#if app.exporting}<div class="float menu">{#each [['copy', 'Copy picture'], ['png', 'Picture (PNG)'], ['svg', 'Drawing (SVG)'], ['csv', 'Numbers (CSV)'], ['html', 'Web page that stands alone']] as [k, n]}<button onclick={() => out(k)}>{n}</button>{/each}</div>{/if}</div>
    <button class="quiet" onclick={() => app.act({ do: 'delete', chart: chart.id })}>Remove</button>
    <div class="fl">{#each chart.filter || [] as f, i}<button class="chip" title="Stop filtering" onclick={() => app.act({ do: 'tweak', chart: chart.id, filter: chart.filter.filter((_, j) => j !== i) })}>{filterText(f)} ×</button>{/each}</div>
  </div>
  <div class="plot">
    <Plot {chart} ondone={r => (done = r)} onpick={(p, l, e) => (ask = { p, x: (e as any).layerX, t: p.map(filterText).join(' and ') })} />
    {#if ask}<div class="float ask"><span>{ask.t}</span><button class="btn" onclick={() => keep(ask.p)}>Keep only this</button>{#if ask.p.length === 1 && ask.p[0].op === '='}<button class="btn" onclick={() => keep(ask.p, true)}>Leave it out</button>{/if}<button class="quiet" onclick={() => (ask = null)}>Cancel</button></div>{/if}
  </div>
  {#if chart.note}<p class="note">{chart.note}</p>{/if}
  {#if notes.length}<p class="cap">{notes.join('. ')}.</p>{/if}
  {#if tab}<div class="tab scroll"><table><thead><tr>{#each tab.cols as c}<th>{pretty(c)}</th>{/each}</tr></thead><tbody>{#each tab.rows.slice(0, 300) as r}<tr>{#each r as v, i}<td class:n={typeof v === 'number'}>{cell(v, tab.cols[i])}</td>{/each}</tr>{/each}</tbody></table></div>{#if tab.rows.length > 300}<p class="cap">First 300 of {fmt(tab.rows.length)}. Export the CSV for all of them.</p>{/if}{/if}
  {#if others.length}<section><h2>Same columns, drawn another way</h2><div class="strip scroll">{#each others as o (chart.id + o.type)}<button title={byId[o.type].blurb} onclick={() => app.act({ do: 'tweak', chart: chart.id, type: o.type })}><Thumb type={o.type} fields={o.fields} ds={chart.ds} /><span>{byId[o.type].name}</span></button>{/each}</div></section>{/if}
</article>
<style>
  article{padding:28px 32px 48px;max-width:1500px;margin:0 auto}h1{font-size:34px;overflow-wrap:anywhere}h1 button{font:inherit;letter-spacing:inherit}h1 button:hover{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:6px;text-decoration-color:var(--line)}.ti{font:500 34px/1.15 var(--serif);padding:0;border:0;border-bottom:1px solid var(--ink);border-radius:0;background:none}header p{font:15px/1.45 var(--serif);color:var(--mid);margin-top:6px;max-width:70ch}
  .bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:16px 0 24px}.bar .quiet{margin-left:6px}.ex{position:relative}.menu{position:absolute;top:34px;left:0;z-index:30;padding:5px 0;width:max-content}.menu button{display:block;width:100%;padding:6px 16px;font-size:11.5px}.menu button:hover{background:var(--well)}.fl{display:flex;flex-wrap:wrap;gap:6px;margin-left:auto}.chip{font-size:11.5px;background:var(--well);border-radius:3px;padding:4px 9px}.chip:hover{text-decoration:line-through}
  .plot{position:relative;background:var(--card);border:1px solid var(--rule);padding:20px}.ask{position:absolute;left:50%;transform:translateX(-50%);bottom:16px;padding:8px 12px;display:flex;gap:10px;align-items:center;font-size:11.5px;z-index:25}
  .note{font:15px/1.5 var(--serif);margin-top:14px;max-width:75ch}.cap{margin-top:10px}
  .tab{max-height:420px;margin-top:20px;border:1px solid var(--rule);background:var(--card)}table{border-collapse:collapse;font-size:11.5px;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:4px 12px;border-bottom:1px solid var(--rule);white-space:nowrap}th{position:sticky;top:0;background:var(--card);font-weight:600}.n{text-align:right}
  section{margin-top:40px}h2{font-size:21px;margin-bottom:12px}.strip{display:flex;border:1px solid var(--rule);background:var(--card)}.strip button{flex:0 0 178px;padding:9px;border-right:1px solid var(--rule);min-width:0}.strip button:hover{background:var(--well)}.strip span{font:13px var(--serif);display:block;margin-top:6px}
</style>
