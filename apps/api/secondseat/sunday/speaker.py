"""Demo-grade speaker verification for Sunday (pure numpy, no ML models).

Method "mfcc-stats-v1": 25 ms / 10 ms frames, pre-emphasis, Hamming, FFT,
32-band mel filterbank, log, DCT -> 19 MFCCs (c1..c19) + deltas. Voiced frames
are chosen by an energy mask. An utterance embedding is mean+std of the static
MFCCs and mean of the deltas over voiced frames. Only these derived features
are stored; raw audio is never kept.

Scoring: the embedding distance to the enrolled centroid (per-dimension
z-scaled by fixed constants) is mapped to 0..1 with exp(-d / D0).

MEASURED (Windows SAPI voices, quiet synthetic speech, 16 kHz; see
tests/test_sunday_speaker.py): 
  enrol on 3 sentences, verify a 4th (leave-one-out over all 4 sentences):
    Zira  vs Zira  : 0.53 / 0.61 / 0.79 / 0.80   (same speaker)
    David vs David : 0.54 / 0.70 / 0.76 / 0.78   (same speaker)
    David vs Zira profile (and reverse): 0.25 - 0.33, i.e. clearly lower.
  Thresholds sit between: match >= 0.60, uncertain >= 0.42, else no_match.
  Even same-speaker TTS sentences occasionally fell into "uncertain"
  (0.53-0.54), so uncertain is a normal outcome, not an error. Cost is about
  10 ms for 4 s of audio on a laptop CPU.

Uses a median log-F0 term (pitch) alongside the spectral statistics. Pitch
separates the two calibration voices most strongly, so cross-gender pairs are
far easier than similar voices (two men of similar pitch), which this module
should not be expected to separate.

HONESTY: this separates *very different* voices in a quiet demo. It is NOT
authentication or biometric security. Microphones, rooms, noise, colds and
distance change scores. Only two TTS voices were used to calibrate, so the
thresholds are indicative. The "uncertain" band must lead to human
confirmation (e.g. "Is this you?"), and "match" should never unlock anything
sensitive on its own.
"""
from __future__ import annotations

import math

import numpy as np

METHOD = "mfcc-stats-v1"

# Calibrated on SAPI voices (see docstring numbers).
THRESHOLDS = {"match": 0.60, "uncertain": 0.42}

MIN_VOICED_SECONDS = 1.0
MIN_ENROL_SECONDS = 3.0

_FRAME_MS, _HOP_MS = 25, 10
_N_MELS, _N_MFCC = 32, 20
_D0 = 5.0  # distance scale for score mapping

_cache: dict = {}


def _tables(sr: int):
    key = sr
    if key in _cache:
        return _cache[key]
    flen = int(sr * _FRAME_MS / 1000)
    hop = int(sr * _HOP_MS / 1000)
    nfft = 1 << (flen - 1).bit_length()
    win = np.hamming(flen)
    fmax = sr / 2.0
    mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
    imel = lambda m: 700.0 * (10 ** (m / 2595.0) - 1.0)
    pts = imel(np.linspace(mel(80.0), mel(min(fmax, 7600.0)), _N_MELS + 2))
    bins = np.fft.rfftfreq(nfft, 1.0 / sr)
    fb = np.zeros((_N_MELS, len(bins)))
    for i in range(_N_MELS):
        lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
        up = (bins - lo) / (c - lo)
        dn = (hi - bins) / (hi - c)
        fb[i] = np.maximum(0.0, np.minimum(up, dn))
    n = np.arange(_N_MELS)
    dct = np.cos(np.pi / _N_MELS * (n + 0.5)[None, :] * np.arange(1, _N_MFCC)[:, None])
    t = (flen, hop, nfft, win, fb, dct)
    _cache[key] = t
    return t


def _features(pcm16: bytes, sr: int):
    """Return (static [T,19], delta [T,19]) for voiced frames, voiced_seconds."""
    x = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
    flen, hop, nfft, win, fb, dct = _tables(sr)
    if len(x) < flen + hop:
        return None, None, 0.0
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    nfr = 1 + (len(x) - flen) // hop
    idx = np.arange(flen)[None, :] + hop * np.arange(nfr)[:, None]
    fr = x[idx]
    energy = 10.0 * np.log10(np.mean(fr ** 2, axis=1) + 1e-12)
    peak = np.percentile(energy, 95)
    voiced = (energy > peak - 25.0) & (energy > -60.0)
    spec = np.abs(np.fft.rfft(fr * win, nfft)) ** 2
    logmel = np.log(spec @ fb.T + 1e-10)
    mfcc = logmel @ dct.T
    # delta over +-2 frames
    pad = np.pad(mfcc, ((2, 2), (0, 0)), mode="edge")
    delta = (2 * (pad[4:] - pad[:-4]) + (pad[3:-1] - pad[1:-3])) / 10.0
    vs = float(voiced.sum()) * _HOP_MS / 1000.0
    if voiced.sum() < 2:
        return None, None, vs
    return mfcc[voiced], delta[voiced], vs


