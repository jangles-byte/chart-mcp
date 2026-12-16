/** Notes people write: blank lines make paragraphs, "# " a heading, "- " a list item, **two stars** bold. Nothing else. */
export interface Block { k: 'h' | 'li' | 'p'; t: string }
export function blocks(s: string): Block[] {
  const out: Block[] = []; let para: string[] = []; const end = () => { if (para.length) out.push({ k: 'p', t: para.join('\n') }); para = []; };
  for (const raw of (s || '').split('\n')) { const l = raw.trimEnd(), h = /^#{1,3}\s+(.+)/.exec(l), li = /^\s*[-*•]\s+(.+)/.exec(l); if (!l.trim()) end(); else if (h) { end(); out.push({ k: 'h', t: h[1] }); } else if (li) { end(); out.push({ k: 'li', t: li[1] }); } else para.push(l); }
  end(); return out;
}
/** Text split into plain and bold runs. */
export const runs = (t: string): { b: boolean; t: string }[] => t.split(/(\*\*[^*\n]+\*\*)/).filter(Boolean).map(q => (/^\*\*[^*]+\*\*$/.test(q) ? { b: true, t: q.slice(2, -2) } : { b: false, t: q }));
export const bare = (t: string) => runs(t).map(r => r.t).join('');
export const esc = (s: unknown) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
/** As web page markup. Everything typed is escaped, so a note can never be code. */
export function html(s: string): string {
  const line = (t: string) => runs(t).map(r => (r.b ? `<b>${esc(r.t)}</b>` : esc(r.t))).join('').replace(/\n/g, '<br>'), bs = blocks(s); let out = '';
  bs.forEach((b, i) => { if (b.k === 'li') { if (bs[i - 1]?.k !== 'li') out += '<ul>'; out += `<li>${line(b.t)}</li>`; if (bs[i + 1]?.k !== 'li') out += '</ul>'; } else out += b.k === 'h' ? `<h2>${line(b.t)}</h2>` : `<p>${line(b.t)}</p>`; }); return out;
}
/** Broken into lines that fit a width, for pictures. `wide` measures a string at a size. */
export function lines(s: string, w: number, wide: (t: string, z: number) => number, z = 14): { t: string; z: number; gap: number; dx: number }[] {
  const out: { t: string; z: number; gap: number; dx: number }[] = [];
  blocks(s).forEach((b, i) => { const size = b.k === 'h' ? z * 1.35 : z, dx = b.k === 'li' ? z : 0; b.t.split('\n').forEach((para, j) => { let cur = '', first = true; const put = (t: string) => { out.push({ t: (b.k === 'li' && first ? '•  ' : '') + t, z: size, gap: first && !j && i ? z * .6 : 0, dx: b.k === 'li' && !first ? dx : 0 }); first = false; }; for (const word of bare(para).split(/\s+/)) { const next = cur ? cur + ' ' + word : word; if (cur && wide(next, size) > w - dx) { put(cur); cur = word; } else cur = next; } if (cur) put(cur); }); });
  return out;
}
