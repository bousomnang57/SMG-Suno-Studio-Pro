"""
High-speed native DSP kernels for SMG Studio Mastering Engine.

Uses Numba LLVM JIT (`@njit(nogil=True, fastmath=True, cache=True)`) when installed
to run tight sample/block loops (lookahead limiter, envelope followers, block-to-sample
interpolation, fractional delay modulators, 2x oversampled saturation) at native C/AVX
speed while releasing the Python GIL for multi-track parallel rendering.

Automatically and transparently falls back to pure NumPy/SciPy when Numba is absent
(e.g. minimal frozen builds), guaranteeing identical API and numerical stability.
"""
from __future__ import annotations

import math
import numpy as np

try:
    from numba import njit
    HAS_NUMBA = True
except Exception:
    HAS_NUMBA = False

    def njit(*args, **kwargs):
        def _wrap(fn):
            return fn
        return _wrap


def _is_frozen_app() -> bool:
    import sys
    return bool(getattr(sys, "frozen", False))


# Enable disk caching when running from source; disable inside PyInstaller frozen bundles
# where the package directory may be read-only.
_USE_CACHE = bool(HAS_NUMBA and not _is_frozen_app())


if HAS_NUMBA:
    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_smooth_envelope(level: np.ndarray, atk_c: float, rel_c: float) -> np.ndarray:
        n = level.shape[0]
        env = np.empty(n, dtype=np.float64)
        if n == 0:
            return env
        cur = float(level[0])
        one_m_atk = 1.0 - atk_c
        one_m_rel = 1.0 - rel_c
        for i in range(n):
            x = float(level[i])
            if x > cur:
                cur = atk_c * cur + one_m_atk * x
            else:
                cur = rel_c * cur + one_m_rel * x
            env[i] = cur
        return env

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_lookahead_gain_env(needed_gain: np.ndarray, atk_c: float, rel_c: float) -> np.ndarray:
        n = needed_gain.shape[0]
        out = np.empty(n, dtype=np.float64)
        g_cur = 1.0
        one_m_atk = 1.0 - atk_c
        one_m_rel = 1.0 - rel_c
        for i in range(n):
            tgt = float(needed_gain[i])
            if tgt < g_cur:
                cand = atk_c * g_cur + one_m_atk * tgt
                g_cur = tgt if tgt < cand else cand
            else:
                g_cur = rel_c * g_cur + one_m_rel * tgt
            out[i] = g_cur
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_interp_blocks_f32(blk: np.ndarray, n_samples: int) -> np.ndarray:
        out = np.empty(n_samples, dtype=np.float32)
        nb = blk.shape[0]
        if n_samples <= 0 or nb <= 0:
            return out
        if nb == 1 or n_samples == 1:
            val = np.float32(blk[0])
            for i in range(n_samples):
                out[i] = val
            return out
        scale = float(nb - 1) / float(n_samples - 1)
        last_idx = nb - 1
        for i in range(n_samples):
            pos = i * scale
            i0 = int(pos)
            if i0 >= last_idx:
                out[i] = np.float32(blk[last_idx])
            else:
                fr = pos - i0
                out[i] = np.float32(blk[i0] * (1.0 - fr) + blk[i0 + 1] * fr)
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_tape_wow_flutter_stereo(
        pad_x: np.ndarray,
        base_d: int,
        n: int,
        sr: float,
        wow_f: float,
        flut_f: float,
        amp: float,
    ) -> np.ndarray:
        out = np.empty((n, 2), dtype=np.float32)
        two_pi_wow = 2.0 * math.pi * wow_f / sr
        two_pi_flut = 2.0 * math.pi * flut_f / sr
        max_i = pad_x.shape[0] - 2
        for i in range(n):
            pw = two_pi_wow * i
            pf = two_pi_flut * i
            mod_l = (0.68 * math.sin(pw) + 0.32 * math.sin(pf + 1.15)) * amp
            mod_r = (0.68 * math.sin(pw + 0.42) + 0.32 * math.sin(pf + 1.85)) * amp

            pl = float(i + base_d) + mod_l
            i0_l = int(math.floor(pl))
            if i0_l < 0:
                i0_l = 0
            elif i0_l > max_i:
                i0_l = max_i
            fl = np.float32(pl - i0_l)
            out[i, 0] = pad_x[i0_l, 0] * (np.float32(1.0) - fl) + pad_x[i0_l + 1, 0] * fl

            pr = float(i + base_d) + mod_r
            i0_r = int(math.floor(pr))
            if i0_r < 0:
                i0_r = 0
            elif i0_r > max_i:
                i0_r = max_i
            fr = np.float32(pr - i0_r)
            out[i, 1] = pad_x[i0_r, 1] * (np.float32(1.0) - fr) + pad_x[i0_r + 1, 1] * fr
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_oversample_2x_tanh_asym_stereo(
        buf: np.ndarray,
        drive: float,
        asym_coeff: float,
        inv_norm: float,
        blend_sat: float,
    ) -> None:
        """In-place 2x linear-upsampled asymmetric tanh transformer saturation with zero temp arrays."""
        n = buf.shape[0]
        nch = buf.shape[1]
        if n < 2:
            return
        one_m_blend = 1.0 - blend_sat
        for ch in range(nch):
            for i in range(n):
                x0 = float(buf[i, ch])
                x1 = float(buf[i + 1, ch]) if i + 1 < n else x0
                xm = 0.5 * (x0 + x1)
                s0 = math.tanh(x0 * drive + asym_coeff * x0 * x0) * inv_norm
                s1 = math.tanh(xm * drive + asym_coeff * xm * xm) * inv_norm
                dec = 0.5 * (s0 + s1)
                buf[i, ch] = np.float32(x0 * one_m_blend + dec * blend_sat)

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_bbd_chorus_stereo(
        px: np.ndarray,
        pad_b: int,
        center_d: int,
        depth_d: float,
        n: int,
        sr: float,
    ) -> np.ndarray:
        out = np.empty((n, 2), dtype=np.float32)
        w1 = 2.0 * math.pi * 0.43 / sr
        w2 = 2.0 * math.pi * 0.59 / sr
        base_off = float(pad_b - center_d)
        max_i = px.shape[0] - 2
        for i in range(n):
            pl = float(i) + base_off + math.sin(w1 * i) * depth_d
            il = int(math.floor(pl))
            if il < 0:
                il = 0
            elif il > max_i:
                il = max_i
            fl = np.float32(pl - il)
            out[i, 0] = px[il, 0] * (np.float32(1.0) - fl) + px[il + 1, 0] * fl

            pr = float(i) + base_off + math.sin(w2 * i + 1.4) * depth_d
            ir = int(math.floor(pr))
            if ir < 0:
                ir = 0
            elif ir > max_i:
                ir = max_i
            fr = np.float32(pr - ir)
            out[i, 1] = px[ir, 1] * (np.float32(1.0) - fr) + px[ir + 1, 1] * fr
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_double_track_delay(
        px_l: np.ndarray,
        px_r: np.ndarray,
        max_pad: int,
        n: int,
        sr: float,
    ):
        dbl_l = np.empty(n, dtype=np.float32)
        dbl_r = np.empty(n, dtype=np.float32)
        w1 = 2.0 * math.pi * 0.31 / sr
        w2 = 2.0 * math.pi * 0.79 / sr
        w3 = 2.0 * math.pi * 0.27 / sr
        w4 = 2.0 * math.pi * 0.67 / sr
        max_i = px_l.shape[0] - 2
        for i in range(n):
            base = float(i + max_pad)
            dl = (0.0135 + 0.0032 * math.sin(w1 * i) + 0.0014 * math.sin(w2 * i)) * sr
            dr = (0.0205 + 0.0036 * math.cos(w3 * i) + 0.0016 * math.sin(w4 * i)) * sr
            pl = base - dl
            il = int(math.floor(pl))
            if il < 0:
                il = 0
            elif il > max_i:
                il = max_i
            fl = pl - il
            dbl_l[i] = np.float32(px_l[il] * (1.0 - fl) + px_l[il + 1] * fl)

            pr = base - dr
            ir = int(math.floor(pr))
            if ir < 0:
                ir = 0
            elif ir > max_i:
                ir = max_i
            fr = pr - ir
            dbl_r[i] = np.float32(px_r[ir] * (1.0 - fr) + px_r[ir + 1] * fr)
        return dbl_l, dbl_r

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_jitter_delay_1d(px: np.ndarray, jitter_blk: np.ndarray, pad_d: int, max_d: float, n: int) -> np.ndarray:
        out = np.empty(n, dtype=np.float32)
        nb = jitter_blk.shape[0]
        scale = float(nb - 1) / float(max(1, n - 1))
        last_b = nb - 1
        max_i = px.shape[0] - 2
        for i in range(n):
            bp = i * scale
            b0 = int(bp)
            if b0 >= last_b:
                jv = jitter_blk[last_b]
            else:
                bf = bp - b0
                jv = jitter_blk[b0] * (1.0 - bf) + jitter_blk[b0 + 1] * bf
            pos = float(i + pad_d) + jv * max_d
            i0 = int(math.floor(pos))
            if i0 < 0:
                i0 = 0
            elif i0 > max_i:
                i0 = max_i
            fr = np.float32(pos - i0)
            out[i] = px[i0] * (np.float32(1.0) - fr) + px[i0 + 1] * fr
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_jitter_delay_2d(px: np.ndarray, jitter_blk: np.ndarray, pad_d: int, max_d: float, n: int) -> np.ndarray:
        nch = px.shape[1]
        out = np.empty((n, nch), dtype=np.float32)
        nb = jitter_blk.shape[0]
        scale = float(nb - 1) / float(max(1, n - 1))
        last_b = nb - 1
        max_i = px.shape[0] - 2
        for i in range(n):
            bp = i * scale
            b0 = int(bp)
            if b0 >= last_b:
                jv = jitter_blk[last_b]
            else:
                bf = bp - b0
                jv = jitter_blk[b0] * (1.0 - bf) + jitter_blk[b0 + 1] * bf
            pos = float(i + pad_d) + jv * max_d
            i0 = int(math.floor(pos))
            if i0 < 0:
                i0 = 0
            elif i0 > max_i:
                i0 = max_i
            fr = np.float32(pos - i0)
            one_m = np.float32(1.0) - fr
            for ch in range(nch):
                out[i, ch] = px[i0, ch] * one_m + px[i0 + 1, ch] * fr
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_micro_tempo_stereo(x: np.ndarray, cum: np.ndarray, out_n: int) -> np.ndarray:
        n = x.shape[0]
        m_pts = cum.shape[0]
        out = np.empty((out_n, 2), dtype=np.float32)
        scale = float(m_pts - 1) / float(max(1, out_n - 1))
        last_m = m_pts - 1
        max_i = n - 2
        for i in range(out_n):
            mp = i * scale
            m0 = int(mp)
            if m0 >= last_m:
                pos = cum[last_m]
            else:
                mf = mp - m0
                pos = cum[m0] * (1.0 - mf) + cum[m0 + 1] * mf
            i0 = int(math.floor(pos))
            if i0 < 0:
                i0 = 0
            elif i0 > max_i:
                i0 = max_i
            fr = np.float32(pos - i0)
            one_m = np.float32(1.0) - fr
            out[i, 0] = x[i0, 0] * one_m + x[i0 + 1, 0] * fr
            out[i, 1] = x[i0, 1] * one_m + x[i0 + 1, 1] * fr
        return out

    @njit(nogil=True, fastmath=True, cache=_USE_CACHE)
    def _nb_laryngeal_scoop_1d(px: np.ndarray, mod_blk: np.ndarray, pad_d: int, n: int) -> np.ndarray:
        out = np.empty(n, dtype=np.float32)
        nb = mod_blk.shape[0]
        scale = float(nb - 1) / float(max(1, n - 1))
        last_b = nb - 1
        max_i = px.shape[0] - 2
        for i in range(n):
            bp = i * scale
            b0 = int(bp)
            if b0 >= last_b:
                mv = mod_blk[last_b]
            else:
                bf = bp - b0
                mv = mod_blk[b0] * (1.0 - bf) + mod_blk[b0 + 1] * bf
            pos = float(i + pad_d) + mv
            i0 = int(math.floor(pos))
            if i0 < 0:
                i0 = 0
            elif i0 > max_i:
                i0 = max_i
            fr = np.float32(pos - i0)
            out[i] = px[i0] * (np.float32(1.0) - fr) + px[i0 + 1] * fr
        return out


