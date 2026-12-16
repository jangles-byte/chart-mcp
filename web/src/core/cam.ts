/** A small camera for 3D charts: turn, tilt, a little perspective. Everything stays vector, so exports and Claude's view match the screen. */
export class Cam {
  private cy: number; private sy: number; private cx: number; private sx: number;
  constructor(turn: number, tilt: number, public size: number, public ox: number, public oy: number, public depth = .22) { const a = turn * Math.PI / 180, b = tilt * Math.PI / 180; this.cy = Math.cos(a); this.sy = Math.sin(a); this.cx = Math.cos(b); this.sx = Math.sin(b); }
  /** x, y on the floor and z up, each from -0.5 to 0.5. Returns screen x, y and how near the point is. */
  at(x: number, y: number, z: number): [number, number, number] { const X = x * this.cy - y * this.sy, Y = x * this.sy + y * this.cy, d = Y * this.cx - z * this.sx, v = Y * this.sx + z * this.cx, k = 1 / (1 + this.depth * d); return [this.ox + X * k * this.size, this.oy - v * k * this.size, -d]; }
  /** The corner of the floor furthest away, as signs. */
  back(): [number, number] { return [this.sy >= 0 ? 1 : -1, this.cy >= 0 ? 1 : -1]; }
}
