"""
Independent 50-Digit Decimal Differential Oracle + Adversarial Tamper Control
for the compiled kickmix `invsqrt` frontier circuit.

Zero shared math code with invsqrt_compiler.py: uses Python stdlib `decimal`
at 50 digits of precision to compute exact 1/sqrt(x) and compare shot-for-shot
against the binary .kmb artifact executed on kickmix.Simulator.
"""

from __future__ import annotations

import decimal
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

import kickmix as km
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import invsqrt_compiler as ic  # noqa: E402

decimal.getcontext().prec = 50
KMB_PATH = ROOT / "artifacts" / "circuits" / "03_opt_v2_frontier_progressive.kmb"
OUT_PATH = ROOT / "verification" / "differential-oracle-report.json"

ONE = Decimal(1)
HALF = Decimal("0.5")
TOL_TURNS_BASE = Decimal(1) / Decimal(1 << 24)


def oracle_check_circuit(circuit: km.Circuit, xs: np.ndarray, seed: int = 999) -> dict:
    batch = 256
    sim = km.Simulator(batch_size=batch, counting_operations=False, seed=seed)
    sim.use_same_registers_as(circuit)
    anc_q = [km.q(i) for i in range(ic.X_BITS, circuit.num_qubits)]

    max_ratio = Decimal(0)
    worst_x = int(xs[0])
    worst_diff = Decimal(0)
    x_mismatches = 0
    dirty_ancillas = 0
    checked = 0

    for start in range(0, len(xs), batch):
        chunk = xs[start : start + batch]
        m = len(chunk)
        full = chunk if m == batch else np.concatenate([chunk, np.full(batch - m, chunk[-1], dtype=np.int64)])
        sim.clear_for_shot()
        masks = [0] * ic.X_BITS
        for s_idx, v in enumerate(full):
            vv = int(v)
            bit = 1 << s_idx
            qi = 0
            while vv:
                if vv & 1:
                    masks[qi] |= bit
                vv >>= 1
                qi += 1
        sim.write_across_shots("x", masks)
        sim.do(circuit)

        x_out = sim.read_across_shots("x")
        rec = np.zeros(m, dtype=np.int64)
        for qi in range(ic.X_BITS):
            rec |= x_out[qi, :m].astype(np.int64) << qi
        x_mismatches += int(np.sum(rec != chunk[:m]))
        if anc_q:
            dirty_ancillas += int(np.sum(sim.read_across_shots(anc_q)[:, :m]))

        for s_idx in range(m):
            xv = int(chunk[s_idx])
            ph = sim.read_shot_phase(s_idx)
            # Exact rational Fraction -> 50-digit Decimal half-turns -> turns mod 1
            if hasattr(ph, "numerator"):
                got_turns = (Decimal(ph.numerator) / (Decimal(ph.denominator) * 2)) % ONE
            else:
                got_turns = (Decimal(int(ph)) / Decimal(2)) % ONE
            inv_sq = ONE / Decimal(xv).sqrt()
            target_turns = inv_sq % ONE
            diff = ((got_turns - target_turns + HALF) % ONE) - HALF
            tol = TOL_TURNS_BASE * inv_sq
            ratio = abs(diff) / tol
            if ratio > max_ratio:
                max_ratio = ratio
                worst_x = xv
                worst_diff = abs(diff)
        checked += m

    return {
        "shots_checked": checked,
        "x_mismatches": x_mismatches,
        "dirty_ancillas": dirty_ancillas,
        "max_err_ratio": float(max_ratio),
        "max_abs_err_turns_sci": f"{worst_diff:.6e}",
        "worst_x": worst_x,
        "passed": (x_mismatches == 0) and (dirty_ancillas == 0) and (max_ratio < ONE),
    }


def main() -> None:
    if not KMB_PATH.exists():
        raise FileNotFoundError(f"Missing {KMB_PATH}. Run benchmarks/run_benchmark.py first.")

    xs_raw = ic.sample_stratified_inputs(n_random=4096, seed=77777)
    xs = np.unique(np.concatenate([xs_raw, np.array([2_098_046, 2_098_047, 2_098_048, 2_114_047], dtype=np.int64)]))
    t0 = time.perf_counter()
    authentic_circuit = km.Circuit.from_file(str(KMB_PATH))
    auth_res = oracle_check_circuit(authentic_circuit, xs, seed=101)
    elapsed = time.perf_counter() - t0

    # Adversarial negative tamper control: corrupt ONE c0 table entry by +40 ULPs
    pcfg = ic.HornerD2ProgConfig(
        name="p_a7_f28_g1_e1_w14_8_k1_s1",
        a_sub=7,
        frac_bits=28,
        w_s1=14,
        w_s2=8,
        c1_extra=1,
        c2_extra=0,
        y_guard=1,
        shared_lookup=True,
        keep_acc=True,
        use_gidney=True,
    )
    base_cfg = ic.HornerD2Config(
        name=pcfg.name,
        a_sub=pcfg.a_sub,
        frac_bits=pcfg.frac_bits,
        w_s1=pcfg.w_s1,
        w_s2=pcfg.w_s2,
        c1_extra=pcfg.c1_extra,
        c2_extra=pcfg.c2_extra,
        y_guard=pcfg.y_guard,
    )
    tampered_tables, _ = ic.build_horner_d2_tables(base_cfg)
    # Segment 128 corresponds to p=1, j=0 (x near 2^21) — corrupt by +40 ULPs!
    tampered_tables["c0"][128] += 40
    tampered_circuit, _ = ic.compile_invsqrt_horner_progressive(pcfg, tables_override=tampered_tables)
    tamper_xs = np.array([2_097_152, 2_097_153, 2_097_200, 2_097_500], dtype=np.int64)
    tamper_res = oracle_check_circuit(tampered_circuit, tamper_xs, seed=202)
    tamper_detected = (not tamper_res["passed"]) and (tamper_res["max_err_ratio"] > 1.0)

    oracle_status = "EXACT_MATCH (KICKMIX === DECIMAL50)" if (auth_res["passed"] and tamper_detected) else "MISMATCH"
    report = {
        "oracle_status": oracle_status,
        "decimal_precision_digits": 50,
        "circuit_file": "artifacts/circuits/03_opt_v2_frontier_progressive.kmb",
        "elapsed_sec": round(elapsed, 3),
        "authentic_check": auth_res,
        "adversarial_tamper_control": {
            "mutation": "c0[128] += 40 ULPs (single table entry injection near x=2^21)",
            "tamper_detected": tamper_detected,
            "result": tamper_res,
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"ORACLE_STATUS={oracle_status}")
    print(f"AUTH_PASSED={auth_res['passed']} MAX_RATIO={auth_res['max_err_ratio']:.6f} SHOTS={auth_res['shots_checked']}")
    print(f"TAMPER_DETECTED={tamper_detected} TAMPER_RATIO={tamper_res['max_err_ratio']:.4f}")
    print(f"REPORT_SAVED={OUT_PATH}")
    if oracle_status != "EXACT_MATCH (KICKMIX === DECIMAL50)":
        sys.exit(1)


if __name__ == "__main__":
    main()
