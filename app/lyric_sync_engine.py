"""
Lyric Sync Engine: time lyrics to the real audio.

Whisper (faster-whisper) listens to the track and returns words with timestamps. Those words
are aligned in order against the lyrics the user wrote, so recognition mistakes, ad-libs,
skipped lines and repeated choruses do not throw the timing off. Scripts written without
spaces (Khmer, Thai, CJK) are aligned character by character instead of word by word.

Output: per-line start/end times with a confidence score, plus .lrc (standard or word-level
"enhanced") and .srt text. Lines that could not be matched get times interpolated between
their neighbours and are flagged so the UI can show them for review.
"""

from __future__ import annotations

import sys
import re
import unicodedata
from dataclasses import dataclass, field
from math import gcd
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

WHISPER_SR = 16000

# Accuracy choices shown in the UI → Whisper model names
MODEL_CHOICES: Dict[str, str] = {
    "Accurate (small, ~45 s per song)": "small",
    "Fast (base, ~15 s per song)": "base",
}
DEFAULT_MODEL = "small"

LANGUAGE_CHOICES: Dict[str, Optional[str]] = {
    "Auto-detect": None,
    "English": "en",
    "Khmer": "km",
}

_SECTION_RE = re.compile(r"^\s*[\[{].*[\]}]\s*$")          # [Verse 1], [Chorus], {Bridge}
_PAREN_RE = re.compile(r"\([^)]*\)")                       # (backing vocals / ad-libs)
_SPACELESS_RANGES = (
    (0x1780, 0x17FF), (0x19E0, 0x19FF),   # Khmer, Khmer symbols
    (0x0E00, 0x0E7F),                     # Thai
    (0x0E80, 0x0EFF),                     # Lao
    (0x1000, 0x109F),                     # Myanmar
    (0x3040, 0x30FF), (0x4E00, 0x9FFF),   # Japanese kana, CJK ideographs
)


# ─────────────────────────────── Data types ───────────────────────────────

@dataclass
class AsrWord:
    start: float
    end: float
    text: str
    probability: float = 1.0


@dataclass
class SyncedLine:
    text: str
    start: float = 0.0
    end: float = 0.0
    confidence: float = 0.0          # share of the line's tokens matched to what was heard
    interpolated: bool = False       # True when no word of the line was matched
    heard: str = ""                  # what Whisper heard in this line's time span
    words: List[Tuple[float, float, str]] = field(default_factory=list)  # word-level times (word mode)

    @property
    def needs_review(self) -> bool:
        return self.interpolated or self.confidence < 0.5


@dataclass
class SyncResult:
    lines: List[SyncedLine]
    language: str
    duration: float
    mode: str                        # "word" or "char"
    asr_words: List[AsrWord]

    @property
    def coverage(self) -> float:
        """Share of lyric lines that were matched to sung audio."""
        if not self.lines:
            return 0.0
        return sum(1 for ln in self.lines if not ln.interpolated) / len(self.lines)

    @property
    def review_count(self) -> int:
        return sum(1 for ln in self.lines if ln.needs_review)


class LyricSyncError(RuntimeError):
    pass


# ─────────────────────────────── Text helpers ───────────────────────────────

