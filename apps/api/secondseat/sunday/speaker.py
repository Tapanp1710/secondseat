"""Demo-grade speaker verification for Sunday (pure numpy, no ML models).

Method "mfcc-vq-v2" (current). v1 profiles ("mfcc-stats-v1") are still verified with the original v1 scorer.

What v2 does
  * 25 ms / 10 ms frames, pre-emphasis, 32-band mel power, log, DCT -> MFCC c2..c19 (c0/c1 dropped: level and
    spectral tilt vary with the microphone). Voiced frames = energy mask relative to the clip's own peak AND at
    least 8 dB above its own noise floor (so noise-only frames are not scored as speech).
  * Enrolment keeps a small k-means codebook (<= 32 mel-domain codewords, with counts) of the speaker's frames,
    plus a median log-F0, a per-sample embedding (mean MFCC + F0) and a spread. Only derived features are stored,
    never audio. Several samples (or later add_sample / merge calls) refine the same codebook.
  * Verification is frame-level vector quantisation: the mean distance from each test frame to its nearest
    codeword. Unlike utterance mean/std statistics this does not depend on the utterance containing the same
    sounds in the same proportions, so short phrases ("okay", "fifty five") score like long ones.
  * The distance is divided by the profile's own held-out spread (distance of held-out enrolment chunks to a
    codebook trained on the rest) -> ratio r, ~1.0 for the same speaker, ~1.4-1.7 for the other TTS voice.
    A small penalty is added for short audio and for a clearly different median pitch (pitch can only ever lower
    the score, never raise it). score = exp(-max(r - 1, 0) / 0.30).
  * Additive-noise compensation (the codebook is re-combined with the test clip's estimated noise floor before
    comparing) and a signal-to-noise estimate: clips below SNR_MIN_DB are "insufficient_audio"; clips below
    SNR_MATCH_DB can be "uncertain" at best, never "match".
  * Clips with less than MIN_VOICED_SECONDS of voiced audio are "insufficient_audio" (honest Unknown).

Measured results (synthetic SAPI voices, see scripts/eval_speaker.py and docs/sunday/SPEAKER_EVAL.md). These
are two TTS voices, not real people: NOT a real-world accuracy figure and NOT authentication. Microphones,
rooms, noise, colds and similar-sounding voices will change scores. "uncertain" must lead to human
confirmation and "match" must never unlock anything sensitive on its own.
"""
from __future__ import annotations

import math

import numpy as np

METHOD = "mfcc-vq-v2"
LEGACY_METHODS = ("mfcc-stats-v1",)

# Calibrated on the synthetic evaluation set (scripts/eval_speaker.py): zero customer->match there.
THRESHOLDS = {"match": 0.60, "uncertain": 0.42}

MIN_VOICED_SECONDS = 0.35   # below this the clip cannot be scored -> insufficient_audio
MIN_ENROL_SECONDS = 3.0     # total voiced audio needed to enrol
SNR_MIN_DB = 10.0           # estimated SNR below this -> insufficient_audio (too noisy to verify)
SNR_MATCH_DB = 20.0         # estimated SNR below this -> never better than "uncertain"
SNR_COMPENSATE_DB = 60.0    # noise compensation is skipped above this (digital silence)

_FRAME_MS, _HOP_MS = 25, 10
_N_MELS, _N_MFCC = 32, 20
_K = 32                     # codewords
_TAU = 0.30                 # score = exp(-(r-1)/_TAU)
_REF_DEFAULT = 18.0         # held-out spread fallback when enrolment is too short to estimate it
_SHORT_PEN = 0.24           # ratio penalty at 0 s voiced, fading to 0 at _SHORT_FULL seconds
_SHORT_FULL = 1.5
_F0_FREE, _F0_SCALE = 0.30, 0.30   # pitch penalty: (|dlogF0| - free) / scale, only when both known
_MAX_FRAMES = 4000          # cap on frames used for fitting

