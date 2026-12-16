<script lang="ts">
  import { app } from '../lib/app.svelte'; import { paint } from '../core/render';
  let { type, fields, ds, params = {} }: { type: string; fields: any; ds: string; params?: any } = $props();
  let box: HTMLDivElement, svg: SVGSVGElement, w = $state(0), seen = $state(false), got = $state.raw<any>(null);
  $effect(() => { const o = new IntersectionObserver(e => { if (e.some(x => x.isIntersecting)) { seen = true; o.disconnect(); } }, { rootMargin: '300px' }); o.observe(box); return () => o.disconnect(); });
  $effect(() => { if (!seen) return; const c = { ...app.temp(type, fields, ds), params }; let live = true; app.data(c).then(r => { if (live) got = r; }).catch(() => { }); return () => { live = false; }; });
  $effect(() => { if (got && w > 30) paint(svg, { ...app.temp(type, fields, ds), params }, got.data, got.meta, app.look, w, Math.round(w * .62), true); });
</script>
<div bind:this={box} bind:clientWidth={w} style="aspect-ratio:1/.62;overflow:hidden"><svg bind:this={svg} class:in={got} aria-hidden="true"></svg></div>
<style>.in{animation:in .25s}</style>
