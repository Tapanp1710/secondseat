"""Live check of the Sarvam integration with the API's own client (secondseat.live.stt.SarvamProvider). Billed: a handful
of short requests. Reads SARVAM_API_KEY from the environment only and never prints it.

    SARVAM_API_KEY=... python scripts/sarvam_probe.py clip1.wav [clip2.wav ...] [--language unknown] [--json out.json]

For each WAV (16-bit PCM, mono/stereo, 8-48 kHz, <= 30 s; use consented or self-recorded speech) it reports HTTP
outcome, detected language and probability, latency and the transcript. It then sends ONE request with a deliberately
invalid key to confirm the rejection path (no billing; Sarvam refuses it). Exit 0 only if every real request succeeded.
A success here is the evidence that live Sarvam transcription works; a mock never counts.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from secondseat.errors import ApiError  # noqa: E402
from secondseat.live.stt import SarvamProvider, TranscriptionError  # noqa: E402
from secondseat.sunday.live import decode_wav  # noqa: E402


def provider(key: str, language: str, timestamps: bool) -> SarvamProvider:
    return SarvamProvider(key, os.environ.get("SARVAM_STT_MODEL", "saaras:v4"),
                          os.environ.get("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text"), language,
                          read_timeout_s=float(os.environ.get("SARVAM_TIMEOUT_S", "20")), max_retries=1,
                          with_timestamps=timestamps)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", nargs="+")
    ap.add_argument("--language", default=os.environ.get("SARVAM_LANGUAGE", "unknown"))
    ap.add_argument("--timestamps", action="store_true")
    ap.add_argument("--skip-invalid-key-check", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("SARVAM_API_KEY is not set in the environment.", file=sys.stderr)
        return 2
    p = provider(key, a.language, a.timestamps)
    rows, ok_all = [], True
    for w in a.wav:
        try:  # any 16-bit WAV at 8-48 kHz: resampled to 16 kHz with the server's anti-aliased resampler (D-15)
            pcm = decode_wav(Path(w).read_bytes())
        except ApiError as e:
            ok_all = False
            rows.append({"file": Path(w).name, "ok": False, "error": (e.detail or {}).get("code", "invalid_audio")})
            print(json.dumps(rows[-1]))
            continue
        t0 = time.perf_counter()
        try:
            tr = p.transcribe(pcm, None, True)
            row = {"file": Path(w).name, "ok": True, "seconds": round(len(pcm) / 32000, 2), "language": tr.language,
                   "language_probability": tr.language_probability, "latency_ms": tr.latency_ms,
                   "timestamps_chunks": len(tr.chunks or []), "transcript": tr.text}
            if not tr.text:
                row["note"] = "empty transcript (silent/short audio is refused before sending)"
        except TranscriptionError as e:
            ok_all = False
            row = {"file": Path(w).name, "ok": False, "error": e.code, "detail": str(e),
                   "latency_ms": int((time.perf_counter() - t0) * 1000)}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    health = p.health()
    health.pop("detail", None)
    out = {"model": p.model, "url": p.url, "requests": rows, "counters": health["counters"],
           "last_error": health["last_error"]}
    if not a.skip_invalid_key_check and any(r.get("ok") for r in rows):
        bad = provider("invalid-key-for-rejection-check", a.language, False)
        try:
            first = next(r["file"] for r in rows if r.get("ok"))
            bad.transcribe(decode_wav(next(Path(w) for w in a.wav if Path(w).name == first).read_bytes()), None, True)
            out["invalid_key_check"] = "UNEXPECTED: accepted"
            ok_all = False
        except TranscriptionError as e:
            out["invalid_key_check"] = f"rejected as expected ({e.code})"
        print("invalid key:", out["invalid_key_check"])
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("LIVE SARVAM OK" if ok_all else "LIVE SARVAM CHECK FAILED")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