_cache: dict = {}


# ------------------------------------------------------------------ shared DSP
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


# --------------------------------------------------------------------- v2 core
def _sqdist(x: np.ndarray, c: np.ndarray) -> np.ndarray:
    d = (x * x).sum(1)[:, None] - 2.0 * x @ c.T + (c * c).sum(1)[None, :]
    return np.maximum(d, 0.0)


def _analyse(pcm16: bytes, sr: int) -> dict | None:
    """Per-clip analysis. None if shorter than one frame."""
    x = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
    flen, hop, nfft, win, fb, dct = _tables(sr)
    if len(x) < flen + hop:
        return None
    xp = np.append(x[0], x[1:] - 0.97 * x[:-1])
    nfr = 1 + (len(xp) - flen) // hop
    fr = xp[np.arange(flen)[None, :] + hop * np.arange(nfr)[:, None]]
    spec = np.abs(np.fft.rfft(fr * win, nfft)) ** 2
    mel = spec @ fb.T + 1e-10
    e = np.log(mel.sum(1))                                   # frame log-energy (nats)
    db = 10.0 / math.log(10.0)
    quiet = e <= np.percentile(e, 20)
    noise_e = math.log(float(mel[quiet].mean(0).sum()))     # power-domain mean: sensitive to noise bursts (SNR estimate)
    floor = e <= np.sort(e)[max(2, int(0.05 * nfr))]         # quietest 5 % of frames: the compensation noise floor
    noise_mel = mel[floor].mean(0)
    peak = float(np.percentile(e, 95))
    thr = max(peak - 25.0 / db, noise_e + 8.0 / db, math.log(1e-6))
    voiced = e > thr
    vs = float(voiced.sum()) * _HOP_MS / 1000.0
    out = {"vs": vs, "snr": min((peak - noise_e) * db, 99.0), "ok": False}
    if voiced.sum() < 3:
        return out
    logm = np.log(mel)
    out.update(
        ok=True,
        cep=(logm @ dct.T)[voiced][:, 1:],                   # c2..c19, level invariant
        logrel=(logm - peak)[voiced],                         # mel log-power relative to the clip's speech level
        noise=noise_mel * math.exp(-peak),          # noise mel power, same relative level
    )
    return out


def _ceps(logmel: np.ndarray, sr: int) -> np.ndarray:
    return (logmel @ _tables(sr)[5].T)[:, 1:]


def _kmeans(c: np.ndarray, w: np.ndarray, k: int) -> np.ndarray:
    """Deterministic weighted k-means (farthest-point init); returns assignment."""
    k = max(1, min(k, len(c)))
    idx = [int(np.argmax(w))]
    d = _sqdist(c, c[idx]).ravel()
    for _ in range(k - 1):
        i = int(np.argmax(d))
        idx.append(i)
        d = np.minimum(d, _sqdist(c, c[[i]]).ravel())
    cen = c[idx].copy()
    for _ in range(12):
        a = np.argmin(_sqdist(c, cen), axis=1)
        for j in range(k):
            m = a == j
            if m.any():
                cen[j] = (c[m] * w[m, None]).sum(0) / w[m].sum()
    return np.argmin(_sqdist(c, cen), axis=1)


def _fit(cep: np.ndarray, logrel: np.ndarray, w: np.ndarray, k: int):
    """Codebook (mel-domain codewords, relative level) and counts."""
    if len(cep) > _MAX_FRAMES:
        sel = np.linspace(0, len(cep) - 1, _MAX_FRAMES).astype(int)
        cep, logrel, w = cep[sel], logrel[sel], w[sel]
    a = _kmeans(cep, w, k)
    ks = [j for j in range(a.max() + 1) if (a == j).any()]
    cw = np.stack([(logrel[a == j] * w[a == j, None]).sum(0) / w[a == j].sum() for j in ks])
    cnt = np.array([w[a == j].sum() for j in ks])
    return cw, cnt