# ── Public Safe Dispatch API (Auto-Fallback to Pure NumPy when Numba Unavailable) ──

def smooth_envelope_fast(level: np.ndarray, hop_sec: float, attack_ms: float, release_ms: float) -> np.ndarray:
    arr = np.ascontiguousarray(level, dtype=np.float64)
    n = arr.shape[0]
    if n <= 1:
        return arr
    atk_c = math.exp(-hop_sec / max(0.0005, attack_ms / 1000.0))
    rel_c = math.exp(-hop_sec / max(0.002, release_ms / 1000.0))
    if HAS_NUMBA:
        return _nb_smooth_envelope(arr, atk_c, rel_c)
    env = np.empty(n, dtype=np.float64)
    cur = float(arr[0])
    for i in range(n):
        x = float(arr[i])
        c = atk_c if x > cur else rel_c
        cur = c * cur + (1.0 - c) * x
        env[i] = cur
    return env


def lookahead_gain_env_fast(needed_gain: np.ndarray, atk_c: float, rel_c: float) -> np.ndarray:
    arr = np.ascontiguousarray(needed_gain, dtype=np.float64)
    if HAS_NUMBA:
        return _nb_lookahead_gain_env(arr, float(atk_c), float(rel_c))
    n = arr.shape[0]
    out = np.empty(n, dtype=np.float64)
    g_cur = 1.0
    for i in range(n):
        tgt = float(arr[i])
        c = atk_c if tgt < g_cur else rel_c
        g_cur = min(tgt, c * g_cur + (1.0 - c) * tgt) if tgt < g_cur else (c * g_cur + (1.0 - c) * tgt)
        out[i] = g_cur
    return out


