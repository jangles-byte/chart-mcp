<script lang="ts">
  import { app, byId } from '../lib/app.svelte'; import { FAMILIES, pretty } from '../core/def'; import Thumb from './Thumb.svelte';
  $effect(() => { if (app.ds) app.suggest(app.ds.id); });
  const r = $derived(app.ds ? app.fits[app.ds.id] : null), fits = $derived((r?.fits ?? []).map((f, i) => ({ ...f, n: i + 1 })).filter(f => !app.family || byId[f.type].family === app.family)), miss = $derived((r?.misses ?? []).filter(m => !app.family || byId[m.type].family === app.family));
  const count = (f: string) => (r?.fits ?? []).filter(q => byId[q.type].family === f).length;
  const uses = (f: any) => Object.values(f.fields).flat().map(v => pretty(v as string)).slice(0, 3).join(', ');
</script>
{#if app.ds}
  <header><div><h1>{r ? `${r.fits.length} charts` : 'Laying out the sheet'}</h1><p>from {app.ds.name}</p></div><button class="btn main" onclick={() => app.find()}>Find patterns</button></header>
  <div class="fam" role="group" aria-label="Kinds of chart"><button class:on={!app.family} onclick={() => (app.family = '')}>All</button>{#each FAMILIES as f}<button class:on={app.family === f} disabled={!r || !count(f) && !r.misses.some(m => byId[m.type].family === f)} onclick={() => (app.family = app.family === f ? '' : f)}>{f} <i>{r ? count(f) : ''}</i></button>{/each}</div>
  <div class="sheet">{#each fits as f (app.ds.id + f.type)}<button class="frame" onclick={() => app.make(f.type, f.fields)} title={byId[f.type].blurb}><Thumb type={f.type} fields={f.fields} ds={app.ds.id} /><span class="t"><i>{String(f.n).padStart(2, '0')}</i>{byId[f.type].name}</span><span class="u">{uses(f)}</span></button>{/each}</div>
  {#if miss.length}<section><h2>Not from this data</h2><ul>{#each miss as m}<li><span>{byId[m.type].name}</span><em>{m.why}</em></li>{/each}</ul></section>{/if}
{/if}
<style>
  header{display:flex;justify-content:space-between;align-items:end;padding:28px 28px 16px}h1{font-size:34px}p{font:15px var(--serif);color:var(--mid);margin-top:2px}
  .fam{display:flex;flex-wrap:wrap;gap:4px 18px;padding:8px 28px 12px;position:sticky;top:0;background:var(--page);z-index:5;border-bottom:1px solid var(--rule)}.fam button{font-size:11.5px;color:var(--mid);padding:3px 0;border-bottom:1.5px solid transparent}.fam button:hover:not(:disabled){color:var(--ink)}.fam .on{color:var(--ink);border-color:var(--ink)}.fam i{font-style:normal;font-size:10.5px}
  .sheet{display:grid;grid-template-columns:repeat(auto-fill,minmax(232px,1fr));margin:0 28px;border-left:1px solid var(--rule)}.frame{border:solid var(--rule);border-width:0 1px 1px 0;padding:12px 12px 10px;background:var(--card);min-width:0;position:relative}.frame:hover{z-index:2;outline:1.5px solid var(--ink);outline-offset:-1px}.t{display:block;font:500 15px/1.2 var(--serif);margin-top:8px}.t i{font:10.5px var(--mono);color:var(--mid);margin-right:8px}.u{display:block;font-size:10.5px;color:var(--mid);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-top:3px}
  section{padding:40px 28px 64px}h2{font-size:21px;margin-bottom:12px}ul{list-style:none;padding:0;columns:2 300px;column-gap:40px}li{display:flex;justify-content:space-between;gap:12px;font-size:11.5px;padding:4px 0;border-bottom:1px solid var(--rule);break-inside:avoid;color:var(--mid)}em{font-style:normal;text-align:right}
</style>
