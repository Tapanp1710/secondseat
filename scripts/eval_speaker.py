"""Repeatable evaluation of the Sunday speaker verifier on SYNTHETIC speech only.

Audio is generated at run time with Windows SAPI (System.Speech; voices "Microsoft David Desktop" and
"Microsoft Zira Desktop", 16 kHz mono 16-bit) into a temporary directory and degraded with numpy
(noise, distance, clipping). Nothing is written into the repository. Two TTS voices are not real people:
the numbers are a regression/calibration harness, not a real-world accuracy claim.

Roles follow the live bridge (secondseat/sunday/live.py role_for), reimplemented here identically:
  match -> shopkeeper;  no_match and score < CUSTOMER_MAX_SCORE -> customer;  everything else
  (uncertain, insufficient_audio, no_match >= cut-off) -> unknown.

Usage (from repo root):
  .venv/Scripts/python.exe scripts/eval_speaker.py [--module PATH_TO_speaker.py] [--cache DIR]
        [--customer-max 0.30] [--json OUT.json] [--markdown]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 16000
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODULE = ROOT / "apps" / "api" / "secondseat" / "sunday" / "speaker.py"

LONG_ENROL = ("Welcome to our shop. Today we have fresh vegetables, rice, wheat flour and cooking oil "
              "at very good prices, so please let me know what you would like to buy.")
SHORT_ENROL = ["Welcome to the shop.", "It is fifty rupees.", "Please pay at the counter.",
               "Thank you, come again.", "Two kilos of rice, okay."]
SHORT_TESTS = ["55.", "Okay.", "Fifty five.", "It is sixty.", "Sixty rupees.", "Okay, fifty five.",
               "Yes, okay.", "Hundred rupees.", "Thank you.", "Two kilos.", "It is 60 rupees."]
MEDIUM_TESTS = ["Can you give me a discount on this one?",
                "I would like two kilos of sugar and one packet of tea.",
                "The total comes to three hundred and forty rupees.",
                "Please keep the change and give me a bill.",
                "Do you have fresh coriander and green chillies today?"]
VOICES = {"Zira": "Microsoft Zira Desktop", "David": "Microsoft David Desktop"}
# (name, SAPI rate, SAPI volume, numpy degradation)
CONDITIONS = [
    ("clean", 0, 100, None), ("rate-2", -2, 100, None), ("rate+2", 2, 100, None), ("quiet", 0, 35, None),
    ("pink20dB", 0, 100, ("pink", 20)), ("pink10dB", 0, 100, ("pink", 10)), ("pink5dB", 0, 100, ("pink", 5)),
    ("babble10dB", 0, 100, ("babble", 10)), ("distance", 0, 100, ("distance", 0)), ("clipped", 0, 100, ("clip", 0)),
]

_PS = r"""
param($dir, $manifest)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
$items = Get-Content -Raw -Encoding UTF8 $manifest | ConvertFrom-Json
foreach ($it in $items) {
  $s.SelectVoice($it.voice); $s.Rate = [int]$it.rate; $s.Volume = [int]$it.volume
  $s.SetOutputToWaveFile((Join-Path $dir ($it.name + ".wav")), $fmt)
  $s.Speak($it.text)
}
$s.Dispose()
"""


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("speaker_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["speaker_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ synthesis
def synthesize(cache: Path) -> dict[str, bytes]:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if sys.platform != "win32" or not ps:
        sys.exit("Windows SAPI via PowerShell is required (synthetic speech generation).")
    items = []

    def add(name, voice, rate, vol, text):
        if not (cache / f"{name}.wav").exists():
            items.append({"name": name, "voice": VOICES[voice], "rate": rate, "volume": vol, "text": text})

    for v in VOICES:
        add(f"{v}__enrol_long", v, 0, 100, LONG_ENROL)
        for i, t in enumerate(SHORT_ENROL):
            add(f"{v}__enrol_short{i}", v, 0, 100, t)
        for cname, rate, vol, deg in CONDITIONS:
            if deg is not None:
                continue  # degraded conditions are derived from the clean render
            for i, t in enumerate(SHORT_TESTS):
                add(f"{v}__short{i}__{cname}", v, rate, vol, t)
            for i, t in enumerate(MEDIUM_TESTS):
                add(f"{v}__medium{i}__{cname}", v, rate, vol, t)
    if items:
        (cache / "manifest.json").write_text(json.dumps(items), encoding="utf-8")
        (cache / "tts.ps1").write_text(_PS, encoding="utf-8")
        r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(cache / "tts.ps1"),
                            "-dir", str(cache), "-manifest", str(cache / "manifest.json")],
                           capture_output=True, text=True, timeout=1500)
        if r.returncode != 0:
            sys.exit(f"SAPI synthesis failed: {r.stderr.strip()[:400]}")
    out = {}
    for w in cache.glob("*.wav"):
        with wave.open(str(w)) as f:
            assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (SR, 1, 2), w
            out[w.stem] = f.readframes(f.getnframes())
    return out


# ---------------------------------------------------------------- degradation
def _f(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768.0


def _pcm(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def _pink(n: int, rng) -> np.ndarray:
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(spec), dtype=float)
    f[0] = 1.0
    x = np.fft.irfft(spec / np.sqrt(f), n)
    return x / (np.std(x) + 1e-12)


def _speech_rms(x: np.ndarray) -> float:
    a = x[np.abs(x) > 0.05 * (np.max(np.abs(x)) + 1e-12)]
    return float(np.sqrt(np.mean(a ** 2))) if len(a) else 1e-6


def degrade(pcm: bytes, kind: str, param: float, seed: int) -> bytes:
    rng = np.random.default_rng(seed)
    x = _f(pcm)
    n = len(x)
    if kind in ("pink", "babble"):
        noise = _pink(n, rng)
        if kind == "babble":  # speech-like slow envelope fluctuations (several overlapping "talkers")
            env = sum(np.abs(np.convolve(rng.standard_normal(n), np.ones(1600) / 1600, "same")) for _ in range(5))
            noise = noise * (0.3 + env / (env.mean() + 1e-12))
        x = x + noise * _speech_rms(x) / (10 ** (param / 20.0)) / (np.std(noise) + 1e-12)
    elif kind == "distance":
        ir = np.zeros(int(0.35 * SR))
        ir[0] = 1.0
        tail = rng.standard_normal(len(ir)) * np.exp(-np.arange(len(ir)) / (0.08 * SR)) * 0.25
        ir += np.concatenate([np.zeros(int(0.012 * SR)), tail[: len(ir) - int(0.012 * SR)]])
        y = np.convolve(x, ir)[:n]
        spec = np.fft.rfft(y)
        fr = np.fft.rfftfreq(n, 1 / SR)
        spec *= 1.0 / (1.0 + (fr / 2800.0) ** 4)  # 2.8 kHz low-pass
        y = np.fft.irfft(spec, n) * 0.12  # ~ -18 dB attenuation
        x = y + _pink(n, rng) * 0.0015  # fixed noise floor, so SNR drops with distance
    elif kind == "clip":
        x = np.clip(x / (np.max(np.abs(x)) + 1e-12) * 0.9 * 3.5, -0.9, 0.9)
    return _pcm(x)


def build_utterances(raw: dict[str, bytes]):
    """Yield (speaker, length, cond, text_id, pcm)."""
    for v in VOICES:
        for length, n in (("short", len(SHORT_TESTS)), ("medium", len(MEDIUM_TESTS))):
            for i in range(n):
                for ci, (cname, _r, _vol, deg) in enumerate(CONDITIONS):
                    if deg is None:
                        pcm = raw[f"{v}__{length}{i}__{cname}"]
                    else:
                        pcm = degrade(raw[f"{v}__{length}{i}__clean"], deg[0], deg[1], seed=1000 * ci + 17 * i)
                    yield v, length, cname, i, pcm


# ------------------------------------------------------------------- scoring
def role_for(spk, profile, pcm, customer_max: float):
    """Identical to live.role_for for kind != meeting (returns role, score, decision)."""
    v = spk.verify(profile, pcm)
    score = float(v.get("score") or 0.0)
    if v["decision"] == "match":
        return "shopkeeper", score, v["decision"]
    if v["decision"] == "no_match" and score < customer_max:
        return "customer", score, v["decision"]
    return "unknown", score, v["decision"]


def enrol_profiles(spk, raw, shop: str):
    out = {}
    try:
        out["long"] = spk.enrol([raw[f"{shop}__enrol_long"]])
    except ValueError as e:
        out["long"] = None
        print(f"[warn] enrol long failed for {shop}: {e}")
    try:
        out["short5"] = spk.enrol([raw[f"{shop}__enrol_short{i}"] for i in range(len(SHORT_ENROL))])
    except ValueError as e:
        out["short5"] = None
        print(f"[warn] enrol short5 failed for {shop}: {e}")
    return out


COLS = ["S>S", "S>unk", "S>C", "C>S(FALSE ID)", "C>unk", "C>C"]


SHIFTS = (0.80, 0.90, 1.10, 1.25)
SHIFT_CONDS = ("clean", "rate-2", "rate+2")


def pitch_shift(pcm: bytes, f: float) -> bytes:
    """Crude resampling shift (pitch AND formants scale by f): a synthetic 'similar but different' voice."""
    x = _f(pcm)
    t = np.arange(0, len(x) - 1, f)
    return _pcm(np.interp(t, np.arange(len(x)), x))


def run_stress(spk, raw, customer_max: float):
    """Near-voice customers: the shopkeeper's own TTS voice resampled by +-10..25 %. Reported separately."""
    rows = []
    for shop in VOICES:
        profs = enrol_profiles(spk, raw, shop)
        for ename, prof in profs.items():
            if prof is None:
                continue
            for length, n in (("short", len(SHORT_TESTS)), ("medium", len(MEDIUM_TESTS))):
                for i in range(n):
                    for cname in SHIFT_CONDS:
                        base = raw[f"{shop}__{length}{i}__{cname}"]
                        for f in SHIFTS:
                            role, score, dec = role_for(spk, prof, pitch_shift(base, f), customer_max)
                            rows.append(dict(shop=shop, enrol=ename, truth="customer", length=length, cond=f"x{f:.2f}",
                                             text=i, role=role, score=score, decision=dec))
    return rows


