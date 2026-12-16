<script lang="ts">
  import { app } from '../lib/app.svelte';
  import Rail from './Rail.svelte'; import Browse from './Browse.svelte'; import Sheet from './Sheet.svelte'; import ChartView from './ChartView.svelte'; import Controls from './Controls.svelte'; import Board from './Board.svelte'; import Findings from './Findings.svelte'; import Colours from './Colours.svelte'; import Command from './Command.svelte'; import Combine from './Combine.svelte'; import Share from './Share.svelte';
  const u = $derived(app.look.ui), vars = $derived(`--page:${u.page};--card:${u.card};--well:${u.well};--ink:${u.ink};--mid:${u.mid};--rule:${u.rule};--line:${u.line};--accent:${u.accent};--on:${u.onAccent};--bad:${u.bad}`);
  $effect(() => { document.documentElement.style.cssText = vars + `;color-scheme:${app.look.mode}`; });
  const views = [['sheet', 'Sheet'], ['chart', 'Chart'], ['board', 'Board'], ['findings', 'Patterns']] as const;
  const by = $derived.by(() => { const a = app.s?.activity ?? [], l = a[a.length - 1]; return l?.who === 'Claude' ? l.text : ''; });
  function key(e: KeyboardEvent) {
    const typing = (e.target as HTMLElement).matches?.('input:not([type=range]):not([type=checkbox]),textarea,select'), m = e.metaKey || e.ctrlKey;
    if (m && e.key.toLowerCase() === 'k') { e.preventDefault(); app.command = !app.command; }
    else if (m && e.key.toLowerCase() === 'z' && !typing) { e.preventDefault(); app.act({ do: e.shiftKey ? 'redo' : 'undo' }); }
    else if (e.key === 'Escape') { app.command = app.browsing = app.colours = app.combining = app.exporting = false; app.sharing = ''; }
  }
