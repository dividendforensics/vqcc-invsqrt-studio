"""
Low-qubit V3 compiler for Google Quantum AI VQCC Benchmark I (`invsqrt`).

License: Apache-2.0

Key algorithmic innovations over V2 (`156Q`, `2,159 Toff`, official score `376,681`):
  1. 1-ancilla CDKM/Cuccaro in-place modular adders (`cuccaro_iadd`, `cuccaro_isub`)
     and 1-ancilla controlled adders (`cuccaro_ctrl_iadd`, `cuccaro_ctrl_isub`)
     using ONLY 1 carry ancilla (vs `kickmix` `iadd` which allocates `n - 2` ancillas = 18-26Q)
     plus borrowed-dirty multi-controlled incrementers for upper-tail carry propagation.
  2. Low-qubit 4x4 grouped CLZ normalization (`_normalize_in_place_lowq`), cutting
     CLZ peak ancillas from 15 down to 7 (total CLZ peak = 34Q, live = 27Q).
  3. Reusable CSWAP phase-kickback helper (`_phase_kickback_shifted_slice`) that handles
     arbitrary signed fixed-point slices with arbitrary LSB weights.
  4. Head-to-head architecture competition:
       - V3-A: Phase-Split Additive Quadratic (+c0, -c1*s1, +c2*s2^2), freeing ALL
               stage registers between phase kickbacks (~51-66Q peak).
       - V3-B: Compact Single-PK Direct Quadratic with 1-ancilla Cuccaro adders,
               emitting only 34-35 arbitrary Z_POW rotations (~68-78Q peak).
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Dict, List, Sequence, Tuple

import kickmix as km
import numpy as np

X_BITS = 22
X_MAX = 3 * ((1 << 10) - 2) ** 2  # 3,133,452
TOL_TURNS_REL = 2.0**-24


# ---------------------------------------------------------------------------
# 1. Exact CDKM/Cuccaro 1-ancilla adders & dirty-ancilla C^k incrementer
# ---------------------------------------------------------------------------


def _maj(cb: km.CircuitBuilder, c: km.q, b: km.q, a: km.q) -> None:
    cb.cx(a, b)
    cb.cx(a, c)
    cb.ccx(c, b, a)


def _uma_uncond(cb: km.CircuitBuilder, c: km.q, b: km.q, a: km.q) -> None:
    cb.ccx(c, b, a)
    cb.cx(a, c)
    cb.cx(c, b)


def _uma_ctrl(cb: km.CircuitBuilder, c: km.q, b: km.q, a: km.q, ctrl: km.q) -> None:
    """Controlled UMA: restores (c, a) unconditionally and sets b ^= ctrl & (a_orig ^ c_orig)."""
    cb.ccx(c, b, a)
    cb.cx(a, b)          # restores b to b_orig while c still holds c_orig ^ a_orig
    cb.ccx(ctrl, c, b)   # b <- b_orig ^ (ctrl & (c_orig ^ a_orig))
    cb.cx(a, c)          # restores c to c_orig


def _mct_dirty(cb: km.CircuitBuilder, controls: Sequence[km.q], target: km.q, dirty: Sequence[km.q]) -> None:
    """Exact multi-controlled X using Barenco Lemma 7.3 with borrowed dirty qubits (0 clean ancillas)."""
    k = len(controls)
    if k == 0:
        cb.x(target)
        return
    if k == 1:
        cb.cx(controls[0], target)
        return
    if k == 2:
        cb.ccx(controls[0], controls[1], target)
        return
    needed = k - 2
    # Deduplicate dirty against controls and target
    used = {q.id for q in controls} | {target.id}
    avail = [q for q in dirty if q.id not in used]
    if len(avail) >= needed:
        g = avail[:needed]
        # Barenco Lemma 7.3 dirty-ancilla V-chain (exact, restores all dirty qubits)
        # Forward
        cb.ccx(controls[k - 1], g[needed - 1], target)
        for i in range(needed - 1, 0, -1):
            cb.ccx(controls[i + 1], g[i - 1], g[i])
        cb.ccx(controls[0], controls[1], g[0])
        for i in range(1, needed):
            cb.ccx(controls[i + 1], g[i - 1], g[i])
        cb.ccx(controls[k - 1], g[needed - 1], target)
        # Second pass to restore dirty qubits
        for i in range(needed - 1, 0, -1):
            cb.ccx(controls[i + 1], g[i - 1], g[i])
        cb.ccx(controls[0], controls[1], g[0])
        for i in range(1, needed):
            cb.ccx(controls[i + 1], g[i - 1], g[i])
    else:
        # Fallback: allocate exact needed clean ancillas (rare, only if caller has insufficient dirty)
        anc = cb.alloc_qubits(needed)
        cb.init_and(controls[0], controls[1], anc[0])
        for i in range(1, needed):
            cb.init_and(controls[i + 1], anc[i - 1], anc[i])
        cb.ccx(controls[k - 1], anc[needed - 1], target)
        for i in range(needed - 1, 0, -1):
            cb.del_and(controls[i + 1], anc[i - 1], anc[i])
        cb.del_and(controls[0], controls[1], anc[0])
        cb.free(anc)


def _cuccaro_inc_dirty(cb: km.CircuitBuilder, target: Sequence[km.q], ctrl: km.q, dirty: Sequence[km.q]) -> None:
    """In-place controlled increment target += ctrl (mod 2^len(target)) using 0 clean ancillas (dirty MCT)."""
    n = len(target)
    if n == 0:
        return
    # Flip MSB down to LSB so carry chain is valid
    for i in range(n - 1, 0, -1):
        _mct_dirty(cb, [ctrl] + list(target[:i]), target[i], dirty)
    cb.cx(ctrl, target[0])


def _cuccaro_dec_dirty(cb: km.CircuitBuilder, target: Sequence[km.q], ctrl: km.q, dirty: Sequence[km.q]) -> None:
    """Exact inverse of _cuccaro_inc_dirty: target -= ctrl (mod 2^len(target))."""
    n = len(target)
    if n == 0:
        return
    cb.cx(ctrl, target[0])
    for i in range(1, n):
        _mct_dirty(cb, [ctrl] + list(target[:i]), target[i], dirty)


def cuccaro_iadd(
    cb: km.CircuitBuilder,
    a: Sequence[km.q],
    target: Sequence[km.q],
    dirty: Sequence[km.q] = (),
) -> None:
    """In-place modular add target += a (mod 2^len(target)) using ONLY 1 clean carry ancilla."""
    m = len(a)
    n = len(target)
    if m == 0 or n == 0:
        return
    if m > n:
        a = a[:n]
        m = n
    if m == 1:
        _cuccaro_inc_dirty(cb, target, a[0], dirty)
        return
    c = cb.alloc_qubits(1)[0]
    _maj(cb, c, target[0], a[0])
    for i in range(1, m):
        _maj(cb, a[i - 1], target[i], a[i])
    if n > m:
        _cuccaro_inc_dirty(cb, target[m:], a[m - 1], dirty)
    for i in range(m - 1, 0, -1):
        _uma_uncond(cb, a[i - 1], target[i], a[i])
    _uma_uncond(cb, c, target[0], a[0])
    cb.free(c)


def cuccaro_isub(
    cb: km.CircuitBuilder,
    a: Sequence[km.q],
    target: Sequence[km.q],
    dirty: Sequence[km.q] = (),
) -> None:
    """In-place modular sub target -= a (mod 2^len(target)) using ONLY 1 clean carry ancilla."""
    m = len(a)
    n = len(target)
    if m == 0 or n == 0:
        return
    if m > n:
        a = a[:n]
        m = n
    if m == 1:
        _cuccaro_dec_dirty(cb, target, a[0], dirty)
        return
    # b - a == ~(~b + a) mod 2^n
    for q in target:
        cb.x(q)
    cuccaro_iadd(cb, a, target, dirty)
    for q in target:
        cb.x(q)


def cuccaro_ctrl_iadd(
    cb: km.CircuitBuilder,
    a: Sequence[km.q],
    target: Sequence[km.q],
    ctrl: km.q,
    dirty: Sequence[km.q] = (),
) -> None:
    """In-place controlled modular add target += ctrl * a (mod 2^len(target)) using 1 clean carry ancilla."""
    m = len(a)
    n = len(target)
    if m == 0 or n == 0:
        return
    if m > n:
        a = a[:n]
        m = n
    if m == 1:
        _mct_dirty(cb, [ctrl, a[0]], target[0], dirty) if n == 1 else None
        if n == 1:
            return
        # Allocate 1 ancilla for ctrl & a[0]
        g = cb.alloc_qubits(1)[0]
        cb.init_and(ctrl, a[0], g)
        _cuccaro_inc_dirty(cb, target, g, dirty)
        cb.del_and(ctrl, a[0], g)
        cb.free(g)
        return
    c = cb.alloc_qubits(1)[0]
    _maj(cb, c, target[0], a[0])
    for i in range(1, m):
        _maj(cb, a[i - 1], target[i], a[i])
    if n > m:
        # Tail increment controlled on (ctrl & carry_out)
        # Note: use Barenco dirty-ancilla MCT inside _cuccaro_inc_dirty with [ctrl, a[m-1]]!
        tail = target[m:]
        nt = len(tail)
        for i in range(nt - 1, 0, -1):
            _mct_dirty(cb, [ctrl, a[m - 1]] + list(tail[:i]), tail[i], dirty)
        cb.ccx(ctrl, a[m - 1], tail[0])
    for i in range(m - 1, 0, -1):
        _uma_ctrl(cb, a[i - 1], target[i], a[i], ctrl)
    _uma_ctrl(cb, c, target[0], a[0], ctrl)
    cb.free(c)


def cuccaro_ctrl_isub(
    cb: km.CircuitBuilder,
    a: Sequence[km.q],
    target: Sequence[km.q],
    ctrl: km.q,
    dirty: Sequence[km.q] = (),
) -> None:
    """In-place controlled modular sub target -= ctrl * a (mod 2^len(target)) using 1 clean carry ancilla."""
    m = len(a)
    n = len(target)
    if m == 0 or n == 0:
        return
    if m > n:
        a = a[:n]
        m = n
    # b - ctrl*a == ~(~b + ctrl*a) mod 2^n (exact even when ctrl == 0 because ~(~b) == b!)
    for q in target:
        cb.x(q)
    cuccaro_ctrl_iadd(cb, a, target, ctrl, dirty)
    for q in target:
        cb.x(q)


def cuccaro_ctrl_add_shifted(
    cb: km.CircuitBuilder,
    target: Sequence[km.q],
    val_reg: Sequence[km.q],
    bit_offset: int,
    subtract: bool,
    ctrl: km.q,
    dirty: Sequence[km.q] = (),
) -> None:
    """target += (or -=) ctrl * (val_reg << bit_offset) using 1-ancilla controlled Cuccaro."""
    n_t = len(target)
    if bit_offset >= 0:
        if bit_offset >= n_t:
            return
        t_slice = list(target[bit_offset:n_t])
        v_len = min(len(val_reg), len(t_slice))
        v_slice = list(val_reg[:v_len])
    else:
        start_v = -bit_offset
        if start_v >= len(val_reg):
            return
        v_len = min(len(val_reg) - start_v, n_t)
        v_slice = list(val_reg[start_v : start_v + v_len])
        t_slice = list(target)
    if v_len <= 0:
        return
    # Extra dirty qubits: unused bits of target & val_reg
    used = {q.id for q in v_slice} | {q.id for q in t_slice} | {ctrl.id}
    all_dirty = [q for q in list(dirty) + list(target) + list(val_reg) if q.id not in used]
    if subtract:
        cuccaro_ctrl_isub(cb, v_slice, t_slice, ctrl, all_dirty)
    else:
        cuccaro_ctrl_iadd(cb, v_slice, t_slice, ctrl, all_dirty)


# ---------------------------------------------------------------------------
# 2. Low-qubit 4x4 grouped CLZ normalization (peak 34Q, live 27Q)
# ---------------------------------------------------------------------------


def _and_tree_init(cb: km.CircuitBuilder, qubits: List[km.q]) -> Tuple[km.q, List[Tuple[km.q, km.q, km.q]]]:
    for q in qubits:
        cb.x(q)
    hist: List[Tuple[km.q, km.q, km.q]] = []
    layer = list(qubits)
    while len(layer) > 1:
        nxt: List[km.q] = []
        i = 0
        while i + 1 < len(layer):
            t = cb.alloc_qubits(1)[0]
            cb.init_and(layer[i], layer[i + 1], t)
            hist.append((layer[i], layer[i + 1], t))
            nxt.append(t)
            i += 2
        if i < len(layer):
            nxt.append(layer[i])
        layer = nxt
    return layer[0], hist


def _and_tree_del(cb: km.CircuitBuilder, qubits: List[km.q], hist: List[Tuple[km.q, km.q, km.q]]) -> None:
    for c1, c2, t in reversed(hist):
        cb.del_and(c1, c2, t)
        cb.free(t)
    for q in qubits:
        cb.x(q)


def _toggle_all_zero_lowq(cb: km.CircuitBuilder, top_qubits: List[km.q], target_sb: km.q) -> None:
    """Toggle target_sb if all top_qubits == 0, using <= 7 temp ancillas even for w = 16."""
    w = len(top_qubits)
    if w <= 8:
        flag, hist = _and_tree_init(cb, top_qubits)
        cb.cx(flag, target_sb)
        _and_tree_del(cb, top_qubits, hist)
        return
    # 4-group 2-level scheme: 4 group flags + 3 combine ancillas = 7 ancillas max (vs 15 flat!)
    # Check each group of 4 serially into g_flags[gi], reusing the 3 intra-group ancillas!
    n_groups = (w + 3) // 4
    g_flags = cb.alloc_qubits(n_groups)
    groups = [top_qubits[4 * gi : min(w, 4 * gi + 4)] for gi in range(n_groups)]
    for gi, grp in enumerate(groups):
        flag, hist = _and_tree_init(cb, grp)
        cb.cx(flag, g_flags[gi])
        _and_tree_del(cb, grp, hist)
    # Combine n_groups flags (<= 4) -> flip target_sb
    cb.x(g_flags)
    flag_top, hist_top = _and_tree_init(cb, list(g_flags))
    cb.cx(flag_top, target_sb)
    _and_tree_del(cb, list(g_flags), hist_top)
    cb.x(g_flags)
    # Uncompute g_flags in reverse (reuse the same 3 intra-group ancillas!)
    for gi in range(n_groups - 1, -1, -1):
        grp = groups[gi]
        flag, hist = _and_tree_init(cb, grp)
        cb.cx(flag, g_flags[gi])
        _and_tree_del(cb, grp, hist)
    cb.free(g_flags)


def _normalize_in_place_lowq(cb: km.CircuitBuilder, x_reg: km.array) -> km.array:
    """In-place CLZ normalization so x_reg in [2^21, 2^22 - 1], peak 34Q, live 27Q."""
    n = len(x_reg)
    shift_bits = cb.alloc_qubits(5)
    for w, bi in zip((16, 8, 4, 2, 1), (4, 3, 2, 1, 0)):
        top_q = [x_reg[i] for i in range(n - w, n)]
        sb = shift_bits[bi]
        _toggle_all_zero_lowq(cb, top_q, sb)
        for i in range(n - 1, w - 1, -1):
            cb.cswap(sb, x_reg[i], x_reg[i - w])
    return shift_bits


def _unnormalize_in_place_lowq(cb: km.CircuitBuilder, x_reg: km.array, shift_bits: km.array) -> None:
    """Exact inverse of _normalize_in_place_lowq, freeing shift_bits."""
    n = len(x_reg)
    for w, bi in zip((1, 2, 4, 8, 16), (0, 1, 2, 3, 4)):
        sb = shift_bits[bi]
        for i in range(w, n):
            cb.cswap(sb, x_reg[i], x_reg[i - w])
        top_q = [x_reg[i] for i in range(n - w, n)]
        _toggle_all_zero_lowq(cb, top_q, sb)
    cb.free(shift_bits)


# ---------------------------------------------------------------------------
# 3. Reusable CSWAP Phase Kickback for Arbitrary Fixed-Point Slices
# ---------------------------------------------------------------------------


def _phase_kickback_shifted_slice(
    cb: km.CircuitBuilder,
    v_reg: Sequence[km.q],
    shift_bits: km.array,
    lsb_exp_turns: int,
    sign: int = 1,
) -> None:
    """Apply exp(sign * 2*pi*i * v_reg * 2^(lsb_exp_turns + s_hi - 10)) cleanly.

    s_hi = s_2 + 2*s_4 + 4*s_8 + 8*s_16 in [0, 10] (shift_bits[1..4]).
    Extends v_reg by 10 clean ancillas, CSWAP-shifts left by s_hi, emits Z / Z_POW
    for bits whose turn weight < 1 (skipping integer turns >= 0!), and unshifts cleanly.
    """
    w = len(v_reg)
    if w == 0:
        return
    ext = cb.alloc_qubits(10)
    p_reg = list(v_reg) + list(ext)
    p_len = w + 10
    shift_stages = [
        (8, 4, w),
        (4, 3, w),
        (2, 2, min(p_len - 2, w + 8)),
        (1, 1, min(p_len - 1, w + 9)),
    ]
    for sh, bi, active_len in shift_stages:
        sb = shift_bits[bi]
        hi_idx = min(p_len - 1, active_len - 1 + sh)
        for i in range(hi_idx, sh - 1, -1):
            cb.cswap(sb, p_reg[i], p_reg[i - sh])

    # Bit b has turn weight sign * 2^(lsb_exp_turns - 10 + b) -> half-turns = sign * 2^(lsb_exp_turns - 9 + b)
    for b in range(p_len):
        turn_exp = lsb_exp_turns - 10 + b
        if turn_exp >= 0:
            continue  # integer turn => global phase +1!
        denom_shift = -1 - turn_exp  # half-turn = sign / 2^denom_shift
        if denom_shift == 0:
            cb.z(p_reg[b])
        else:
            cb.z_pow(p_reg[b], Fraction(sign, 1 << denom_shift))

    for sh, bi, active_len in reversed(shift_stages):
        sb = shift_bits[bi]
        hi_idx = min(p_len - 1, active_len - 1 + sh)
        for i in range(sh, hi_idx + 1):
            cb.cswap(sb, p_reg[i], p_reg[i - sh])

    cb.free(ext)


def _del_lookup_safe(cb: km.CircuitBuilder, table: List[int], address: km.array, target: km.array) -> None:
    """Use Gidney del_lookup for len(address) <= 9, else fallback init_lookup."""
    if len(address) <= 9:
        cb.del_lookup(table=table, address=address, target=target)
    else:
        cb.init_lookup(table=table, address=address, target=target)


# ---------------------------------------------------------------------------
# 4. Exact Chebyshev Quadratic Tables (Direct & Phase-Split Friendly)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class V3QuadConfig:
    name: str
    arch: str          # "v3a_split" | "v3a_split2" | "v3b_direct" | "v3b_keepc1"
    a_sub: int         # segments = 2^(a_sub + 1)
    frac_bits: int     # target fixed-point fraction bits F for y ~ 2^F / sqrt(scale_m * m)
    w_s1: int          # width of centered s1 for c1 * s1
    w_s2: int          # width of centered s2 for c2 * s2^2
    c1_extra: int = 0  # extra fraction bits in c1 before shifting right by sh1
    c2_extra: int = 0  # extra fraction bits in c2 before shifting right by sh2
    y_guard: int = 0   # extra LSB guard bits in y (phase-kickback drops them if > 0)
    sq_shift: int = 0  # right shift applied to s2^2 in lookup table (0 = exact)
    split_c0: bool = False  # V3-A only: split c0 phase kickback into 2 halves to save ~14Q


def _bit_width(vals: Sequence[int]) -> int:
    mx = max((int(v) for v in vals), default=0)
    return max(1, mx.bit_length())


def build_v3_tables(cfg: V3QuadConfig) -> Tuple[Dict[str, List[int]], Dict[str, int]]:
    """Build exact minimax-centered Chebyshev deg-2 tables for f(m) = c0 - c1*s1 + c2*s2^2.

    For centered s_1 in [-2^(w1-1), 2^(w1-1)), we represent d_m = s1 / 2^(a_sub + w1).
    Let's store unsigned magnitudes:
      c0 > 0  (in 2^yf units, shifted so all errors are centered!)
      c1 > 0  (so linear term is -((c1 * s1) >> sh1))
      c2 > 0  (so quadratic term is +((c2 * sq) >> sh2), where sq = (s2^2) >> sq_shift >= 0!)
    WAIT: For signed s1, c1 * s1 has TWO parts:
      s1_pos = u1 ^ 2^(w1-1), weight of bit i is (+2^i for i < w1-1, -2^(w1-1) for i == w1-1).
      Equivalently, with positive-only accumulation in V3-A:
        -(c1 * s1) = -(c1 * u1) + c1 * 2^(w1-1)
      Fold +((c1 * 2^(w1-1)) >> sh1) (WAIT: exact integer identity!) into c0?!
      YES! STOP AND CHECK THAT!
      For every segment addr, c1_i * 2^(w1-1) >> sh1 is a CONSTANT offset independent of u1!
      So in **V3-A (unsigned u1 in [0, 2^w1))**, we don't even need a signed bit or negative MSB flip!
      Instead, fold the constant shift into c0 (using Taylor/Chebyshev around lo_m: f(lo_m + d) = a0 - a1*d + a2*d^2,
      WAIT: around midpoint mid_m:
        c0 - c1*(u - H) + c2*(u - H)^2 = (c0 + c1*H) - c1*u + c2*(u - H)^2!
      Because u >= 0 is STRICTLY UNSIGNED, EVERY bit of u has weight +2^i,
      so -c1*u is a PURE UNSIGNED product (0 extra overflow bits, 1 fewer controlled add sign)!
      AND (u2 - H2)^2 >= 0 is ALWAYS NON-NEGATIVE!
      Check: in V3-B, adding +c2*sq and subtracting c1*u1 keeps y strictly >= 0 if we check min(y)!
    """
    rem = X_BITS - 1 - cfg.a_sub
    w1 = max(2, min(rem, cfg.w_s1))
    w2 = max(2, min(rem, cfg.w_s2))
    yf = cfg.frac_bits + cfg.y_guard
    # Shifts so integer products land cleanly at yf
    sh1 = max(0, w1 + cfg.c1_extra)
    sh2 = max(0, 2 * w2 - cfg.sq_shift + cfg.c2_extra)
    n_seg = 1 << (cfg.a_sub + 1)
    step = 2.0**-cfg.a_sub

    c0_tbl: List[int] = []
    c1_tbl: List[int] = []
    c2_tbl: List[int] = []

    max_u = (1 << rem) - 1
    u_grid = np.unique(np.linspace(0, max_u, 256, dtype=np.int64))
    half1 = 1 << (w1 - 1)
    half2 = 1 << (w2 - 1)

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

        # Evaluate Chebyshev around mid_m in terms of unsigned u1 in [0, 2^w1):
        # d1 = (u1 - half1) / 2^(a_sub + w1)
        # => -cm1 * d1 = (+cm1 * half1 / 2^(a+w1)) - (-cm1 / 2^(a+w1)) * u1
        # Wait: cm[1] < 0, cm[2] > 0.
        c1_i = int(round((-cm[1]) * (2.0 ** (yf + sh1 - cfg.a_sub - w1))))
        c2_i = int(round(cm[2] * (2.0 ** (yf + sh2 + cfg.sq_shift - 2 * cfg.a_sub - 2 * w2))))
        # Exact constant part folded into c0: cm[0] + (-cm[1]) * half1 / 2^(a_sub + w1)
        c0_real = (cm[0] + (-cm[1]) * (half1 / float(1 << (cfg.a_sub + w1)))) * (2.0**yf)
        c0_i = int(round(c0_real))
        if c1_i < 0 or c2_i < 0:
            raise ValueError("Unexpected negative coefficient magnitude")

        # Simulate exact unsigned bit-sliced arithmetic for minimax centering of c0!
        m_vals = lo_m + (u_grid.astype(np.float64) / float(1 << rem)) * step
        u1 = u_grid >> (rem - w1)
        u2 = u_grid >> (rem - w2)
        s2_abs = np.abs(u2 - half2)
        sq = (s2_abs * s2_abs) >> cfg.sq_shift

        # Exact linear product -sum_i ((c1_i << i) >> sh1) * bit_i(u1) (matches cuccaro_ctrl_add_shifted!)
        lin_term = np.zeros(len(u_grid), dtype=np.int64)
        for i in range(w1):
            off = i - sh1
            bit_v = (u1 >> i) & 1
            term = (c1_i << off) if off >= 0 else (c1_i >> (-off))
            lin_term += bit_v * term

        # Exact quadratic product +sum_i ((c2_i << i) >> sh2) * bit_i(sq)
        sq_bits = max(1, int(np.max(sq)).bit_length())
        quad_term = np.zeros(len(u_grid), dtype=np.int64)
        for i in range(sq_bits):
            off = i - sh2
            bit_v = (sq >> i) & 1
            term = (c2_i << off) if off >= 0 else (c2_i >> (-off))
            quad_term += bit_v * term

        y_est = c0_i - lin_term + quad_term
        y_ph = (y_est >> cfg.y_guard) if cfg.y_guard > 0 else y_est
        true_y = (2.0**cfg.frac_bits) / np.sqrt(scale_m * m_vals)
        resid = (true_y - y_ph.astype(np.float64)) * (2.0**cfg.y_guard)
        c0_i += int(round(0.5 * (float(np.min(resid)) + float(np.max(resid)))))

        c0_tbl.append(c0_i)
        c1_tbl.append(c1_i)
        c2_tbl.append(c2_i)

    sq_max = ((1 << (w2 - 1)) ** 2) >> cfg.sq_shift
    # Folded unsigned symmetric table for sq = ((u2 - 2^(w2-1))^2) >> sq_shift
    # Wait: u2 in [0, 2^w2) has symmetry around 2^(w2-1):
    #   bit (w2-1) gives sign: index = u2[:w2-1] if u2[w2-1]==1 else ((1<<(w2-1)) - u2[:w2-1])
    # Easier & super clean: direct lookup table of length 2^w2 (for w2 <= 8, only <= 256 entries!)
    sq_tbl = [((u - half2) ** 2) >> cfg.sq_shift for u in range(1 << w2)]

    # Compute exact max product widths (for V3-A phase-split product registers, no overflow!)
    p1_max = 0
    for c1 in c1_tbl:
        s = sum(((c1 << (i - sh1)) if (i - sh1) >= 0 else (c1 >> (sh1 - i))) for i in range(w1))
        if s > p1_max:
            p1_max = s
    sq_w = _bit_width(sq_tbl)
    p2_max = 0
    for c2 in c2_tbl:
        s = sum(((c2 << (i - sh2)) if (i - sh2) >= 0 else (c2 >> (sh2 - i))) for i in range(sq_w))
        if s > p2_max:
            p2_max = s

    # Check non-negativity of c0 - p1_max + 0 (for V3-B single register y_reg)
    # Wait: in V3-B, c0 + p2_max < 2^w_y!
    w_c0 = _bit_width(c0_tbl)
    w_y = _bit_width([c0 + p2_max for c0 in c0_tbl])
    meta = {
        "rem": rem,
        "w_s1": w1,
        "w_s2": w2,
        "yf": yf,
        "sh1": sh1,
        "sh2": sh2,
        "sq_w": sq_w,
        "w_c0": w_c0,
        "w_c1": _bit_width(c1_tbl),
        "w_c2": _bit_width(c2_tbl),
        "w_p1": max(1, p1_max.bit_length()),
        "w_p2": max(1, p2_max.bit_length()),
        "w_y": max(w_c0, w_y),
    }
    return {"c0": c0_tbl, "c1": c1_tbl, "c2": c2_tbl, "sq": sq_tbl}, meta


def eval_v3_model_vectorized(
    cfg: V3QuadConfig,
    tables: Dict[str, List[int]],
    meta: Dict[str, int],
    xs: np.ndarray,
) -> Tuple[float, int, int]:
    """Fast vectorized exact fixed-point integer model matching BOTH V3-A and V3-B bit-for-bit!

    Returns (max_err_ratio, worst_x, num_failures).
    """
    rem = meta["rem"]
    mask_rem = (1 << rem) - 1
    w1, w2 = meta["w_s1"], meta["w_s2"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    sq_w = meta["sq_w"]
    c0_a = np.asarray(tables["c0"], dtype=np.int64)
    c1_a = np.asarray(tables["c1"], dtype=np.int64)
    c2_a = np.asarray(tables["c2"], dtype=np.int64)
    sq_a = np.asarray(tables["sq"], dtype=np.int64)
    scale_out = float(1 << (cfg.frac_bits + 10))
    mod_mask = (1 << (cfg.frac_bits + 10)) - 1

    # Vectorized CLZ across chunks to keep memory tiny even for all 3,133,452 inputs
    max_ratio = 0.0
    worst_x = 1
    failures = 0
    chunk_sz = 250_000
    for start in range(0, len(xs), chunk_sz):
        xv = xs[start : start + chunk_sz].astype(np.int64)
        # bit_length via frexp: for int >= 1, floor(log2(x)) == exp - 1
        _, exps = np.frexp(xv.astype(np.float64))
        shift = X_BITS - exps  # exact for all x < 2^22
        m_int = xv << shift
        p = 1 - (shift & 1)
        s_hi = shift >> 1
        j = (m_int >> rem) - (1 << cfg.a_sub)
        addr = (p << cfg.a_sub) | j
        u_full = m_int & mask_rem
        u1 = u_full >> (rem - w1)
        u2 = u_full >> (rem - w2)

        c0 = c0_a[addr]
        c1 = c1_a[addr]
        c2 = c2_a[addr]
        sq = sq_a[u2]

        lin = np.zeros_like(xv)
        for i in range(w1):
            off = i - sh1
            term = (c1 << off) if off >= 0 else (c1 >> (-off))
            lin += ((u1 >> i) & 1) * term

        quad = np.zeros_like(xv)
        for i in range(sq_w):
            off = i - sh2
            term = (c2 << off) if off >= 0 else (c2 >> (-off))
            quad += ((sq >> i) & 1) * term

        y_est = c0 - lin + quad
        y_ph = (y_est >> cfg.y_guard) if cfg.y_guard > 0 else y_est
        p_int = (y_ph << s_hi) & mod_mask
        got_turns = p_int / scale_out
        inv_s = 1.0 / np.sqrt(xv.astype(np.float64))
        target_turns = inv_s % 1.0
        diff = ((got_turns - target_turns + 0.5) % 1.0) - 0.5
        tol = TOL_TURNS_REL * inv_s
        ratios = np.abs(diff) / tol
        idx = int(np.argmax(ratios))
        r_max = float(ratios[idx])
        if r_max > max_ratio:
            max_ratio = r_max
            worst_x = int(xv[idx])
        failures += int(np.sum(ratios >= 1.0))

    return max_ratio, worst_x, failures


# ---------------------------------------------------------------------------
# 5. Circuit Compilers: V3-A (Phase-Split) & V3-B (Compact Single-PK Direct)
# ---------------------------------------------------------------------------


def _accum_unsigned_prod_cuccaro(
    cb: km.CircuitBuilder,
    target: Sequence[km.q],
    val_reg: Sequence[km.q],
    ctrl_bits: Sequence[km.q],
    shift_r: int,
    subtract: bool,
    invert: bool,
    dirty: Sequence[km.q],
) -> None:
    """target += (or -=) sum_i ctrl_bits[i] * ((val_reg << i) >> shift_r) via 1-ancilla Cuccaro."""
    eff_sub = subtract ^ invert
    rng = range(len(ctrl_bits) - 1, -1, -1) if invert else range(len(ctrl_bits))
    for i in rng:
        cuccaro_ctrl_add_shifted(cb, target, val_reg, i - shift_r, eff_sub, ctrl_bits[i], dirty)


def compile_v3_circuit(cfg: V3QuadConfig) -> Tuple[km.Circuit, Dict[str, object]]:
    """Compile either V3-A (Phase-Split) or V3-B (Compact Single-PK Direct) circuit."""
    tables, meta = build_v3_tables(cfg)
    rem = meta["rem"]
    w1, w2 = meta["w_s1"], meta["w_s2"]
    sh1, sh2 = meta["sh1"], meta["sh2"]
    lsb_exp = -meta["yf"]  # bit 0 of y_est represents 2^(-yf) turns before s_hi - 10

    cb = km.CircuitBuilder()
    x_reg = cb.create_quantum_register(X_BITS, "x")
    shift_bits = _normalize_in_place_lowq(cb, x_reg)
    cb.x(shift_bits[0])
    addr_reg = km.array([x_reg[rem + i] for i in range(cfg.a_sub)] + [shift_bits[0]])
    s1_reg = x_reg[rem - w1 : rem]
    s2_reg = x_reg[rem - w2 : rem]
    dirty_pool = list(x_reg) + list(shift_bits)

    if cfg.arch == "v3a_split":
        # Stage 1: +c0 phase kickback (free c0 right after!)
        if cfg.split_c0 and meta["w_c0"] >= 16:
            split = meta["w_c0"] // 2
            c0_lo_tbl = [v & ((1 << split) - 1) for v in tables["c0"]]
            c0_hi_tbl = [v >> split for v in tables["c0"]]
            r_lo = cb.alloc_qubits(split)
            cb.init_lookup(table=c0_lo_tbl, address=addr_reg, target=r_lo)
            _phase_kickback_shifted_slice(cb, r_lo, shift_bits, lsb_exp, sign=+1)
            _del_lookup_safe(cb, c0_lo_tbl, addr_reg, r_lo)
            cb.free(r_lo)
            r_hi = cb.alloc_qubits(meta["w_c0"] - split)
            cb.init_lookup(table=c0_hi_tbl, address=addr_reg, target=r_hi)
            _phase_kickback_shifted_slice(cb, r_hi, shift_bits, lsb_exp + split, sign=+1)
            _del_lookup_safe(cb, c0_hi_tbl, addr_reg, r_hi)
            cb.free(r_hi)
        else:
            c0_reg = cb.alloc_qubits(meta["w_c0"])
            cb.init_lookup(table=tables["c0"], address=addr_reg, target=c0_reg)
            _phase_kickback_shifted_slice(cb, c0_reg, shift_bits, lsb_exp, sign=+1)
            _del_lookup_safe(cb, tables["c0"], addr_reg, c0_reg)
            cb.free(c0_reg)

        # Stage 2: -c1 * s1 phase kickback (unload c1 before ext(10Q) to save peak Q!)
        p1_reg = cb.alloc_qubits(meta["w_p1"])
        c1_reg = cb.alloc_qubits(meta["w_c1"])
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        _accum_unsigned_prod_cuccaro(cb, p1_reg, c1_reg, s1_reg, sh1, subtract=False, invert=False, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c1"], addr_reg, c1_reg)
        cb.free(c1_reg)
        _phase_kickback_shifted_slice(cb, p1_reg, shift_bits, lsb_exp, sign=-1)
        c1_reg = cb.alloc_qubits(meta["w_c1"])
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        _accum_unsigned_prod_cuccaro(cb, p1_reg, c1_reg, s1_reg, sh1, subtract=False, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c1"], addr_reg, c1_reg)
        cb.free(c1_reg)
        cb.free(p1_reg)

        # Stage 3: +c2 * sq phase kickback
        p2_reg = cb.alloc_qubits(meta["w_p2"])
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        c2_reg = cb.alloc_qubits(meta["w_c2"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, p2_reg, c2_reg, sq_reg, sh2, subtract=False, invert=False, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        cb.free(c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        _phase_kickback_shifted_slice(cb, p2_reg, shift_bits, lsb_exp, sign=+1)
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        c2_reg = cb.alloc_qubits(meta["w_c2"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, p2_reg, c2_reg, sq_reg, sh2, subtract=False, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        cb.free(c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        cb.free(p2_reg)

    elif cfg.arch == "v3b_direct":
        # Compact Single-PK Direct Quadratic with 1-ancilla Cuccaro adders!
        y_reg = cb.alloc_qubits(meta["w_y"])
        # Load c0 into y_reg[:w_c0]
        cb.init_lookup(table=tables["c0"], address=addr_reg, target=y_reg[: meta["w_c0"]])

        # +c2 * sq into y_reg (load & unload c2, sq right away so peak Q stays tiny!)
        c2_reg = cb.alloc_qubits(meta["w_c2"])
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c2_reg, sq_reg, sh2, subtract=False, invert=False, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        cb.free(c2_reg)

        # -c1 * s1 from y_reg (load & unload c1 right away!)
        c1_reg = cb.alloc_qubits(meta["w_c1"])
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c1_reg, s1_reg, sh1, subtract=True, invert=False, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c1"], addr_reg, c1_reg)
        cb.free(c1_reg)

        # Single phase kickback on top bits (skipping y_guard LSBs!)
        y_slice = y_reg[cfg.y_guard :]
        _phase_kickback_shifted_slice(cb, y_slice, shift_bits, -cfg.frac_bits, sign=+1)

        # Exact reverse uncomputation
        c1_reg = cb.alloc_qubits(meta["w_c1"])
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c1_reg, s1_reg, sh1, subtract=True, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c1"], addr_reg, c1_reg)
        cb.free(c1_reg)

        c2_reg = cb.alloc_qubits(meta["w_c2"])
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c2_reg, sq_reg, sh2, subtract=False, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        cb.free(c2_reg)

        _del_lookup_safe(cb, tables["c0"], addr_reg, y_reg[: meta["w_c0"]])
        cb.free(y_reg)

    elif cfg.arch == "v3b_keepc1":
        # Keep c1 alive across PK to save 2x init/del_lookup(c1) when Q tradeoff wins!
        y_reg = cb.alloc_qubits(meta["w_y"])
        cb.init_lookup(table=tables["c0"], address=addr_reg, target=y_reg[: meta["w_c0"]])

        c2_reg = cb.alloc_qubits(meta["w_c2"])
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c2_reg, sq_reg, sh2, subtract=False, invert=False, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        cb.free(c2_reg)

        c1_reg = cb.alloc_qubits(meta["w_c1"])
        cb.init_lookup(table=tables["c1"], address=addr_reg, target=c1_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c1_reg, s1_reg, sh1, subtract=True, invert=False, dirty=dirty_pool)

        y_slice = y_reg[cfg.y_guard :]
        _phase_kickback_shifted_slice(cb, y_slice, shift_bits, -cfg.frac_bits, sign=+1)

        _accum_unsigned_prod_cuccaro(cb, y_reg, c1_reg, s1_reg, sh1, subtract=True, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c1"], addr_reg, c1_reg)
        cb.free(c1_reg)

        c2_reg = cb.alloc_qubits(meta["w_c2"])
        sq_reg = cb.alloc_qubits(meta["sq_w"])
        cb.init_lookup(table=tables["sq"], address=s2_reg, target=sq_reg)
        cb.init_lookup(table=tables["c2"], address=addr_reg, target=c2_reg)
        _accum_unsigned_prod_cuccaro(cb, y_reg, c2_reg, sq_reg, sh2, subtract=False, invert=True, dirty=dirty_pool)
        _del_lookup_safe(cb, tables["c2"], addr_reg, c2_reg)
        _del_lookup_safe(cb, tables["sq"], s2_reg, sq_reg)
        cb.free(sq_reg)
        cb.free(c2_reg)

        _del_lookup_safe(cb, tables["c0"], addr_reg, y_reg[: meta["w_c0"]])
        cb.free(y_reg)
    else:
        raise ValueError(f"Unknown arch: {cfg.arch}")

    cb.x(shift_bits[0])
    _unnormalize_in_place_lowq(cb, x_reg, shift_bits)

    circuit = cb.finish_circuit()
    info = {"config": cfg.__dict__, "meta": meta}
    return circuit, info
