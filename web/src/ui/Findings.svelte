<script lang="ts">
  import { app, byId } from '../lib/app.svelte'; import { pretty } from '../core/def'; import Thumb from './Thumb.svelte';
  const f = $derived(app.s!.findings && app.s!.findings.ds === app.s!.ds ? app.s!.findings : null); let target = $state(''), weak = $state(false);
  const good = $derived((f?.found ?? []).filter((x: any) => x.held)), bad = $derived((f?.found ?? []).filter((x: any) => !x.held));
  const open = (x: any) => app.make(x.chart.type, x.chart.fields, { params: x.chart.params, note: x.text, filter: x.chart.filter, marks: x.chart.marks });
</script>
<header><h1>Patterns</h1><p>Chart-MCP looks for links, trends, cycles, shifts, odd points and groups, then checks each one on rows it hadn’t used to find it.</p>
  <div class="go"><label><span class="cap">Looking for</span><select bind:value={target} aria-label="What to look for"><option value="">anything</option>{#each app.ds!.columns.filter((c: any) => c.type === 'number' || c.type === 'category') as c}<option value={c.name}>what goes with {pretty(c.name)}</option>{/each}</select></label><button class="btn main" disabled={!!app.busy} onclick={() => app.find(target || undefined)}>{f ? 'Look again' : 'Find patterns'}</button></div></header>
{#if f}
  <section><h2>{good.length ? `${good.length} held up` : 'Nothing held up'}</h2>{#if !good.length}<p class="cap">Chart-MCP tried {f.tried} things. None of them stood out from chance and held up on the rows kept back.</p>{/if}
    <ol>{#each good as x, i}<li><button onclick={() => open(x)}><div class="th">{#if byId[x.chart.type]}<Thumb type={x.chart.type} fields={x.chart.fields} params={x.chart.params} ds={f.ds} />{/if}</div><div><h3>{x.text}</h3><p class="cap">{x.proof}</p></div><em>{String(i + 1).padStart(2, '0')}</em></button></li>{/each}</ol></section>
  {#if bad.length}<section><button class="quiet" aria-expanded={weak} onclick={() => (weak = !weak)}>{weak ? 'Hide' : 'Show'} {bad.length} that didn’t hold up</button>{#if weak}<ol class="weak">{#each bad as x}<li><button onclick={() => open(x)}><div class="th"></div><div><h3>{x.text}</h3><p class="cap">{x.proof}</p></div></button></li>{/each}</ol>{/if}</section>{/if}
  {#if f.same?.length}<p class="cap foot" style="padding-bottom:0">{f.same.join(" ")}</p>{/if}
  <p class="cap foot">Tried {f.tried} things on {f.rows.toLocaleString()} rows in {f.seconds} seconds. The bar for calling something real goes up with how many things were tried. A pattern is a link, not a cause.</p>
{/if}
<style>
  header{padding:28px 28px 20px;max-width:900px}h1{font-size:34px}header>p{font:15px/1.5 var(--serif);color:var(--mid);margin-top:6px;max-width:62ch}.go{display:flex;gap:10px;margin-top:18px;align-items:center}.go label{display:flex;gap:10px;align-items:center;white-space:nowrap}.go select{width:260px}section{padding:12px 28px}h2{font-size:21px;margin-bottom:10px}ol{list-style:none;padding:0;border-top:1px solid var(--rule);max-width:1100px}li{border-bottom:1px solid var(--rule)}li button{display:grid;grid-template-columns:190px 1fr 24px;gap:24px;width:100%;padding:14px 8px;align-items:center}li button:hover{background:var(--well)}li h3{font-size:17px;line-height:1.35;max-width:60ch}li p{margin-top:5px;max-width:90ch}em{font-style:normal;font-size:10.5px;color:var(--mid);align-self:start}.weak button{grid-template-columns:0 1fr;gap:0}.weak{margin-top:10px}.foot{padding:16px 28px 56px;max-width:90ch}
</style>