def _vq(cep: np.ndarray, cw: np.ndarray, noise, sr: int) -> float:
    """Mean nearest-codeword distance; codewords get the test clip's noise floor added (power domain)."""
    cc = _ceps(np.log(np.exp(cw) + (0.0 if noise is None else noise)), sr)
    return float(np.sqrt(_sqdist(cep, cc).min(1)).mean())


def _heldout_spread(cep: np.ndarray, logrel: np.ndarray, sr: int, folds: int = 4) -> float:
    if len(cep) < 80:
        return _REF_DEFAULT
    blk = (np.arange(len(cep)) // 25) % folds
    ds, ws = [], []
    for f in range(folds):
        tr = blk != f
        if tr.sum() < 40 or (~tr).sum() < 10:
            continue
        cw, _ = _fit(cep[tr], logrel[tr], np.ones(int(tr.sum())), _K)
        ds.append(_vq(cep[~tr], cw, None, sr))
        ws.append(int((~tr).sum()))
    return float(np.average(ds, weights=ws)) if ds else _REF_DEFAULT


def _f2l(a) -> list[float]:
    return [float(v) for v in np.ravel(a)]


def _sample_embedding(an: dict, f0: float) -> list[float]:
    return _f2l(np.concatenate([an["cep"].mean(0), [f0]]))


def _profile(cep, logrel, w, n, vs, f0s, sample_embs, sr, spread=None) -> dict:
    cw, cnt = _fit(cep, logrel, w, _K)
    if spread is None:
        spread = _heldout_spread(cep, logrel, sr)
    f0 = float(np.median(f0s)) if len(f0s) else 0.0
    centroid = np.concatenate([np.average(cep, axis=0, weights=w), [f0]])
    return {
        "method": METHOD,
        "centroid": _f2l(centroid),
        "spread": float(spread),
        "n": int(n),
        "voiced_seconds": round(float(vs), 3),
        "codebook": [_f2l(np.round(r, 5)) for r in cw],
        "counts": _f2l(np.round(cnt, 2)),
        "f0": f0,
        "f0_samples": _f2l(f0s),
        "sample_embeddings": sample_embs,
        "sample_rate": int(sr),
    }


def _is_v2(profile: dict) -> bool:
    return profile.get("method") == METHOD


def _check_legacy(profile: dict) -> None:
    if profile.get("method") not in (METHOD, *LEGACY_METHODS):
        raise ValueError(f"unsupported speaker profile method: {profile.get('method')!r}")


# ------------------------------------------------------------------ public API
def embed(pcm16: bytes, sample_rate: int = 16000) -> list[float] | None:
    """Utterance embedding (mean MFCC c2..c19 + median log-F0), or None if too little voiced audio."""
    an = _analyse(pcm16, sample_rate)
    if an is None or not an["ok"] or an["vs"] < MIN_VOICED_SECONDS:
        return None
    return _sample_embedding(an, _log_f0(pcm16, sample_rate))


def enrol(samples: list[bytes], sample_rate: int = 16000) -> dict:
    """Build a v2 profile from one or more audio samples (>= MIN_ENROL_SECONDS voiced in total)."""
    ans, f0s, embs, total = [], [], [], 0.0
    for s in samples:
        an = _analyse(s, sample_rate)
        if an is None or not an["ok"]:
            continue
        total += an["vs"]
        if an["vs"] < 0.2:
            continue
        f0 = _log_f0(s, sample_rate)
        ans.append(an)
        embs.append(_sample_embedding(an, f0))
        if f0 > 0:
            f0s.append(f0)
    if total < MIN_ENROL_SECONDS or not ans:
        raise ValueError(
            f"need at least {MIN_ENROL_SECONDS:.0f} s of voiced audio to enrol; got {total:.1f} s"
        )
    cep = np.vstack([a["cep"] for a in ans])
    logrel = np.vstack([a["logrel"] for a in ans])
    return _profile(cep, logrel, np.ones(len(cep)), len(ans), total, np.asarray(f0s), embs, sample_rate)


def merge(a: dict, b: dict) -> dict:
    """Combine two v2 profiles of the same speaker (re-clusters the weighted codebooks). Pure function."""
    if not (_is_v2(a) and _is_v2(b)):
        raise ValueError("merge needs two mfcc-vq-v2 profiles; re-enrol legacy profiles")
    sr = int(a.get("sample_rate", 16000))
    cw = np.vstack([np.asarray(p["codebook"], dtype=float) for p in (a, b)])
    w = np.concatenate([np.asarray(p["counts"], dtype=float) for p in (a, b)])
    na, nb = float(np.sum(a["counts"])), float(np.sum(b["counts"]))
    f0s = np.asarray(list(a.get("f0_samples", [])) + list(b.get("f0_samples", [])))
    spread = (a["spread"] * na + b["spread"] * nb) / (na + nb)
    return _profile(_ceps(cw, sr), cw, w, a["n"] + b["n"], a["voiced_seconds"] + b["voiced_seconds"], f0s,
                    list(a.get("sample_embeddings", [])) + list(b.get("sample_embeddings", [])), sr, spread)


def add_sample(profile: dict, pcm16: bytes, sample_rate: int = 16000, check: bool = True) -> dict:
    """Return a new profile with one more enrolment sample. Raises ValueError for legacy profiles, for a sample
    with too little voiced audio, or (check=True) for a sample that clearly does not sound like the profile."""
    if not _is_v2(profile):
        raise ValueError("add_sample needs an mfcc-vq-v2 profile; re-enrol this legacy profile")
    an = _analyse(pcm16, sample_rate)
    if an is None or not an["ok"] or an["vs"] < MIN_VOICED_SECONDS:
        raise ValueError(f"sample has too little voiced audio (< {MIN_VOICED_SECONDS} s)")
    if check:
        v = verify(profile, pcm16, sample_rate)
        if v["decision"] == "no_match":
            raise ValueError("sample does not sound like the enrolled voice; not added")
    f0 = _log_f0(pcm16, sample_rate)
    new = _profile(an["cep"], an["logrel"], np.ones(len(an["cep"])), 1, an["vs"],
                   np.asarray([f0] if f0 > 0 else []), [_sample_embedding(an, f0)], sample_rate,
                   spread=profile["spread"])
    return merge(profile, new)


def _score_parts(profile: dict, pcm16: bytes, sr: int) -> dict:
    an = _analyse(pcm16, sr)
    if an is None:
        return {"reason": "too_short", "vs": 0.0}
    if an["snr"] < SNR_MIN_DB:
        return {"reason": "too_noisy", "vs": an["vs"], "snr": an["snr"]}
    if not an["ok"] or an["vs"] < MIN_VOICED_SECONDS:
        return {"reason": "too_short", "vs": an["vs"]}
    cw = np.asarray(profile["codebook"], dtype=float)
    noise = an["noise"] if an["snr"] < SNR_COMPENSATE_DB else None
    r = _vq(an["cep"], cw, noise, sr) / max(float(profile["spread"]), 1e-6)
    short = _SHORT_PEN * max(0.0, 1.0 - an["vs"] / _SHORT_FULL)
    f0 = _log_f0(pcm16, sr)
    pen_f0 = 0.0
    if f0 > 0 and profile.get("f0", 0) > 0:
        pen_f0 = max(0.0, abs(f0 - profile["f0"]) - _F0_FREE) / _F0_SCALE
    return {"r": r, "short": short, "f0": pen_f0, "vs": an["vs"], "snr": an["snr"]}


def verify(profile: dict, pcm16: bytes, sample_rate: int = 16000) -> dict:
    """{"score", "decision", "method"[, "reason"]}; decision in match|uncertain|no_match|insufficient_audio."""
    _check_legacy(profile)
    if not _is_v2(profile):
        return _v1_verify(profile, pcm16, sample_rate)
    p = _score_parts(profile, pcm16, sample_rate)
    if "r" not in p:
        return {"score": 0.0, "decision": "insufficient_audio", "method": METHOD, "reason": p["reason"]}
    r_total = p["r"] + p["short"] + p["f0"]
    score = float(math.exp(-max(r_total - 1.0, 0.0) / _TAU))
    t = THRESHOLDS
    decision = "match" if score >= t["match"] else "uncertain" if score >= t["uncertain"] else "no_match"
    out = {"score": round(score, 4), "decision": decision, "method": METHOD}
    if decision == "match" and p["snr"] < SNR_MATCH_DB:
        out["decision"], out["reason"] = "uncertain", "noisy_audio"
    return out


# =================================================== legacy v1 (mfcc-stats-v1)
# Kept verbatim in behaviour so profiles already stored in the database still verify.
_V1_THRESHOLDS = {"match": 0.60, "uncertain": 0.42}
_V1_MIN_VOICED = 1.0
_V1_D0 = 5.0
_V1_F0_SCALE = 0.12


def _v1_features(pcm16: bytes, sr: int):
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
    mfcc = np.log(spec @ fb.T + 1e-10) @ dct.T
    pad = np.pad(mfcc, ((2, 2), (0, 0)), mode="edge")
    delta = (2 * (pad[4:] - pad[:-4]) + (pad[3:-1] - pad[1:-3])) / 10.0
    vs = float(voiced.sum()) * _HOP_MS / 1000.0
    if voiced.sum() < 2:
        return None, None, vs
    return mfcc[voiced], delta[voiced], vs


def _v1_embed(pcm16: bytes, sr: int):
    st, de, vs = _v1_features(pcm16, sr)
    if st is None or vs < _V1_MIN_VOICED:
        return None
    return np.concatenate([st.mean(0), st.std(0), de.std(0), [_log_f0(pcm16, sr)]])


def _v1_dist(a: np.ndarray, b: np.ndarray) -> float:
    d2 = float(np.mean((a[:-1] - b[:-1]) ** 2))
    if a[-1] > 0 and b[-1] > 0:
        d2 += ((a[-1] - b[-1]) / _V1_F0_SCALE) ** 2
    return math.sqrt(d2)


def _v1_verify(profile: dict, pcm16: bytes, sr: int) -> dict:
    e = _v1_embed(pcm16, sr)
    if e is None:
        return {"score": 0.0, "decision": "insufficient_audio", "method": "mfcc-stats-v1"}
    d = _v1_dist(e, np.asarray(profile["centroid"], dtype=float))
    score = float(math.exp(-d / _V1_D0))
    t = _V1_THRESHOLDS
    decision = "match" if score >= t["match"] else "uncertain" if score >= t["uncertain"] else "no_match"
    return {"score": round(score, 4), "decision": decision, "method": "mfcc-stats-v1"}


def _v1_enrol(samples: list[bytes], sample_rate: int = 16000) -> dict:
    """Legacy enrolment, retained only so tests can produce v1 profiles for compatibility checks."""
    embs, total = [], 0.0
    for s in samples:
        st, _de, vs = _v1_features(s, sample_rate)
        total += vs
        e = _v1_embed(s, sample_rate)
        if e is not None:
            embs.append(e)
    if total < 3.0 or not embs:
        raise ValueError("need at least 3 s of voiced audio to enrol")
    arr = np.stack(embs)
    centroid = arr.mean(0)
    f0s = arr[:, -1][arr[:, -1] > 0]
    centroid[-1] = f0s.mean() if len(f0s) else 0.0
    spread = float(np.mean([_v1_dist(e, centroid) for e in embs])) if len(embs) > 1 else 0.0
    return {"method": "mfcc-stats-v1", "centroid": [float(v) for v in centroid], "spread": spread,
            "n": len(embs), "voiced_seconds": round(total, 3)}