def interp_blocks_f32(blk: np.ndarray, n_samples: int) -> np.ndarray:
    """Fast linear upsample of a 1D block envelope to `n_samples` float32 samples with zero float64 index arrays."""
    arr = np.ascontiguousarray(blk, dtype=np.float64)
    if HAS_NUMBA:
        return _nb_interp_blocks_f32(arr, int(n_samples))
    nb = len(arr)
    if nb <= 1:
        return np.full(int(n_samples), float(arr[0]) if nb == 1 else 0.0, dtype=np.float32)
    return np.interp(np.linspace(0.0, nb - 1.0, int(n_samples)), np.arange(nb, dtype=np.float64), arr).astype(np.float32)


def oversample_2x_tanh_asym_stereo_fast(
    buf: np.ndarray,
    drive: float,
    asym_coeff: float,
    inv_norm: float,
    blend_sat: float,
) -> np.ndarray:
    arr = np.ascontiguousarray(buf, dtype=np.float32)
    if HAS_NUMBA:
        _nb_oversample_2x_tanh_asym_stereo(arr, float(drive), float(asym_coeff), float(inv_norm), float(blend_sat))
        return arr
    n = len(arr)
    chunk_sz = 262144
    for s in range(0, n, chunk_sz):
        e = min(n, s + chunk_sz)
        blk = arr[s:e]
        m = len(blk)
        if m < 8:
            continue
        up = np.empty((m * 2, blk.shape[1]), dtype=np.float32)
        up[0::2] = blk
        up[1:-1:2] = 0.5 * (blk[:-1] + blk[1:])
        up[-1] = blk[-1]
        sat_up = (np.tanh(up * drive + asym_coeff * (up ** 2)) * inv_norm).astype(np.float32)
        decim = (0.5 * (sat_up[0::2] + sat_up[1::2])).astype(np.float32)
        arr[s:e] = (blk * (1.0 - blend_sat) + decim * blend_sat).astype(np.float32)
    return arr


