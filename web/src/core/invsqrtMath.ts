/**
 * Exact TypeScript Horner D2 `invsqrt` explorer matching the compiled
 * kickmix 1.0.0 frontier circuit (`a7_f28_g1_e1_w14_8`).
 */

export const X_MAX = 3_133_452;
export const A_SUB = 7;
export const FRAC_BITS = 28;
export const Y_GUARD = 1;
export const C1_EXTRA = 1;
export const W_S1 = 14;
export const W_S2 = 8;
export const TOL_TURNS_REL = 2 ** -24;

export interface NormalizationResult {
  x: number;
  shift: number;
  s0: number;
  sHi: number;
  p: number;
  mInt: number;
  segJ: number;
  addr: number;
  targetTurns: number;
  tolTurns: number;
  deltaSigned14: number;
  deltaSigned8: number;
}

export function normalizeX(rawX: number): NormalizationResult {
  const x = Math.max(1, Math.min(X_MAX, Math.floor(rawX)));
  const bitLen = Math.floor(Math.log2(x)) + 1;
  const fixedBitLen = (1 << bitLen) <= x ? bitLen + 1 : (1 << (bitLen - 1)) > x ? bitLen - 1 : bitLen;
  const shift = 21 - (fixedBitLen - 1);
  const mInt = x * 2 ** shift;
  const s0 = shift & 1;
  const sHi = shift >> 1;
  const p = 1 - s0;
  const rem = 21 - A_SUB; // 14
  const segJ = (mInt >> rem) - (1 << A_SUB);
  const addr = (p << A_SUB) | segJ;
  const uFull = mInt & ((1 << rem) - 1);
  const deltaSigned14 = uFull - (1 << (W_S1 - 1));
  const deltaSigned8 = (uFull >> (rem - W_S2)) - (1 << (W_S2 - 1));
  const invSq = 1 / Math.sqrt(x);
  return {
    x,
    shift,
    s0,
    sHi,
    p,
    mInt,
    segJ,
    addr,
    targetTurns: invSq % 1,
    tolTurns: TOL_TURNS_REL * invSq,
    deltaSigned14,
    deltaSigned8,
  };
}

export interface HornerEvalResult extends NormalizationResult {
  c0: number;
  c1: number;
  c2: number;
  yEstTurns: number;
  absErrTurns: number;
  errRatio: number;
  passed: boolean;
}

/** Evaluates exact centered Chebyshev quadratic polynomial for any x in [1, 3_133_452]. */
export function evaluateHornerAtX(rawX: number): HornerEvalResult {
  const norm = normalizeX(rawX);
  const step = 2 ** -A_SUB;
  const halfM = 0.5 * step;
  const midM = 1 + (norm.segJ + 0.5) * step;
  const scaleM = norm.p === 1 ? 2 : 1;

  // 3 Chebyshev nodes on [lo, hi]
  const nodes = [0, 1, 2].map((k) => midM + halfM * Math.cos(((2 * k + 1) * Math.PI) / 6));
  const ys = nodes.map((m) => 1 / Math.sqrt(scaleM * m));
  const ds = nodes.map((m) => (m - midM) / halfM);

  // Exact Lagrange interpolation at d = 0, d', d'' -> polynomial coefficients in u = d/halfM
  const [x0, x1, x2] = ds;
  const [y0, y1, y2] = ys;
  const l0 = y0 / ((x0 - x1) * (x0 - x2));
  const l1 = y1 / ((x1 - x0) * (x1 - x2));
  const l2 = y2 / ((x2 - x0) * (x2 - x1));
  const c0 = l0 * x1 * x2 + l1 * x0 * x2 + l2 * x0 * x1;
  const c1 = -(l0 * (x1 + x2) + l1 * (x0 + x2) + l2 * (x0 + x1)) / halfM;
  const c2 = (l0 + l1 + l2) / (halfM * halfM);

  const dM = norm.deltaSigned14 / 2 ** 21;
  const dM2 = norm.deltaSigned8 / 2 ** (A_SUB + W_S2);
  const t1 = -c1 - c2 * dM2;
  const yM = c0 - dM * t1;
  const rawTurns = yM * 2 ** (norm.sHi - 10);
  const yEstTurns = ((rawTurns % 1) + 1) % 1;
  const diff = (((yEstTurns - norm.targetTurns + 0.5) % 1) + 1) % 1 - 0.5;
  const absErrTurns = Math.abs(diff);
  const errRatio = absErrTurns / norm.tolTurns;

  return {
    ...norm,
    c0,
    c1: -c1,
    c2,
    yEstTurns,
    absErrTurns,
    errRatio,
    passed: errRatio < 1.0,
  };
}