def run(spk, raw, customer_max: float):
    rows = []  # dicts
    utts = list(build_utterances(raw))
    for shop in VOICES:
        other = "David" if shop == "Zira" else "Zira"
        profs = enrol_profiles(spk, raw, shop)
        for ename, prof in profs.items():
            if prof is None:
                continue
            for v, length, cname, i, pcm in utts:
                if v not in (shop, other):
                    continue
                role, score, dec = role_for(spk, prof, pcm, customer_max)
                rows.append(dict(shop=shop, enrol=ename, truth="shopkeeper" if v == shop else "customer",
                                 length=length, cond=cname, text=i, role=role, score=score, decision=dec))
    return rows


def tally(rows):
    c = dict.fromkeys(COLS, 0)
    for r in rows:
        if r["truth"] == "shopkeeper":
            c[{"shopkeeper": "S>S", "unknown": "S>unk", "customer": "S>C"}[r["role"]]] += 1
        else:
            c[{"shopkeeper": "C>S(FALSE ID)", "unknown": "C>unk", "customer": "C>C"}[r["role"]]] += 1
    return c


def table(title, groups):
    lines = [f"### {title}", "", "| condition | " + " | ".join(COLS) + " |", "|---|" + "---:|" * len(COLS)]
    for name, rs in groups:
        c = tally(rs)
        lines.append(f"| {name} | " + " | ".join(str(c[k]) for k in COLS) + " |")
    return "\n".join(lines) + "\n"


