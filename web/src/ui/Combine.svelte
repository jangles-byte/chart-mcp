<script lang="ts">
  import { app } from '../lib/app.svelte'; import { fmt } from '../core/ctx';
  const sets = $derived(app.s!.datasets); let how = $state<'join' | 'stack' | 'sql'>(app.s!.datasets.length > 1 ? 'join' : 'sql'), l = $state(app.s!.ds!), r = $state(app.s!.datasets.find(d => d.id !== app.s!.ds)?.id ?? ''), on = $state<[string, string][]>([]), keep = $state('keep all left rows'), picked = $state<string[]>([]), sql = $state(''), out = $state.raw<any>(null), err = $state(''), busy = $state(false);
  const L = $derived(sets.find(d => d.id === l)), Rr = $derived(sets.find(d => d.id === r));
  $effect(() => { const a = L, b = Rr; if (!a || !b) return; const same = a.columns.filter((c: any) => c.type !== 'number' || c.whole).find((c: any) => b.columns.some((k: any) => k.name.toLowerCase() === c.name.toLowerCase())); on = same ? [[same.name, b.columns.find((k: any) => k.name.toLowerCase() === same.name.toLowerCase()).name]] : [['', '']]; });
  const ready = $derived(!!r && on.every(p => p[0] && p[1]));
  $effect(() => { if (how === 'sql' && !sql) sql = `SELECT *\nFROM ${app.s!.ds}\nLIMIT 100`; });
  async function run(b: any) { busy = true; const x = await app.act(b); busy = false; if (x) { app.combining = false; app.say(x.rows != null ? `Made ${fmt(x.rows)} rows` : 'Made a new dataset'); } }
  async function tryIt() { busy = true; err = ''; try { out = await app.post('sql', { sql, limit: 30 }); } catch (e: any) { err = e.message; out = null; } busy = false; }
</script>
<div class="float w" role="dialog" aria-label="Combine data">
  <div class="tabs">{#each [['join', 'Join side by side'], ['stack', 'Stack on top'], ['sql', 'Reshape with SQL']] as [k, n]}<button class:on={how === k} disabled={k !== 'sql' && sets.length < 2} onclick={() => (how = k as any)}>{n}</button>{/each}</div>
  {#if how === 'join'}
    <div class="g"><select bind:value={l} aria-label="Left data">{#each sets as d}<option value={d.id}>{d.name}</option>{/each}</select><select bind:value={r} aria-label="Right data">{#each sets.filter(d => d.id !== l) as d}<option value={d.id}>{d.name}</option>{/each}</select></div>
    {#if L && Rr}<p class="cap">{on.length === 1 && !on[0][0] && !on[0][1] ? 'These two share no column name. Pick the ones that mean the same thing.' : 'Match rows where'}</p>{#each on as p, i}<div class="g m"><select bind:value={p[0]} aria-label="Left column"><option value="" disabled>pick a column</option>{#each L.columns as c}<option>{c.name}</option>{/each}</select><span>equals</span><select bind:value={p[1]} aria-label="Right column"><option value="" disabled>pick a column</option>{#each Rr.columns as c}<option>{c.name}</option>{/each}</select>{#if on.length > 1}<button class="quiet" onclick={() => (on = on.filter((_, j) => j !== i))}>×</button>{/if}</div>{/each}<button class="quiet" onclick={() => (on = [...on, ['', '']])}>And another match</button>{/if}
    <select bind:value={keep} aria-label="Which rows to keep"><option>keep all left rows</option><option>only matches</option><option>keep everything</option></select>
    <footer><button class="btn" onclick={() => (app.combining = false)}>Cancel</button><button class="btn main" disabled={busy || !ready} onclick={() => run({ do: 'join', left: l, right: r, on, how: keep })}>Join</button></footer>
  {:else if how === 'stack'}
    <p class="cap">Rows go one under another, matched by column name. A “from file” column says where each came from.</p>
    {#each sets as d}<label class="ck"><input type="checkbox" checked={picked.includes(d.id)} onchange={() => (picked = picked.includes(d.id) ? picked.filter(x => x !== d.id) : [...picked, d.id])} />{d.name} <span class="cap">{fmt(d.rows)} rows</span></label>{/each}
    <footer><button class="btn" onclick={() => (app.combining = false)}>Cancel</button><button class="btn main" disabled={busy || picked.length < 2} onclick={() => run({ do: 'stack', datasets: picked })}>Stack {picked.length || ''}</button></footer>
  {:else}
    <p class="cap">Open data: {sets.map(d => d.id).join(', ')}. This only reads; your files never change.</p>
    <textarea rows="7" bind:value={sql} spellcheck="false" aria-label="SQL" onkeydown={e => e.key === 'Enter' && e.metaKey && tryIt()}></textarea>{#if err}<p class="bad">{err}</p>{/if}
    {#if out}<div class="pv scroll"><table><thead><tr>{#each out.columns as c}<th>{c}</th>{/each}</tr></thead><tbody>{#each out.rows as r}<tr>{#each r as v}<td>{typeof v === 'number' ? fmt(v) : v ?? ''}</td>{/each}</tr>{/each}</tbody></table></div>{/if}
    <footer><button class="btn" onclick={() => (app.combining = false)}>Cancel</button><button class="btn" disabled={busy} onclick={tryIt}>Preview</button><button class="btn main" disabled={busy || !sql.trim()} onclick={() => run({ do: 'derive', sql, name: 'result' })}>Make a dataset</button></footer>
  {/if}
</div>
<style>.w{width:min(640px,100%);padding:20px;display:flex;flex-direction:column;gap:12px;max-height:86vh;overflow:auto}.tabs{display:flex;gap:20px;border-bottom:1px solid var(--rule)}.tabs button{padding-bottom:8px;border-bottom:2px solid transparent;color:var(--mid);font:15px var(--serif)}.tabs .on{color:var(--ink);border-color:var(--ink)}.g{display:grid;grid-template-columns:1fr 1fr;gap:10px;align-items:center}.m{grid-template-columns:1fr auto 1fr auto;font-size:11.5px;color:var(--mid)}footer{display:flex;gap:8px;justify-content:flex-end;margin-top:8px}.ck{display:flex;gap:9px;align-items:center}.bad{color:var(--bad);font-size:11.5px}.pv{max-height:240px;border:1px solid var(--rule)}table{border-collapse:collapse;font-size:11.5px}th,td{padding:3px 10px;text-align:left;border-bottom:1px solid var(--rule);white-space:nowrap}</style>