def bbd_chorus_stereo_fast(
    px: np.ndarray,
    pad_b: int,
    center_d: int,
    depth_d: float,
    n: int,
    sr: float,
) -> np.ndarray:
    arr = np.ascontiguousarray(px, dtype=np.float32)
    if HAS_NUMBA:
        return _nb_bbd_chorus_stereo(arr, int(pad_b), int(center_d), float(depth_d), int(n), float(sr))
    bbd = np.empty((n, 2), dtype=np.float32)
    chunk_sz = 262144
    for s in range(0, n, chunk_sz):
        e = min(n, s + chunk_sz)
        t = np.arange(s, e, dtype=np.float64) / float(sr)
        dl = pad_b - center_d + np.sin(2.0 * np.pi * 0.43 * t) * depth_d
        dr = pad_b - center_d + np.sin(2.0 * np.pi * 0.59 * t + 1.4) * depth_d
        idx_base = np.arange(s, e, dtype=np.float64)
        pl = idx_base + dl
        pr = idx_base + dr
        il = np.floor(pl).astype(np.int64)
        fl = (pl - il).astype(np.float32)
        ir = np.floor(pr).astype(np.int64)
        fr = (pr - ir).astype(np.float32)
        bbd[s:e, 0] = arr[il, 0] * (1.0 - fl) + arr[il + 1, 0] * fl
        bbd[s:e, 1] = arr[ir, 1] * (1.0 - fr) + arr[ir + 1, 1] * fr
    return bbd


