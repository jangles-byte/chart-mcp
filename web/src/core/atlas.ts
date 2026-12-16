import * as d3 from 'd3';
import { feature, mesh } from 'topojson-client';
import spell from '../../../chart_mcp/geo.json';
/** Map outlines, fetched from Chart-MCP itself the first time a map is drawn. */
export type Shapes = { list: any[]; by: Map<string, any>; edges: any };
const got: Record<string, Shapes> = {};
const SRC: Record<string, [() => Promise<any>, string]> = { world: [() => import('world-atlas/countries-50m.json'), 'countries'], us: [() => import('us-atlas/states-10m.json'), 'states'], county: [() => import('us-atlas/counties-10m.json'), 'counties'] };
export async function loadAtlas(k: string) { if (got[k]) return; const [f, o] = SRC[k], m = await f(), t = m.default || m, fc: any = feature(t, t.objects[o]); fc.features.forEach((q: any) => fixWinding(q)); got[k] = { list: fc.features, by: new Map(fc.features.map((q: any) => [k === 'county' ? String(q.id).padStart(5, '0') : q.properties.name, q])), edges: mesh(t, t.objects[o], (a: any, b: any) => a !== b) }; }
const fixWinding = (q: any) => { if (d3.geoArea(q) > 2 * Math.PI) { const r = (c: any[]) => c.forEach(p => p.reverse()); q.geometry.type === 'Polygon' ? r(q.geometry.coordinates) : q.geometry.coordinates.forEach(r); } };
export const atlas = (k: string) => got[k];
const C = (spell as any).countries, S = (spell as any).states;
/** Turn however the file spells a place into the name the outlines use. */
export function place(v: any, kind: string): string | undefined { const s = String(v).trim(); if (kind === 'county') return s.replace(/\.0$/, '').padStart(5, '0'); const t = (kind === 'us' ? S : C) as Record<string, string>; return t[s.toLowerCase()]; }
