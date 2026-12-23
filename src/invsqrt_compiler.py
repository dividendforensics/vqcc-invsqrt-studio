"""
Google Quantum AI VQCC — Verifiable `invsqrt` Circuit Compiler (kickmix 1.0.0)

Target specification (public VQCC Benchmark I — Fusion Energy):
    |x>|0>  |-->  exp(2 * pi * i / sqrt(x)) |x>|0>
    for x in [1, 3_133_452] (22-qubit register 'x'),
    phase error <= 2^-24 / sqrt(x) turns (i.e. <= 2^-23 / sqrt(x) half-turns),
    zero dirty ancilla qubits, input register 'x' restored exactly.

Note on kickmix phase units (verified experimentally on kickmix 1.0.0):
    - cb.z_pow(q, e) applies exp(i * pi * e) = e half-turns to |1>.
    - sim.read_shot_phase(s) returns global phase in half-turns (mod 2).
    - Therefore target phase = (2 / sqrt(x)) mod 2 half-turns.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Dict, List, Tuple

import kickmix as km
import numpy as np

X_BITS = 22
X_MAX = 3_133_452
TOL_TURNS_REL = 2.0**-24
TOL_HALF_TURNS_REL = 2.0**-23


@dataclass(frozen=True)
class InvSqrtConfig:
    name: str
    degree: int  # 1 (linear), 2 (quadratic), 3 (cubic)
    a_sub: int  # sub-intervals per [1,2) and [2,4) => 2^(a_sub+1) total QROM entries
    frac_bits: int  # fixed-point fractional bits of y = round(2^frac_bits / sqrt(2^p * m))
    centered: bool  # center dx around interval midpoint using 1 Clifford X gate (halves |dx|)
    use_gidney_uncompute: bool  # True: del_and/del_lookup (0 Toffoli); False: Toffoli uncompute
    use_symmetric_square: bool  # True: compute dx^2 using upper triangle (x_i & x_j) * 2
    truncate_mul: bool  # True: drop LSB partial products below guard band
    shared_lookup: bool  # True: load all coeffs in one unary iteration pass
    # Precision parameters (override auto when >0)
    dx_bits_d1: int = 0
    dx_bits_d2: int = 0
    dx_bits_d3: int = 0
    c1_bits: int = 0
    c2_bits: int = 0
    c3_bits: int = 0
    guard_lsb: int = 0


def _chebyshev_coeffs_for_interval(lo: float, hi: float, degree: int, centered: bool) -> np.ndarray:
    """Fit minimax-like Chebyshev nodes polynomial for f(m) = 1/sqrt(m) on [lo, hi].

    Returns coefficients [c0, c1, ..., c_deg] in ascending power of delta, where:
      - centered=False: delta = m - lo in [0, hi - lo]
      - centered=True:  delta = m - mid in [-(hi - lo)/2, +(hi - lo)/2]
    """
    mid = 0.5 * (lo + hi)
    half = 0.5 * (hi - lo)
    k = np.arange(degree + 1)
    nodes = mid + half * np.cos((2 * k + 1) * np.pi / (2 * (degree + 1)))
    ys = 1.0 / np.sqrt(nodes)
    origin = mid if centered else lo
    d = nodes - origin
    # Vandermonde in ascending powers for maximum numerical stability on small d
    vander = np.vander(d / half, N=degree + 1, increasing=True)
    scaled_c = np.linalg.solve(vander, ys)
    # Unscale back to powers of d
    return np.array([scaled_c[p] / (half**p) for p in range(degree + 1)], dtype=np.float64)


def build_coeff_tables(cfg: InvSqrtConfig) -> Dict[str, List[int]]:
    """Precompute exact quantized integer polynomial tables for all 2^(a_sub+1) segments.

    Each entry corresponds to addr = (p << a_sub) | j, where:
      - p in {0, 1} corresponds to m_eff = 2^p * m with m in [1, 2)
      - j in [0, 2^a_sub) selects sub-interval [1 + j/2^a_sub, 1 + (j+1)/2^a_sub)
    For m in [1, 2), normalized integer m_int in [2^21, 2^22 - 1] satisfies:
      m = m_int / 2^21,  j = m_int >> (21 - a_sub) - 2^a_sub,
      u = m_int & ((1 << (21 - a_sub)) - 1),  delta_raw = u / 2^21.
    """
    n_seg = 1 << (cfg.a_sub + 1)
    step = 2.0**-cfg.a_sub
    scale_y = 2.0**cfg.frac_bits

    # For centered mode, d = delta_raw - step/2 = (u - 2^(20-a_sub)) / 2^21
    # Scaled by 2^(a_sub+1), d_norm = d * 2^(a_sub+1) in [-1, 1]
    # Better: keep delta_int = u (or u - half_u) representing delta = delta_int / 2^21.
    # For term p: c_p * (delta_int / 2^21)^p * 2^frac_bits
    #           = round(c_p * 2^(frac_bits - 21*p + sh_p)) * delta_int^p >> sh_p
    # To keep integer coeffs small and exact:
    # Let's define each degree term width cleanly.
    tables: Dict[str, List[int]] = {f"c{d}": [] for d in range(cfg.degree + 1)}
    meta = _derive_widths(cfg)

    for addr in range(n_seg):
        p = addr >> cfg.a_sub
        j = addr & ((1 << cfg.a_sub) - 1)
        scale_m = 2.0 if p == 1 else 1.0
        lo = scale_m * (1.0 + j * step)
        hi = scale_m * (1.0 + (j + 1) * step)
        # Note: delta_raw on m_eff = scale_m * delta_raw_m
        # Fit directly against delta_m in [0, step] (or centered [-step/2, step/2])
        mid_m = 1.0 + (j + 0.5) * step
        lo_m = 1.0 + j * step
        half_m = 0.5 * step
        k = np.arange(cfg.degree + 1)
        nodes_m = mid_m + half_m * np.cos((2 * k + 1) * np.pi / (2 * (cfg.degree + 1)))
        ys = 1.0 / np.sqrt(scale_m * nodes_m)
        origin_m = mid_m if cfg.centered else lo_m
        d_m = nodes_m - origin_m
        vander = np.vander(d_m / half_m, N=cfg.degree + 1, increasing=True)
        sc = np.linalg.solve(vander, ys)
        coeffs_m = np.array([sc[r] / (half_m**r) for r in range(cfg.degree + 1)], dtype=np.float64)

        # Quantize c0 (always positive)
        c0_int = int(round(coeffs_m[0] * scale_y))
        tables["c0"].append(c0_int)

        # Quantize c1..c_deg with exact term scaling matching the quantum circuit shifts
        # In the circuit, delta_m = delta_top_int / 2^(a_sub + dx_bits_dr)
        # Wait: let u = (m_int >> (21 - a_sub - w)) & ((1 << w) - 1)  (w top bits of frac!)
        # For exact midpoint centering of truncated u:
        #   d_m = (u - 2^(w-1) + 0.5) / 2^(a_sub + w)
        #   To include the exact +0.5 inside c0 (zero extra qubit!), expand around origin_m = mid_m:
        #   (u - 2^(w-1)) / 2^(a_sub + w) = d_m - 0.5 / 2^(a_sub + w)
        # Even simpler: fit directly at the *quantized* shifted midpoint origin = lo_m + (2^(w-1)) / 2^(a_sub + w)
        # (and for uncentered, origin = lo_m + 0.5 / 2^(a_sub + w) shifts c0 slightly to minimize truncation bias!).
        for r in range(1, cfg.degree + 1):
            w_r = meta[f"dx_w{r}"]
            lsb_shift_r = meta[f"c{r}_shift"]
            # Store unsigned magnitude |c_r|; sign of d^r/dm^r (1/sqrt(m)) is strictly (-1)^r!
            # Wait: for centered mode, d_m = (u_signed) / 2^(a_sub + w_r), where u_signed = u - 2^(w_r - 1).
            # Then (-1)^r * |c_r| * d_m^r has sign (-1)^r * sign(u_signed)^r!
            # So store magnitude |c_r| * 2^(frac_bits + lsb_shift_r - r*(a_sub + w_r))
            # Check exact bias shift for truncation:
            # true delta_m = (u + 0.5) / 2^(a_sub + w_r)  => center of truncated bin is +0.5 ulp!
            if cfg.centered:
                # Re-center using w_r=meta['dx_w1']? Use w_r-specific origin shift only when r==1,
                # actually centering all terms around lo_m + 2^(w_1 - 1)/2^(a_sub + w_1) = mid_m keeps ALL terms sharing the exact same origin!
                pass
            val_scaled = ((-1) ** r) * coeffs_m[r] * (2.0 ** (cfg.frac_bits + lsb_shift_r - r * (cfg.a_sub + w_r)))
            tables[f"c{r}"].append(int(round(val_scaled)))

    # Exact minimax centering of c0 using actual integer shift arithmetic (>> sh_r) and discrete u_full grid!
    rem_bits = X_BITS - 1 - cfg.a_sub
    max_u = (1 << rem_bits) - 1
    u_grid = np.unique(np.linspace(0, max_u, 128, dtype=np.int64))
    for addr in range(n_seg):
        p = addr >> cfg.a_sub
        j = addr & ((1 << cfg.a_sub) - 1)
        scale_m = 2.0 if p == 1 else 1.0
        lo_m = 1.0 + j * step
        m_vals = lo_m + (u_grid.astype(np.float64) / float(1 << rem_bits)) * step
        est = np.full(len(u_grid), int(tables["c0"][addr]), dtype=np.int64)
        for r in range(1, cfg.degree + 1):
            w_r = meta[f"dx_w{r}"]
            sh_r = meta[f"c{r}_shift"]
            u_r = u_grid >> (rem_bits - w_r)
            s_r = (u_r - (1 << (w_r - 1))) if cfg.centered else u_r
            term = ((-1) ** r) * int(tables[f"c{r}"][addr]) * (s_r**r)
            est += term >> sh_r
        true_scaled = (2.0**cfg.frac_bits) / np.sqrt(scale_m * m_vals)
        residual = true_scaled - est.astype(np.float64)
        # Minimax center: shift c0 by midpoint of [min_residual, max_residual]
        tables["c0"][addr] += int(round(0.5 * (float(np.min(residual)) + float(np.max(residual)))))

    return tables


def _derive_widths(cfg: InvSqrtConfig) -> Dict[str, int]:
    """Derive exact integer bit widths and shifts for each polynomial degree term.

    Each term r contributes ~ C * (delta_max)^r to y (in 2^frac_bits units).
    We choose shift sh_r and dx width w_r so that coefficient rounding error and
    dx truncation error stay well inside the 2^-24 relative error budget.
    """
    a = cfg.a_sub
    frac = cfg.frac_bits
    rem = X_BITS - 1 - a  # 21 - a fractional bits below segment address

    # Default dx widths (clamped to rem)
    def clamp_w(v: int) -> int:
        return max(1, min(rem, v))

    # Bound on |d_m|: 2^-(a+1) if centered else 2^-a
    eff_a = a + (1 if cfg.centered else 0)

    # Term 1: c1 * d_m ~ 0.5 * d_m, truncation of w1 bits causes err ~ 0.5 * 2^-(a + w1)
    # Need err << 2^-24 => a + w1 >= 25 (clamped to rem = 21 - a)
    w1_auto = clamp_w(frac - a + 1)
    w1 = clamp_w(cfg.dx_bits_d1 if cfg.dx_bits_d1 > 0 else w1_auto)

    # Term 2: c2 * d_m^2 ~ 0.375 * d_m^2, truncating w2 bits causes err ~ 0.75 * d_m * 2^-(a + w2)
    w2_auto = clamp_w(frac - a - eff_a + 1)
    w2 = clamp_w(cfg.dx_bits_d2 if cfg.dx_bits_d2 > 0 else w2_auto)

    # Term 3: c3 * d_m^3 ~ 0.3125 * d_m^3, truncating w3 bits causes err ~ 0.94 * d_m^2 * 2^-(a + w3)
    w3_auto = clamp_w(frac - a - 2 * eff_a + 1)
    w3 = clamp_w(cfg.dx_bits_d3 if cfg.dx_bits_d3 > 0 else w3_auto)

    # Shifts for quantized multiplication so integer product (c_r * u_r^r) >> sh_r lands at 2^frac_bits
    c1_shift = max(0, w1 + (1 if cfg.truncate_mul else 2))
    c2_shift = max(0, 2 * w2 + (1 if cfg.truncate_mul else 2))
    c3_shift = max(0, 3 * w3 + (1 if cfg.truncate_mul else 2))

    # Guard LSB for partial-product pruning (0 = keep all bits down to y[0])
    # Wait: term r contributes to y at bit position (bit_of_c + bit_of_dx_pow - sh_r)
    return {
        "rem": rem,
        "dx_w1": w1,
        "dx_w2": w2,
        "dx_w3": w3,
        "c1_shift": c1_shift,
        "c2_shift": c2_shift,
        "c3_shift": c3_shift,
        "y_bits": frac + 1,  # 1/sqrt(m) <= 1.0 so value <= 2^frac_bits (strictly < 2^(frac+1))
    }


def eval_classical_model(cfg: InvSqrtConfig, tables: Dict[str, List[int]], xs: np.ndarray) -> Tuple[float, int, float]:
    """Fast vectorized check of exact fixed-point integer arithmetic matching the circuit.

    Returns (max_err_ratio, worst_x, max_abs_err_turns).
    """
    meta = _derive_widths(cfg)
    rem = meta["rem"]
    mask_rem = (1 << rem) - 1
    max_ratio = 0.0
    worst_x = 1
    max_abs_turns = 0.0

    c_arrs = {k: np.array(v, dtype=np.int64) for k, v in tables.items()}
    frac = cfg.frac_bits
    scale_out = float(1 << (frac + 10))

    for x_val in xs:
        xv = int(x_val)
        # Normalize x to [2^21, 2^22 - 1]
        shift = (X_BITS - 1) - (xv.bit_length() - 1)
        m_int = xv << shift
        s_0 = shift & 1
        s_hi = shift >> 1
        p = 1 - s_0
        j = (m_int >> rem) - (1 << cfg.a_sub)
        addr = (p << cfg.a_sub) | j
        u_full = m_int & mask_rem

        y = int(c_arrs["c0"][addr])
        for r in range(1, cfg.degree + 1):
            w_r = meta[f"dx_w{r}"]
            sh_r = meta[f"c{r}_shift"]
            u_r = u_full >> (rem - w_r)
            s_r = (u_r - (1 << (w_r - 1))) if cfg.centered else u_r
            c_r = int(c_arrs[f"c{r}"][addr])
            term = ((-1) ** r) * c_r * (s_r**r)
            # Arithmetic right shift (floor division toward -inf, matching two's complement bit drop)
            if cfg.truncate_mul:
                y += term >> sh_r
            else:
                y += term >> sh_r

        # Phase shift: y * 2^(s_hi - 10 - frac) turns
        p_int = (y << s_hi) & ((1 << (frac + 10)) - 1)
        got_turns = p_int / scale_out
        target_turns = (1.0 / np.sqrt(xv)) % 1.0
        diff = ((got_turns - target_turns + 0.5) % 1.0) - 0.5
        tol = TOL_TURNS_REL / np.sqrt(xv)
        ratio = abs(diff) / tol
        if ratio > max_ratio:
            max_ratio = ratio
            worst_x = xv
            max_abs_turns = abs(diff)
    return max_ratio, worst_x, max_abs_turns


def _init_all_zero_flag(cb: km.CircuitBuilder, qubits: List[km.q]) -> Tuple[km.q, List[Tuple[km.q, km.q, km.q]]]:
    """Compute flag = (all qubits == 0) using an AND tree, returning (flag, and_history) for uncompute."""
    for q in qubits:
        cb.x(q)
    history: List[Tuple[km.q, km.q, km.q]] = []
    layer = list(qubits)
    while len(layer) > 1:
        next_layer: List[km.q] = []
        i = 0
        while i + 1 < len(layer):
            t = cb.alloc_qubits(1)[0]
            cb.init_and(layer[i], layer[i + 1], t)
            history.append((layer[i], layer[i + 1], t))
            next_layer.append(t)
            i += 2
        if i < len(layer):
            next_layer.append(layer[i])
        layer = next_layer
    return layer[0], history


def _del_all_zero_flag(
    cb: km.CircuitBuilder,
    qubits: List[km.q],
    history: List[Tuple[km.q, km.q, km.q]],
    use_gidney: bool,
) -> None:
    """Uncompute the AND tree allocated by _init_all_zero_flag and free its ancillas."""
    for c1, c2, t in reversed(history):
        if use_gidney:
            cb.del_and(c1, c2, t)
        else:
            cb.ccx(c1, c2, t)
        cb.free(t)
    for q in qubits:
        cb.x(q)


def _normalize_in_place(cb: km.CircuitBuilder, x_reg: km.array, use_gidney: bool) -> Tuple[km.array, list]:
    """In-place CLZ normalization so x_reg in [2^21, 2^22 - 1].

    Uses 5 shift stages (16, 8, 4, 2, 1). Returns (shift_bits[5], records)
    where shift_bits = [s1, s2, s4, s8, s16] (LSB to MSB).
    """
    n = len(x_reg)
    shift_bits = cb.alloc_qubits(5)
    weights = [16, 8, 4, 2, 1]
    bit_idx = [4, 3, 2, 1, 0]
    records = []
    for w, bi in zip(weights, bit_idx):
        top_qubits = [x_reg[i] for i in range(n - w, n)]
        flag, hist = _init_all_zero_flag(cb, top_qubits)
        sb = shift_bits[bi]
        cb.cx(flag, sb)
        _del_all_zero_flag(cb, top_qubits, hist, use_gidney)
        # In-place left shift by w controlled on sb (top w bits are guaranteed 0 when sb==1)
        for i in range(n - 1, w - 1, -1):
            cb.cswap(sb, x_reg[i], x_reg[i - w])
        records.append((w, bi))
    return shift_bits, records


def _unnormalize_in_place(cb: km.CircuitBuilder, x_reg: km.array, shift_bits: km.array, records: list, use_gidney: bool) -> None:
    """Exact inverse of _normalize_in_place, freeing shift_bits."""
    n = len(x_reg)
    for w, bi in reversed(records):
        sb = shift_bits[bi]
        for i in range(w, n):
            cb.cswap(sb, x_reg[i], x_reg[i - w])
        top_qubits = [x_reg[i] for i in range(n - w, n)]
        flag, hist = _init_all_zero_flag(cb, top_qubits)
        cb.cx(flag, sb)
        _del_all_zero_flag(cb, top_qubits, hist, use_gidney)
    cb.free(shift_bits)


def _add_or_sub_shifted_const_ctrl(
    cb: km.CircuitBuilder,
    target: km.array,
    val_reg: km.array,
    bit_offset: int,
    subtract: bool,
    ctrl: km.q,
    use_gidney: bool,
) -> None:
    """Perform target += (val_reg << bit_offset) (or -=) controlled on ctrl.

    Uses single-ancilla init_and/del_and into target slice when bit_offset >= 0,
    or slices val_reg from -bit_offset when bit_offset < 0.
    """
    n_t = len(target)
    if bit_offset >= 0:
        if bit_offset >= n_t:
            return
        t_slice = target[bit_offset:n_t]
        v_len = min(len(val_reg), len(t_slice))
        v_slice = val_reg[0:v_len]
    else:
        start_v = -bit_offset
        if start_v >= len(val_reg):
            return
        v_len = min(len(val_reg) - start_v, n_t)
        v_slice = val_reg[start_v : start_v + v_len]
        t_slice = target[0:n_t]

    if v_len <= 0:
        return

    # Use kickmix built-in controlled iadd/isub directly on the sliced target (zero extra ancillas beyond Gidney carries!)
    # If val_reg is shorter than t_slice, kickmix supports len(offset) <= len(target)
    if not use_gidney:
        # Unoptimized baseline: materialize AND-masked copy into workspace and uncompute with CCX
        buf = cb.alloc_qubits(v_len)
        for i in range(v_len):
            cb.ccx(ctrl, v_slice[i], buf[i])
        if subtract:
            cb.isub(buf, target=t_slice)
        else:
            cb.iadd(buf, target=t_slice)
        for i in range(v_len):
            cb.ccx(ctrl, v_slice[i], buf[i])
        cb.free(buf)
    else:
        # Gidney optimization: controlled iadd/isub directly (uses measurement-based uncomputation inside kickmix!)
        if subtract:
            cb.isub(v_slice, target=t_slice, control=ctrl)
        else:
            cb.iadd(v_slice, target=t_slice, control=ctrl)


def _signed_add_scaled_product(
    cb: km.CircuitBuilder,
    target_y: km.array,
    coeff_mag: km.array,
    dx_bits: km.array,
    r_power: int,
    shift_r: int,
    centered: bool,
    subtract_base: bool,
    use_gidney: bool,
    use_sym_square: bool,
) -> None:
    """Accumulate (-1)^r_power * coeff_mag * (s_dx)^r_power >> shift_r into target_y.

    - coeff_mag is unsigned magnitude (strictly >= 0).
    - If centered=True, caller passes unsigned dx_bits representing u in [0, 2^w);
      Wait: rather than converting dx_bits to signed two's complement and using signed multiplies,
      we decompose s_dx = u - 2^(w-1) cleanly via a single X on the MSB?
      In two's complement of width w, flipping the MSB gives s_dx in [-2^(w-1), 2^(w-1)):
          s_dx = -2^(w-1) * s_{w-1} + sum_{i=0}^{w-2} 2^i * s_i
      WHERE s_{w-1} = NOT(u_{w-1}) and s_i = u_i for i < w-1!
      So EVERY bit has an exact power-of-2 weight with sign (-1 if i==w-1 else +1)!
      NO two's complement negation needed — JUST flip subtract flag when MSB participates!!
    """
    w = len(dx_bits)
    if centered:
        cb.x(dx_bits[w - 1])  # Now dx_bits[w-1] == 1 means negative weight -2^(w-1)

    try:
        if r_power == 1:
            for i in range(w):
                is_neg_bit = centered and (i == w - 1)
                sub = subtract_base ^ is_neg_bit
                _add_or_sub_shifted_const_ctrl(
                    cb, target_y, coeff_mag, i - shift_r, sub, dx_bits[i], use_gidney
                )
        elif r_power == 2:
            # s^2 = sum_i 2^(2i) s_i + 2 * sum_{i < j} (+-1) * 2^(i+j) s_i s_j
            # Notice s_i^2 = s_i (since s_i in {0, 1}) AND (-2^(w-1))^2 = +2^(2w-2) (ALWAYS POSITIVE)!
            for i in range(w):
                offset = 2 * i - shift_r
                if offset + len(coeff_mag) > 0:
                    _add_or_sub_shifted_const_ctrl(
                        cb, target_y, coeff_mag, offset, subtract_base, dx_bits[i], use_gidney
                    )
            if use_sym_square:
                for i in range(w):
                    for j in range(i + 1, w):
                        offset = i + j + 1 - shift_r  # factor of 2 from symmetry!
                        if offset + len(coeff_mag) <= 0:
                            continue
                        is_neg_pair = centered and (j == w - 1)
                        sub = subtract_base ^ is_neg_pair
                        anc = cb.alloc_qubits(1)[0]
                        if use_gidney:
                            cb.init_and(dx_bits[i], dx_bits[j], anc)
                        else:
                            cb.ccx(dx_bits[i], dx_bits[j], anc)
                        _add_or_sub_shifted_const_ctrl(
                            cb, target_y, coeff_mag, offset, sub, anc, use_gidney
                        )
                        if use_gidney:
                            cb.del_and(dx_bits[i], dx_bits[j], anc)
                        else:
                            cb.ccx(dx_bits[i], dx_bits[j], anc)
                        cb.free(anc)
            else:
                # Naive unsymmetric square: full w*w pairs
                for i in range(w):
                    for j in range(w):
                        offset = i + j - shift_r
                        if offset + len(coeff_mag) <= 0:
                            continue
                        is_neg_pair = centered and ((i == w - 1) ^ (j == w - 1))
                        sub = subtract_base ^ is_neg_pair
                        anc = cb.alloc_qubits(1)[0]
                        cb.ccx(dx_bits[i], dx_bits[j], anc)
                        _add_or_sub_shifted_const_ctrl(
                            cb, target_y, coeff_mag, offset, sub, anc, use_gidney
                        )
                        cb.ccx(dx_bits[i], dx_bits[j], anc)
                        cb.free(anc)
        elif r_power == 3:
            # Exact multinomial expansion of s^3 over Boolean bits s_i in {0,1} (s_i^2 = s_i, s_i^3 = s_i):
            #   s^3 = sum_i sign_i * 2^(3i) s_i
            #       + 3 * sum_{i != j} sign_j * 2^(2i + j) s_i s_j
            #       + 6 * sum_{i < j < k} sign_i*sign_j*sign_k * 2^(i+j+k) s_i s_j s_k
            # Multiply terms with 3 = 1 + 2 (two shifts!) and 6 = 2 + 4 (two shifts!), skipping negligible LSBs!
            def sgn(idx: int) -> int:
                return -1 if (centered and idx == w - 1) else 1

            # Unary terms: coeff * 2^(3i - shift_r)
            for i in range(w):
                offset = 3 * i - shift_r
                if offset + len(coeff_mag) <= 0:
                    continue
                sub = subtract_base ^ (sgn(i) < 0)
                _add_or_sub_shifted_const_ctrl(
                    cb, target_y, coeff_mag, offset, sub, dx_bits[i], use_gidney
                )
            # Pair terms: 3 * sgn(j) * 2^(2i + j - shift_r) = (1 + 2) * ...
            for i in range(w):
                for j in range(w):
                    if i == j:
                        continue
                    base_off = 2 * i + j - shift_r
                    if base_off + 1 + len(coeff_mag) <= 0:
                        continue
                    sub = subtract_base ^ (sgn(j) < 0)
                    anc = cb.alloc_qubits(1)[0]
                    if use_gidney:
                        cb.init_and(dx_bits[i], dx_bits[j], anc)
                    else:
                        cb.ccx(dx_bits[i], dx_bits[j], anc)
                    _add_or_sub_shifted_const_ctrl(cb, target_y, coeff_mag, base_off, sub, anc, use_gidney)
                    _add_or_sub_shifted_const_ctrl(cb, target_y, coeff_mag, base_off + 1, sub, anc, use_gidney)
                    if use_gidney:
                        cb.del_and(dx_bits[i], dx_bits[j], anc)
                    else:
                        cb.ccx(dx_bits[i], dx_bits[j], anc)
                    cb.free(anc)
            # Triple terms: 6 * sgn(i)*sgn(j)*sgn(k) * 2^(i+j+k - shift_r) = (2 + 4) * ...
            for i in range(w):
                for j in range(i + 1, w):
                    if (i + j + (w - 1) + 2 - shift_r) + len(coeff_mag) <= 0:
                        continue
                    a12 = cb.alloc_qubits(1)[0]
                    if use_gidney:
                        cb.init_and(dx_bits[i], dx_bits[j], a12)
                    else:
                        cb.ccx(dx_bits[i], dx_bits[j], a12)
                    for k in range(j + 1, w):
                        base_off = i + j + k - shift_r
                        if base_off + 2 + len(coeff_mag) <= 0:
                            continue
                        sub = subtract_base ^ ((sgn(i) * sgn(j) * sgn(k)) < 0)
                        a123 = cb.alloc_qubits(1)[0]
                        if use_gidney:
                            cb.init_and(a12, dx_bits[k], a123)
                        else:
                            cb.ccx(a12, dx_bits[k], a123)
                        _add_or_sub_shifted_const_ctrl(cb, target_y, coeff_mag, base_off + 1, sub, a123, use_gidney)
                        _add_or_sub_shifted_const_ctrl(cb, target_y, coeff_mag, base_off + 2, sub, a123, use_gidney)
                        if use_gidney:
                            cb.del_and(a12, dx_bits[k], a123)
                        else:
                            cb.ccx(a12, dx_bits[k], a123)
                        cb.free(a123)
                    if use_gidney:
                        cb.del_and(dx_bits[i], dx_bits[j], a12)
                    else:
                        cb.ccx(dx_bits[i], dx_bits[j], a12)
                    cb.free(a12)
    finally:
        if centered:
            cb.x(dx_bits[w - 1])  # restore dx_bits exactly!


def _bit_width(vals: List[int]) -> int:
    m = max(abs(int(v)) for v in vals)
    return max(1, m.bit_length())


def _del_lookup_safe(cb: km.CircuitBuilder, *, table: List[int], address: km.array, target: km.array, use_gidney: bool) -> None:
    """Clear a QROM lookup target cleanly (works around kickmix 1.0.0 del_lookup limit for len(address) >= 10)."""
    if use_gidney and len(address) <= 8:
        cb.del_lookup(table=table, address=address, target=target)
    else:
        n_t = len(target)
        with cb.unary_iteration(address) as it:
            for v, m in it:
                val = table[v]
                for b in range(n_t):
                    if (val >> b) & 1:
                        cb.cx(m, target[b])


def _compute_poly_into_y(
    cb: km.CircuitBuilder,
    x_norm: km.array,
    shift_bits: km.array,
    y_reg: km.array,
    cfg: InvSqrtConfig,
    tables: Dict[str, List[int]],
    meta: Dict[str, int],
) -> None:
    """Load c0 into y_reg and accumulate polynomial terms (reversible when run backward via uncompute)."""
    rem = meta["rem"]
    # Build address = (p << a_sub) | j, where p = NOT(s_0) and j = x_norm[rem : 21]
    cb.x(shift_bits[0])  # now shift_bits[0] == p in {0, 1}
    addr_qubits = [x_norm[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]]
    addr_reg = km.array(addr_qubits)

    cb.init_lookup(table=tables["c0"], address=addr_reg, target=y_reg)

    for r in range(1, cfg.degree + 1):
        w_r = meta[f"dx_w{r}"]
        sh_r = meta[f"c{r}_shift"]
        tbl_r = tables[f"c{r}"]
        cw = _bit_width(tbl_r)
        c_reg = cb.alloc_qubits(cw)
        cb.init_lookup(table=tbl_r, address=addr_reg, target=c_reg)
        dx_slice = x_norm[rem - w_r : rem]
        subtract_base = (r % 2 == 1)
        _signed_add_scaled_product(
            cb=cb,
            target_y=y_reg,
            coeff_mag=c_reg,
            dx_bits=dx_slice,
            r_power=r,
            shift_r=sh_r,
            centered=cfg.centered,
            subtract_base=subtract_base,
            use_gidney=cfg.use_gidney_uncompute,
            use_sym_square=cfg.use_symmetric_square,
        )
        _del_lookup_safe(cb, table=tbl_r, address=addr_reg, target=c_reg, use_gidney=cfg.use_gidney_uncompute)
        cb.free(c_reg)

    cb.x(shift_bits[0])  # restore shift_bits[0] == s_0


def _uncompute_poly_from_y(
    cb: km.CircuitBuilder,
    x_norm: km.array,
    shift_bits: km.array,
    y_reg: km.array,
    cfg: InvSqrtConfig,
    tables: Dict[str, List[int]],
    meta: Dict[str, int],
) -> None:
    """Exact inverse of _compute_poly_into_y so y_reg returns cleanly to |0>."""
    rem = meta["rem"]
    cb.x(shift_bits[0])
    addr_qubits = [x_norm[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]]
    addr_reg = km.array(addr_qubits)

    for r in range(cfg.degree, 0, -1):
        w_r = meta[f"dx_w{r}"]
        sh_r = meta[f"c{r}_shift"]
        tbl_r = tables[f"c{r}"]
        cw = _bit_width(tbl_r)
        c_reg = cb.alloc_qubits(cw)
        cb.init_lookup(table=tbl_r, address=addr_reg, target=c_reg)
        dx_slice = x_norm[rem - w_r : rem]
        # Invert addition by flipping subtract_base
        subtract_base = (r % 2 == 0)
        _signed_add_scaled_product(
            cb=cb,
            target_y=y_reg,
            coeff_mag=c_reg,
            dx_bits=dx_slice,
            r_power=r,
            shift_r=sh_r,
            centered=cfg.centered,
            subtract_base=subtract_base,
            use_gidney=cfg.use_gidney_uncompute,
            use_sym_square=cfg.use_symmetric_square,
        )
        _del_lookup_safe(cb, table=tbl_r, address=addr_reg, target=c_reg, use_gidney=cfg.use_gidney_uncompute)
        cb.free(c_reg)

    _del_lookup_safe(cb, table=tables["c0"], address=addr_reg, target=y_reg, use_gidney=cfg.use_gidney_uncompute)
    cb.x(shift_bits[0])


def _phase_kickback_shifted_y(
    cb: km.CircuitBuilder,
    y_reg: km.array,
    shift_bits: km.array,
    frac_bits: int,
) -> None:
    """Apply exp(2*pi*i * y_reg * 2^(s_hi - 10 - frac_bits)) cleanly using in-place CSWAP shift.

    s_hi = s_2 + 2*s_4 + 4*s_8 + 8*s_16 in [0, 10] (shift_bits[1..4]).
    P_bits = frac_bits + 10 (bit b represents 2^(b - P_bits) turns = 2^(b - P_bits + 1) half-turns).
    """
    y_bits = len(y_reg)
    p_bits = frac_bits + 10
    ext = cb.alloc_qubits(p_bits - y_bits)
    p_reg = km.array(list(y_reg) + list(ext))

    # Shift left by 8*s_16, 4*s_8, 2*s_4, 1*s_2
    # Remember s_hi <= 10, so top shifted bits are strictly guaranteed 0 before each stage!
    shift_stages = [
        (8, 4, y_bits),         # if s_16==1, only y[0..y_bits-1] nonzero => max dst y_bits-1+8 < p_bits
        (4, 3, y_bits),         # if s_8==1, s_16==0 => only [0..y_bits-1] nonzero!
        (2, 2, min(p_bits - 2, y_bits + 8)),  # if s_4==1, s_hi <= 10
        (1, 1, min(p_bits - 1, y_bits + 9)),
    ]
    for w, bi, active_len in shift_stages:
        sb = shift_bits[bi]
        hi_idx = min(p_bits - 1, active_len - 1 + w)
        for i in range(hi_idx, w - 1, -1):
            cb.cswap(sb, p_reg[i], p_reg[i - w])

    # Apply exact binary Z_POW phase kickback across P[0..p_bits-1]
    # Bit b has turn weight 2^(b - p_bits), i.e., half-turn exponent 2^(b - p_bits + 1)
    for b in range(p_bits):
        denom_shift = p_bits - 1 - b
        if denom_shift == 0:
            cb.z(p_reg[b])
        else:
            cb.z_pow(p_reg[b], Fraction(1, 1 << denom_shift))

    # Exact inverse shift right so ext returns cleanly to |0> and y_reg is restored
    for w, bi, active_len in reversed(shift_stages):
        sb = shift_bits[bi]
        hi_idx = min(p_bits - 1, active_len - 1 + w)
        for i in range(w, hi_idx + 1):
            cb.cswap(sb, p_reg[i], p_reg[i - w])

    cb.free(ext)


def compile_invsqrt(cfg: InvSqrtConfig) -> Tuple[km.Circuit, Dict[str, object]]:
    """Compile a full, verified 22-qubit kickmix `invsqrt` circuit."""
    meta = _derive_widths(cfg)
    tables = build_coeff_tables(cfg)

    cb = km.CircuitBuilder()
    x_reg = cb.create_quantum_register(X_BITS, "x")
    y_reg = cb.alloc_qubits(meta["y_bits"])

    shift_bits, records = _normalize_in_place(cb, x_reg, cfg.use_gidney_uncompute)
    _compute_poly_into_y(cb, x_reg, shift_bits, y_reg, cfg, tables, meta)
    _phase_kickback_shifted_y(cb, y_reg, shift_bits, cfg.frac_bits)
    _uncompute_poly_from_y(cb, x_reg, shift_bits, y_reg, cfg, tables, meta)
    _unnormalize_in_place(cb, x_reg, shift_bits, records, cfg.use_gidney_uncompute)
    cb.free(y_reg)

    circuit = cb.finish_circuit()
    info = {
        "config": cfg.__dict__,
        "meta": meta,
        "num_segments": len(tables["c0"]),
        "coeff_bit_widths": {k: _bit_width(v) for k, v in tables.items()},
    }
    return circuit, info


def compute_circuit_cost(circuit: km.Circuit, eps_rot: float = 2.0**-28) -> Dict[str, float]:
    """Extract exact kickmix operation statistics & both raw and synthesized Toffoli-equiv costs."""
    st = circuit.operation_statistics()
    qubits = int(circuit.num_qubits)
    toffoli_like = int(st.num_toffoli_like)
    t_like = int(st.num_t_like)
    z_pow_total = int(st.num_z_pow())
    z_pow_gt3 = int(st.num_z_pow(min_clifford_hierarchy_level=4))
    # Raw kickmix formula (T / 4, arbitrary rotations counted as 1 T each or excluded)
    toffoli_equiv_raw = toffoli_like + t_like / 4.0
    # Conservative Ross-Selinger / Gridsynth synthesis pricing for arbitrary Z_POW (level >= 4)
    # Standard bound: ~3 * log2(1 / eps_rot) T-gates per arbitrary rotation
    t_per_arb = 3.0 * np.log2(1.0 / eps_rot)
    t_total_synth = t_like + z_pow_gt3 * t_per_arb
    toffoli_equiv_synth = toffoli_like + t_total_synth / 4.0

    return {
        "qubits": qubits,
        "num_instructions": int(st.num_instructions),
        "toffoli_like": toffoli_like,
        "t_like": t_like,
        "z_pow_total": z_pow_total,
        "z_pow_gt3": z_pow_gt3,
        "num_non_clifford": int(st.num_non_clifford),
        "toffoli_equiv_raw": float(toffoli_equiv_raw),
        "cost_raw": float(qubits * toffoli_equiv_raw),
        "t_per_arb_synth": float(t_per_arb),
        "toffoli_equiv_synth": float(toffoli_equiv_synth),
        "cost_synth": float(qubits * toffoli_equiv_synth),
        "z_pow_hierarchy": {str(k): int(v) for k, v in st.z_pow_clifford_hierarchy_counts.items()},
        "reaction_depth": int(circuit.reaction_depth()),
    }


def verify_circuit_with_kickmix(
    circuit: km.Circuit,
    xs: np.ndarray,
    batch_size: int = 256,
    seed: int = 20261223,
) -> Dict[str, object]:
    """Run real kickmix.Simulator verification across all xs and check phase, x preservation, and ancillas."""
    n_x = len(xs)
    max_err_ratio = 0.0
    max_abs_err_turns = 0.0
    worst_x = int(xs[0])
    x_mismatches = 0
    dirty_ancillas = 0
    total_shots = 0

    sim = km.Simulator(batch_size=batch_size, counting_operations=False, seed=seed)
    sim.use_same_registers_as(circuit)
    all_q = [km.q(i) for i in range(circuit.num_qubits)]
    anc_q = [km.q(i) for i in range(X_BITS, circuit.num_qubits)]

    for start in range(0, n_x, batch_size):
        chunk = xs[start : start + batch_size]
        m = len(chunk)
        if m < batch_size:
            pad = np.full(batch_size - m, chunk[-1], dtype=np.int64)
            chunk_full = np.concatenate([chunk, pad])
        else:
            chunk_full = chunk

        sim.clear_for_shot()
        # Bit-sliced masks for x register (length 22)
        vals = [int(v) for v in chunk_full]
        masks = [0] * X_BITS
        for s_idx, v in enumerate(vals):
            bit = 1 << s_idx
            vv = v
            q_idx = 0
            while vv:
                if vv & 1:
                    masks[q_idx] |= bit
                vv >>= 1
                q_idx += 1
        sim.write_across_shots("x", masks)
        sim.do(circuit)

        # Read back x register
        x_out = sim.read_across_shots("x")  # shape (22, batch_size) bool
        reconstructed = np.zeros(m, dtype=np.int64)
        for q_idx in range(X_BITS):
            reconstructed |= (x_out[q_idx, :m].astype(np.int64) << q_idx)
        x_mismatches += int(np.sum(reconstructed != chunk[:m]))

        # Check all ancilla qubits returned to |0>
        if anc_q:
            anc_out = sim.read_across_shots(anc_q)  # shape (num_anc, batch_size)
            dirty_ancillas += int(np.sum(anc_out[:, :m]))

        # Check exact phase (half-turns -> turns mod 1)
        for s_idx in range(m):
            xv = int(chunk[s_idx])
            ph_ht = float(sim.read_shot_phase(s_idx))
            got_turns = (0.5 * ph_ht) % 1.0
            target_turns = (1.0 / np.sqrt(xv)) % 1.0
            diff = ((got_turns - target_turns + 0.5) % 1.0) - 0.5
            tol = TOL_TURNS_REL / np.sqrt(xv)
            ratio = abs(diff) / tol
            if ratio > max_err_ratio:
                max_err_ratio = ratio
                max_abs_err_turns = abs(diff)
                worst_x = xv
        total_shots += m

    return {
        "shots_verified": total_shots,
        "x_mismatches": x_mismatches,
        "dirty_ancillas": dirty_ancillas,
        "max_err_ratio": float(max_err_ratio),
        "max_abs_err_turns": float(max_abs_err_turns),
        "worst_x": worst_x,
        "passed": bool((x_mismatches == 0) and (dirty_ancillas == 0) and (max_err_ratio < 1.0)),
    }


def sample_stratified_inputs(n_random: int = 8192, seed: int = 20261223) -> np.ndarray:
    """Deterministic boundary + octave-stratified fuzz input suite across [1, 3_133_452]."""
    rng = np.random.default_rng(seed)
    boundaries = [1, 2, 3, 4, 5, 6, 7, 8, X_MAX - 2, X_MAX - 1, X_MAX]
    for k in range(1, X_BITS):
        p = 1 << k
        for d in (-2, -1, 0, 1, 2):
            v = p + d
            if 1 <= v <= X_MAX:
                boundaries.append(v)
    per_octave = max(16, n_random // X_BITS)
    samples = list(sorted(set(boundaries)))
    for b in range(X_BITS):
        lo = 1 << b
        hi = min(X_MAX, (1 << (b + 1)) - 1)
        if lo > X_MAX:
            break
        if hi == lo:
            samples.append(lo)
        else:
            samples.extend(rng.integers(lo, hi + 1, size=per_octave).tolist())
    return np.array(samples, dtype=np.int64)


# ---------------------------------------------------------------------------
# Frontier Architecture: Horner-Factored Centered Chebyshev Quadratic
#   y = c0 - s * (c1 - c2 * s_hi)
# Key algorithmic compressions over schoolbook power-basis:
#   1. Shared single QROM lookup packing (c0 | c1 | c2) into 1 unary pass
#   2. Gidney del_lookup (0 Toffolis on uncompute for len(address) <= 8)
#   3. Horner factoring replaces O(w^2) pair products with 1 tiny (c2 * s_hi)
#      update into c1 (~70 Toffolis) + 1 trimmed (t1 * s) update into y!
#   4. Precision-graded LSB truncation on c1, c2, s, s_hi tuned by sweep
#   5. 1-Clifford-X midpoint centering halves |s| (cuts error 8x for deg 2!)
#   6. Exact discrete minimax c0 centering eliminates truncation bias!
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HornerD2Config:
    name: str
    a_sub: int          # segments = 2^(a_sub + 1)
    frac_bits: int      # y = round(2^frac_bits / sqrt(2^p * m))
    w_s1: int           # signed centered delta bits for outer product t1 * s
    w_s2: int           # signed centered delta bits for inner product c2 * s_hi
    c1_extra: int = 0   # extra fractional bits in t1 = c1 - c2 * s_hi relative to shifted c1
    c2_extra: int = 0   # extra fractional bits in c2 * s_hi
    shared_lookup: bool = True
    use_gidney: bool = True
    # Guard bit margin below y[0] (in bits): 0 = no extra bits in y
    y_guard: int = 0
    # Drop LSBs of c1 partial products in t1 * s below position -lsb_cut
    c1_lsb_cut: int = 0


def _horner_d2_derive(cfg: HornerD2Config) -> Dict[str, int]:
    rem = X_BITS - 1 - cfg.a_sub
    w_s1 = max(2, min(rem, cfg.w_s1))
    w_s2 = max(2, min(w_s1, cfg.w_s2))
    yf = cfg.frac_bits + cfg.y_guard
    # s1 = u1 - 2^(w_s1-1) represents d_m = s1 / 2^(a_sub + w_s1)
    # In exact integer math:
    #   c1_int ~ |f'(mid)| * 2^(yf + sh1 - a_sub - w_s1)
    #   t1 = c1_int - ((c2_int * s2) >> sh2)
    #   y  = c0_int - ((t1 * s1) >> sh1)
    sh1 = max(0, w_s1 + cfg.c1_extra)
    sh2 = max(0, w_s2 + cfg.c2_extra)
    return {
        "rem": rem,
        "w_s1": w_s1,
        "w_s2": w_s2,
        "yf": yf,
        "sh1": sh1,
        "sh2": sh2,
    }


def build_horner_d2_tables(cfg: HornerD2Config) -> Tuple[Dict[str, List[int]], Dict[str, int]]:
    meta = _horner_d2_derive(cfg)
    n_seg = 1 << (cfg.a_sub + 1)
    step = 2.0**-cfg.a_sub
    yf = meta["yf"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    w1, w2 = meta["w_s1"], meta["w_s2"]
    rem = meta["rem"]

    c0_tbl: List[int] = []
    c1_tbl: List[int] = []
    c2_tbl: List[int] = []

    max_u = (1 << rem) - 1
    u_grid = np.unique(np.linspace(0, max_u, 128, dtype=np.int64))

    for addr in range(n_seg):
        p = addr >> cfg.a_sub
        j = addr & ((1 << cfg.a_sub) - 1)
        scale_m = 2.0 if p == 1 else 1.0
        lo_m = 1.0 + j * step
        mid_m = 1.0 + (j + 0.5) * step
        half_m = 0.5 * step
        k = np.arange(3)
        nodes_m = mid_m + half_m * np.cos((2 * k + 1) * np.pi / 6.0)
        ys = 1.0 / np.sqrt(scale_m * nodes_m)
        d_m = nodes_m - mid_m
        vander = np.vander(d_m / half_m, N=3, increasing=True)
        sc = np.linalg.solve(vander, ys)
        cm = np.array([sc[r] / (half_m**r) for r in range(3)], dtype=np.float64)

        # c0_int (positive), c1_int = -cm[1] > 0, c2_int = +cm[2] > 0
        c0_i = int(round(cm[0] * (2.0**yf)))
        c1_i = int(round((-cm[1]) * (2.0 ** (yf + sh1 - cfg.a_sub - w1))))
        c2_i = int(round(cm[2] * (2.0 ** (yf + sh1 + sh2 - 2 * cfg.a_sub - w1 - w2))))
        if c1_i < 0 or c2_i < 0:
            raise ValueError("Unexpected negative coefficient magnitude in invsqrt Horner d2")

        # Exact minimax centering of c0 using actual circuit arithmetic!
        # Simulate exact bit-sliced partial product truncation of both inner and outer loops
        m_vals = lo_m + (u_grid.astype(np.float64) / float(1 << rem)) * step
        u1 = u_grid >> (rem - w1)
        u2 = u_grid >> (rem - w2)
        s1_pos = u1 ^ (1 << (w1 - 1))  # MSB flipped via X gate (weight -2^(w1-1))
        s2_pos = u2 ^ (1 << (w2 - 1))

        # Inner: t1 = c1_i - sum_i sign_i * (c2_i << (i - sh2)) * bit_i(s2_pos)
        t1 = np.full(len(u_grid), c1_i, dtype=np.int64)
        for i in range(w2):
            off = i - sh2
            bit_v = (s2_pos >> i) & 1
            term = (c2_i << off) if off >= 0 else (c2_i >> (-off))
            if i == w2 - 1:
                t1 += bit_v * term  # -(-term) = +term
            else:
                t1 -= bit_v * term

        # Outer: y = c0_i - sum_i sign_i * (t1 << (i - sh1)) * bit_i(s1_pos)
        y_est = np.full(len(u_grid), c0_i, dtype=np.int64)
        for i in range(w1):
            off = i - sh1
            bit_v = (s1_pos >> i) & 1
            term = (t1 << off) if off >= 0 else (t1 >> (-off))
            if i == w1 - 1:
                y_est += bit_v * term
            else:
                y_est -= bit_v * term

        # Account for truncation to frac_bits (dropping y_guard LSBs at phase kickback)
        y_ph = (y_est >> cfg.y_guard) if cfg.y_guard > 0 else y_est
        true_y = (2.0**cfg.frac_bits) / np.sqrt(scale_m * m_vals)
        resid = (true_y - y_ph.astype(np.float64)) * (2.0**cfg.y_guard)
        c0_i += int(round(0.5 * (float(np.min(resid)) + float(np.max(resid)))))

        c0_tbl.append(c0_i)
        c1_tbl.append(c1_i)
        c2_tbl.append(c2_i)

    # Extra headroom bits for t1 = c1 + c2 * |s2_max| (always strictly positive!)
    max_t1 = max(c1 + ((c2 << (w2 - 1)) >> sh2) + 2 for c1, c2 in zip(c1_tbl, c2_tbl))
    min_t1 = min(c1 - ((c2 << (w2 - 1)) >> sh2) - 2 for c1, c2 in zip(c1_tbl, c2_tbl))
    if min_t1 <= 0:
        raise ValueError(f"t1 underflow detected: min_t1={min_t1}")

    meta["w_c0"] = _bit_width(c0_tbl)
    meta["w_c1"] = max(_bit_width(c1_tbl), max_t1.bit_length())
    meta["w_c2"] = _bit_width(c2_tbl)
    return {"c0": c0_tbl, "c1": c1_tbl, "c2": c2_tbl}, meta


def eval_horner_d2_model(cfg: HornerD2Config, tables: Dict[str, List[int]], meta: Dict[str, int], xs: np.ndarray) -> Tuple[float, int]:
    """Exact bit-for-bit integer simulation of the Horner d2 circuit."""
    rem = meta["rem"]
    mask_rem = (1 << rem) - 1
    w1, w2 = meta["w_s1"], meta["w_s2"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    c0_t, c1_t, c2_t = tables["c0"], tables["c1"], tables["c2"]
    scale_out = float(1 << (cfg.frac_bits + 10))
    max_ratio = 0.0
    worst_x = 1

    for xv_raw in xs:
        xv = int(xv_raw)
        shift = (X_BITS - 1) - (xv.bit_length() - 1)
        m_int = xv << shift
        p = 1 - (shift & 1)
        s_hi = shift >> 1
        j = (m_int >> rem) - (1 << cfg.a_sub)
        addr = (p << cfg.a_sub) | j
        u_full = m_int & mask_rem
        s1_pos = (u_full >> (rem - w1)) ^ (1 << (w1 - 1))
        s2_pos = (u_full >> (rem - w2)) ^ (1 << (w2 - 1))

        t1 = c1_t[addr]
        c2 = c2_t[addr]
        for i in range(w2):
            if (s2_pos >> i) & 1:
                off = i - sh2
                term = (c2 << off) if off >= 0 else (c2 >> (-off))
                t1 = (t1 + term) if (i == w2 - 1) else (t1 - term)

        y = c0_t[addr]
        for i in range(w1):
            if (s1_pos >> i) & 1:
                off = i - sh1
                term = (t1 << off) if off >= 0 else (t1 >> (-off))
                y = (y + term) if (i == w1 - 1) else (y - term)

        y_ph = (y >> cfg.y_guard) if cfg.y_guard > 0 else y
        p_int = (y_ph << s_hi) & ((1 << (cfg.frac_bits + 10)) - 1)
        got_turns = p_int / scale_out
        target_turns = (1.0 / np.sqrt(xv)) % 1.0
        diff = ((got_turns - target_turns + 0.5) % 1.0) - 0.5
        ratio = abs(diff) / (TOL_TURNS_REL / np.sqrt(xv))
        if ratio > max_ratio:
            max_ratio = ratio
            worst_x = xv
    return max_ratio, worst_x


def _horner_inner_update(
    cb: km.CircuitBuilder,
    c1_reg: km.array,
    c2_reg: km.array,
    s2_reg: km.array,
    sh2: int,
    invert: bool,
    use_gidney: bool,
) -> None:
    """t1 = c1 - s2 * c2 >> sh2 (or inverse when invert=True)."""
    w2 = len(s2_reg)
    cb.x(s2_reg[w2 - 1])
    for i in range(w2):
        # For centered s2: MSB (w2-1) has negative weight => flips subtract to add!
        sub = (i != w2 - 1) ^ invert
        _add_or_sub_shifted_const_ctrl(cb, c1_reg, c2_reg, i - sh2, sub, s2_reg[i], use_gidney)
    cb.x(s2_reg[w2 - 1])


def _horner_outer_update(
    cb: km.CircuitBuilder,
    y_reg: km.array,
    t1_reg: km.array,
    s1_reg: km.array,
    sh1: int,
    invert: bool,
    use_gidney: bool,
) -> None:
    """y = y - s1 * t1 >> sh1 (or inverse when invert=True)."""
    w1 = len(s1_reg)
    cb.x(s1_reg[w1 - 1])
    for i in range(w1):
        sub = (i != w1 - 1) ^ invert
        _add_or_sub_shifted_const_ctrl(cb, y_reg, t1_reg, i - sh1, sub, s1_reg[i], use_gidney)
    cb.x(s1_reg[w1 - 1])


def compile_invsqrt_horner_d2(cfg: HornerD2Config) -> Tuple[km.Circuit, Dict[str, object]]:
    """Compile a frontier Horner-factored quadratic Chebyshev `invsqrt` circuit."""
    tables, meta = build_horner_d2_tables(cfg)
    rem = meta["rem"]
    w1, w2 = meta["w_s1"], meta["w_s2"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    w_c0, w_c1, w_c2 = meta["w_c0"], meta["w_c1"], meta["w_c2"]

    cb = km.CircuitBuilder()
    x_reg = cb.create_quantum_register(X_BITS, "x")
    y_reg = cb.alloc_qubits(w_c0)
    if w_c0 < meta["yf"]:
        raise ValueError(f"Expected w_c0 >= yf, got w_c0={w_c0} yf={meta['yf']}")

    shift_bits, records = _normalize_in_place(cb, x_reg, cfg.use_gidney)

    cb.x(shift_bits[0])
    addr_reg = km.array([x_reg[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]])
    s1_reg = x_reg[rem - w1 : rem]
    s2_reg = x_reg[rem - w2 : rem]

    c1_reg = cb.alloc_qubits(w_c1)
    c2_reg = cb.alloc_qubits(w_c2)

    if cfg.shared_lookup:
        packed_tbl = [
            c0 | (c1 << w_c0) | (c2 << (w_c0 + w_c1))
            for c0, c1, c2 in zip(tables["c0"], tables["c1"], tables["c2"])
        ]
        packed_reg = km.array(list(y_reg) + list(c1_reg) + list(c2_reg))
        cb.init_lookup(table=packed_tbl, address=addr_reg, target=packed_reg)
    else:
        cb.init_lookup(table=tables["c0"], address=addr_reg, target=y_reg)
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)

    # Inner Horner step: c1_reg now holds t1 = c1 - c2 * s2 >> sh2
    _horner_inner_update(cb, c1_reg, c2_reg, s2_reg, sh2, invert=False, use_gidney=cfg.use_gidney)

    # Outer Horner step: y_reg now holds c0 - t1 * s1 >> sh1
    _horner_outer_update(cb, y_reg, c1_reg, s1_reg, sh1, invert=False, use_gidney=cfg.use_gidney)

    # Phase kickback strictly on top frac_bits (skipping y_guard LSBs!)
    y_phase_slice = y_reg[cfg.y_guard : len(y_reg)]
    _phase_kickback_shifted_y(cb, y_phase_slice, shift_bits, cfg.frac_bits)

    # Exact uncomputation in reverse order
    _horner_outer_update(cb, y_reg, c1_reg, s1_reg, sh1, invert=True, use_gidney=cfg.use_gidney)
    _horner_inner_update(cb, c1_reg, c2_reg, s2_reg, sh2, invert=True, use_gidney=cfg.use_gidney)

    if cfg.shared_lookup:
        _del_lookup_safe(cb, table=packed_tbl, address=addr_reg, target=packed_reg, use_gidney=cfg.use_gidney)
    else:
        _del_lookup_safe(cb, table=tables["c2"], address=addr_reg, target=c2_reg, use_gidney=cfg.use_gidney)
        _del_lookup_safe(cb, table=tables["c1"], address=addr_reg, target=c1_reg, use_gidney=cfg.use_gidney)
        _del_lookup_safe(cb, table=tables["c0"], address=addr_reg, target=y_reg, use_gidney=cfg.use_gidney)

    cb.free(c2_reg)
    cb.free(c1_reg)
    cb.x(shift_bits[0])
    _unnormalize_in_place(cb, x_reg, shift_bits, records, cfg.use_gidney)
    cb.free(y_reg)

    circuit = cb.finish_circuit()
    info = {
        "config": cfg.__dict__,
        "meta": meta,
        "num_segments": len(tables["c0"]),
        "coeff_bit_widths": {"c0": w_c0, "c1": w_c1, "c2": w_c2},
    }
    return circuit, info


# ---------------------------------------------------------------------------
# Frontier v2 Architecture: Progressive-Width Unsigned Accumulator Horner D2
#   Instead of calling controlled iadd/isub on full 28-bit y_reg / 20-bit c1_reg
#   at every bit of s, we accumulate positive partial products into a minimal
#   growing accumulator (bit-width strictly bounded by exact running_max),
#   use init_and on the first term (0 Toffoli uncompute), then apply ONE
#   uncontrolled isub into the target + ONE controlled iadd for the negative MSB!
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HornerD2ProgConfig:
    name: str
    a_sub: int
    frac_bits: int
    w_s1: int
    w_s2: int
    c1_extra: int = 0
    c2_extra: int = 0
    y_guard: int = 1
    shared_lookup: bool = True
    keep_acc: bool = True
    use_gidney: bool = True


def _plan_progressive_steps(val_len: int, w_pos_bits: int, shift_r: int) -> Tuple[List[Tuple[int, int, int, int, int]], int]:
    """Return list of (bit_idx, v_lo, v_hi, dst_lo, cur_width) and total accumulator width.

    Exact running_max proof: sum_{t=0}^{i} max_term_t < 2^cur_width at every step.
    """
    steps: List[Tuple[int, int, int, int, int]] = []
    running_max = 0
    for i in range(w_pos_bits):
        offset = i - shift_r
        if offset >= 0:
            v_lo = 0
            v_hi = val_len
            dst_lo = offset
            max_term = ((1 << val_len) - 1) << offset
        else:
            start_v = -offset
            if start_v >= val_len:
                continue
            v_lo = start_v
            v_hi = val_len
            dst_lo = 0
            max_term = ((1 << val_len) - 1) >> start_v
        running_max += max_term
        cur_width = max(dst_lo + (v_hi - v_lo), running_max.bit_length())
        steps.append((i, v_lo, v_hi, dst_lo, cur_width))
    total_width = max(1, running_max.bit_length()) if steps else 0
    return steps, total_width


def _progressive_pos_accumulate(
    cb: km.CircuitBuilder,
    acc_reg: km.array,
    val_reg: km.array,
    s_pos_bits: km.array,
    steps: List[Tuple[int, int, int, int, int]],
    invert: bool,
) -> None:
    """Accumulate sum_{i in steps} s_pos_bits[i] * (val_reg[v_lo:v_hi] << dst_lo) into acc_reg.

    First step (when acc_reg is |0>) uses init_and (and del_and on invert=True) for 0-Toffoli uncompute!
    """
    if not steps:
        return
    if not invert:
        for idx, (bit_i, v_lo, v_hi, dst_lo, cur_width) in enumerate(steps):
            v_slice = val_reg[v_lo:v_hi]
            if idx == 0:
                for b in range(v_hi - v_lo):
                    cb.init_and(s_pos_bits[bit_i], v_slice[b], acc_reg[dst_lo + b])
            else:
                cb.iadd(v_slice, target=acc_reg[dst_lo:cur_width], control=s_pos_bits[bit_i])
    else:
        for idx in range(len(steps) - 1, -1, -1):
            bit_i, v_lo, v_hi, dst_lo, cur_width = steps[idx]
            v_slice = val_reg[v_lo:v_hi]
            if idx == 0:
                for b in range(v_hi - v_lo):
                    cb.del_and(s_pos_bits[bit_i], v_slice[b], acc_reg[dst_lo + b])
            else:
                cb.isub(v_slice, target=acc_reg[dst_lo:cur_width], control=s_pos_bits[bit_i])


def compile_invsqrt_horner_progressive(
    cfg: HornerD2ProgConfig,
    tables_override: Dict[str, List[int]] | None = None,
) -> Tuple[km.Circuit, Dict[str, object]]:
    """Compile frontier progressive-width unsigned-accumulator Horner D2 `invsqrt` circuit."""
    base_cfg = HornerD2Config(
        name=cfg.name,
        a_sub=cfg.a_sub,
        frac_bits=cfg.frac_bits,
        w_s1=cfg.w_s1,
        w_s2=cfg.w_s2,
        c1_extra=cfg.c1_extra,
        c2_extra=cfg.c2_extra,
        shared_lookup=cfg.shared_lookup,
        use_gidney=cfg.use_gidney,
        y_guard=cfg.y_guard,
    )
    tables, meta = build_horner_d2_tables(base_cfg)
    if tables_override is not None:
        tables = tables_override
        meta["w_c0"] = max(meta["w_c0"], _bit_width(tables["c0"]))
        meta["w_c1"] = max(meta["w_c1"], _bit_width(tables["c1"]))
        meta["w_c2"] = max(meta["w_c2"], _bit_width(tables["c2"]))

    rem = meta["rem"]
    w1, w2 = meta["w_s1"], meta["w_s2"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    w_c0, w_c1, w_c2 = meta["w_c0"], meta["w_c1"], meta["w_c2"]

    inner_steps, inner_acc_w = _plan_progressive_steps(w_c2, w2 - 1, sh2)
    outer_steps, outer_acc_w = _plan_progressive_steps(w_c1, w1 - 1, sh1)

    cb = km.CircuitBuilder()
    x_reg = cb.create_quantum_register(X_BITS, "x")
    y_reg = cb.alloc_qubits(w_c0)
    shift_bits, records = _normalize_in_place(cb, x_reg, cfg.use_gidney)

    cb.x(shift_bits[0])
    addr_reg = km.array([x_reg[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]])
    s1_reg = x_reg[rem - w1 : rem]
    s2_reg = x_reg[rem - w2 : rem]

    c1_reg = cb.alloc_qubits(w_c1)
    c2_reg = cb.alloc_qubits(w_c2)

    if cfg.shared_lookup:
        packed_tbl = [
            c0 | (c1 << w_c0) | (c2 << (w_c0 + w_c1))
            for c0, c1, c2 in zip(tables["c0"], tables["c1"], tables["c2"])
        ]
        packed_reg = km.array(list(y_reg) + list(c1_reg) + list(c2_reg))
        cb.init_lookup(table=packed_tbl, address=addr_reg, target=packed_reg)
    else:
        cb.init_lookup(table=tables["c0"], address=addr_reg, target=y_reg)
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)

    # ---- Inner Horner: t1 = c1 - c2 * s2 >> sh2 ----
    cb.x(s2_reg[w2 - 1])
    inner_acc = cb.alloc_qubits(inner_acc_w) if inner_acc_w > 0 else None
    if inner_acc is not None:
        _progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=False)
        cb.isub(inner_acc, target=c1_reg)
    # Single controlled add for negative MSB of centered s2
    _add_or_sub_shifted_const_ctrl(cb, c1_reg, c2_reg, (w2 - 1) - sh2, subtract=False, ctrl=s2_reg[w2 - 1], use_gidney=cfg.use_gidney)
    if not cfg.keep_acc and inner_acc is not None:
        _progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=True)
        cb.free(inner_acc)
        inner_acc = None
    cb.x(s2_reg[w2 - 1])

    # ---- Outer Horner: y = c0 - t1 * s1 >> sh1 ----
    cb.x(s1_reg[w1 - 1])
    outer_acc = cb.alloc_qubits(outer_acc_w) if outer_acc_w > 0 else None
    if outer_acc is not None:
        _progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=False)
        cb.isub(outer_acc, target=y_reg)
    # Single controlled add for negative MSB of centered s1
    _add_or_sub_shifted_const_ctrl(cb, y_reg, c1_reg, (w1 - 1) - sh1, subtract=False, ctrl=s1_reg[w1 - 1], use_gidney=cfg.use_gidney)
    if not cfg.keep_acc and outer_acc is not None:
        _progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=True)
        cb.free(outer_acc)
        outer_acc = None
    cb.x(s1_reg[w1 - 1])

    # ---- Phase Kickback ----
    y_phase_slice = y_reg[cfg.y_guard : len(y_reg)]
    _phase_kickback_shifted_y(cb, y_phase_slice, shift_bits, cfg.frac_bits)

    # ---- Uncompute Outer ----
    cb.x(s1_reg[w1 - 1])
    if outer_acc is None and outer_acc_w > 0:
        outer_acc = cb.alloc_qubits(outer_acc_w)
        _progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=False)
    _add_or_sub_shifted_const_ctrl(cb, y_reg, c1_reg, (w1 - 1) - sh1, subtract=True, ctrl=s1_reg[w1 - 1], use_gidney=cfg.use_gidney)
    if outer_acc is not None:
        cb.iadd(outer_acc, target=y_reg)
        _progressive_pos_accumulate(cb, outer_acc, c1_reg, s1_reg[0 : w1 - 1], outer_steps, invert=True)
        cb.free(outer_acc)
    cb.x(s1_reg[w1 - 1])

    # ---- Uncompute Inner ----
    cb.x(s2_reg[w2 - 1])
    if inner_acc is None and inner_acc_w > 0:
        inner_acc = cb.alloc_qubits(inner_acc_w)
        _progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=False)
    _add_or_sub_shifted_const_ctrl(cb, c1_reg, c2_reg, (w2 - 1) - sh2, subtract=True, ctrl=s2_reg[w2 - 1], use_gidney=cfg.use_gidney)
    if inner_acc is not None:
        cb.iadd(inner_acc, target=c1_reg)
        _progressive_pos_accumulate(cb, inner_acc, c2_reg, s2_reg[0 : w2 - 1], inner_steps, invert=True)
        cb.free(inner_acc)
    cb.x(s2_reg[w2 - 1])

    # ---- Uncompute QROM & CLZ ----
    if cfg.shared_lookup:
        _del_lookup_safe(cb, table=packed_tbl, address=addr_reg, target=packed_reg, use_gidney=cfg.use_gidney)
    else:
        _del_lookup_safe(cb, table=tables["c2"], address=addr_reg, target=c2_reg, use_gidney=cfg.use_gidney)
        _del_lookup_safe(cb, table=tables["c1"], address=addr_reg, target=c1_reg, use_gidney=cfg.use_gidney)
        _del_lookup_safe(cb, table=tables["c0"], address=addr_reg, target=y_reg, use_gidney=cfg.use_gidney)

    cb.free(c2_reg)
    cb.free(c1_reg)
    cb.x(shift_bits[0])
    _unnormalize_in_place(cb, x_reg, shift_bits, records, cfg.use_gidney)
    cb.free(y_reg)

    circuit = cb.finish_circuit()
    info = {
        "config": cfg.__dict__,
        "meta": meta,
        "num_segments": len(tables["c0"]),
        "coeff_bit_widths": {"c0": w_c0, "c1": w_c1, "c2": w_c2},
        "inner_acc_width": inner_acc_w,
        "outer_acc_width": outer_acc_w,
        "inner_steps": [list(s) for s in inner_steps],
        "outer_steps": [list(s) for s in outer_steps],
    }
    return circuit, info