</script>
<svelte:window onkeydown={key} />
{#if app.ready && app.s}
  <div class="app">
    <header>
      <button class="mark" onclick={() => app.act({ do: 'view', view: 'sheet' })} aria-label="Chart-MCP, back to the sheet">Chart-MCP</button>
      <nav aria-label="Views">
        {#each views as [v, n]}<button class:on={app.s.view === v} aria-current={app.s.view === v ? 'page' : undefined} disabled={!app.ds || (v === 'chart' && !app.s.open)} onclick={() => app.act({ do: 'view', view: v, ...(v === 'chart' ? { chart: app.s!.open } : {}) })}>{n}{#if v === 'board' && app.s.board.length}<i>{app.s.board.length}</i>{/if}</button>{/each}
      </nav>
      <button class="find" onclick={() => (app.command = true)}><span>Search charts, columns, actions</span><kbd>⌘K</kbd></button>
      {#if by && Date.now() - app.claude < 6e5}<span class="by" title={by}><b></b>Claude {by}</span>{/if}
      <div class="right">
        <button class="quiet" disabled={!app.s.can_undo} onclick={() => app.act({ do: 'undo' })}>Undo</button>
        <button class="quiet" disabled={!app.s.can_redo} onclick={() => app.act({ do: 'redo' })}>Redo</button>
        <button class="btn" class:on={app.colours} onclick={() => (app.colours = !app.colours)}>Colours <span class="chips">{#each app.look.cat.slice(0, 4) as c}<i style="background:{c}"></i>{/each}</span></button>
        <button class="btn" onclick={() => app.act({ do: 'look', mode: app.look.mode === 'dark' ? 'light' : 'dark' })}>{app.look.mode === 'dark' ? 'Light' : 'Dark'}</button>
      </div>
    </header>
    {#if !app.s.datasets.length}
      <main class="first scroll"><div><h1>Pick some data.</h1><p>Chart-MCP reads it, draws every chart it can make, and never saves a copy.</p></div><Browse /></main>
    {:else}
      <Rail />
      <main class="scroll">{#if app.s.view === 'chart' && app.chart}<ChartView chart={app.chart} />{:else if app.s.view === 'board'}<Board />{:else if app.s.view === 'findings'}<Findings />{:else}<Sheet />{/if}</main>
      {#if app.s.view === 'chart' && app.chart}<Controls chart={app.chart} />{/if}
    {/if}
  </div>
  {#if app.browsing}<div class="veil" role="presentation" onclick={e => e.target === e.currentTarget && (app.browsing = false)}><div class="float dlg"><Browse /></div></div>{/if}
  {#if app.combining}<div class="veil" role="presentation" onclick={e => e.target === e.currentTarget && (app.combining = false)}><Combine /></div>{/if}
  {#if app.sharing}<Share />{/if}
  {#if app.colours}<Colours />{/if}
  {#if app.command}<Command />{/if}
{:else if app.ready}<div class="down"><h1>Chart-MCP isn’t running.</h1><p class="cap">Open Chart-MCP.command, then reload this page.</p></div>{/if}
{#if app.offline && app.s}<div class="note bad" role="alert">Chart-MCP stopped. Start it again and this page will reconnect. Open data will need picking again.</div>
{:else if app.toast}<div class="note" class:bad={app.toast.bad} role="status">{app.toast.text}</div>
{:else if app.busy}<div class="note" role="status">{app.busy}…</div>{/if}
<style>
  .app{display:grid;grid-template:52px minmax(0,1fr)/272px minmax(0,1fr) auto;height:100%}
  header{grid-column:1/-1;display:flex;align-items:center;gap:20px;border-bottom:1px solid var(--rule);padding:0 16px}
  .mark{font:500 19px/1 var(--serif);letter-spacing:.14em;width:236px;flex:none}
  nav{display:flex;gap:18px;align-self:stretch}nav button{border-bottom:2px solid transparent;border-top:2px solid transparent;color:var(--mid);font-size:13px}nav button.on{color:var(--ink);border-bottom-color:var(--ink)}nav button:hover:not(:disabled){color:var(--ink)}nav i{font-style:normal;font-size:10.5px;margin-left:5px}
  .find{flex:0 1 300px;min-width:120px;display:flex;justify-content:space-between;gap:10px;border:1px solid var(--rule);border-radius:3px;padding:5px 9px;color:var(--mid);font-size:11.5px;margin-left:12px;overflow:hidden;white-space:nowrap}.find:hover{border-color:var(--line)}.find span{overflow:hidden;text-overflow:ellipsis}kbd{font:inherit}
  .by{font-size:11.5px;color:var(--mid);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}.by b{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--accent);margin-right:7px}
  .right{margin-left:auto;display:flex;gap:14px;align-items:center;flex:none}.chips{display:inline-flex;gap:2px;margin-left:5px}.chips i{width:8px;height:8px;border-radius:50%}
  main{min-width:0;grid-row:2}.first{grid-column:1/-1;padding:56px 24px 40px;display:flex;flex-direction:column;align-items:center;gap:28px}.first>div{width:min(820px,100%)}.first h1{font-size:52px}.first p{font:15px/1.5 var(--serif);color:var(--mid);margin-top:8px}
  .dlg{width:min(820px,100%);padding:16px}
  .note{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--ink);color:var(--page);padding:9px 15px;border-radius:3px;font-size:11.5px;z-index:60;max-width:min(640px,90vw);animation:in .15s}.note.bad{background:var(--bad);color:var(--card)}
  .down{height:100%;display:grid;place-content:center;text-align:center;gap:10px}
  @media(max-width:1180px){.app{grid-template-columns:220px minmax(0,1fr) auto}.mark{width:184px}.by{display:none}}
  @media(max-width:820px){.app{grid-template:auto auto minmax(660px,1fr) auto/minmax(0,1fr);overflow-y:auto}header{flex-wrap:wrap;padding:10px 12px;gap:10px 16px}.mark{width:auto}.find{display:none}main{grid-row:3}}
</style>
