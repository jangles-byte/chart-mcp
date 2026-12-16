// Colour maths. Everything is built in OKLCH, where equal steps look equal, and turned into hex at the end.
export type Oklch = [number, number, number];
const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const toLin = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toGam = (c: number) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
export const hexLin = (h: string) => [1, 3, 5].map(i => toLin(parseInt(h.slice(i, i + 2), 16) / 255));
export const linHex = (l: number[]) => '#' + l.map(c => Math.round(clamp(toGam(clamp(c))) * 255).toString(16).padStart(2, '0')).join('');
export function linLab([r, g, b]: number[]) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
export function labLin([L, a, b]: number[]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}
export function lch(L: number, C: number, h: number): string {
  const r = (h * Math.PI) / 180;
  for (let c = C; c >= 0; c -= 0.004) { const x = labLin([L, c * Math.cos(r), c * Math.sin(r)]); if (x.every(v => v > -0.0005 && v < 1.0005)) return linHex(x); }
  return linHex(labLin([L, 0, 0]));
}
export function toLch(hex: string): Oklch { const [L, a, b] = linLab(hexLin(hex)); return [L, Math.hypot(a, b), ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360]; }
export const lum = (hex: string) => { const [r, g, b] = hexLin(hex); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
export const contrast = (a: string, b: string) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
export const mix = (a: string, b: string, t: number) => { const x = linLab(hexLin(a)), y = linLab(hexLin(b)); return linHex(labLin(x.map((v, i) => v + (y[i] - v) * t))); };
export const inkOn = (fill: string) => (contrast(fill, '#ffffff') >= 3.2 ? '#ffffff' : '#16120e');

// Colour-blindness simulation: Machado, Oliveira & Fernandes (2009), full severity, linear RGB.
const CVD = { protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]], deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]] };
const sim = (hex: string, m: number[][]) => { const l = hexLin(hex); return linLab(m.map(r => clamp(r[0] * l[0] + r[1] * l[1] + r[2] * l[2]))); };
const dE = (a: number[], b: number[]) => 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
export const gapNormal = (a: string, b: string) => dE(linLab(hexLin(a)), linLab(hexLin(b)));
export const gapBlind = (a: string, b: string) => Math.min(dE(sim(a, CVD.protan), sim(b, CVD.protan)), dE(sim(a, CVD.deutan), sim(b, CVD.deutan)));

export interface PaletteReport { ok: boolean; warnings: string[]; blind: number; normal: number; contrast: number }
/** Neighbours must stay apart for everyone, including red-green colour-blind readers, and show up on the page. */
export function checkPalette(cols: string[], surface: string): PaletteReport {
  let blind = 99, normal = 99, low = 99; const warnings: string[] = [];
  cols.forEach((c, i) => { low = Math.min(low, contrast(c, surface)); if (i) { blind = Math.min(blind, gapBlind(cols[i - 1], c)); normal = Math.min(normal, gapNormal(cols[i - 1], c)); } });
  if (blind < 8) warnings.push('Two neighbouring colours look alike to colour-blind readers.');
  if (normal < 15) warnings.push('Two neighbouring colours look alike to everyone.');
  if (low < 2) warnings.push('One colour is too close to the background.');
  return { ok: !warnings.length, warnings, blind, normal, contrast: low };
}
