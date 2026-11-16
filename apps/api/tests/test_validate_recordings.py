"""The real-world validation harness (scripts/validate_recordings.py): metrics are correct, consent and billing gates hold,
and a session without audio is never scored as a perfect transcription."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("validate_recordings", ROOT / "scripts" / "validate_recordings.py")
VR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(VR)


def test_wer_cer_counts():
    assert VR.wer_cer("one kg potatoes", "one kg potatoes") == (0, 3, 0, 13)
    we, wn, ce, cn = VR.wer_cer("one kg potatoes", "one kilo potatoes")
    assert (we, wn) == (1, 3) and cn == 13 and ce > 0
    # punctuation, case and the Devanagari danda do not count as errors
    assert VR.wer_cer("ठीक है।", "ठीक है")[0] == 0
    assert VR.wer_cer("Okay, fifty five.", "okay fifty five")[0] == 0


def _manifest(tmp_path, sessions):
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"catalogue": "kirana_demo", "sessions": sessions}), encoding="utf-8")
    return str(p)


SESSION = {"id": "a", "consent": True, "language": "en-IN",
           "segments": [{"speaker": "customer", "reference": "Give me one kg potatoes"},
                        {"speaker": "shopkeeper", "reference": "Sixty rupees"},
                        {"speaker": "customer", "reference": "Fifty five?"},
                        {"speaker": "shopkeeper", "reference": "Okay fifty five"}],
           "expected": [{"product": "Potatoes", "qty_milli": 1000, "price_paise": 5500, "state": "AGREED"}]}


def test_refuses_without_consent(tmp_path, capsys):
    m = _manifest(tmp_path, [{**SESSION, "consent": False}])
    assert VR.main([m]) == 2
    assert "consent" in capsys.readouterr().err


def test_refuses_remote_provider_without_flag(tmp_path, capsys):
    assert VR.main([_manifest(tmp_path, [SESSION]), "--provider", "sarvam"]) == 2
    assert "--allow-remote" in capsys.readouterr().err


def test_sarvam_needs_key_from_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        VR.main([_manifest(tmp_path, [SESSION]), "--provider", "sarvam", "--allow-remote"])
    assert "SARVAM_API_KEY" in str(e.value)


def test_reference_only_run_scores_extraction_not_transcription(tmp_path):
    out = tmp_path / "out"
    assert VR.main([_manifest(tmp_path, [SESSION]), "--out", str(out)]) == 0
    res = json.loads((out / "results.json").read_text(encoding="utf-8"))
    s = res["summary"]
    assert s["stt"]["en-IN"]["ref_words"] == 0          # no audio → nothing scored as a perfect transcript
    assert s["speaker"]["confusion"] == {}              # no voice → no speaker claims
    t = s["transactions_oracle"]
    assert (t["found"], t["price_ok"], t["qty_ok"], t["extra_agreed"]) == (1, 1, 1, 0)


def test_extra_agreed_transaction_is_counted(tmp_path):
    out = tmp_path / "out"
    m = _manifest(tmp_path, [{**SESSION, "id": "b", "expected": []}])
    assert VR.main([m, "--out", str(out)]) == 0
    s = json.loads((out / "results.json").read_text(encoding="utf-8"))["summary"]
    assert s["transactions_oracle"]["extra_agreed"] == 1   # a sale nobody expected is reported, not hidden


# ── scripts/sarvam_probe.py against a LOCAL fake server (wiring only; this is not live verification) ──
def test_sarvam_probe_reports_success_and_invalid_key_rejection(tmp_path, monkeypatch, capsys):
    import http.server
    import io
    import threading
    import wave

    import numpy as np

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            if self.headers.get("api-subscription-key") != "good-key":
                self.send_response(403); self.end_headers(); return
            body = json.dumps({"transcript": "oka kilo tamata", "language_code": "te-IN", "language_probability": 0.91}).encode()
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        t = np.arange(16000) / 16000
        pcm = (0.3 * 32767 * np.sin(2 * np.pi * 220 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t))).astype("<i2").tobytes()
        wav = tmp_path / "clip.wav"
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
        wav.write_bytes(buf.getvalue())
        spec2 = importlib.util.spec_from_file_location("sarvam_probe", ROOT / "scripts" / "sarvam_probe.py")
        SP = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(SP)
        monkeypatch.setenv("SARVAM_API_KEY", "good-key")
        monkeypatch.setenv("SARVAM_STT_URL", f"http://127.0.0.1:{srv.server_port}/speech-to-text")
        out = tmp_path / "probe.json"
        assert SP.main([str(wav), "--json", str(out)]) == 0
        res = json.loads(out.read_text(encoding="utf-8"))
        assert res["requests"][0]["ok"] and res["requests"][0]["language"] == "te-IN"
        assert res["invalid_key_check"].startswith("rejected as expected")
        assert "good-key" not in capsys.readouterr().out + out.read_text(encoding="utf-8")   # key never printed
    finally:
        srv.shutdown()