def report(rows):
    out = []
    for ename in ("long", "short5"):
        er = [r for r in rows if r["enrol"] == ename]
        for length in ("short", "medium"):
            lr = [r for r in er if r["length"] == length]
            groups = [(cname, [r for r in lr if r["cond"] == cname]) for cname, *_ in CONDITIONS]
            groups.append(("ALL", lr))
            out.append(table(f"Enrolment: {ename} / test utterances: {length}", groups))
    out.append(table("Totals by enrolment x length",
                     [(f"{e} / {l}", [r for r in rows if r["enrol"] == e and r["length"] == l])
                      for e in ("long", "short5") for l in ("short", "medium")] + [("ALL", rows)]))
    sc = lambda sel: np.array([r["score"] for r in rows if sel(r)])
    lines = ["### Score summary (min / median / max)", "", "| enrol | length | truth | n | min | median | max |", "|---|---|---|---:|---:|---:|---:|"]
    for e in ("long", "short5"):
        for l in ("short", "medium"):
            for t in ("shopkeeper", "customer"):
                a = sc(lambda r: r["enrol"] == e and r["length"] == l and r["truth"] == t)
                if len(a):
                    lines.append(f"| {e} | {l} | {t} | {len(a)} | {a.min():.2f} | {np.median(a):.2f} | {a.max():.2f} |")
    out.append("\n".join(lines) + "\n")
    return "\n".join(out)


