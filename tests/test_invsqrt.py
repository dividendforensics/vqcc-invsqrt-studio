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