def _log_f0(pcm16: bytes, sr: int) -> float:
    """Median log-F0 (Hz) over clearly periodic frames; 0.0 if undetectable.

    Batched FFT autocorrelation on 40 ms frames (20 ms hop, 8 kHz), search range 60-400 Hz.
    """
    x = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
    if sr >= 16000:  # 2x decimation (crude low-pass) keeps this cheap
        m = len(x) // 2 * 2
        x = (x[:m:2] + x[1:m:2]) / 2.0
        sr //= 2
    fl, hop = int(0.04 * sr), int(0.02 * sr)
    if len(x) < fl + hop:
        return 0.0
    nfr = 1 + (len(x) - fl) // hop
    fr = x[np.arange(fl)[None, :] + hop * np.arange(nfr)[:, None]]
    fr = fr - fr.mean(1, keepdims=True)
    e = np.mean(fr ** 2, axis=1)
    nfft = 1 << (2 * fl - 1).bit_length()
    spec = np.fft.rfft(fr, nfft)
    ac = np.fft.irfft(spec * np.conj(spec), nfft)[:, :fl]
    ac = ac / (ac[:, :1] + 1e-12)
    lo, hi = int(sr / 400), int(sr / 60)
    k = lo + np.argmax(ac[:, lo:hi], axis=1)
    pk = ac[np.arange(nfr), k]
    ok = (pk > 0.6) & (e > 1e-5)
    if ok.sum() < 10:
        return 0.0
    return float(np.median(np.log(sr / k[ok])))


def _embed_full(pcm16: bytes, sr: int):
    st, de, vs = _features(pcm16, sr)
    if st is None or vs < MIN_VOICED_SECONDS:
        return None, vs
    f0 = _log_f0(pcm16, sr)
    return np.concatenate([st.mean(0), st.std(0), de.std(0), [f0]]), vs


def embed(pcm16: bytes, sample_rate: int = 16000) -> list[float] | None:
    """Utterance embedding, or None if < 1.0 s of voiced audio."""
    e, _ = _embed_full(pcm16, sample_rate)
    return None if e is None else [float(v) for v in e]


_F0_SCALE = 0.12  # log-F0 difference that counts as one unit of distance


def _dist(a: np.ndarray, b: np.ndarray) -> float:
    """RMS MFCC-statistics distance, plus a log-F0 term when both are known."""
    d2 = float(np.mean((a[:-1] - b[:-1]) ** 2))
    if a[-1] > 0 and b[-1] > 0:
        d2 += ((a[-1] - b[-1]) / _F0_SCALE) ** 2
    return math.sqrt(d2)


def enrol(samples: list[bytes], sample_rate: int = 16000) -> dict:
    embs, total = [], 0.0
    for s in samples:
        e, vs = _embed_full(s, sample_rate)
        total += vs
        if e is not None:
            embs.append(e)
    if total < MIN_ENROL_SECONDS or not embs:
        raise ValueError(
            f"need at least {MIN_ENROL_SECONDS:.0f} s of voiced audio to enrol; got {total:.1f} s"
        )
    arr = np.stack(embs)
    centroid = arr.mean(0)
    f0s = arr[:, -1][arr[:, -1] > 0]
    centroid[-1] = f0s.mean() if len(f0s) else 0.0
    spread = float(np.mean([_dist(e, centroid) for e in embs])) if len(embs) > 1 else 0.0
    return {
        "method": METHOD,
        "centroid": [float(v) for v in centroid],
        "spread": spread,
        "n": len(embs),
        "voiced_seconds": round(total, 3),
    }


def verify(profile: dict, pcm16: bytes, sample_rate: int = 16000) -> dict:
    e, _ = _embed_full(pcm16, sample_rate)
    if e is None:
        return {"score": 0.0, "decision": "insufficient_audio", "method": METHOD}
    d = _dist(e, np.asarray(profile["centroid"], dtype=float))
    score = float(math.exp(-d / _D0))
    t = THRESHOLDS
    decision = "match" if score >= t["match"] else "uncertain" if score >= t["uncertain"] else "no_match"
    return {"score": round(score, 4), "decision": decision, "method": METHOD}