def double_track_delay_fast(
    px_l: np.ndarray,
    px_r: np.ndarray,
    max_pad: int,
    n: int,
    sr: float,
):
    al = np.ascontiguousarray(px_l, dtype=np.float32)
    ar = np.ascontiguousarray(px_r, dtype=np.float32)
    if HAS_NUMBA:
        return _nb_double_track_delay(al, ar, int(max_pad), int(n), float(sr))
    dbl_l = np.empty(n, dtype=np.float32)
    dbl_r = np.empty(n, dtype=np.float32)
    chunk_sz = 262144
    for s in range(0, n, chunk_sz):
        e = min(n, s + chunk_sz)
        t = np.arange(s, e, dtype=np.float64) / float(sr)
        del_l = (0.0135 + 0.0032 * np.sin(2.0 * np.pi * 0.31 * t) + 0.0014 * np.sin(2.0 * np.pi * 0.79 * t)) * sr
        del_r = (0.0205 + 0.0036 * np.cos(2.0 * np.pi * 0.27 * t) + 0.0016 * np.sin(2.0 * np.pi * 0.67 * t)) * sr
        base = np.arange(s + max_pad, e + max_pad, dtype=np.float64)
        pl = base - del_l
        pr = base - del_r
        il0 = np.floor(pl).astype(np.int64)
        ir0 = np.floor(pr).astype(np.int64)
        fl = (pl - il0).astype(np.float32)
        fr = (pr - ir0).astype(np.float32)
        dbl_l[s:e] = al[il0] * (1.0 - fl) + al[il0 + 1] * fl
        dbl_r[s:e] = ar[ir0] * (1.0 - fr) + ar[ir0 + 1] * fr
    return dbl_l, dbl_r


def jitter_delay_fast(px: np.ndarray, jitter_blk: np.ndarray, pad_d: int, max_d: float, n: int) -> np.ndarray:
    arr = np.ascontiguousarray(px, dtype=np.float32)
    jb = np.ascontiguousarray(jitter_blk, dtype=np.float64)
    if HAS_NUMBA:
        if arr.ndim == 1:
            return _nb_jitter_delay_1d(arr, jb, int(pad_d), float(max_d), int(n))
        return _nb_jitter_delay_2d(arr, jb, int(pad_d), float(max_d), int(n))
    jitter_s = interp_blocks_f32(jb, n).astype(np.float64)
    out = np.empty((n,) if arr.ndim == 1 else (n, arr.shape[1]), dtype=np.float32)
    chunk_sz = 262144
    for s in range(0, n, chunk_sz):
        e = min(n, s + chunk_sz)
        pos = np.arange(s + pad_d, e + pad_d, dtype=np.float64) + jitter_s[s:e] * max_d
        i0 = np.floor(pos).astype(np.int64)
        fr = (pos - i0).astype(np.float32)
        if arr.ndim == 1:
            out[s:e] = arr[i0] * (1.0 - fr) + arr[i0 + 1] * fr
        else:
            fr2 = fr[:, None]
            out[s:e] = arr[i0] * (1.0 - fr2) + arr[i0 + 1] * fr2
    return out