def is_spaceless_script(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    hits = sum(1 for c in letters if any(a <= ord(c) <= b for a, b in _SPACELESS_RANGES))
    return hits / len(letters) >= 0.3


def lyric_lines(lyrics: str) -> List[str]:
    """Singable lines: drops blank lines and section tags like [Chorus]; keeps (backing) parts as text."""
    out = []
    for raw in (lyrics or "").splitlines():
        line = raw.strip()
        if not line or _SECTION_RE.match(line):
            continue
        out.append(line)
    return out


def _norm_word(w: str) -> str:
    w = unicodedata.normalize("NFKC", w).lower()
    return "".join(c for c in w if c.isalnum() or unicodedata.category(c).startswith("M"))


def _tokens_for_line(line: str, char_mode: bool) -> List[str]:
    core = _PAREN_RE.sub(" ", line)   # backing vocals are often not recognised; don't require them
    if not _norm_word(core):
        core = line
    if char_mode:
        return [c for c in _norm_word(core.replace(" ", ""))]
    return [t for t in (_norm_word(w) for w in re.split(r"[\s\-–—/]+", core)) if t]


def _asr_tokens(words: Sequence[AsrWord], char_mode: bool) -> Tuple[List[str], np.ndarray, np.ndarray, List[int]]:
    """Tokens with start/end times and the index of the source ASR word."""
    toks: List[str] = []
    starts: List[float] = []
    ends: List[float] = []
    src: List[int] = []
    for wi, w in enumerate(words):
        if char_mode:
            chars = list(_norm_word(w.text))
            n = len(chars)
            span = max(1e-3, w.end - w.start)
            for k, c in enumerate(chars):
                toks.append(c)
                starts.append(w.start + span * k / n)
                ends.append(w.start + span * (k + 1) / n)
                src.append(wi)
        else:
            for part in re.split(r"[\s\-–—/]+", w.text):
                t = _norm_word(part)
                if t:
                    toks.append(t)
                    starts.append(w.start)
                    ends.append(w.end)
                    src.append(wi)
    return toks, np.asarray(starts, float), np.asarray(ends, float), src


def _word_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        ca = a[i - 1]
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != b[j - 1]))
        prev = cur
    return 1.0 - prev[lb] / max(la, lb)


# ─────────────────────────────── Alignment ───────────────────────────────

def align_tokens(sim: np.ndarray, skip_lyric: float = 0.6, skip_heard: float = 0.25) -> np.ndarray:
    """
    Global alignment of lyric tokens (rows) to heard tokens (columns).

    sim[i, j] in [0, 1]. Matching scores 2*sim - 1; skipping a lyric token costs `skip_lyric`;
    skipping a heard token (ad-lib, noise, misrecognition) costs `skip_heard`. Leading and
    trailing heard tokens are free (intros/outros). Rows are filled with numpy: the
    left-to-right dependency is solved with a running maximum.

    Returns match[i] = j for each lyric token, or -1 when it was skipped.
    """
    n, m = sim.shape
    if n == 0 or m == 0:
        return -np.ones(n, dtype=int)
    score = 2.0 * sim - 1.0
    g_h = skip_heard
    idx = np.arange(m + 1, dtype=float)
    prev = np.zeros(m + 1)                      # row 0: leading heard tokens are free
    move = np.zeros((n + 1, m + 1), dtype=np.int8)   # 1 diag, 2 up (skip lyric), 3 left (skip heard)
    for i in range(1, n + 1):
        diag = np.full(m + 1, -np.inf)
        diag[1:] = prev[:-1] + score[i - 1]
        up = prev - skip_lyric
        d = np.maximum(diag, up)
        from_diag = diag >= up
        # H[j] = max_k<=j (d[k] - g_h*(j-k))  →  running max of d[k] + g_h*k
        shifted = d + g_h * idx
        run = np.maximum.accumulate(shifted)
        cur = run - g_h * idx
        from_left = shifted < run - 1e-12
        row_move = np.where(from_left, 3, np.where(from_diag, 1, 2)).astype(np.int8)
        move[i] = row_move
        prev = cur
    # Free trailing heard tokens: end at the best column of the last row
    i, j = n, int(np.argmax(prev))
    match = -np.ones(n, dtype=int)
    while i > 0:
        mv = move[i, j] if j > 0 else 2
        if mv == 1:
            match[i - 1] = j - 1
            i -= 1
            j -= 1
        elif mv == 2:
            i -= 1
        else:
            j -= 1
    return match


