import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { evaluateHornerAtX, normalizeX, X_MAX } from "../src/core/invsqrtMath";

describe("VQCC invsqrt Studio — TypeScript Horner D2 Math Mirror", () => {
  it("normalizes every fuzzed x in [1, 3_133_452] into [2^21, 2^22 - 1] with valid QROM address", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: X_MAX }), (x) => {
        const n = normalizeX(x);
        expect(n.mInt).toBeGreaterThanOrEqual(1 << 21);
        expect(n.mInt).toBeLessThan(1 << 22);
        expect(n.shift).toBeGreaterThanOrEqual(0);
        expect(n.shift).toBeLessThanOrEqual(21);
        expect(n.addr).toBeGreaterThanOrEqual(0);
        expect(n.addr).toBeLessThan(256);
        expect(n.sHi).toBeGreaterThanOrEqual(0);
        expect(n.sHi).toBeLessThanOrEqual(10);
      }),
      { numRuns: 200 }
    );
  });

  it("matches exact boundary & global worst_x inputs strictly within 2^-24/sqrt(x) tolerance", () => {
    const cases = [1, 2, 3, 4, 7, 16, 255, 1024, 65536, 1_048_576, 2_097_152, 2_098_047, 2_114_047, X_MAX];
    for (const x of cases) {
      const r = evaluateHornerAtX(x);
      expect(r.passed).toBe(true);
      expect(r.errRatio).toBeLessThan(1.0);
    }
  });
});
