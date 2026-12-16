<script lang="ts">
  import { app } from '../lib/app.svelte';
  import { fmt, when } from '../core/ctx'; import { pretty } from '../core/def';
  let q = $state('');
  const cols = $derived((app.ds?.columns ?? []).filter((c: any) => c.name.toLowerCase().includes(q.toLowerCase())));
  const bars = (s: number[]) => { const m = Math.max(...s, 1), w = 60 / s.length; return s.map((v, i) => `M${(i * w).toFixed(1)},18h${Math.max(.6, w - 1).toFixed(1)}v${(-Math.max(v ? 1 : 0, v / m * 17)).toFixed(1)}h${(-Math.max(.6, w - 1)).toFixed(1)}z`).join(''); };
  const says = (c: any) => c.type === 'number' ? `${fmt(c.min)} to ${fmt(c.max)}` : c.type === 'date' ? `${when(c.min, 'month')} to ${when(c.max, 'month')}` : `${fmt(c.distinct)} different`;
  /** Dragging isn't needed: clicking a column offers the simplest chart of it. */
  const see = (c: any) => c.type === 'number' ? app.make('histogram', { col: c.name }) : c.type === 'date' ? app.make('line', { x: c.name }) : c.type === 'category' ? app.make('bar', { x: c.name }) : app.make('words', { x: c.name });
</script>
<aside class="scroll" aria-label="Data">
  <div class="top"><h3>Data</h3><button class="btn" onclick={() => (app.browsing = true)}>Open files</button></div>
  <ul>{#each app.s!.datasets as d (d.id)}<li class:on={d.id === app.s!.ds}><button onclick={() => app.act({ do: 'view', ds: d.id, view: app.s!.view === 'chart' ? 'sheet' : app.s!.view })}><span>{d.name}</span><em>{fmt(d.rows)} rows, {d.columns.length} columns{(d.sampled ?? 0) > 1 ? ', sampled' : ''}</em></button><button class="x" aria-label="Close {d.name}" title="Close" onclick={() => app.act({ do: 'close', ds: d.id })}>×</button></li>{/each}</ul>
  <button class="quiet join" onclick={() => (app.combining = true)}>Join, stack or reshape</button>
  {#if app.ds}
    <div class="top"><h3>Columns</h3>{#if app.ds.columns.length > 10}<input type="search" placeholder="Filter" bind:value={q} aria-label="Filter columns" />{/if}</div>
    {#each cols as c (c.name)}<button class="col" onclick={() => see(c)} title="Draw {pretty(c.name)}"><span>{pretty(c.name)}</span><svg viewBox="0 0 60 18" width="60" height="18" aria-hidden="true"><path d={bars(c.spark?.length ? c.spark : [1])} fill="var(--line)" /></svg><em>{c.geo ? 'place' : c.type}, {says(c)}{c.nulls ? `, ${fmt(c.nulls)} empty` : ''}</em></button>{/each}
    {#if app.ds.dropped?.length}<p class="cap">Left out because they look like keys or passwords: {app.ds.dropped.join(', ')}</p>{/if}
  {/if}
</aside>
<style>
  aside{border-right:1px solid var(--rule);padding:16px 0 40px;grid-row:2}.top{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:0 16px 8px;min-height:36px}.top input{width:110px}h3{font-size:15px}
  ul{list-style:none;padding:0}li{display:flex;border-left:2px solid transparent}li.on{border-color:var(--ink);background:var(--well)}li button:first-child{flex:1;min-width:0;padding:7px 0 7px 14px}li span,.col span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}em{font-style:normal;color:var(--mid);font-size:10.5px;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.x{width:32px;text-align:center;color:var(--mid);font-size:15px}.x:hover{color:var(--ink)}
  .join{padding:8px 16px 24px;text-decoration:underline;text-underline-offset:3px;text-decoration-color:var(--line)}
  .col{display:grid;grid-template-columns:1fr 60px;gap:0 10px;width:100%;padding:6px 16px;font-size:11.5px;align-items:end}.col em{grid-column:1/-1}.col:hover{background:var(--well)}p{padding:12px 16px}
  @media(max-width:820px){aside{grid-row:2;max-height:150px;border-right:0;border-bottom:1px solid var(--rule)}}
</style>
