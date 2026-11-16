"""Tests for the Sunday speaker verification demo module."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
import pytest

from secondseat.sunday import speaker

SR = 16000

SENTENCES = [
    "Please bring two kilos of rice and one litre of mustard oil.",
    "The shop opens at seven in the morning every day.",
    "Customer payment is pending since last Tuesday evening.",
    "I will order more sugar and tea leaves tomorrow.",
]


# ---------------------------------------------------------------- synthetic
def _voice(f0: float, formants, seconds: float, seed: int) -> bytes:
    """Additive harmonic voice: glottal harmonics shaped by formant peaks."""
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = np.arange(n) / SR
    f0_t = f0 * (1 + 0.05 * np.sin(2 * np.pi * rng.uniform(0.5, 1.5) * t + rng.uniform(0, 6)))
    phase = 2 * np.pi * np.cumsum(f0_t) / SR
    x = np.zeros(n)
    for h in range(1, int(4000 / f0) + 1):
        fh = h * f0
        gain = sum(np.exp(-0.5 * ((fh - f) / 150.0) ** 2) for f in formants) + 0.02
        x += gain / h ** 0.5 * np.sin(h * phase)
    x *= np.sin(np.pi * rng.uniform(2, 4) * t) ** 2  # syllable-like AM with dips (real speech is not flat)
    x += 0.002 * rng.standard_normal(n)
    x = x / np.max(np.abs(x)) * 0.5
    return (x * 32767).astype("<i2").tobytes()


A = dict(f0=115.0, formants=(500, 1500, 2500))
B = dict(f0=210.0, formants=(800, 2200, 3300))


def test_identical_audio_scores_near_one():
    seg = _voice(**A, seconds=4.5, seed=1)
    prof = speaker.enrol([seg])
    res = speaker.verify(prof, seg)
    assert res["score"] >= 0.85  # in-sample; v2 compensates the clip noise floor, so not exactly 1
    assert res["decision"] == "match"
    assert res["method"] == speaker.METHOD == prof["method"]


def test_synthetic_voices_are_separated():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2, 3)])
    same = speaker.verify(prof, _voice(**A, seconds=2.5, seed=10))
    other = speaker.verify(prof, _voice(**B, seconds=2.5, seed=11))
    assert same["decision"] == "match"
    assert other["decision"] == "no_match"
    assert same["score"] > other["score"] + 0.3


def test_profile_has_no_raw_audio_and_is_plain_data():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2)])
    assert {"method", "centroid", "spread", "n", "voiced_seconds", "codebook"} <= set(prof)
    assert prof["n"] == 2 and prof["voiced_seconds"] >= 3.0
    assert all(isinstance(v, float) for v in prof["centroid"])
    assert len(prof["centroid"]) < 500  # features, not samples
    assert sum(len(r) for r in prof["codebook"]) < 3000
    json.loads(json.dumps(prof))  # plain JSON data, storable in the DB as-is


def test_embedding_deterministic():
    seg = _voice(**A, seconds=2.0, seed=4)
    assert speaker.embed(seg) == speaker.embed(seg)


def test_silence_and_short_audio_are_insufficient():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2)])
    silence = bytes(SR * 2 * 3)
    assert speaker.embed(silence) is None
    assert speaker.verify(prof, silence)["decision"] == "insufficient_audio"
    short = _voice(**A, seconds=0.3, seed=5)  # < MIN_VOICED_SECONDS of voiced audio
    assert speaker.embed(short) is None
    assert speaker.verify(prof, short)["decision"] == "insufficient_audio"
    assert speaker.verify(prof, b"")["decision"] == "insufficient_audio"


def test_enrol_requires_three_seconds_voiced():
    with pytest.raises(ValueError):
        speaker.enrol([_voice(**A, seconds=2.0, seed=1)])  # 2 s only
    with pytest.raises(ValueError):
        speaker.enrol([bytes(SR * 2 * 10)])  # long silence
    with pytest.raises(ValueError):
        speaker.enrol([])


def test_thresholds_ordered():
    t = speaker.THRESHOLDS
    assert 0 < t["uncertain"] < t["match"] < 1


def test_embed_is_fast():
    seg = _voice(**A, seconds=5.0, seed=6)
    speaker.embed(seg)  # warm tables
    best = float("inf")
    for _ in range(5):  # fastest of 5: a load spike from other processes must not fail a performance guard
        t0 = time.perf_counter()
        speaker.embed(seg)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.05, f"{best * 1000:.1f} ms"


# ------------------------------------------------- v2: multi-sample, short, v1
def test_method_is_versioned_v2():
    assert speaker.METHOD == "mfcc-vq-v2"
    assert speaker.enrol([_voice(**A, seconds=4.5, seed=1)])["method"] == speaker.METHOD


def test_multi_sample_enrolment_keeps_per_sample_embeddings():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2, 3)])
    assert prof["n"] == 3 and len(prof["sample_embeddings"]) == 3
    assert len(prof["codebook"]) == len(prof["counts"]) <= 32
    assert prof["spread"] > 0


def test_short_utterances_score_like_long_ones():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2, 3)])
    for sec, seed in ((1.0, 21), (1.3, 22), (1.8, 23)):
        same = speaker.verify(prof, _voice(**A, seconds=sec, seed=seed))
        other = speaker.verify(prof, _voice(**B, seconds=sec, seed=seed + 50))
        assert same["decision"] in ("match", "uncertain"), (sec, same)
        assert other["decision"] == "no_match", (sec, other)
        assert same["score"] > other["score"] + 0.3


def test_too_short_is_insufficient_not_a_guess():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2)])
    res = speaker.verify(prof, _voice(**B, seconds=0.25, seed=9))
    assert res["decision"] == "insufficient_audio" and res["score"] == 0.0


def test_noisy_clip_is_never_a_match():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2)])
    clean = _voice(**A, seconds=2.5, seed=30)
    x = np.frombuffer(clean, dtype="<i2").astype(float)
    rng = np.random.default_rng(0)
    noisy = np.clip(x + rng.standard_normal(len(x)) * np.std(x) * 0.9, -32768, 32767).astype("<i2").tobytes()  # ~1 dB SNR
    assert speaker.verify(prof, clean)["decision"] == "match"
    assert speaker.verify(prof, noisy)["decision"] in ("insufficient_audio", "uncertain", "no_match")


def test_add_sample_and_merge_refine_a_profile():
    p1 = speaker.enrol([_voice(**A, seconds=4.5, seed=1)])
    p2 = speaker.add_sample(p1, _voice(**A, seconds=1.2, seed=2))
    assert p2["n"] == 2 and p2["voiced_seconds"] > p1["voiced_seconds"]
    assert p1["n"] == 1  # pure: original untouched
    assert speaker.verify(p2, _voice(**A, seconds=1.5, seed=3))["decision"] in ("match", "uncertain")
    assert speaker.verify(p2, _voice(**B, seconds=1.5, seed=4))["decision"] == "no_match"
    pb = speaker.enrol([_voice(**A, seconds=4.5, seed=7)])
    m = speaker.merge(p1, pb)
    assert m["n"] == 2 and m["method"] == speaker.METHOD
    assert speaker.verify(m, _voice(**A, seconds=2.0, seed=8))["decision"] == "match"
    with pytest.raises(ValueError):  # a different voice must not silently pollute the profile
        speaker.add_sample(p1, _voice(**B, seconds=2.0, seed=5))
    with pytest.raises(ValueError):
        speaker.add_sample(p1, _voice(**A, seconds=0.2, seed=6))


def test_v1_profiles_still_verify():
    v1 = speaker._v1_enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2, 3)])
    assert v1["method"] == "mfcc-stats-v1"
    same = speaker.verify(v1, _voice(**A, seconds=2.5, seed=10))
    other = speaker.verify(v1, _voice(**B, seconds=2.5, seed=11))
    assert same["method"] == other["method"] == "mfcc-stats-v1"
    assert same["decision"] in ("match", "uncertain") and other["decision"] == "no_match"
    assert speaker.verify(v1, _voice(**A, seconds=0.5, seed=12))["decision"] == "insufficient_audio"
    with pytest.raises(ValueError):
        speaker.add_sample(v1, _voice(**A, seconds=2.0, seed=13))  # legacy: re-enrol instead
    with pytest.raises(ValueError):
        speaker.verify({"method": "something-else", "centroid": []}, _voice(**A, seconds=2.0, seed=14))


def test_enrol_and_verify_deterministic():
    segs = [_voice(**A, seconds=2.0, seed=s) for s in (1, 2)]
    assert speaker.enrol(segs) == speaker.enrol(segs)
    prof = speaker.enrol(segs)
    probe = _voice(**A, seconds=1.0, seed=3)
    assert speaker.verify(prof, probe) == speaker.verify(prof, probe)


def test_verify_is_fast():
    prof = speaker.enrol([_voice(**A, seconds=2.0, seed=s) for s in (1, 2)])
    seg = _voice(**A, seconds=5.0, seed=6)
    speaker.verify(prof, seg)  # warm tables
    best = float("inf")
    for _ in range(5):  # fastest of 5 (see test_embed_is_fast)
        t0 = time.perf_counter()
        speaker.verify(prof, seg)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.05, f"{best * 1000:.1f} ms"


# --------------------------------------------------------------------- SAPI
def _powershell() -> str | None:
    if sys.platform != "win32":
        return None
    return shutil.which("powershell") or shutil.which("pwsh")


_PS = r"""
param($dir, $voice, $text, $name)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice($voice)
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile("$dir\$name.wav", $fmt)
$s.Speak($text)
$s.Dispose()
"""


@pytest.fixture(scope="module")
def tts():
    ps = _powershell()
    if not ps:
        pytest.skip("SAPI speech synthesis unavailable: not Windows / no PowerShell")
    with tempfile.TemporaryDirectory() as d:
        script = Path(d) / "tts.ps1"
        script.write_text(_PS, encoding="utf-8")
        out: dict[tuple[str, int], bytes] = {}
        for voice in ("David", "Zira"):
            for i, text in enumerate(SENTENCES):
                r = subprocess.run(
                    [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                     "-dir", d, "-voice", f"Microsoft {voice} Desktop", "-text", text,
                     "-name", f"{voice}{i}"],
                    capture_output=True, text=True, timeout=120,
                )
                wav = Path(d) / f"{voice}{i}.wav"
                if r.returncode != 0 or not wav.exists():
                    pytest.skip(f"SAPI voice {voice} unavailable: {r.stderr.strip()[:200]}")
                with wave.open(str(wav)) as w:
                    assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (SR, 1, 2)
                    out[voice, i] = w.readframes(w.getnframes())
        yield out


def test_zira_enrolled_accepts_zira_rejects_david(tts):
    prof = speaker.enrol([tts["Zira", i] for i in range(3)])
    zira = speaker.verify(prof, tts["Zira", 3])
    david = speaker.verify(prof, tts["David", 3])
    assert zira["decision"] in ("match", "uncertain")
    assert zira["score"] > david["score"] + 0.2
    assert david["decision"] == "no_match"


def test_david_enrolled_rejects_zira(tts):
    prof = speaker.enrol([tts["David", i] for i in range(3)])
    david = speaker.verify(prof, tts["David", 3])
    zira = speaker.verify(prof, tts["Zira", 3])
    assert david["decision"] in ("match", "uncertain")
    assert zira["decision"] == "no_match"
    assert david["score"] > zira["score"]


def test_sapi_short_phrases_from_truncated_sentences(tts):
    """Short clips (first 1.3 s of a sentence) from one long enrolment sentence: never a false match."""
    prof = speaker.enrol([tts["Zira", 0]])
    cut = lambda v, i: tts[v, i][: int(1.3 * SR) * 2]
    for i in range(1, 4):
        assert speaker.verify(prof, cut("David", i))["decision"] != "match"
        assert speaker.verify(prof, cut("David", i))["score"] < 0.42
        assert speaker.verify(prof, cut("Zira", i))["decision"] != "no_match" or speaker.verify(prof, cut("Zira", i))["score"] > 0.3


def test_sapi_incremental_enrolment(tts):
    prof = speaker.enrol([tts["Zira", 0]])
    for i in (1, 2):
        prof = speaker.add_sample(prof, tts["Zira", i])
    assert prof["n"] == 3
    assert speaker.verify(prof, tts["Zira", 3])["decision"] in ("match", "uncertain")
    assert speaker.verify(prof, tts["David", 3])["decision"] == "no_match"


def test_sapi_embedding_deterministic_and_insufficient_cases(tts):
    assert speaker.embed(tts["Zira", 0]) == speaker.embed(tts["Zira", 0])
    prof = speaker.enrol([tts["Zira", i] for i in range(3)])
    assert speaker.verify(prof, tts["Zira", 1][: SR // 2])["decision"] == "insufficient_audio"  # 0.25 s
    with pytest.raises(ValueError):
        speaker.enrol([tts["Zira", 1][: SR * 2 * 2]])  # ~2 s of speech