def _similarity_matrix(lyric_toks: List[str], heard_toks: List[str], char_mode: bool) -> np.ndarray:
    if char_mode:
        a = np.array(lyric_toks, dtype=object)[:, None]
        b = np.array(heard_toks, dtype=object)[None, :]
        return (a == b).astype(float)
    uniq_a = {t: k for k, t in enumerate(dict.fromkeys(lyric_toks))}
    uniq_b = {t: k for k, t in enumerate(dict.fromkeys(heard_toks))}
    table = np.zeros((len(uniq_a), len(uniq_b)))
    for ta, ka in uniq_a.items():
        for tb, kb in uniq_b.items():
            s = _word_similarity(ta, tb)
            table[ka, kb] = s if s >= 0.5 else 0.0
    ia = np.array([uniq_a[t] for t in lyric_toks])
    ib = np.array([uniq_b[t] for t in heard_toks])
    return table[np.ix_(ia, ib)]


def _voice_band_energy_db(audio: np.ndarray, hop: int = 160, win: int = 512) -> np.ndarray:
    """Log energy per 10 ms frame in the main voice band (300-3500 Hz) of 16 kHz mono audio."""
    if audio is None or len(audio) < win:
        return np.zeros(0)
    n_frames = 1 + (len(audio) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n_frames)[:, None]
    frames = audio[idx] * np.hanning(win)[None, :]
    spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    freqs = np.fft.rfftfreq(win, 1.0 / WHISPER_SR)
    band = (freqs >= 300) & (freqs <= 3500)
    return 10.0 * np.log10(spec[:, band].sum(axis=1) + 1e-10)


