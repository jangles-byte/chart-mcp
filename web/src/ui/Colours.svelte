<script lang="ts">
  import { app } from '../lib/app.svelte'; import { PALETTES, UI, ui } from '../core/themes'; import { checkPalette, toLch } from '../core/color';
  const L = $derived(app.s!.look), dark = $derived(L.mode === 'dark'), cu = $derived(L.custom || {}); let mine = $state('');
  $effect(() => { mine = (cu.cat || []).join(' '); });
  const set = (o: any) => app.act({ do: 'look', ...o }), list = $derived(mine.match(/#[0-9a-f]{6}\b/gi) || []), res = $derived(list.length > 1 ? checkPalette(list, app.look.ui.card) : null);
  const seedOf = (hex: string) => toLch(hex);
</script>
<div class="float pop scroll" role="dialog" aria-label="Colours">
  <div class="hd"><h3>Chart colours</h3><button class="quiet" onclick={() => (app.colours = false)}>Close</button></div>
  <div class="pals">{#each PALETTES as p}<button class:on={L.chart === p.id} onclick={() => set({ chart: p.id })}><span class="sw">{#each dark ? p.dark : p.light as c}<i style="background:{c}"></i>{/each}</span>{p.name}</button>{/each}</div>
  <label class="own"><span class="cap">Your own: two to eight colours, like #3a6ea5</span><textarea rows="2" bind:value={mine} spellcheck="false" placeholder="#3a6ea5 #c8553d #7a9e4b"></textarea></label>
  {#if list.length}<div class="sw big">{#each list.slice(0, 8) as c}<i style="background:{c}"></i>{/each}</div>{/if}
  {#if res}{#if res.ok}<p class="cap">These are easy to tell apart, colour-blind readers included.</p>{:else}{#each res.warnings as w}<p class="warn">{w}</p>{/each}{/if}{/if}
  <button class="btn" disabled={list.length < 2} onclick={() => set({ chart: 'custom', custom: { ...cu, cat: list.slice(0, 8) } })}>Use my colours</button>
  <h3 class="sp">Page colours</h3>
  <div class="uis">{#each UI as s}{@const k = ui(s, dark)}<button class:on={L.ui === s.id} style="background:{k.page};color:{k.ink};border-color:{L.ui === s.id ? k.ink : k.line}" onclick={() => set({ ui: s.id })}><i style="background:{k.accent}"></i>{s.name}</button>{/each}</div>
  <div class="cust"><label class="cap">Page tint<input type="range" min="0" max="360" value={cu.hue ?? 84} style="--p:{(cu.hue ?? 84) / 3.6}%" onchange={e => set({ ui: 'custom', custom: { ...cu, hue: +e.currentTarget.value } })} /></label><label class="cap">How strong<input type="range" min="0" max="0.05" step="0.002" value={cu.tint ?? .013} style="--p:{(cu.tint ?? .013) * 2000}%" onchange={e => set({ ui: 'custom', custom: { ...cu, tint: +e.currentTarget.value } })} /></label><label class="cap">Accent <input type="color" aria-label="Accent colour" value={app.look.ui.accent} onchange={e => set({ ui: 'custom', custom: { ...cu, accent: Math.round(seedOf(e.currentTarget.value)[2]) } })} /></label></div>
</div>
<style>
  .pop{position:fixed;top:58px;right:16px;width:340px;max-height:calc(100vh - 80px);z-index:35;padding:16px;animation:in .12s}.hd{display:flex;justify-content:space-between;margin-bottom:8px}h3{font-size:15px}.sp{margin:22px 0 8px}.pals{display:flex;flex-direction:column;margin:0 -8px 10px}.pals button{display:flex;gap:12px;align-items:center;padding:5px 8px;font-size:11.5px;border-left:2px solid transparent}.pals button:hover,.pals .on{background:var(--well)}.pals .on{border-color:var(--ink)}.sw{display:flex;gap:2px}.sw i{width:17px;height:17px;border-radius:2px}.big{margin:8px 0}.own textarea{margin-top:4px}.btn{margin-top:8px}.warn{font-size:11.5px;color:var(--bad);margin-top:6px}.uis{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}.uis button{border:1px solid;border-radius:3px;padding:7px 8px;font-size:11.5px}.uis .on{border-width:2px;padding:6px 7px}.uis i{display:block;width:12px;height:12px;border-radius:50%;margin-bottom:8px}.cust{margin-top:12px;display:flex;flex-direction:column;gap:4px}input[type=color]{width:34px;height:22px;border:1px solid var(--line);border-radius:3px;background:none;padding:1px;vertical-align:middle;margin-left:8px}
</style>
