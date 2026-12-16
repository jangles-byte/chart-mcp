<script lang="ts">
  import { app } from '../lib/app.svelte'; import type { Chart } from '../core/render'; import type { Param } from '../core/def';
  let { chart, p }: { chart: Chart; p: Param } = $props();
  const v = $derived(app.live(chart).params[p.key] ?? p.def), moved = $derived(v !== p.def), id = $derived(`${chart.id}-${p.key}`), zero = $derived(p.key === 'tall' && v <= .25);
  const set = (x: any) => app.set(chart, { [p.key]: x }), reset = () => set(p.def), free = $derived(p.max! >= 1e9), at = $derived(p.type === 'range' && !free ? ((v - p.min!) / (p.max! - p.min!)) * 100 : 0);
  const typed = (e: any) => { const n = +e.currentTarget.value; if (isFinite(n)) set(Math.min(p.max!, Math.max(p.min!, n))); };
</script>
<div class="c" class:moved>
  {#if p.type === 'toggle'}<label class="tg"><span>{p.label}</span><input type="checkbox" checked={v} onchange={e => set(e.currentTarget.checked)} /></label>
  {:else}
    <div class="l"><label for={id}>{p.label}</label>{#if p.type === 'range' && !free}<span><input class="n" type="number" aria-label="{p.label}, exact" min={p.min} max={p.max} step={p.step} value={zero ? '' : v} placeholder="auto" onchange={typed} />{p.unit && !p.unit.startsWith('% ') ? p.unit : p.unit ? '%' : ''}</span>{/if}</div>
    {#if p.type === 'select'}<select {id} value={v} onchange={e => set(p.options!.find(o => String(o) === e.currentTarget.value))}>{#each p.options! as o}<option value={o}>{o}</option>{/each}</select>
    {:else if p.type === 'text'}<input {id} type="text" value={v} onchange={e => set(e.currentTarget.value)} />
    {:else if free}<input {id} type="number" placeholder="auto" value={Math.abs(v) >= 1e9 ? '' : v} onchange={e => set(e.currentTarget.value === '' ? p.def : +e.currentTarget.value)} />
    {:else}<input {id} type="range" min={p.min} max={p.max} step={p.step} value={v} style="--p:{at}%" oninput={e => set(+e.currentTarget.value)} ondblclick={reset} title="Double-click to reset" />{/if}
  {/if}
</div>
<style>.c{padding:4px 0}.l{display:flex;justify-content:space-between;align-items:baseline;font-size:11.5px;color:var(--mid);gap:8px;margin-bottom:2px}.moved .l label,.moved .tg span{color:var(--ink)}.moved .l label::after,.moved .tg span::after{content:"";display:inline-block;width:5px;height:5px;border-radius:50%;background:var(--accent);margin-left:6px;vertical-align:2px}.l>span{color:var(--ink);white-space:nowrap}.n{width:58px!important;border:0!important;background:none!important;text-align:right;padding:0 1px!important;appearance:textfield;-moz-appearance:textfield}.n::-webkit-inner-spin-button{display:none}.tg{display:flex;justify-content:space-between;align-items:center;font-size:11.5px;color:var(--mid);cursor:pointer;min-height:24px}</style>
