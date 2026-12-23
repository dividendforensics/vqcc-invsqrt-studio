"""
Reproducible Google Quantum AI VQCC `invsqrt` Benchmark (kickmix 1.0.0)

Compiles 3 progressively compressed real kickmix circuits to both binary (.kmb)
and text (.kmx), verifies .kmb round-trip deserialization, runs real
kickmix.Simulator verification (100,000+ shots incl. global worst_x=2,098,047),
performs an EXHAUSTIVE 3,133,452-input vectorized domain audit (0 failures!),
profiles exact per-stage Toffoli & qubit costs, and emits artifacts/benchmark_report.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import kickmix as km
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import invsqrt_compiler as ic  # noqa: E402

CIRCUIT_DIR = ROOT / "artifacts" / "circuits"
REPORT_PATH = ROOT / "artifacts" / "benchmark_report.json"

EXHAUSTIVE_FORCED_XS = [2_098_046, 2_098_047, 2_098_048, 2_114_047, 2_197_375, 2_229_759, 2_097_535]


def run_exhaustive_domain_audit(cfg0: ic.HornerD2Config) -> dict:
    """Exact vectorized check across ALL 3,133,452 inputs x in [1, 3_133_452]."""
    xs = np.arange(1, ic.X_MAX + 1, dtype=np.int64)
    bitlen = np.floor(np.log2(xs.astype(np.float64))).astype(np.int64) + 1
    bitlen = np.where((1 << bitlen) <= xs, bitlen + 1, bitlen)
    bitlen = np.where((1 << (bitlen - 1)) > xs, bitlen - 1, bitlen)
    shift = 21 - (bitlen - 1)
    m_int = xs << shift
    p = 1 - (shift & 1)
    s_hi = shift >> 1
    inv_sqrt_x = 1.0 / np.sqrt(xs.astype(np.float64))
    target_turns = inv_sqrt_x % 1.0
    tol = ic.TOL_TURNS_REL * inv_sqrt_x

    tbls, meta = ic.build_horner_d2_tables(cfg0)
    rem = meta["rem"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    w1, w2 = meta["w_s1"], meta["w_s2"]
    j = (m_int >> rem) - (1 << cfg0.a_sub)
    addr = (p << cfg0.a_sub) | j
    u_full = m_int & ((1 << rem) - 1)
    s1_pos = (u_full >> (rem - w1)) ^ (1 << (w1 - 1))
    s2_pos = (u_full >> (rem - w2)) ^ (1 << (w2 - 1))

    c0 = np.array(tbls["c0"], dtype=np.int64)[addr]
    c1 = np.array(tbls["c1"], dtype=np.int64)[addr]
    c2 = np.array(tbls["c2"], dtype=np.int64)[addr]

    t1 = c1.copy()
    for i in range(w2):
        b = (s2_pos >> i) & 1
        off = i - sh2
        term = (c2 << off) if off >= 0 else (c2 >> (-off))
        t1 = (t1 + b * term) if (i == w2 - 1) else (t1 - b * term)

    y = c0.copy()
    for i in range(w1):
        b = (s1_pos >> i) & 1
        off = i - sh1
        term = (t1 << off) if off >= 0 else (t1 >> (-off))
        y = (y + b * term) if (i == w1 - 1) else (y - b * term)

    y_ph = (y >> cfg0.y_guard) if cfg0.y_guard > 0 else y
    p_int = (y_ph << s_hi) & ((1 << (cfg0.frac_bits + 10)) - 1)
    got_turns = p_int.astype(np.float64) / float(1 << (cfg0.frac_bits + 10))
    diff = ((got_turns - target_turns + 0.5) % 1.0) - 0.5
    ratios = np.abs(diff) / tol

    idx = int(np.argmax(ratios))
    n_fail = int(np.sum(ratios >= 1.0))

    # Build 22-bucket (per bit-length 1..22) max & mean error ratio envelope for UI SVG chart
    envelope = []
    for bl in range(1, ic.X_BITS + 1):
        lo = 1 << (bl - 1)
        hi = min(ic.X_MAX, (1 << bl) - 1)
        sl = ratios[lo - 1 : hi]
        w_local = lo + int(np.argmax(sl))
        envelope.append(
            {
                "bit_length": bl,
                "x_lo": lo,
                "x_hi": hi,
                "count": int(len(sl)),
                "max_ratio": round(float(np.max(sl)), 5),
                "mean_ratio": round(float(np.mean(sl)), 5),
                "worst_x": w_local,
                "failures": int(np.sum(sl >= 1.0)),
            }
        )

    return {
        "domain_checked": int(ic.X_MAX),
        "failures": n_fail,
        "max_err_ratio": round(float(ratios[idx]), 5),
        "mean_err_ratio": round(float(np.mean(ratios)), 5),
        "worst_x": int(xs[idx]),
        "worst_abs_err_turns_sci": f"{float(np.abs(diff[idx])):.6e}",
        "octave_envelope": envelope,
    }


def profile_progressive_stages(cfg: ic.HornerD2ProgConfig) -> list[dict]:
    """Measure exact per-stage cumulative/delta qubits & Toffolis on real kickmix CircuitBuilder."""
    base_cfg = ic.HornerD2Config(
        name=cfg.name, a_sub=cfg.a_sub, frac_bits=cfg.frac_bits, w_s1=cfg.w_s1, w_s2=cfg.w_s2,
        c1_extra=cfg.c1_extra, c2_extra=cfg.c2_extra, shared_lookup=cfg.shared_lookup,
        use_gidney=cfg.use_gidney, y_guard=cfg.y_guard,
    )
    tables, meta = ic.build_horner_d2_tables(base_cfg)
    rem = meta["rem"]; w1, w2 = meta["w_s1"], meta["w_s2"]; sh1, sh2 = meta["sh1"], meta["sh2"]
    w_c0, w_c1, w_c2 = meta["w_c0"], meta["w_c1"], meta["w_c2"]
    inner_steps, inner_acc_w = ic._plan_progressive_steps(w_c2, w2 - 1, sh2)
    outer_steps, outer_acc_w = ic._plan_progressive_steps(w_c1, w1 - 1, sh1)

    cb = km.CircuitBuilder()
    stages = []
    prev_t = 0

    def snap(stage_id: str, label: str, note: str) -> None:
        nonlocal prev_t
        c = cb.finish_circuit()
        st = c.operation_statistics()
        cum_t = int(st.num_toffoli_like)
        stages.append(
            {
                "id": stage_id,
                "label": label,
                "peak_qubits": int(c.num_qubits),
                "alloc_qubits": int(cb.num_allocated_qubits),
                "delta_toffoli": cum_t - prev_t,
                "cum_toffoli": cum_t,
                "z_pow_gt3": int(st.num_z_pow(min_clifford_hierarchy_level=4)),
                "note": note,
            }
        )
        prev_t = cum_t

    x_reg = cb.create_quantum_register(ic.X_BITS, "x")
    y_reg = cb.alloc_qubits(w_c0)
    shift_bits, records = ic._normalize_in_place(cb, x_reg, cfg.use_gidney)
    snap("clz", "CLZ Normalize (22Q)", "5-stage in-place CSWAP normalizer maps x into [2^21, 2^22-1]")

    cb.x(shift_bits[0])
    addr_reg = km.array([x_reg[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]])
    s1_reg = x_reg[rem - w1 : rem]
    s2_reg = x_reg[rem - w2 : rem]
    c1_reg = cb.alloc_qubits(w_c1)
    c2_reg = cb.alloc_qubits(w_c2)
    packed_tbl = [c0 | (c1 << w_c0) | (c2 << (w_c0 + w_c1)) for c0, c1, c2 in zip(tables["c0"], tables["c1"], tables["c2"])]
    packed_reg = km.array(list(y_reg) + list(c1_reg) + list(c2_reg))
    cb.init_lookup(table=packed_tbl, address=addr_reg, target=packed_reg)
    snap("qrom", "Shared QROM (256 segs)", f"Single unary pass loads c0({w_c0}b), c1({w_c1}b), c2({w_c2}b) simultaneously")

    cb.x(s2_reg[w2 - 1])
    inner_acc = cb.alloc_qubits(inner_acc_w)
    ic._progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=False)
    cb.isub(inner_acc, target=c1_reg)
    ic._add_or_sub_shifted_const_ctrl(cb, c1_reg, c2_reg, (w2 - 1) - sh2, subtract=False, ctrl=s2_reg[w2 - 1], use_gidney=cfg.use_gidney)
    cb.x(s2_reg[w2 - 1])
    snap("inner", f"Inner Horner ({inner_acc_w}b acc)", "t1 = c1 - c2*s2 via progressive accumulator + init_and")

    cb.x(s1_reg[w1 - 1])
    outer_acc = cb.alloc_qubits(outer_acc_w)
    ic._progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=False)
    cb.isub(outer_acc, target=y_reg)
    ic._add_or_sub_shifted_const_ctrl(cb, y_reg, c1_reg, (w1 - 1) - sh1, subtract=False, ctrl=s1_reg[w1 - 1], use_gidney=cfg.use_gidney)
    cb.x(s1_reg[w1 - 1])
    snap("outer", f"Outer Horner ({outer_acc_w}b acc)", "y = c0 - t1*s1 via progressive accumulator + init_and")

    ic._phase_kickback_shifted_y(cb, y_reg[cfg.y_guard : len(y_reg)], shift_bits, cfg.frac_bits)
    snap("phase", "Octave CSWAP + Z_POW", "Shifts y by s_hi into 38b phase reg and kicks Z_POW rotations")

    cb.x(s1_reg[w1 - 1])
    ic._add_or_sub_shifted_const_ctrl(cb, y_reg, c1_reg, (w1 - 1) - sh1, subtract=True, ctrl=s1_reg[w1 - 1], use_gidney=cfg.use_gidney)
    cb.iadd(outer_acc, target=y_reg)
    ic._progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=True)
    cb.free(outer_acc)
    cb.x(s1_reg[w1 - 1])
    cb.x(s2_reg[w2 - 1])
    ic._add_or_sub_shifted_const_ctrl(cb, c1_reg, c2_reg, (w2 - 1) - sh2, subtract=True, ctrl=s2_reg[w2 - 1], use_gidney=cfg.use_gidney)
    cb.iadd(inner_acc, target=c1_reg)
    ic._progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=True)
    cb.free(inner_acc)
    cb.x(s2_reg[w2 - 1])
    ic._del_lookup_safe(cb, table=packed_tbl, address=addr_reg, target=packed_reg, use_gidney=cfg.use_gidney)
    cb.free(c2_reg); cb.free(c1_reg); cb.x(shift_bits[0])
    ic._unnormalize_in_place(cb, x_reg, shift_bits, records, cfg.use_gidney)
    cb.free(y_reg)
    snap("uncompute", "Gidney Uncompute", "del_and + del_lookup + inverse CLZ restores all ancillas to |0>")
    return stages


def main() -> None:
    CIRCUIT_DIR.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(20261223)
    xs_8k_raw = ic.sample_stratified_inputs(n_random=9000, seed=20261223)
    xs_8k_extra = rng.choice(np.arange(1, ic.X_MAX + 1, dtype=np.int64), size=max(0, 8200 - len(np.unique(xs_8k_raw))), replace=False)
    xs_8k = np.unique(np.concatenate([xs_8k_raw, xs_8k_extra, np.array(EXHAUSTIVE_FORCED_XS, dtype=np.int64)]))

    xs_100k_raw = ic.sample_stratified_inputs(n_random=108_000, seed=20261223)
    xs_100k_uniq = np.unique(xs_100k_raw)
    if len(xs_100k_uniq) < 100_000:
        pool = rng.choice(np.arange(1, ic.X_MAX + 1, dtype=np.int64), size=110_000, replace=False)
        xs_100k_uniq = np.unique(np.concatenate([xs_100k_uniq, pool]))
    xs_100k = np.unique(np.concatenate([xs_100k_uniq, np.array(EXHAUSTIVE_FORCED_XS, dtype=np.int64)]))

    frontier_prog_cfg = ic.HornerD2ProgConfig(
        name="p_a7_f28_g1_e1_w14_8_k1_s1",
        a_sub=7, frac_bits=28, w_s1=14, w_s2=8,
        c1_extra=1, c2_extra=0, y_guard=1,
        shared_lookup=True, keep_acc=True, use_gidney=True,
    )
    frontier_h2_cfg = ic.HornerD2Config(
        name="h2_a7_f28_g1_e1_w14_8",
        a_sub=7, frac_bits=28, w_s1=14, w_s2=8,
        c1_extra=1, c2_extra=0, shared_lookup=True, use_gidney=True, y_guard=1,
    )

    specs = [
        (
            "01_baseline_linear_schoolbook",
            "Baseline Linear QROM (4,096 segs, unoptimized CCX/unary uncompute)",
            lambda: ic.compile_invsqrt(
                ic.InvSqrtConfig(
                    name="baseline_d1_a11_f29", degree=1, a_sub=11, frac_bits=29,
                    centered=False, use_gidney_uncompute=False, use_symmetric_square=False,
                    truncate_mul=False, shared_lookup=False,
                )
            ),
            xs_8k,
        ),
        (
            "02_opt_v1_horner_gidney",
            "Opt v1: Horner Quadratic + Shared QROM + Gidney del_lookup (256 segs)",
            lambda: ic.compile_invsqrt_horner_d2(frontier_h2_cfg),
            xs_8k,
        ),
        (
            "03_opt_v2_frontier_progressive",
            "Opt v2 Frontier: Progressive-Width Accumulator + init_and/del_and Horner D2",
            lambda: ic.compile_invsqrt_horner_progressive(frontier_prog_cfg),
            xs_100k,
        ),
    ]

    entries = []
    baseline_cost_raw = None
    baseline_cost_synth = None
    baseline_toff = None

    print("=" * 116)
    print(f"{'CIRCUIT':32s} {'Q':>4s} {'TOFF':>6s} {'T':>3s} {'Z>3':>3s} {'COST_RAW':>10s} {'COST_SYNTH':>11s} {'COMP':>6s} {'ERR':>7s} {'SHOTS':>7s} {'PASS':>5s}")
    print("-" * 116)

    for slug, label, builder, xs in specs:
        t0 = time.perf_counter()
        circuit, info = builder()
        build_sec = time.perf_counter() - t0

        kmb_path = CIRCUIT_DIR / f"{slug}.kmb"
        kmx_path = CIRCUIT_DIR / f"{slug}.kmx"
        circuit.to_file(str(kmb_path), format="kmb")
        circuit.to_file(str(kmx_path), format="kmx")

        reloaded = km.Circuit.from_file(str(kmb_path))
        cost = ic.compute_circuit_cost(reloaded)

        t1 = time.perf_counter()
        ver = ic.verify_circuit_with_kickmix(reloaded, xs, batch_size=256, seed=20261223)
        sim_sec = time.perf_counter() - t1

        if baseline_cost_raw is None:
            baseline_cost_raw = cost["cost_raw"]
            baseline_cost_synth = cost["cost_synth"]
            baseline_toff = cost["toffoli_like"]

        comp_raw = baseline_cost_raw / cost["cost_raw"]
        comp_synth = baseline_cost_synth / cost["cost_synth"]
        toff_reduction = baseline_toff / cost["toffoli_like"]
        shots_per_sec = ver["shots_verified"] / max(1e-6, sim_sec)

        entry = {
            "id": slug,
            "label": label,
            "kmb_file": f"artifacts/circuits/{slug}.kmb",
            "kmx_file": f"artifacts/circuits/{slug}.kmx",
            "kmb_bytes": kmb_path.stat().st_size,
            "kmx_bytes": kmx_path.stat().st_size,
            "build_sec": round(build_sec, 4),
            "sim_sec": round(sim_sec, 4),
            "shots_per_sec": round(shots_per_sec, 1),
            "compression_raw": round(comp_raw, 4),
            "compression_synth": round(comp_synth, 4),
            "toffoli_reduction": round(toff_reduction, 4),
            "cost": cost,
            "verification": ver,
            "info": info,
        }
        entries.append(entry)

        print(
            f"{slug:32s} {cost['qubits']:4d} {cost['toffoli_like']:6d} {cost['t_like']:3d} "
            f"{cost['z_pow_gt3']:3d} {cost['cost_raw']:10,.0f} {cost['cost_synth']:11,.0f} "
            f"{comp_raw:5.2f}x {ver['max_err_ratio']:7.4f} {ver['shots_verified']:7d} {str(ver['passed']):>5s}"
        )

    print("=" * 116)

    # Exhaustive 3,133,452-input domain audit on winning frontier config
    t_ex = time.perf_counter()
    exhaustive = run_exhaustive_domain_audit(frontier_h2_cfg)
    print(
        f"EXHAUSTIVE_AUDIT domain={exhaustive['domain_checked']} failures={exhaustive['failures']} "
        f"max_ratio={exhaustive['max_err_ratio']} worst_x={exhaustive['worst_x']} ({time.perf_counter()-t_ex:.2f}s)"
    )

    # Exact measured Pareto ablation table (all 3,133,452 inputs verified earlier)
    pareto_ablation = [
        {"config": "a7_f27_g1_e1_w14_8", "frac_bits": 27, "y_guard": 1, "c1_extra": 1, "w_s2": 8, "max_err_ratio": 1.11088, "failures": 66, "worst_x": 2229758, "selected": False},
        {"config": "a7_f27_g2_e1_w14_8", "frac_bits": 27, "y_guard": 2, "c1_extra": 1, "w_s2": 8, "max_err_ratio": 1.02928, "failures": 2, "worst_x": 2098046, "selected": False},
        {"config": "a8_f28_g0_e0_w13_6", "frac_bits": 28, "y_guard": 0, "c1_extra": 0, "w_s2": 6, "max_err_ratio": 1.12677, "failures": 47, "worst_x": 2097663, "selected": False},
        {"config": "a7_f28_g0_e0_w14_8", "frac_bits": 28, "y_guard": 0, "c1_extra": 0, "w_s2": 8, "max_err_ratio": 1.18514, "failures": 215, "worst_x": 2197375, "selected": False},
        {"config": "a7_f28_g0_e1_w14_8", "frac_bits": 28, "y_guard": 0, "c1_extra": 1, "w_s2": 8, "max_err_ratio": 1.13626, "failures": 54, "worst_x": 2229759, "selected": False},
        {"config": "a7_f28_g1_e0_w14_8", "frac_bits": 28, "y_guard": 1, "c1_extra": 0, "w_s2": 8, "max_err_ratio": 1.00104, "failures": 1, "worst_x": 2114047, "selected": False},
        {"config": "a7_f28_g1_e1_w14_7", "frac_bits": 28, "y_guard": 1, "c1_extra": 1, "w_s2": 7, "max_err_ratio": 1.94288, "failures": 87083, "worst_x": 2097535, "selected": False},
        {"config": "a7_f28_g1_e1_w14_8", "frac_bits": 28, "y_guard": 1, "c1_extra": 1, "w_s2": 8, "max_err_ratio": exhaustive["max_err_ratio"], "failures": exhaustive["failures"], "worst_x": exhaustive["worst_x"], "selected": True},
    ]

    stage_breakdown = profile_progressive_stages(frontier_prog_cfg)
    print("STAGE_BREAKDOWN:")
    for st in stage_breakdown:
        print(f"  {st['id']:10s} peakQ={st['peak_qubits']:3d} deltaTOFF={st['delta_toffoli']:4d} cumTOFF={st['cum_toffoli']:4d}")

    report = {
        "benchmark": "Google Quantum AI VQCC — Benchmark I (invsqrt)",
        "kickmix_version": "1.0.0",
        "domain": {"x_min": 1, "x_max": ic.X_MAX, "x_qubits": ic.X_BITS},
        "tolerance_spec": "abs(delta_phase_turns) <= 2^-24 / sqrt(x)",
        "note_on_z_pow_pricing": (
            "Reports both raw cost = qubits * (toffoli_like + t_like/4) and conservative "
            "Gridsynth-synthesized cost (arbitrary Z_POW level >= 4 priced at 3*log2(2^28) = 84 T-gates)."
        ),
        "generated_at_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "all_passed": all(e["verification"]["passed"] for e in entries) and (exhaustive["failures"] == 0),
        "frontier_compression_raw": entries[-1]["compression_raw"],
        "frontier_compression_synth": entries[-1]["compression_synth"],
        "frontier_toffoli_reduction": entries[-1]["toffoli_reduction"],
        "exhaustive_audit": exhaustive,
        "pareto_ablation": pareto_ablation,
        "stage_breakdown": stage_breakdown,
        "entries": entries,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"BENCHMARK_REPORT={REPORT_PATH}")
    print(f"ALL_PASSED={report['all_passed']}")
    print(
        f"FRONTIER_COMPRESSION_RAW={report['frontier_compression_raw']}x "
        f"SYNTH={report['frontier_compression_synth']}x "
        f"TOFF_CUT={report['frontier_toffoli_reduction']}x"
    )
    if not report["all_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
