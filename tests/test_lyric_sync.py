"""Lyric Sync Engine tests: alignment, onset refinement, phrase timing (Khmer path) and LRC/SRT output.

These run without the Whisper model: recognition output is simulated with the kinds of errors
real recognition makes (misheard words, ad-libs, early word starts, missing words).
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import lyric_sync_engine as L  # noqa: E402

SR = L.WHISPER_SR

LYRICS = """[Verse 1]
Midnight passenger trains rattling down the coast
I'm staring at my phone and looking at your ghost
This line is written but never sung
[Chorus]
I almost sent the file, I almost pressed play
Instead I hit delete and threw the thought away
I almost sent the file, I almost pressed play
"""


def _words(spec):
    """spec: list of (start, text) sung word by word, 0.35 s per word."""
    out = []
    for start, text in spec:
        t = start
        for w in text.split():
            out.append(L.AsrWord(t, t + 0.3, " " + w, 0.9))
            t += 0.35
    return out


def test_alignment_handles_mishearing_adlibs_repeats_and_unsung_lines():
    lines = L.lyric_lines(LYRICS)
    assert len(lines) == 6 and not any(ln.startswith("[") for ln in lines)
    heard = _words([
        (0.5, "Music"),                                                       # intro noise
        (6.0, "Midnight passenger trains rattling down the coast"),
        (11.0, "I'm staring at my phone and looking at your ghost"),
        (16.0, "yeah yeah come on"),                                          # ad-lib, not in lyrics
        (20.0, "I almost simplified I almost pressed play"),                 # misheard
        (25.0, "Instead I hip deleyed and threw the thought away"),           # misheard
        (30.0, "I almost sent the file I almost pressed play"),              # repeated chorus line
    ])
    timed, mode = L.build_synced_lines(lines, heard, 40.0)
    assert mode == "word"
    starts = [round(t.start, 2) for t in timed]
    assert starts[0] == 6.0 and starts[1] == 11.0, starts
    assert starts[3] == 20.0 and starts[4] == 25.0 and starts[5] == 30.0, starts
    unsung = timed[2]
    assert unsung.interpolated and unsung.needs_review
    assert 11.0 < unsung.start < 20.0
    assert timed[3].confidence >= 0.6 and not timed[3].needs_review
    assert all(timed[k].start <= timed[k + 1].start for k in range(len(timed) - 1))
    assert "simplified" in timed[3].heard


def test_unmatched_first_line_is_placed_before_the_next_line_not_at_zero():
    lines = ["Completely unheard opening line here", "I'm staring at my phone and looking at your ghost"]
    timed, _ = L.build_synced_lines(lines, _words([(40.0, lines[1])]), 60.0)
    assert timed[0].interpolated
    assert 30.0 < timed[0].start < 40.0, timed[0].start


def test_onset_refinement_moves_early_start_to_the_voice():
    audio = 0.01 * np.random.default_rng(0).standard_normal(SR * 6).astype(np.float32)
    t = np.arange(int(SR * 1.5)) / SR
    voice = 0.4 * np.sin(2 * np.pi * 900 * t) * np.sin(2 * np.pi * 3 * t) ** 2
    onset = 2.40
    audio[int(onset * SR):int(onset * SR) + len(voice)] += voice.astype(np.float32)
    energy = L._voice_band_energy_db(audio)
    refined = L.refine_onset(energy, start=2.0, first_word_end=3.2)
    assert abs(refined - onset) < 0.12, refined
    assert L.refine_onset(energy, start=4.5, first_word_end=4.6) == 4.5   # too short to judge: unchanged


def _phrase_audio(spans, total):
    rng = np.random.default_rng(1)
    audio = 0.003 * rng.standard_normal(int(SR * total)).astype(np.float32)
    for a, b in spans:
        t = np.arange(int(SR * (b - a))) / SR
        audio[int(a * SR):int(a * SR) + len(t)] += (0.3 * np.sin(2 * np.pi * 700 * t)).astype(np.float32)
    return audio


def test_khmer_lines_are_timed_from_sung_phrases():
    km = ["ភ្លៀងធ្លាក់ពេលយប់ ខ្ញុំនៅតែនឹកអូន", "ផ្លូវវែងឆ្ងាយណាស់ តែចិត្តនៅជិតគ្នា", "ព្រះចន្ទភ្លឺថ្លា ពន្លឺលើទឹកទន្លេ"]
    assert L.is_spaceless_script(" ".join(km))
    assert 7 <= L.count_syllables(km[0]) <= 10
    spans = [(4.0, 7.2), (9.0, 12.1), (14.5, 17.6)]
    phrases = L.find_vocal_phrases(L._voice_band_energy_db(_phrase_audio(spans, 22.0)))
    assert len(phrases) == 3, phrases
    timed = L.align_lines_to_phrases(km, phrases, 22.0)
    for sl, (a, _b) in zip(timed, spans):
        assert abs(sl.start - a) < 0.15, (sl.start, a)
        assert not sl.interpolated


def test_two_lines_in_one_breath_are_split_by_syllables():
    lines = ["one two three four", "five six seven eight", "nine ten eleven twelve"]
    phrases = [(2.0, 4.0), (5.0, 9.0)]          # lines 2 and 3 sung without a breath between them
    timed = L.align_lines_to_phrases(lines, phrases, 12.0)
    assert abs(timed[0].start - 2.0) < 0.01
    assert abs(timed[1].start - 5.0) < 0.01
    assert 6.0 < timed[2].start < 8.0


def test_lrc_and_srt_output():
    res = L.SyncResult(
        lines=[
            L.SyncedLine("Midnight trains", 6.0, 8.0, 1.0, words=[(6.0, 6.5, "midnight"), (6.6, 7.2, "trains")]),
            L.SyncedLine("Down the coast", 65.5, 68.0, 1.0),
        ],
        language="en", duration=200.0, mode="word", asr_words=[],
    )
    lrc = L.to_lrc(res, title="Northbound", artist="SMG")
    assert "[ti:Northbound]" in lrc and "[ar:SMG]" in lrc
    assert "[00:06.00]Midnight trains" in lrc and "[01:05.50]Down the coast" in lrc
    enhanced = L.to_lrc(res, word_level=True, offset=0.5)
    assert "[00:06.50]<00:06.50>Midnight <00:07.10>trains" in enhanced
    srt = L.to_srt(res)
    assert srt.startswith("1\n00:00:06,000 --> ") and "2\n00:01:05,500 --> " in srt
    first_end = srt.split("\n")[1].split(" --> ")[1]
    assert first_end == "00:00:08,600"     # line end + 0.6 s hold, before the next line


def test_section_tags_and_blank_lines_are_not_timed():
    lines = L.lyric_lines("[Intro]\n\n(oh oh)\nReal line one\n{Bridge}\nReal line two\n")
    assert lines == ["(oh oh)", "Real line one", "Real line two"]
    assert L._tokens_for_line("Hold me (hold me) tonight", char_mode=False) == ["hold", "me", "tonight"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("LYRIC_SYNC_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