def refine_onset(energy_db: np.ndarray, start: float, first_word_end: float,
                 min_rise_db: float = 1.5, look: int = 5, hop_s: float = 0.01) -> float:
    """
    Whisper tends to place a word's start in the silence (or music) before it. Within the first
    word, find where voice-band energy rises most sharply and move the start there. Uses the
    relative rise rather than an absolute threshold, so it still works when the voice sits in a
    busy mix. Never moves earlier, and never past the first word.
    """
    if len(energy_db) == 0:
        return start
    i0 = int(start / hop_s)
    i1 = int(min(first_word_end - 0.05, start + 1.5) / hop_s)
    if i1 <= i0 + look + 2 or i1 + look >= len(energy_db):
        return start
    smooth = np.convolve(energy_db, np.ones(5) / 5.0, mode="same")
    rise = smooth[i0 + look:i1 + look] - smooth[i0:i1]
    best = float(rise.max())
    if best < min_rise_db:
        return start
    k = int(np.argmax(rise >= 0.6 * best))
    return start + (k + look // 2) * hop_s


def build_synced_lines(lines: List[str], words: List[AsrWord], duration: float,
                       char_mode: Optional[bool] = None,
                       audio: Optional[np.ndarray] = None) -> Tuple[List[SyncedLine], str]:
    """Align recognised words to lyric lines and return timed lines."""
    if char_mode is None:
        char_mode = is_spaceless_script(" ".join(lines))
    mode = "char" if char_mode else "word"
    per_line = [_tokens_for_line(ln, char_mode) for ln in lines]
    flat = [t for toks in per_line for t in toks]
    owner = [li for li, toks in enumerate(per_line) for _ in toks]
    heard, h_start, h_end, h_src = _asr_tokens(words, char_mode)

    out = [SyncedLine(text=ln) for ln in lines]
    if flat and heard:
        sim = _similarity_matrix(flat, heard, char_mode)
        match = align_tokens(sim)
        good = [(k, int(match[k])) for k in range(len(flat)) if match[k] >= 0 and sim[k, match[k]] >= 0.5]
        by_line: Dict[int, List[int]] = {}
        for k, j in good:
            by_line.setdefault(owner[k], []).append(j)
        for li, js in by_line.items():
            sl = out[li]
            sl.start = float(h_start[min(js)])
            sl.end = float(h_end[max(js)])
            sl.confidence = len(js) / max(1, len(per_line[li]))
            if not char_mode:
                seen = set()
                for k, j in good:
                    if owner[k] == li and j not in seen:
                        seen.add(j)
                        sl.words.append((float(h_start[j]), float(h_end[j]), flat[k]))
    # Tighten matched line starts to the actual vocal onset
    if audio is not None:
        energy = _voice_band_energy_db(audio)
        for sl in out:
            if sl.confidence > 0:
                first_end = sl.words[0][1] if sl.words else sl.end
                new_start = refine_onset(energy, sl.start, first_end)
                if sl.words and new_start != sl.start:
                    ws, we, wt = sl.words[0]
                    sl.words[0] = (new_start, we, wt)
                sl.start = new_start
    # Lines without any matched token: interpolate between matched neighbours by text length
    matched = [i for i, sl in enumerate(out) if sl.confidence > 0]
    for i, sl in enumerate(out):
        if sl.confidence > 0:
            continue
        sl.interpolated = True
        lo = max((m for m in matched if m < i), default=None)
        hi = min((m for m in matched if m > i), default=None)
        a = lo + 1 if lo is not None else 0
        b = hi if hi is not None else len(out)
        span_lines = range(a, b)
        weights = np.array([max(1, len(out[k].text)) for k in span_lines], float)
        sung_len = float(weights.sum()) * 0.075 + 0.8 * len(weights)   # ~typical sung pace
        t0 = out[lo].end if lo is not None else None
        t1 = out[hi].start if hi is not None else None
        if t0 is None and t1 is None:
            t0, t1 = 0.0, duration
        elif t0 is None:
            t0 = max(0.0, t1 - sung_len)
        elif t1 is None:
            t1 = min(max(t0 + 2.0, duration), t0 + sung_len)
        edges = t0 + (t1 - t0) * np.concatenate([[0.0], np.cumsum(weights) / weights.sum()])
        pos = i - a
        sl.start, sl.end = float(edges[pos]), float(edges[pos + 1])
    # Keep lines in order and non-overlapping
    for i in range(1, len(out)):
        if out[i].start < out[i - 1].start:
            out[i].start = out[i - 1].start
        if out[i - 1].end > out[i].start:
            out[i - 1].end = out[i].start
        out[i].end = max(out[i].end, out[i].start)
    # What was actually heard during each line (for "sung differently" review)
    for sl in out:
        heard_txt = [w.text.strip() for w in words if sl.start - 0.5 <= (w.start + w.end) / 2 <= sl.end + 0.1]
        sl.heard = " ".join(heard_txt) if not char_mode else "".join(heard_txt)
    return out, mode


# ─────────────────────── Phrase-based timing (no speech recognition) ───────────────────────
# Used for Khmer (Whisper cannot recognise sung Khmer) and as a fallback when recognition
# matches too little of the lyrics. Finds sung phrases from vocal energy, then matches lyric
# lines to phrases in order using each line's syllable count to predict its length.

def count_syllables(line: str) -> int:
    text = _PAREN_RE.sub(" ", line) or line
    if any(0x1780 <= ord(c) <= 0x17FF for c in text):
        try:
            from app.khmer_poetry_meter import segment_khmer_syllables
            return max(1, len(segment_khmer_syllables(text)))
        except Exception:
            pass
    try:
        from app.syllable_meter import count_line_syllables
        return max(1, int(count_line_syllables(text)))
    except Exception:
        return max(1, len(text.split()))


def _vocal_activity_db(audio: np.ndarray, original_path: Optional[str] = None) -> np.ndarray:
    """Per-10 ms voice energy, from the isolated vocal stem when available (it suppresses
    sustained pads and drums), otherwise from the mix's voice band."""
    if original_path:
        try:
            import soundfile as sf
            from scipy.signal import resample_poly
            from app.audio_mastering_engine import AudioMasteringEngine

            x, sr = sf.read(str(original_path), dtype="float32", always_2d=True)
            v = AudioMasteringEngine.extract_vocal_and_backing_buffers(x, sr)["vocals"]
            v = v.mean(axis=1) if v.ndim == 2 else v
            g = gcd(WHISPER_SR, int(sr))
            v16 = resample_poly(v, WHISPER_SR // g, int(sr) // g).astype(np.float32)
            return _voice_band_energy_db(v16)
        except Exception:
            pass
    return _voice_band_energy_db(audio)


def find_vocal_phrases(energy_db: np.ndarray, hop_s: float = 0.01, min_gap: float = 0.3,
                       min_len: float = 0.3) -> List[Tuple[float, float]]:
    """Sung phrases as (start, end) seconds, using a two-level (Otsu) threshold on smoothed energy."""
    if len(energy_db) < 20:
        return []
    sm = np.convolve(energy_db, np.ones(10) / 10.0, mode="same")
    lo, hi = np.percentile(sm, 5), np.percentile(sm, 99)
    if hi - lo < 3.0:
        return []
    hist, edges = np.histogram(np.clip(sm, lo, hi), bins=64, range=(lo, hi))
    centers = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(hist)
    w1 = w0[-1] - w0
    m0 = np.cumsum(hist * centers) / np.maximum(w0, 1)
    m1 = (np.sum(hist * centers) - np.cumsum(hist * centers)) / np.maximum(w1, 1)
    thr = centers[int(np.argmax(w0 * w1 * (m0 - m1) ** 2))]
    active = sm > thr
    phrases: List[List[float]] = []
    k = 0
    n = len(active)
    while k < n:
        if not active[k]:
            k += 1
            continue
        j = k
        while j < n and active[j]:
            j += 1
        st, en = k * hop_s, j * hop_s
        if phrases and st - phrases[-1][1] < min_gap:
            phrases[-1][1] = en
        else:
            phrases.append([st, en])
        k = j
    return [(a, b) for a, b in phrases if b - a >= min_len]


def align_lines_to_phrases(lines: List[str], phrases: List[Tuple[float, float]],
                           duration: float) -> List[SyncedLine]:
    """Order-preserving match of lyric lines to sung phrases (dynamic programming).

    Moves: one line ↔ one phrase; one line ↔ two phrases (a breath inside the line);
    two lines ↔ one phrase (no breath between them); skip a phrase (ad-lib, extra vocal);
    skip a line (written but not sung). Cost is the log-ratio of phrase length to the length
    predicted from the line's syllables."""
    out = [SyncedLine(text=t) for t in lines]
    if not lines or not phrases:
        for sl in out:
            sl.interpolated = True
        return out
    syl = np.array([count_syllables(t) for t in lines], float)
    dur = np.array([b - a for a, b in phrases], float)
    rate = dur.sum() / syl.sum()
    n, m = len(lines), len(phrases)
    INF = 1e18

    def pair_cost(d: float, e: float) -> float:
        return abs(np.log(max(d, 0.05) / max(e, 0.05)))

    for _ in range(2):   # second pass re-estimates the singing rate from the first matching
        exp_len = syl * rate
        cost = np.full((n + 1, m + 1), INF)
        back = np.zeros((n + 1, m + 1, 2), dtype=int)
        cost[0, :] = np.arange(m + 1) * 0.0          # phrases before the first line (intro ad-libs) are cheap
        for i in range(n + 1):
            for j in range(m + 1):
                c0 = cost[i, j]
                if c0 >= INF:
                    continue
                if i < n and j < m:                                    # 1 line : 1 phrase
                    c = c0 + pair_cost(dur[j], exp_len[i])
                    if c < cost[i + 1, j + 1]:
                        cost[i + 1, j + 1] = c
                        back[i + 1, j + 1] = (1, 1)
                if i < n and j + 1 < m and phrases[j + 1][0] - phrases[j][1] < 1.5:   # 1 line : 2 phrases
                    c = c0 + pair_cost(dur[j] + dur[j + 1], exp_len[i]) + 0.35
                    if c < cost[i + 1, j + 2]:
                        cost[i + 1, j + 2] = c
                        back[i + 1, j + 2] = (1, 2)
                if i + 1 < n and j < m:                                # 2 lines : 1 phrase
                    c = c0 + pair_cost(dur[j], exp_len[i] + exp_len[i + 1]) + 0.35
                    if c < cost[i + 2, j + 1]:
                        cost[i + 2, j + 1] = c
                        back[i + 2, j + 1] = (2, 1)
                if j < m:                                              # skip phrase
                    c = c0 + 0.9 + 0.1 * dur[j]
                    if c < cost[i, j + 1]:
                        cost[i, j + 1] = c
                        back[i, j + 1] = (0, 1)
                if i < n:                                              # skip line
                    c = c0 + 1.4
                    if c < cost[i + 1, j]:
                        cost[i + 1, j] = c
                        back[i + 1, j] = (1, 0)
        i, j = n, int(np.argmin(cost[n, :] + (m - np.arange(m + 1)) * 0.0))
        pairs = []
        while i > 0 or j > 0:
            di, dj = back[i, j]
            if di == 0 and dj == 0:
                break
            pairs.append((i - di, di, j - dj, dj))
            i, j = i - di, j - dj
        pairs.reverse()
        matched = [(li, nl, pj, npj) for li, nl, pj, npj in pairs if nl and npj]
        ratios = [sum(dur[pj:pj + npj]) / syl[li:li + nl].sum() for li, nl, pj, npj in matched]
        if ratios:
            rate = float(np.median(ratios))

    for li, nl, pj, npj in matched:
        t0, t1 = phrases[pj][0], phrases[pj + npj - 1][1]
        e = syl[li:li + nl] * rate
        conf = float(np.exp(-pair_cost(t1 - t0, e.sum()))) * 0.85   # estimated, never "certain"
        edges = t0 + (t1 - t0) * np.concatenate([[0.0], np.cumsum(e) / e.sum()])
        for k in range(nl):
            sl = out[li + k]
            sl.start, sl.end = float(edges[k]), float(edges[k + 1])
            sl.confidence = conf * (0.8 if nl > 1 else 1.0)
    # Unmatched (skipped) lines: place between neighbours, flagged
    timed = [k for k, sl in enumerate(out) if sl.confidence > 0]
    for k, sl in enumerate(out):
        if sl.confidence > 0:
            continue
        sl.interpolated = True
        prev = max((t for t in timed if t < k), default=None)
        nxt = min((t for t in timed if t > k), default=None)
        a = out[prev].end if prev is not None else max(0.0, (out[nxt].start if nxt is not None else 0.0) - 2.0)
        b = out[nxt].start if nxt is not None else min(duration, a + 3.0)
        sl.start, sl.end = a, max(a, b)
    return out


# ─────────────────────────────── Audio + ASR ───────────────────────────────

def is_asr_available() -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        return False


def load_audio_16k_mono(path: str) -> np.ndarray:
    import soundfile as sf
    from scipy.signal import resample_poly

    try:
        x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception as exc:
        raise LyricSyncError(f"Could not read audio file: {Path(path).name} ({exc})") from exc
    x = x.mean(axis=1)
    if sr != WHISPER_SR:
        g = gcd(WHISPER_SR, int(sr))
        x = resample_poly(x, WHISPER_SR // g, int(sr) // g).astype(np.float32)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    if peak > 1.0:
        x = x / peak
    return x


_MODEL_CACHE: Dict[str, object] = {}


def _raise_open_file_limit() -> None:
    """Windows' C runtime allows 512 open files by default; the model loader needs a few
    while fonts or media may already hold many. Raise it (best effort, harmless elsewhere)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        crt = ctypes.cdll.ucrtbase
        if crt._getmaxstdio() < 8192:
            crt._setmaxstdio(8192)
    except Exception:
        pass


def _get_model(model_size: str):
    """Load a Whisper model: from the local cache offline when it is already downloaded,
    otherwise download it (one retry for a network hiccup)."""
    from faster_whisper import WhisperModel

    if model_size in _MODEL_CACHE:
        return _MODEL_CACHE[model_size]
    _raise_open_file_limit()
    model = None
    try:
        model = WhisperModel(model_size, device="cpu", compute_type="int8", local_files_only=True)
    except Exception:
        model = None  # not cached yet
    last_error = None
    for _attempt in range(2):
        if model is not None:
            break
        try:
            model = WhisperModel(model_size, device="cpu", compute_type="int8")
        except Exception as exc:
            last_error = exc
    if model is None:
        raise LyricSyncError(
            f"Couldn't download or load the speech model '{model_size}' ({last_error}). "
            "Check the internet connection and press Sync again; it is only downloaded once."
        ) from last_error
    _MODEL_CACHE[model_size] = model
    return model


def _gap_windows(lines: List[SyncedLine], duration: float, min_len: float = 1.5) -> List[Tuple[float, float, str]]:
    """Time windows around runs of unmatched lines, with the expected text of that run."""
    out = []
    i = 0
    n = len(lines)
    while i < n:
        if not lines[i].interpolated:
            i += 1
            continue
        j = i
        while j < n and lines[j].interpolated:
            j += 1
        t0 = lines[i - 1].end if i > 0 else 0.0
        t1 = lines[j].start if j < n else duration
        if t1 - t0 >= min_len:
            out.append((max(0.0, t0 - 0.2), min(duration, t1 + 0.2), " ".join(ln.text for ln in lines[i:j])))
        i = j
    return out


def transcribe_gaps(audio: np.ndarray, windows: List[Tuple[float, float, str]], language: Optional[str],
                    model_size: str = DEFAULT_MODEL, min_prob: float = 0.45) -> List[AsrWord]:
    """Re-listen to gaps with the expected lyrics as a hint. Low-confidence words are dropped,
    because a hint can make Whisper 'hear' text in a gap where nothing was sung."""
    model = _get_model(model_size)
    found: List[AsrWord] = []
    for t0, t1, hint in windows:
        seg = audio[int(t0 * WHISPER_SR):int(t1 * WHISPER_SR)]
        if len(seg) < WHISPER_SR:
            continue
        segments, _info = model.transcribe(
            seg, language=language, word_timestamps=True, beam_size=5,
            condition_on_previous_text=False, initial_prompt=hint[:400], vad_filter=False,
        )
        for sg in segments:
            for w in sg.words or []:
                p = float(w.probability or 0.0)
                if p >= min_prob:
                    found.append(AsrWord(t0 + float(w.start), t0 + float(w.end), str(w.word), p))
    return found


def transcribe_words(audio: np.ndarray, language: Optional[str], model_size: str = DEFAULT_MODEL,
                     progress: Optional[Callable[[float, str], None]] = None,
                     cancelled: Optional[Callable[[], bool]] = None) -> Tuple[List[AsrWord], str]:
    if not is_asr_available():
        raise LyricSyncError(
            "Speech recognition is not installed. Install it with: pip install faster-whisper"
        )
    if progress:
        progress(0.02, "Loading the speech model (first use downloads it once)…")
    model = _get_model(model_size)
    duration = len(audio) / WHISPER_SR
    segments, info = model.transcribe(
        audio,
        language=language,
        word_timestamps=True,
        beam_size=1,
        condition_on_previous_text=False,
        vad_filter=False,
    )
    words: List[AsrWord] = []
    for seg in segments:
        if cancelled and cancelled():
            raise LyricSyncError("Cancelled")
        for w in seg.words or []:
            words.append(AsrWord(float(w.start), float(w.end), str(w.word), float(w.probability or 0.0)))
        if progress and duration > 0:
            progress(min(0.95, 0.05 + 0.9 * float(seg.end) / duration), f"Listening… {seg.end:5.1f}s / {duration:.0f}s")
    return words, str(info.language or language or "")


def sync_lyrics(audio_path: str, lyrics: str, language: Optional[str] = None,
                model_size: str = DEFAULT_MODEL,
                progress: Optional[Callable[[float, str], None]] = None,
                cancelled: Optional[Callable[[], bool]] = None) -> SyncResult:
    lines = lyric_lines(lyrics)
    if not lines:
        raise LyricSyncError("No lyric lines to sync (section tags like [Chorus] are ignored).")
    text = " ".join(lines)
    is_khmer = any(0x1780 <= ord(c) <= 0x17FF for c in text) and is_spaceless_script(text)
    audio = load_audio_16k_mono(audio_path)
    duration = len(audio) / WHISPER_SR

    def by_phrases(lang_code: str) -> SyncResult:
        if progress:
            progress(0.5, "Finding sung phrases…")
        phrases = find_vocal_phrases(_vocal_activity_db(audio, audio_path))
        timed_p = align_lines_to_phrases(lines, phrases, duration)
        if progress:
            progress(1.0, "Done")
        return SyncResult(lines=timed_p, language=lang_code, duration=duration, mode="phrases", asr_words=[])

    if language == "km" or (language is None and is_khmer):
        # Whisper cannot recognise sung Khmer (it returns unrelated script), so time from phrases.
        return by_phrases("km")
    if not is_asr_available():
        return by_phrases(language or "")
    words, lang = transcribe_words(audio, language, model_size, progress, cancelled)
    if progress:
        progress(0.95, "Matching what was sung to your lyrics…")
    timed, mode = build_synced_lines(lines, words, duration, audio=audio)
    windows = _gap_windows(timed, duration)
    if windows and not (cancelled and cancelled()):
        if progress:
            progress(0.96, f"Listening again to {len(windows)} unmatched part(s)…")
        extra = transcribe_gaps(audio, windows, lang or language, model_size)
        if extra:
            inside = lambda w: any(a <= (w.start + w.end) / 2 <= b for a, b, _ in windows)  # noqa: E731
            words = sorted([w for w in words if not inside(w)] + extra, key=lambda w: w.start)
            timed, mode = build_synced_lines(lines, words, duration, audio=audio)
    result = SyncResult(lines=timed, language=lang, duration=duration, mode=mode, asr_words=words)
    if result.coverage < 0.4:
        # Recognition matched too little (unsupported language, heavy effects): phrases do better.
        fallback = by_phrases(lang)
        if fallback.coverage > result.coverage:
            return fallback
    if progress:
        progress(1.0, "Done")
    return result


# ─────────────────────────────── Output formats ───────────────────────────────

def _lrc_ts(t: float) -> str:
    t = max(0.0, t)
    m = int(t // 60)
    s = t - 60 * m
    return f"{m:02d}:{s:05.2f}"


def _srt_ts(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_lrc(result: SyncResult, title: str = "", artist: str = "", offset: float = 0.0,
           word_level: bool = False) -> str:
    """Standard LRC (one time per line) or enhanced LRC with <mm:ss.xx> word times."""
    out = []
    if title:
        out.append(f"[ti:{title}]")
    if artist:
        out.append(f"[ar:{artist}]")
    if result.duration:
        out.append(f"[length:{_lrc_ts(result.duration)[:5]}]")
    out.append("[re:SMG Suno Studio Pro - Lyric Sync]")
    for sl in result.lines:
        start = sl.start + offset
        if word_level and sl.words and not sl.interpolated:
            parts = " ".join(f"<{_lrc_ts(ws + offset)}>{_display_word(sl.text, w)}" for ws, _we, w in sl.words)
            out.append(f"[{_lrc_ts(start)}]{parts}")
        else:
            out.append(f"[{_lrc_ts(start)}]{sl.text}")
    return "\n".join(out) + "\n"


def _display_word(line: str, token: str) -> str:
    """Use the user's spelling/casing for a normalised token when it can be found in the line."""
    for w in re.split(r"\s+", line):
        if _norm_word(w) == token:
            return w
    return token


def to_srt(result: SyncResult, offset: float = 0.0, min_len: float = 1.2, hold: float = 0.6) -> str:
    """Subtitles: each line shows from its start until shortly after it ends (or the next line)."""
    out = []
    lines = result.lines
    for k, sl in enumerate(lines, start=1):
        start = sl.start + offset
        nxt = lines[k].start + offset if k < len(lines) else result.duration + offset
        end = min(max(sl.end + offset + hold, start + min_len), nxt) if nxt > start else start + min_len
        out.append(f"{k}\n{_srt_ts(start)} --> {_srt_ts(end)}\n{sl.text}\n")
    return "\n".join(out)
