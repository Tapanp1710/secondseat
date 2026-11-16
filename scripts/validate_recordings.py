"""Real-world validation harness for Sunday's counter pipeline: transcription → speaker role → negotiation.

Runs CONSENTED recordings through the same code the API uses (secondseat.live.stt providers, secondseat.sunday.speaker
via live.role_for, secondseat.sunday.negotiation.analyse) and measures it against human-written references. It touches no
database and changes nothing; only the chosen speech provider sees the audio.

    python scripts/validate_recordings.py MANIFEST.json --provider sarvam --allow-remote --out results/
    python scripts/validate_recordings.py MANIFEST.json --provider faster_whisper
    python scripts/validate_recordings.py MANIFEST.json --provider none      # references only: tests extraction alone

Manifest (paths relative to the manifest; keep real recordings OUTSIDE the repository):
{
  "catalogue": "kirana_demo" | "path/to/products.csv",          # CSV columns as scripts/create_sunday_business.py
  "sessions": [{
    "id": "s01", "consent": true,                                 # required: every speaker agreed to recording + transcription
    "language": "te-IN", "condition": "quiet, 1 m, two speakers", # free text, reported per group
    "enrol": "s01_enrol.wav",                                     # optional: 15-30 s of the shopkeeper alone
    "segments": [{"audio": "s01_01.wav", "speaker": "customer", "reference": "ఒక కిలో ఉల్లిపాయలు ఇవ్వండి"}, ...],
        # OR "audio": "s01_full.wav" + "reference": "whole conversation text" (segmented by the real VAD; no speaker truth)
    "expected": [{"product": "Onions", "qty_milli": 1000, "price_paise": 4000, "state": "AGREED"}]
        # state: AGREED | REJECTED | CANCELLED | NEGOTIATING | PENDING; [] means "no transaction must be found"
  }]
}

Each session is run twice: "pipeline" (provider text + voice-derived roles) and "oracle" (reference text + true roles), so
an error can be attributed to transcription/speaker identification or to the negotiation extractor.
Reported: WER and CER per language (CER is the meaningful one for Telugu/Hindi script), segment latency, speaker confusion
(customer→shopkeeper must be 0), and per expected transaction: product, quantity, price, state, plus any EXTRA agreed
transaction (a false sale proposal — the most serious error). Remote providers need --allow-remote and per-session consent.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
import unicodedata
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "scripts"))

from secondseat.live.audio import Segmenter  # noqa: E402
from secondseat.live.stt import FasterWhisperProvider, SarvamProvider, TranscriptionError  # noqa: E402
from secondseat.sunday import negotiation as N  # noqa: E402
from secondseat.sunday import speaker as SPK  # noqa: E402
from secondseat.sunday.live import decode_wav, role_for  # noqa: E402

REMOTE = {"sarvam"}
STATES = {"AGREED", "REJECTED", "CANCELLED", "NEGOTIATING", "PENDING"}


# ── text metrics ──────────────────────────────────────────────────────────────
_PUNCT = re.compile(r"[।॥]")   # Devanagari danda / double danda


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").lower()
    s = _PUNCT.sub(" ", s)
    s = "".join(ch if not unicodedata.category(ch).startswith("P") else " " for ch in s)
    return " ".join(s.split())


def edits(ref: list, hyp: list) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1]


def wer_cer(ref: str, hyp: str) -> tuple[int, int, int, int]:
    """(word edits, reference words, char edits, reference chars) — summed per group, never averaged per segment."""
    r, h = norm_text(ref), norm_text(hyp)
    return edits(r.split(), h.split()), len(r.split()), edits(list(r.replace(" ", "")), list(h.replace(" ", ""))), len(r.replace(" ", ""))


# ── catalogue ─────────────────────────────────────────────────────────────────
def load_catalogue(spec: str, base: Path) -> list[N.CatalogueItem]:
    if spec == "kirana_demo":
        from seed_sunday import KIRANA  # synthetic demo catalogue with local-language aliases
        return [N.CatalogueItem(i, name, list(dict.fromkeys([name.lower(), *al])), unit, price * 100)
                for i, (sku, name, _c, unit, price, _s, _l, al) in enumerate(KIRANA, 1)]
    items = []
    with open(base / spec, newline="", encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            name = r["name"].strip()
            al = [a.strip() for a in (r.get("aliases") or "").split("|") if a.strip()]
            items.append(N.CatalogueItem(i, name, list(dict.fromkeys([name.lower(), *al])), r["unit"].strip().lower(),
                                         int((Decimal(r["price_rupees"]) * 100).to_integral_value())))
    return items


# ── providers ─────────────────────────────────────────────────────────────────
def make_provider(name: str):
    if name == "none":
        return None
    if name == "sarvam":
        key = os.environ.get("SARVAM_API_KEY", "").strip()
        if not key:
            raise SystemExit("SARVAM_API_KEY is not set in the environment (it is never read from files or printed).")
        return SarvamProvider(key, os.environ.get("SARVAM_STT_MODEL", "saaras:v4"),
                              os.environ.get("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text"),
                              os.environ.get("SARVAM_LANGUAGE", "unknown"),
                              read_timeout_s=float(os.environ.get("SARVAM_TIMEOUT_S", "20")), max_retries=1,
                              with_timestamps=False)
    if name == "faster_whisper":
        return FasterWhisperProvider(os.environ.get("LIVE_STT_MODEL", "tiny.en"),
                                     cpu_threads=int(os.environ.get("LIVE_STT_THREADS", "2")))
    raise SystemExit(f"unknown provider {name}")


def read_pcm(path: Path) -> bytes:
    return decode_wav(path.read_bytes())


def vad_segments(pcm: bytes) -> list[bytes]:
    seg, out, step = Segmenter(), [], 16000  # 500 ms chunks of 16 kHz PCM16, like the browser
    for i in range(0, len(pcm), step):
        out += [s.pcm for s in seg.feed(pcm[i:i + step]) if s.final]
    out += [s.pcm for s in seg.flush() if s.final]
    return out


# ── per-session run ───────────────────────────────────────────────────────────
def transcribe(prov, pcm: bytes) -> dict:
    t0 = time.perf_counter()
    try:
        tr = prov.transcribe(pcm, None, True)
        return {"text": tr.text, "language": tr.language, "ms": int((time.perf_counter() - t0) * 1000), "error": None}
    except TranscriptionError as e:
        return {"text": "", "language": None, "ms": int((time.perf_counter() - t0) * 1000), "error": e.code}


def score_txns(analysis: N.Analysis, expected: list[dict]) -> dict:
    found = list(analysis.transactions)
    rows, used = [], set()
    for e in expected:
        want = e["product"].strip().lower()
        k = next((i for i, t in enumerate(found) if i not in used and t.product_name.lower() == want), None)
        if k is None:
            rows.append({"product": e["product"], "found": False})
            continue
        used.add(k)
        t = found[k]
        row = {"product": e["product"], "found": True, "state": t.state, "state_ok": t.state == e.get("state", "AGREED"),
               "confidence": round(t.confidence, 2), "uncertainty": list(t.uncertainty)}
        if "qty_milli" in e:
            row["qty_ok"] = t.qty_milli == e["qty_milli"]
        if "price_paise" in e:
            row["price_ok"] = t.agreed_price_paise == e["price_paise"]
            row["price_found"] = t.agreed_price_paise
        rows.append(row)
    extra = [{"product": t.product_name, "state": t.state, "price": t.agreed_price_paise}
             for i, t in enumerate(found) if i not in used]
    return {"rows": rows, "extra": extra, "extra_agreed": sum(1 for x in extra if x["state"] == "AGREED")}


def run_session(s: dict, base: Path, prov, catalogue) -> dict:
    out = {"id": s["id"], "language": s.get("language", "?"), "condition": s.get("condition", ""), "segments": []}
    profile = None
    if s.get("enrol"):
        try:
            profile = SPK.enrol([read_pcm(base / s["enrol"])])
        except Exception as e:  # noqa: BLE001 - an enrolment failure is a result, not a crash
            out["enrol_error"] = type(e).__name__
    pipe_utts, oracle_utts = [], []
    if s.get("segments"):
        for i, seg in enumerate(s["segments"], 1):
            pcm = read_pcm(base / seg["audio"]) if seg.get("audio") else b""
            tr = transcribe(prov, pcm) if (prov and pcm) else {"text": seg.get("reference", ""), "language": None, "ms": 0, "error": None}
            role = role_for(profile, pcm, "counter")[0] if (profile and pcm) else "unknown"
            true_role = seg.get("speaker", "unknown")
            out["segments"].append({"i": i, "true_role": true_role if (profile and pcm) else None, "role": role, **{k: tr[k] for k in ("language", "ms", "error")},
                                    # only scored when audio was really transcribed (never reference-vs-itself)
                                    "counts": wer_cer(seg["reference"], tr["text"]) if (seg.get("reference") and prov and pcm) else None,
                                    "hyp": tr["text"]})
            pipe_utts.append(N.Utt(i, role, tr["text"]))
            oracle_utts.append(N.Utt(i, true_role, seg.get("reference", "")))
    elif s.get("audio"):
        pcm = read_pcm(base / s["audio"])
        texts = []
        for i, sp in enumerate(vad_segments(pcm), 1):
            tr = transcribe(prov, sp) if prov else {"text": "", "language": None, "ms": 0, "error": None}
            role = role_for(profile, sp, "counter")[0] if profile else "unknown"
            out["segments"].append({"i": i, "true_role": None, "role": role, **{k: tr[k] for k in ("language", "ms", "error")},
                                    "counts": None, "hyp": tr["text"]})
            pipe_utts.append(N.Utt(i, role, tr["text"]))
            texts.append(tr["text"])
        if s.get("reference") and prov:
            out["whole_counts"] = wer_cer(s["reference"], " ".join(texts))
    exp = s.get("expected", [])
    out["pipeline"] = score_txns(N.analyse(pipe_utts, catalogue, ended=True), exp)
    if oracle_utts:
        out["oracle"] = score_txns(N.analyse(oracle_utts, catalogue, ended=True), exp)
    return out


# ── aggregate ─────────────────────────────────────────────────────────────────
def aggregate(results: list[dict]) -> dict:
    by_lang: dict[str, list[int]] = {}
    lat, conf, errs = [], {}, 0
    for r in results:
        acc = by_lang.setdefault(r["language"], [0, 0, 0, 0])
        for sg in r["segments"]:
            if sg["counts"]:
                acc[:] = [a + b for a, b in zip(acc, sg["counts"])]
            if sg["ms"]:
                lat.append(sg["ms"])
            errs += bool(sg["error"])
            if sg["true_role"] in ("shopkeeper", "customer"):
                key = f"{sg['true_role']}->{sg['role']}"
                conf[key] = conf.get(key, 0) + 1
        if r.get("whole_counts"):
            acc[:] = [a + b for a, b in zip(acc, r["whole_counts"])]

    def txn(mode):
        t = {"expected": 0, "found": 0, "state_ok": 0, "qty_ok": 0, "qty_n": 0, "price_ok": 0, "price_n": 0, "extra_agreed": 0}
        for r in results:
            sc = r.get(mode)
            if not sc:
                continue
            t["extra_agreed"] += sc["extra_agreed"]
            for row in sc["rows"]:
                t["expected"] += 1
                t["found"] += row["found"]
                t["state_ok"] += row.get("state_ok", False)
                if "qty_ok" in row:
                    t["qty_n"] += 1; t["qty_ok"] += row["qty_ok"]
                if "price_ok" in row:
                    t["price_n"] += 1; t["price_ok"] += row["price_ok"]
        return t

    sk_tp = conf.get("shopkeeper->shopkeeper", 0)
    sk_pred = sk_tp + conf.get("customer->shopkeeper", 0)
    sk_true = sum(v for k, v in conf.items() if k.startswith("shopkeeper->"))
    return {
        "sessions": len(results),
        "stt": {lang: {"wer": round(a[0] / a[1], 3) if a[1] else None, "cer": round(a[2] / a[3], 3) if a[3] else None,
                       "ref_words": a[1]} for lang, a in by_lang.items()},
        "segment_latency_ms": {"n": len(lat), "p50": int(statistics.median(lat)) if lat else None,
                               "p95": sorted(lat)[min(len(lat) - 1, int(len(lat) * 0.95))] if lat else None},
        "stt_errors": errs,
        "speaker": {"confusion": conf, "shopkeeper_precision": round(sk_tp / sk_pred, 3) if sk_pred else None,
                    "shopkeeper_recall": round(sk_tp / sk_true, 3) if sk_true else None,
                    "customer_labelled_shopkeeper": conf.get("customer->shopkeeper", 0)},
        "transactions_pipeline": txn("pipeline"),
        "transactions_oracle": txn("oracle"),
    }


def markdown(agg: dict, results: list[dict], provider: str) -> str:
    L = [f"# Recording validation ({provider})", "", f"Sessions: {agg['sessions']}", "", "## Transcription",
         "| Language | WER | CER | Reference words |", "|---|---|---|---|"]
    L += [f"| {k} | {v['wer']} | {v['cer']} | {v['ref_words']} |" for k, v in agg["stt"].items()]
    lt = agg["segment_latency_ms"]
    L += ["", f"Segment latency: n={lt['n']} p50={lt['p50']} ms p95={lt['p95']} ms; provider errors: {agg['stt_errors']}",
          "", "## Speaker roles", f"Confusion: {json.dumps(agg['speaker']['confusion'], ensure_ascii=False)}",
          f"Shopkeeper precision {agg['speaker']['shopkeeper_precision']}, recall {agg['speaker']['shopkeeper_recall']}, "
          f"customer labelled shopkeeper: **{agg['speaker']['customer_labelled_shopkeeper']}** (must be 0)", "",
          "## Transactions", "| Mode | Expected | Found | State ok | Qty ok | Price ok | Extra AGREED (false sales) |",
          "|---|---|---|---|---|---|---|"]
    for mode in ("pipeline", "oracle"):
        t = agg[f"transactions_{mode}"]
        L.append(f"| {mode} | {t['expected']} | {t['found']} | {t['state_ok']} | {t['qty_ok']}/{t['qty_n']} | "
                 f"{t['price_ok']}/{t['price_n']} | {t['extra_agreed']} |")
    L += ["", "## Per session"]
    for r in results:
        p = r["pipeline"]
        L.append(f"- **{r['id']}** ({r['language']}; {r['condition']}): {len(r['segments'])} segments; "
                 f"pipeline {json.dumps(p['rows'], ensure_ascii=False)}; extra {json.dumps(p['extra'], ensure_ascii=False)}")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--provider", choices=["none", "faster_whisper", "sarvam"], default="none")
    ap.add_argument("--allow-remote", action="store_true", help="required to send audio to a remote, billed provider")
    ap.add_argument("--out", help="directory for results.json and results.md")
    a = ap.parse_args(argv)
    mpath = Path(a.manifest).resolve()
    man = json.loads(mpath.read_text(encoding="utf-8"))
    base = mpath.parent
    if a.provider in REMOTE and not a.allow_remote:
        print(f"Refusing: {a.provider} is remote and billed; pass --allow-remote after confirming participants' consent.",
              file=sys.stderr)
        return 2
    sessions = man.get("sessions", [])
    missing = [s.get("id") for s in sessions if s.get("consent") is not True]
    if missing:
        print(f"Refusing: sessions without \"consent\": true: {missing}", file=sys.stderr)
        return 2
    for s in sessions:
        for e in s.get("expected", []):
            if e.get("state", "AGREED") not in STATES:
                print(f"{s['id']}: unknown expected state {e.get('state')}", file=sys.stderr)
                return 2
    catalogue = load_catalogue(man.get("catalogue", "kirana_demo"), base)
    prov = make_provider(a.provider)
    results = [run_session(s, base, prov, catalogue) for s in sessions]
    agg = aggregate(results)
    md = markdown(agg, results, a.provider)
    print(md)
    if a.out:
        od = Path(a.out)
        od.mkdir(parents=True, exist_ok=True)
        (od / "results.json").write_text(json.dumps({"provider": a.provider, "summary": agg, "sessions": results},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
        (od / "results.md").write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