def report_stress(rows):
    lines = ["### Near-voice customers (shopkeeper's own TTS voice resampled; pitch and formants scale together)", "",
             "| enrol | shift | length | n | customer->shopkeeper | customer->unknown | customer->customer |",
             "|---|---|---|---:|---:|---:|---:|"]
    for e in ("long", "short5"):
        for f in SHIFTS:
            for ln in ("short", "medium"):
                rs = [r for r in rows if r["enrol"] == e and r["cond"] == f"x{f:.2f}" and r["length"] == ln]
                c = tally(rs)
                lines.append(f"| {e} | x{f:.2f} | {ln} | {len(rs)} | {c['C>S(FALSE ID)']} | {c['C>unk']} | {c['C>C']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--module", default=str(DEFAULT_MODULE))
    ap.add_argument("--cache", default=None, help="directory to cache synthesized wavs (default: fresh temp dir)")
    ap.add_argument("--customer-max", type=float, default=0.30)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    spk = load_module(Path(args.module))
    tmp = None
    if args.cache:
        cache = Path(args.cache)
        cache.mkdir(parents=True, exist_ok=True)
    else:
        tmp = tempfile.TemporaryDirectory(prefix="spk_eval_")
        cache = Path(tmp.name)
    if str(cache.resolve()).startswith(str(ROOT)):
        sys.exit("refusing to write audio inside the repository")
    raw = synthesize(cache)
    rows = run(spk, raw, args.customer_max)
    print(f"# SYNTHETIC speech evaluation (SAPI David/Zira + numpy degradations); method={spk.METHOD}; "
          f"thresholds={spk.THRESHOLDS}; customer_max={args.customer_max}\n")
    print(report(rows))
    fi = sum(1 for r in rows if r["truth"] == "customer" and r["role"] == "shopkeeper")
    print(f"FALSE shopkeeper identifications (customer -> shopkeeper): {fi}\n")
    stress = run_stress(spk, raw, args.customer_max)
    print(report_stress(stress))
    fs = sum(1 for r in stress if r["role"] == "shopkeeper")
    print(f"FALSE shopkeeper identifications on near-voice stress set: {fs} of {len(stress)}")
    rows = rows + stress
    if args.json:
        Path(args.json).write_text(json.dumps(rows), encoding="utf-8")
    if tmp:
        tmp.cleanup()


if __name__ == "__main__":
    main()
