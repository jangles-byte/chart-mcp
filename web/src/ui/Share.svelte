<script lang="ts">
  import { app } from '../lib/app.svelte'; import * as cap from '../lib/capture'; import { metaOf, titleOf } from '../core/render';
  const board = app.sharing === 'board', c = board ? null : app.chart!, s = app.s!, title = board ? s.board_title : titleOf(c!, metaOf(s.datasets.find(d => d.id === c!.ds)));
  let note = $state(board ? s.board_note : c!.note), by = $state(''), numbers = $state(false), busy = $state(''), first: HTMLTextAreaElement;
  const file = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'chart-mcp', touch = typeof navigator.share === 'function';
  const keep = async () => { if (note !== (board ? app.s!.board_note : app.s!.charts[c!.id].note)) await app.act(board ? { do: 'board', note } : { do: 'tweak', chart: c!.id, note }); };
  const bytes = (url: string) => Uint8Array.from(atob(url.split(',')[1]), q => q.charCodeAt(0));
  async function make(kind: 'html' | 'png'): Promise<File> {
    await keep(); const now = () => app.s!.charts[c!.id];
    if (kind === 'html') return new File([await (board ? cap.boardPage({ numbers, by: by.trim() }) : cap.chartPage(now(), { numbers, by: by.trim() }))], file + '.html', { type: 'text/html' });
    const r = board ? await cap.boardDrawing(1600) : await cap.drawing(now()); return new File([bytes(await cap.png(r.svg, r.w, r.h, 2))], file + '.png', { type: 'image/png' });
  }
  async function go(how: 'send' | 'page' | 'picture' | 'copy') {
    busy = how; try {
      if (how === 'copy') { await navigator.clipboard.write([new ClipboardItem({ 'image/png': make('png') })]); app.say('Picture copied. Paste it anywhere.'); }
      else { const f = await make(how === 'picture' ? 'png' : 'html');
        if (how === 'send') { if (!navigator.canShare?.({ files: [f] })) throw Error('This browser can’t send files. Save the page and attach it instead.'); await navigator.share({ files: [f], title }); }
        else { const a = document.createElement('a'); a.href = URL.createObjectURL(f); a.download = f.name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); app.say(`Saved ${f.name} to your downloads`); } }
      app.sharing = '';
    } catch (e: any) { if (e.name !== 'AbortError') app.say(e.name === 'NotAllowedError' ? 'The browser blocked that. Save the page and attach it instead.' : e.message, true); } busy = '';
  }
  const close = async () => { await keep(); app.sharing = ''; };
  $effect(() => first.focus());
</script>
<div class="veil" role="presentation" onclick={e => e.target === e.currentTarget && close()}><div class="float w" role="dialog" aria-modal="true" aria-label="Share">
  <h2>Share this {board ? 'board' : 'chart'}</h2><p class="what">{title}</p>
  <label>Note <span class="cap">(optional)</span><textarea bind:this={first} bind:value={note} rows="5" placeholder="What should people notice?"></textarea></label>
  <label>From <span class="cap">(optional)</span><input type="text" bind:value={by} maxlength="80" placeholder="Your name or team" autocomplete="off" /></label>
  <label class="ck"><input type="checkbox" bind:checked={numbers} />Add a table of the numbers under {board ? 'each chart' : 'the chart'}</label>
  <div class="acts">{#if touch}<button class="btn main" disabled={!!busy} onclick={() => go('send')}>Send…</button>{/if}<button class="btn" class:main={!touch} disabled={!!busy} onclick={() => go('page')}>Save as a page</button><button class="btn" disabled={!!busy} onclick={() => go('picture')}>Save as a picture</button><button class="btn" disabled={!!busy} onclick={() => go('copy')}>Copy picture</button></div>
  <p class="cap">{busy ? 'Making it…' : 'The page is one file that opens in any browser, on a phone too. It holds the numbers drawn in it, so anyone with the file can read those. Nothing is uploaded.'}</p>
</div></div>
<style>.w{width:min(540px,100%);padding:22px 24px;display:grid;gap:14px;max-height:88vh;overflow:auto}h2{font-size:24px}.what{font:15px/1.4 var(--serif);color:var(--mid);margin-top:-10px}label{display:grid;gap:5px;font-size:11.5px}label:not(.ck){grid-template-columns:auto 1fr;column-gap:6px}label textarea,label input[type=text]{grid-column:1/-1}textarea{font:15px/1.5 var(--serif);resize:vertical}.ck{display:flex;gap:9px;align-items:center}.acts{display:flex;gap:8px;flex-wrap:wrap}</style>
