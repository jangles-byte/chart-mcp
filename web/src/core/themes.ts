import { lch, mix, toLch } from './color';
import cats from './palettes.json';

// ---- The page around the charts. Each theme is one hue and one accent; light and dark are built as siblings.
export interface UiSeed { id: string; name: string; hue: number; tint: number; accent: number; chroma: number }
export const UI: UiSeed[] = [
  { id: 'paper', name: 'Paper', hue: 84, tint: 0.013, accent: 250, chroma: 0.12 },
  { id: 'plain', name: 'Plain', hue: 250, tint: 0.002, accent: 255, chroma: 0.14 },
  { id: 'slate', name: 'Slate', hue: 248, tint: 0.014, accent: 48, chroma: 0.13 },
  { id: 'moss', name: 'Moss', hue: 135, tint: 0.016, accent: 148, chroma: 0.1 },
  { id: 'clay', name: 'Clay', hue: 42, tint: 0.018, accent: 36, chroma: 0.14 },
  { id: 'plum', name: 'Plum', hue: 325, tint: 0.015, accent: 345, chroma: 0.14 },
  { id: 'tide', name: 'Tide', hue: 205, tint: 0.017, accent: 205, chroma: 0.1 },
  { id: 'lamp', name: 'Lamp', hue: 70, tint: 0.028, accent: 62, chroma: 0.13 },
];
export interface Ui { page: string; card: string; well: string; ink: string; mid: string; dim: string; rule: string; line: string; accent: string; onAccent: string; bad: string; dark: boolean }
export function ui(seed: UiSeed, dark: boolean): Ui {
  const { hue: h, tint: t, accent: a, chroma: c } = seed, k = (L: number, m = 1) => lch(L, t * m, h);
  return dark
    ? { page: k(0.185), card: k(0.215), well: k(0.26), ink: k(0.935, 0.9), mid: k(0.735), dim: k(0.6), rule: k(0.315), line: k(0.43), accent: lch(0.74, c, a), onAccent: k(0.16), bad: lch(0.7, 0.16, 28), dark }
    : { page: k(0.965), card: k(0.985, 0.6), well: k(0.925, 1.3), ink: k(0.225, 0.9), mid: k(0.475), dim: k(0.6), rule: k(0.885), line: k(0.76), accent: lch(0.47, c, a), onAccent: k(0.985), bad: lch(0.53, 0.17, 32), dark };
}

// ---- The data. `cat` tells things apart, `seq` shows how much, `div` shows which side of zero.
export interface Palette { id: string; name: string; light: string[]; dark: string[]; seq: [number, number]; div: [number, number] }
export const PALETTES: Palette[] = cats as any;

export interface Look { ui: Ui; cat: string[]; seq: (t: number) => string; div: (t: number) => string; pos: string; neg: string; mode: 'light' | 'dark' }
export interface LookChoice { ui: string; chart: string; mode: 'light' | 'dark'; custom: { hue?: number; tint?: number; accent?: number; cat?: string[] } | null }

const ramp = (stops: string[]) => (t: number) => { const x = Math.min(0.99999, Math.max(0, isFinite(t) ? t : 0)) * (stops.length - 1), i = Math.floor(x); return mix(stops[i], stops[i + 1], x - i); };
export function buildLook(ch: LookChoice): Look {
  const dark = ch.mode === 'dark', cu = ch.custom || {};
  const seed = ch.ui === 'custom' ? { id: 'custom', name: 'Yours', hue: cu.hue ?? 84, tint: cu.tint ?? 0.013, accent: cu.accent ?? 250, chroma: 0.12 } : UI.find(u => u.id === ch.ui) || UI[0];
  const p = PALETTES.find(x => x.id === ch.chart) || PALETTES[0], own = ch.chart === 'custom' && cu.cat?.length ? cu.cat : null;
  const u = ui(seed, dark), cat = own ? Array.from({ length: 8 }, (_, i) => own[i] || u.dim) : dark ? p.dark : p.light;
  const [sh, sc] = own ? [toLch(own[0])[2], Math.max(0.06, toLch(own[0])[1])] : p.seq, [cool, warm] = own && own[1] ? [toLch(own[0])[2], toLch(own[1])[2]] : p.div;
  // light mode runs pale to deep; dark mode runs dim to bright, so "more" always stands out from the page
  const S = dark ? [lch(0.29, sc * 0.35, sh), lch(0.42, sc * 0.75, sh), lch(0.56, sc, sh), lch(0.7, sc, sh), lch(0.87, sc * 0.6, sh)] : [lch(0.935, sc * 0.2, sh), lch(0.82, sc * 0.6, sh), lch(0.67, sc, sh), lch(0.51, sc, sh), lch(0.33, sc * 0.75, sh)];
  const arm = (h: number) => (dark ? [lch(0.45, 0.08, h), lch(0.6, 0.13, h), lch(0.76, 0.13, h)] : [lch(0.83, 0.07, h), lch(0.65, 0.14, h), lch(0.46, 0.15, h)]);
  const A = arm(cool), B = arm(warm), z = dark ? lch(0.3, 0.004, seed.hue) : lch(0.925, 0.006, seed.hue);
  return { ui: u, cat, seq: ramp(S), div: ramp([B[2], B[1], B[0], z, A[0], A[1], A[2]]), pos: dark ? A[2] : lch(0.5, 0.135, cool), neg: dark ? B[2] : lch(0.54, 0.165, warm), mode: ch.mode };
}
