"""
pytest suite verifying Google Quantum AI VQCC `invsqrt` compiler,
.kmb round-trip, kickmix simulation, differential oracle, and Z3 6/6 UNSAT proofs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import kickmix as km
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import invsqrt_compiler as ic  # noqa: E402


def test_benchmark_report_all_passed_and_monotonic():
    path = ROOT / "artifacts" / "benchmark_report.json"
    assert path.exists(), "Run benchmarks/run_benchmark.py first"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["all_passed"] is True
    e0, e1, e2 = data["entries"]
    assert e2["cost"]["cost_raw"] < e1["cost"]["cost_raw"] < e0["cost"]["cost_raw"]
    assert e2["cost"]["toffoli_like"] < e1["cost"]["toffoli_like"] < e0["cost"]["toffoli_like"]
    assert e2["compression_raw"] >= 4.5
    assert e2["verification"]["shots_verified"] >= 100_000
    assert e2["verification"]["x_mismatches"] == 0
    assert e2["verification"]["dirty_ancillas"] == 0
    assert e2["verification"]["max_err_ratio"] < 1.0
    assert data["exhaustive_audit"]["domain_checked"] == 3_133_452
    assert data["exhaustive_audit"]["failures"] == 0
    assert data["exhaustive_audit"]["max_err_ratio"] < 1.0


def test_kmb_roundtrip_and_boundary_inputs():
    kmb = ROOT / "artifacts" / "circuits" / "03_opt_v2_frontier_progressive.kmb"
    assert kmb.exists() and kmb.stat().st_size > 1000
    c = km.Circuit.from_file(str(kmb))
    boundaries = np.array(
        [1, 2, 3, 4, 5, 7, 8, 15, 16, 17, 255, 256, 257, 65535, 65536, 65537, 1_048_575, 1_048_576, 2_097_152, 2_097_153, 2_098_047, 2_114_047, ic.X_MAX - 1, ic.X_MAX],
        dtype=np.int64,
    )
    res = ic.verify_circuit_with_kickmix(c, boundaries, batch_size=64, seed=42)
    assert res["passed"] is True
    assert res["x_mismatches"] == 0
    assert res["dirty_ancillas"] == 0
    assert res["max_err_ratio"] < 1.0


def test_progressive_step_planner_never_overflows():
    for vlen, wpos, sh in [(13, 7, 8), (20, 13, 14), (16, 10, 10)]:
        steps, total_w = ic._plan_progressive_steps(vlen, wpos, sh)
        running = 0
        for _, v_lo, v_hi, dst_lo, cur_w in steps:
            running += ((1 << (v_hi - v_lo)) - 1) << dst_lo
            assert running < (1 << cur_w)
            assert cur_w <= total_w


def test_differential_oracle_and_tamper_rejection():
    path = ROOT / "verification" / "differential-oracle-report.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["oracle_status"] == "EXACT_MATCH (KICKMIX === DECIMAL50)"
    assert data["authentic_check"]["passed"] is True
    assert data["adversarial_tamper_control"]["tamper_detected"] is True
    assert data["adversarial_tamper_control"]["result"]["max_err_ratio"] > 1.0


def test_z3_six_theorems_proved_unsat():
    path = ROOT / "verification" / "z3-proof-report.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["all_proved"] is True
    assert data["status"] == "6/6 PROVED (UNSAT)"
    assert len(data["theorems"]) == 6
    assert all(t["proved"] for t in data["theorems"])


@pytest.mark.parametrize("a_sub,fb,w1,w2", [(7, 27, 14, 8), (8, 27, 13, 6)])
def test_compile_and_simulate_multiple_horner_configs(a_sub: int, fb: int, w1: int, w2: int):
    cfg = ic.HornerD2ProgConfig(
        name=f"test_a{a_sub}", a_sub=a_sub, frac_bits=fb, w_s1=w1, w_s2=w2, y_guard=1, keep_acc=True
    )
    circ, _ = ic.compile_invsqrt_horner_progressive(cfg)
    xs = ic.sample_stratified_inputs(n_random=256, seed=99)
    res = ic.verify_circuit_with_kickmix(circ, xs, batch_size=256, seed=99)
    assert res["passed"] is True
    assert res["dirty_ancillas"] == 0
    assert res["x_mismatches"] == 0


def test_v3_cuccaro_adders_and_lowq_clz():
    import invsqrt_v3 as v3

    rng = np.random.default_rng(2026)
    for m, n in [(1, 6), (4, 4), (4, 9), (8, 16)]:
        for op_name in ("add", "sub", "cadd", "csub"):
            cb = km.CircuitBuilder()
            a = cb.alloc_qubits(m)
            b = cb.alloc_qubits(n)
            ctrl = cb.alloc_qubits(1)[0] if op_name.startswith("c") else None
            dirty = cb.alloc_qubits(8)
            if op_name == "add":
                v3.cuccaro_iadd(cb, a, b, dirty)
            elif op_name == "sub":
                v3.cuccaro_isub(cb, a, b, dirty)
            elif op_name == "cadd":
                v3.cuccaro_ctrl_iadd(cb, a, b, ctrl, dirty)
            else:
                v3.cuccaro_ctrl_isub(cb, a, b, ctrl, dirty)
            circ = cb.finish_circuit()
            bs = 256
            sim = km.Simulator(batch_size=bs, seed=7)
            sim.use_same_registers_as(circ)
            av = rng.integers(0, 1 << m, size=bs, dtype=np.int64)
            bv = rng.integers(0, 1 << n, size=bs, dtype=np.int64)
            cv = rng.integers(0, 2, size=bs, dtype=np.int64) if ctrl is not None else np.ones(bs, dtype=np.int64)
            dv = rng.integers(0, 1 << 8, size=bs, dtype=np.int64)
            av[:4] = [0, (1 << m) - 1, (1 << m) - 1, 1]
            bv[:4] = [0, (1 << n) - 1, (1 << n) - (1 << m), (1 << n) - 1]
            sim.write_across_shots(km.array(a), ((av[None, :] >> np.arange(m)[:, None]) & 1).astype(bool))
            sim.write_across_shots(km.array(b), ((bv[None, :] >> np.arange(n)[:, None]) & 1).astype(bool))
            sim.write_across_shots(km.array(dirty), ((dv[None, :] >> np.arange(8)[:, None]) & 1).astype(bool))
            if ctrl is not None:
                sim.write_across_shots(km.array([ctrl]), cv[None, :].astype(bool))
            sim.do(circ)
            a_out = (1 << np.arange(m)) @ sim.read_across_shots(km.array(a)).astype(np.int64)
            b_out = (1 << np.arange(n)) @ sim.read_across_shots(km.array(b)).astype(np.int64)
            d_out = (1 << np.arange(8)) @ sim.read_across_shots(km.array(dirty)).astype(np.int64)
            exp_b = (bv + cv * av) & ((1 << n) - 1) if op_name.endswith("add") else (bv - cv * av) & ((1 << n) - 1)
            anc_q = [km.q(i) for i in range(m + n + (1 if ctrl is not None else 0) + 8, circ.num_qubits)]
            assert np.array_equal(a_out, av)
            assert np.array_equal(b_out, exp_b)
            assert np.array_equal(d_out, dv)
            if anc_q:
                assert not np.any(sim.read_across_shots(km.array(anc_q)))
            assert not np.any(sim.read_phase_flipped_across_shots())

    cb = km.CircuitBuilder()
    xr = cb.create_quantum_register(22, "x")
    sb = v3._normalize_in_place_lowq(cb, xr)
    v3._unnormalize_in_place_lowq(cb, xr, sb)
    c_clz = cb.finish_circuit()
    assert c_clz.num_qubits == 34
    sim = km.Simulator(batch_size=256, seed=9)
    sim.use_same_registers_as(c_clz)
    xv = np.concatenate([
        np.array([1, 2, 3, 4, 15, 16, 255, 256, 65535, 65536, 1048575, 1048576, v3.X_MAX], dtype=np.int64),
        rng.integers(1, v3.X_MAX + 1, size=256 - 13, dtype=np.int64),
    ])
    sim.write_across_shots("x", ((xv[None, :] >> np.arange(22)[:, None]) & 1).astype(bool))
    sim.do(c_clz)
    x_out = (1 << np.arange(22)) @ sim.read_across_shots("x").astype(np.int64)
    assert np.array_equal(x_out, xv)
    assert not np.any(sim.read_across_shots(km.array([km.q(i) for i in range(22, c_clz.num_qubits)])))
    assert not np.any(sim.read_phase_flipped_across_shots())


def test_official_verifier_report_valid():
    path = ROOT / "artifacts" / "official_verifier_report.json"
    assert path.exists(), "Run benchmarks/run_official_suite.py first"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["submission_not_uploaded"] is True
    assert data["invsqrt"]["ours_v2"]["status"] == "PASS"
    assert data["invsqrt"]["ours_v2"]["failures"] == 0
    assert data["invsqrt"]["ours_v2"]["compression_vs_official"] > 5.5
    assert data["invsqrt"]["circuit_validation"]["passed"] is True
    assert data["combined_geomean"] > 1.75