def micro_tempo_stereo_fast(x: np.ndarray, cum: np.ndarray, out_n: int) -> np.ndarray:
    arr = np.ascontiguousarray(x, dtype=np.float32)
    c_arr = np.ascontiguousarray(cum, dtype=np.float64)
    if HAS_NUMBA:
        return _nb_micro_tempo_stereo(arr, c_arr, int(out_n))
    n = len(arr)
    out = np.empty((out_n, 2), dtype=np.float32)
    chunk_sz = 262144
    x_grid = np.linspace(0.0, float(out_n - 1), len(c_arr), dtype=np.float64)
    for s in range(0, out_n, chunk_sz):
        e = min(out_n, s + chunk_sz)
        pos = np.interp(np.arange(s, e, dtype=np.float64), x_grid, c_arr)
        i0 = np.clip(np.floor(pos).astype(np.int64), 0, n - 2)
        fr = (pos - i0).astype(np.float32)
        out[s:e, 0] = arr[i0, 0] * (1.0 - fr) + arr[i0 + 1, 0] * fr
        out[s:e, 1] = arr[i0, 1] * (1.0 - fr) + arr[i0 + 1, 1] * fr
    return out


def laryngeal_scoop_1d_fast(px: np.ndarray, mod_blk: np.ndarray, pad_d: int, n: int) -> np.ndarray:
    arr = np.ascontiguousarray(px, dtype=np.float32)
    mb = np.ascontiguousarray(mod_blk, dtype=np.float64)
    if HAS_NUMBA:
        return _nb_laryngeal_scoop_1d(arr, mb, int(pad_d), int(n))
    ms = interp_blocks_f32(mb, n).astype(np.float64)
    out = np.empty(n, dtype=np.float32)
    chunk_sz = 262144
    for s in range(0, n, chunk_sz):
        e = min(n, s + chunk_sz)
        pos = np.arange(s + pad_d, e + pad_d, dtype=np.float64) + ms[s:e]
        i0 = np.clip(np.floor(pos).astype(np.int64), 0, len(arr) - 2)
        fr = (pos - i0).astype(np.float32)
        out[s:e] = arr[i0] * (1.0 - fr) + arr[i0 + 1] * fr
    return out


def warmup_kernels() -> bool:
    """Optional one-time tiny JIT warmup (no-op when already compiled/cached)."""
    if not HAS_NUMBA:
        return False
    z = np.zeros(32, dtype=np.float64)
    z32 = np.zeros((32, 2), dtype=np.float32)
    z1 = np.zeros(32, dtype=np.float32)
    _nb_smooth_envelope(z, 0.9, 0.99)
    _nb_lookahead_gain_env(z, 0.9, 0.99)
    _nb_interp_blocks_f32(z, 64)
    _nb_tape_wow_flutter_stereo(z32, 4, 16, 44100.0, 0.37, 5.83, 1.0)
    _nb_oversample_2x_tanh_asym_stereo(z32.copy(), 1.2, 0.02, 0.9, 0.5)
    _nb_bbd_chorus_stereo(z32, 8, 4, 1.0, 16, 44100.0)
    _nb_double_track_delay(z1, z1, 8, 16, 44100.0)
    _nb_jitter_delay_1d(z1, z, 4, 1.0, 16)
    _nb_jitter_delay_2d(z32, z, 4, 1.0, 16)
    _nb_micro_tempo_stereo(z32, np.linspace(0.0, 16.0, 16, dtype=np.float64), 16)
    _nb_laryngeal_scoop_1d(z1, z, 4, 16)
    return True
