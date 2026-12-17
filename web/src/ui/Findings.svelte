<script lang="ts">
  import { app, byId } from '../lib/app.svelte'; import { pretty } from '../core/def'; import Thumb from './Thumb.svelte';
  const hunt = $derived(app.s!.hunt), f = $derived(!hunt && app.s!.findings && app.s!.findings.ds === app.s!.ds ? app.s!.findings : null); let target = $state(''), weak = $state(false);
  const claude = $derived(f?.by === 'Claude'), good = $derived((f?.found ?? []).filter((x: any) => x.held)), bad = $derived((f?.found ?? []).filter((x: any) => !x.held));
  const open = (x: any) => x.chart && app.make(x.chart.type, x.chart.fields, { params: x.chart.params, note: x.text, filter: x.chart.filter, marks: x.chart.marks });
</script>
{#snippet list(items: any[], plain = false)}
  <ol class:plain>{#each items as x, i}<li><button disabled={!x.chart} onclick={() => open(x)}>{#if !plain}<div class="th">{#if x.chart && byId[x.chart.type]}<Thumb type={x.chart.type} fields={x.chart.fields} params={x.chart.params} ds={f.ds} />{/if}</div>{/if}<div><h3>{x.text}</h3><p class="cap">{#if x.verdict && !x.held}<b>{x.verdict === 'not sure' ? 'Not sure.' : 'Didn’t hold.'}</b>{' '}{/if}{x.proof}</p></div>{#if !plain}<em>{String(i + 1).padStart(2, '0')}</em>{/if}</button></li>{/each}</ol>
{/snippet}
{#if hunt}
  <header><h1>{hunt.who === 'Claude' ? 'Claude is looking' : 'Looking'} for patterns</h1>
    <p>{hunt.about ? `The question: ${hunt.about}` : `In ${hunt.name}.`}</p>
    <p>It can read {hunt.rows.toLocaleString()} rows. The other {hunt.locked.toLocaleString()} are locked: {hunt.how}. Once the ideas below are written down, Chart-MCP tests them all on the locked rows, once.</p>
    <div class="go"><button class="btn" onclick={() => app.act({ do: 'hunt', step: 'stop' })}>Stop and unlock</button></div></header>
  <section><h2>{hunt.ideas.length ? `${hunt.ideas.length} idea${hunt.ideas.length === 1 ? '' : 's'} waiting for the test` : 'No ideas yet'}</h2>{#if hunt.ideas.length}{@render list(hunt.ideas.map((i: any) => ({ ...i, proof: `${i.checks} ${i.proof}` })), true)}{/if}</section>
{:else}
  <header><h1>Patterns</h1><p>Ask Claude, if it’s connected: “find patterns in this”. It thinks about what the data means, and Chart-MCP tests its ideas on rows it never saw. Or run the quick scan, which checks for links, trends, cycles, shifts, odd points and groups.</p>
    <div class="go"><label><span class="cap">Looking for</span><select bind:value={target} aria-label="What to look for"><option value="">anything</option>{#each app.ds!.columns.filter((c: any) => c.type === 'number' || c.type === 'category') as c}<option value={c.name}>what goes with {pretty(c.name)}</option>{/each}</select></label><button class="btn main" disabled={!!app.busy} onclick={() => app.find(target || undefined)}>{f && !claude ? 'Scan again' : 'Quick scan'}</button></div></header>
{/if}
{#if f}
  <section><h2>{good.length ? `${good.length} held up` : 'Nothing held up'}</h2>{#if claude && f.about}<p class="cap ask">Claude was asked: {f.about}</p>{/if}{#if !good.length}<p class="cap">{claude ? `Claude had ${f.found.length} idea${f.found.length === 1 ? '' : 's'}. None passed on the rows that were locked.` : `Chart-MCP tried ${f.tried} things. None of them stood out from chance and held up on the rows kept back.`}</p>{/if}
    {#if good.length}{@render list(good)}{/if}</section>
  {#if bad.length}<section><button class="quiet" aria-expanded={weak} onclick={() => (weak = !weak)}>{weak ? 'Hide' : 'Show'} {bad.length} that didn’t{claude ? ' pass' : ' hold up'}</button>{#if weak}{@render list(bad, true)}{/if}</section>{/if}
  {#each f.notes ?? [] as n}<p class="cap foot tight">{n}</p>{/each}
  {#if f.same?.length}<p class="cap foot tight">{f.same.join(' ')}</p>{/if}
  <p class="cap foot">{claude ? `Claude’s ideas came from ${(f.rows - f.locked).toLocaleString()} rows and were tested once on ${f.locked.toLocaleString()} locked ones: ${f.how}. The bar goes up with the number of ideas.` : `Tried ${f.tried} things on ${f.rows.toLocaleString()} rows in ${f.seconds} seconds. The bar for calling something real goes up with how many things were tried.`} A pattern is a link, not a cause.</p>
{/if}
<style>
  header{padding:28px 28px 20px;max-width:900px}h1{font-size:34px}header>p{font:15px/1.5 var(--serif);color:var(--mid);margin-top:6px;max-width:62ch}.go{display:flex;gap:10px;margin-top:18px;align-items:center}.go label{display:flex;gap:10px;align-items:center;white-space:nowrap}.go select{width:260px}section{padding:12px 28px}h2{font-size:21px;margin-bottom:10px}ol{list-style:none;padding:0;border-top:1px solid var(--rule);max-width:1100px}li{border-bottom:1px solid var(--rule)}li button{display:grid;grid-template-columns:190px 1fr 24px;gap:24px;width:100%;padding:14px 8px;align-items:center}li button:hover:not(:disabled){background:var(--well)}li button:disabled{opacity:1;cursor:default;color:var(--ink)}li h3{font-size:17px;line-height:1.35;max-width:60ch}li p{margin-top:5px;max-width:90ch}li b{font-weight:500;color:var(--ink)}em{font-style:normal;font-size:10.5px;color:var(--mid);align-self:start}.plain button{grid-template-columns:1fr}section button+.plain{margin-top:10px}.ask{margin-bottom:12px}.foot{padding:16px 28px 56px;max-width:90ch}.tight{padding-bottom:0}@media(max-width:820px){.go{flex-wrap:wrap}.go label{width:100%}.go select{flex:1;width:auto;min-width:0}li button{grid-template-columns:1fr 24px;gap:10px 16px}.th{grid-column:1/-1;max-width:260px}.plain button{grid-template-columns:1fr}}
</style>
