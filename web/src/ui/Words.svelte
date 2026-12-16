<script lang="ts">
  import { blocks, runs } from '../core/words'; let { text }: { text: string } = $props(); const bs = $derived(blocks(text));
</script>
<div class="words">{#each bs as b}<svelte:element this={b.k === 'h' ? 'h3' : 'p'} class={b.k}>{#each runs(b.t) as r}{#if r.b}<b>{r.t}</b>{:else}{r.t}{/if}{/each}</svelte:element>{/each}</div>
<style>.words{font:15px/1.5 var(--serif);overflow-wrap:anywhere}p,h3{white-space:pre-line}p+p,h3+p,p+h3{margin-top:.6em}h3{font-size:20px}.li{padding-left:1.1em;text-indent:-1.1em}.li+.li{margin-top:.15em}.li::before{content:"•  "}b{font-weight:600}</style>
