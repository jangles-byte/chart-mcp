<script lang="ts">
  import { app, size } from '../lib/app.svelte';
  let at = $state.raw<any>(null), q = $state(''), picked = $state<string[]>([]), err = $state(''), busy = $state(false), typed = $state('');
  async function go(path?: string) { try { at = await app.post('browse', { path, query: '' }); err = ''; q = ''; typed = at.path; } catch (e: any) { err = e.message; } }
  go();
  const hit = (n: string) => n.toLowerCase().includes(q.toLowerCase()), files = $derived((at?.files ?? []).filter((f: any) => hit(f.name))), dirs = $derived((at?.dirs ?? []).filter((d: any) => hit(d.name)));
  const flip = (p: string) => (picked = picked.includes(p) ? picked.filter(x => x !== p) : [...picked, p]);
  async function open(list = picked) { busy = true; let n = 0; for (const p of list) { app.busy = 'Reading ' + p.split('/').pop(); if (await app.act({ do: 'open', path: p })) n++; } app.busy = ''; busy = false; if (n) { picked = []; app.browsing = false; } }
  const ago = (s: number) => { const d = (Date.now() / 1000 - s) / 86400; return d < 1 ? 'today' : d < 2 ? 'yesterday' : d < 60 ? Math.round(d) + ' days ago' : new Date(s * 1000).toLocaleDateString('en-US', { month: 'short', year: 'numeric' }); };
</script>
<section class="br" aria-label="Browse files">
  <form onsubmit={e => { e.preventDefault(); go(typed); }}><input type="text" bind:value={typed} aria-label="Folder" spellcheck="false" /><input type="search" bind:value={q} placeholder="Filter this folder" aria-label="Filter this folder" /></form>
  <div class="cols">
    <ul class="places">{#each at?.places ?? [] as p}<li><button class:on={at.path === p.path} onclick={() => go(p.path)}>{p.name}</button></li>{/each}</ul>
    <div class="list scroll" aria-live="polite">
      {#if err}<p class="bad">{err}</p>{/if}
      {#if at?.parent}<button class="row" onclick={() => go(at.parent)}><span></span><span>Up one folder</span></button>{/if}
      {#each dirs as d (d.path)}<button class="row dir" onclick={() => go(d.path)}><span></span><span>{d.name}/</span></button>{/each}
      {#each files as f (f.path)}<label class="row" class:sel={picked.includes(f.path)} ondblclick={() => open([f.path])}><input type="checkbox" checked={picked.includes(f.path)} onchange={() => flip(f.path)} /><span>{f.name}</span><em>{f.kind}</em><em>{size(f.size)}</em><em>{ago(f.modified)}</em></label>{/each}
      {#if at && !files.length && !dirs.length}<p class="cap">No folders or data files here{q ? ' match that' : ''}.</p>{/if}
    </div>
  </div>
  <footer><span class="cap">{picked.length ? `${picked.length} picked` : at?.not_shown ? `${at.not_shown} other files aren’t data, so they’re not listed` : 'CSV, TSV, Parquet, JSON, JSONL, Excel and SQLite'}</span>{#if app.browsing}<button class="btn" onclick={() => (app.browsing = false)}>Cancel</button>{/if}<button class="btn main" disabled={!picked.length || busy} onclick={() => open()}>{busy ? 'Reading…' : picked.length > 1 ? `Open ${picked.length} files` : 'Open'}</button></footer>
</section>
<style>
  .br{width:min(820px,100%);display:flex;flex-direction:column;gap:12px}form{display:grid;grid-template-columns:1fr 200px;gap:8px}
  .cols{display:grid;grid-template-columns:150px 1fr;border:1px solid var(--rule);background:var(--card);height:min(440px,56vh)}ul{list-style:none;padding:8px 0;border-right:1px solid var(--rule);overflow:auto}ul button{width:100%;padding:4px 14px;font-size:11.5px;color:var(--mid);overflow:hidden;text-overflow:ellipsis}ul button:hover,ul .on{color:var(--ink);background:var(--well)}
  .list{padding:8px 0}.row{display:grid;grid-template-columns:16px 1fr 60px 70px 92px;gap:10px;align-items:center;padding:4px 14px;width:100%;font-size:11.5px;cursor:pointer}.row span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row:hover{background:var(--well)}.sel{background:var(--well)}.dir{color:var(--mid)}em{font-style:normal;color:var(--mid);text-align:right;white-space:nowrap}p{padding:6px 14px}.bad{color:var(--bad);font-size:11.5px}
  footer{display:flex;gap:10px;align-items:center}footer span{margin-right:auto}
</style>
