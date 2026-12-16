<script lang="ts">
  import { app } from '../lib/app.svelte'; import { heightFor, paint, type Chart } from '../core/render'; import type { Ctx, Line, Pick } from '../core/ctx';
  let { chart, height = 0, extra = [], onpick, ondone }: { chart: Chart; height?: number; extra?: any[]; onpick?: (p: Pick[], lines: Line[], e: MouseEvent) => void; ondone?: (r: any) => void } = $props();
  let svg: SVGSVGElement, w = $state(0), got = $state.raw<any>(null), ctx: Ctx | null = null, loading = $state(true), hover = $state.raw<{ x: number; y: number; title?: string; lines: Line[]; pick?: Pick[] } | null>(null), line = $state.raw<any>(null);
  const live = $derived(app.live(chart)), ex = $derived(JSON.stringify(extra)), turns = $derived(app.def(live).params.some(p => p.key === 'tilt'));
  $effect(() => { const c = live, e = JSON.parse(ex); let on = true; const t = setTimeout(() => { if (on) loading = true; }, 220); app.data(c, e).then(r => { if (on) { got = { ...r, c }; loading = false; } }).catch(() => { }).finally(() => clearTimeout(t)); return () => { on = false; clearTimeout(t); }; });
  $effect(() => { if (got && w > 60) { ctx = paint(svg, got.c, got.data, got.meta, app.look, w, height || heightFor(got.c.type, got.c.params, w)); hover = line = null; ondone?.({ ctx, ...got }); } });
  let drag: any = null, moved = false;
  function move(e: PointerEvent | MouseEvent) {
    if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) moved = true; const t = app.def(live).params.find(p => p.key === 'tilt')!; app.set(chart, { turn: Math.round(((drag.turn + dx * .4 + 540) % 360) - 180), tilt: Math.round(Math.max(t.min!, Math.min(t.max!, drag.tilt + dy * .3))) }); hover = null; return; }
    if (!ctx) return; const el = (e.target as Element).closest?.('[data-tip]') as any, b = svg.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top; line = null;
    if (el?.__tip) { const t = el.__tip(); hover = { x, y, lines: t.lines, pick: [t.pick].flat().filter(Boolean) }; return; }
    const px = x - ctx.m.l, py = y - ctx.m.t;
    if (ctx.near) { let best = ctx.near.r, hit: any = null; for (const q of ctx.near.pts) { const d = Math.hypot(q[0] - px, q[1] - py); if (d < best) { best = d; hit = q; } } if (hit) { line = { ring: [hit[0] + ctx.m.l, hit[1] + ctx.m.t] }; hover = { x, y, lines: hit[2].lines, pick: [hit[2].pick].flat().filter(Boolean) }; return; } }
    if (ctx.cross && px > -12 && px < ctx.iw + 12 && py > -8 && py < ctx.ih + 24) { const xs = ctx.cross.xs; let i = 0, d = 1e9; for (let k = 0; k < xs.length; k++) { const q = Math.abs(xs[k] - px); if (q < d) { d = q; i = k; } } const a = ctx.cross.at(i); line = { x: xs[i] + ctx.m.l, y0: ctx.m.t, y1: ctx.m.t + ctx.ih, dots: (a.dots || []).map(q => [q[0] + ctx!.m.t, q[1]]) }; hover = { x, y, title: a.title, lines: a.lines.slice(0, 14) }; return; }
    hover = null;
  }
  const down = (e: PointerEvent) => { moved = false; if (!turns) return; const p = Object.fromEntries(app.def(live).params.map(q => [q.key, live.params[q.key] ?? q.def])); drag = { x: e.clientX, y: e.clientY, turn: p.turn, tilt: p.tilt }; svg.setPointerCapture(e.pointerId); };
  const click = (e: MouseEvent) => { if (!moved) move(e); if (!moved && hover?.pick?.length) onpick?.(hover.pick, hover.lines, e); };
  const tx = $derived(hover ? (hover.x > w * .6 ? `right:${w - hover.x + 14}px` : `left:${hover.x + 16}px`) : '');
</script>
<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
<div class="p" bind:clientWidth={w} onpointermove={move} onpointerdown={down} onpointerup={() => (drag = null)} onpointerleave={() => { hover = line = null; }} onclick={click} class:turns>
  <svg bind:this={svg} role="img" aria-label={chart.title || app.def(chart).name}></svg>
  {#if line}<svg class="over" width={w} height="100%">{#if line.ring}<circle cx={line.ring[0]} cy={line.ring[1]} r="8" fill="none" stroke="var(--ink)" stroke-width="1.5" />{:else}<line x1={line.x} x2={line.x} y1={line.y0} y2={line.y1} stroke="var(--mid)" />{#each line.dots as d}<circle cx={line.x} cy={d[0]} r="4" fill={d[1]} stroke="var(--card)" stroke-width="1.5" />{/each}{/if}</svg>{/if}
  {#if hover}<div class="tip float" style="{tx};top:{Math.max(0, hover.y - 14)}px">{#if hover.title}<b class="h">{hover.title}</b>{/if}{#each hover.lines as [k, v, c]}<div class:solo={!k}>{#if k}<span>{#if c}<i style="background:{c}"></i>{/if}{k}</span>{/if}<b>{v}</b></div>{/each}</div>{/if}
  {#if loading}<span class="ld cap">Working it out…</span>{/if}
</div>
<style>.p{position:relative;min-height:60px}.turns{cursor:grab;touch-action:none;user-select:none}.turns:active{cursor:grabbing}.over{position:absolute;inset:0;pointer-events:none}.tip{position:absolute;z-index:20;pointer-events:none;padding:8px 11px;font-size:11.5px;max-width:340px;width:max-content}.tip div{display:flex;justify-content:space-between;gap:18px}.tip .solo{order:-1;font-weight:600}.tip b{font-weight:500;overflow-wrap:anywhere}.tip .h{display:block;margin-bottom:3px}.tip span{color:var(--mid);white-space:nowrap}.tip i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:7px}.ld{position:absolute;right:0;top:-18px}</style>
