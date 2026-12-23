# VQCC `invsqrt` Studio — Verifiable Quantum Circuit Compression

**Google Quantum AI — Verifiable Quantum Circuit Compilation (`$150,000`, Kaggle · Benchmark I: `invsqrt`)**
Licensed under **Apache-2.0** (matching official VQCC `/rules` `WINNER LICENSE TYPE: Apache 2.0`).

- **Live Studio Dashboard:** https://dividendforensics.github.io/vqcc-invsqrt-studio/
- **GitHub Repository:** https://github.com/dividendforensics/vqcc-invsqrt-studio
- **Ready-to-Drop Kaggle Circuit:** [`artifacts/circuits/03_opt_v2_frontier_progressive.kmb`](artifacts/circuits/03_opt_v2_frontier_progressive.kmb) (rename to `invsqrt.kmb` inside `submission.zip`)
- **Official Rules Audit (Verbatim + `미확인` tags):** [`docs/OFFICIAL_RULES_AUDIT.md`](docs/OFFICIAL_RULES_AUDIT.md)
- **Muse Submission Pack:** [`docs/MUSE-SUBMISSION-PACK.md`](docs/MUSE-SUBMISSION-PACK.md)

## Measured Compression Results (Official `kickmix==1.0.0`)

Target specification (public Benchmark I — Fusion Energy):
`|x>|0> -> exp(2 * pi * i / sqrt(x)) |x>|0>` for `x in [1, 3,133,452]` (22-qubit register `x`), phase error at most `2^-24 / sqrt(x)` turns, zero dirty ancillas.

| Architecture | Qubits | Toffoli-like | T-like | Z_POW (≥4) | Cost (Raw `Q × Teq`) | Cost (Gridsynth 84T) | Compression (Raw) | Toffoli Cut | Max Err Ratio | Verified Shots | PASS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `01_baseline_linear_schoolbook` | 122 | 26,446 | 1 | 36 | 3,226,442 | 3,318,674 | 1.00× | 1.00× | 0.4242 | 8,200 | True |
| `02_opt_v1_horner_gidney` | 122 | 3,649 | 1 | 35 | 445,208 | 534,878 | **7.25×** | **7.25×** | 0.9608 | 8,200 | True |
| `03_opt_v2_frontier_progressive` | 156 | **2,159** | 1 | 35 | **336,843** | **451,503** | **9.58×** | **12.25×** | 0.9608 | **156,648** | True |

## Key Algorithmic Innovations
1. **5-Stage In-Place CLZ Octave Normalization:** Maps every `x in [1, 3,133,452]` into `[2^21, 2^22 - 1]` with `0` extra address-decoding Toffolis.
2. **1-Clifford-X Midpoint Centering:** A single `X` gate on the MSB centers `delta` around each interval midpoint, cutting quadratic error 8× at zero Toffoli cost.
3. **Horner Factorization (`y = c0 - s · (c1 - c2 · s_hi)`):** Replaces `O(w²)` quadratic pair products with two compact multiply-adds.
4. **Single Shared 256-Segment QROM + Gidney `del_lookup`:** Packs `(c0 | c1 | c2)` into one unary pass with 0-Toffoli measurement-based uncomputation (`len(address) = 8`, sidestepping the `kickmix 1.0.0` `del_lookup` clean-qubit error observed at `len(address) >= 10`).
5. **Progressive-Width Unsigned Accumulator + `init_and`/`del_and`:** Accumulates partial products into a minimal dynamically widened unsigned register (strictly overflow-free, Z3-proved in `T4`), eliminating redundant full-width controlled adders.

## Verification Artifacts
- **Exhaustive Domain Audit:** **`0 / 3,133,452` failures** (`max_err_ratio = 0.96085` at global worst `x = 2,098,047`).
- **50-Digit Decimal Differential Oracle:** `EXACT_MATCH (KICKMIX === DECIMAL50)`, `AUTH_PASSED=True`, `MAX_RATIO=0.960848`, adversarial `+40 ULP` tamper rejected (`TAMPER_DETECTED=True`, `TAMPER_RATIO=2.3818`).
- **Z3 SMT Formal Proofs:** `6/6 PROVED (UNSAT)` (`verification/z3-proof-report.json`).
- **Test Suites:** `pytest` `7/7 passed`; `web` Vitest + `fast-check` (200 fuzzed runs) passing.

## Reproduce Locally
```powershell
pip install kickmix==1.0.0 numpy scipy z3-solver pytest
python benchmarks/run_benchmark.py
python verification/differential_oracle.py
python verification/z3_proofs.py
python -m pytest -v
```
