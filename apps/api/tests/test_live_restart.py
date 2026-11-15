"""Live capture across a real API process restart (not a simulated one): a separate uvicorn process runs the development
adapter; a statement is captured and recorded; the process is killed and a new one started; the old stream must be
reported lost (409 stream_lost) and closed as server_restart, the recorded statement must survive, nothing must be
duplicated, and a new capture must work."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import psycopg
import pytest

from conftest import DEMO_PASSWORD, requires_db
from test_permissions_workspace import ROHAN, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)
API_DIR = Path(__file__).resolve().parents[1]
SR = 16000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _speech(n: int) -> bytes:
    t = np.arange(SR * 1500 // 1000) / SR
    tone = (np.sin(2 * np.pi * 220 * t) * 0.3 * 32767).astype("<i2").tobytes()
    q = np.zeros(SR // 2, dtype="<i2").tobytes()
    return q + b"".join(tone + q + q for _ in range(n))


class Api:
    def __init__(self, port: int):
        env = {**os.environ, "LIVE_STT_PROVIDER": "dev_fixture", "ALERT_SCAN_INTERVAL_S": "0", "APP_ENV": "development",
               "COOKIE_SECURE": "false", "LLM_PROVIDER": "none"}
        self.port = port
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "secondseat.main:app", "--port", str(port)], cwd=API_DIR,
                                     env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        self.kill()
        raise RuntimeError("API did not start")

    def kill(self):
        self.proc.kill()  # abrupt, like a crash or a platform restart: no shutdown hooks
        self.proc.wait(10)


def _client(port: int) -> httpx.Client:
    c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15)
    assert c.post("/api/auth/login", json={"email": ROHAN, "password": DEMO_PASSWORD}).status_code == 200
    return c


def _push(c, sid, stream, pcm, seq0=0):
    step = SR
    out = []
    for i in range(0, len(pcm), step):
        n = seq0 + i // step
        out.append(c.post(f"/api/meetings/{sid}/live/streams/{stream}/chunks?seq={n}&offset_ms={n * 500}", content=pcm[i:i + step],
                          headers={"content-type": "application/octet-stream"}))
    return out


@seeded
def test_a_real_process_restart_loses_the_stream_cleanly_and_keeps_what_was_recorded():
    port = _free_port()
    api = Api(port)
    try:
        c = _client(port)
        s = c.post("/api/meetings", json={"title": "Restart probe", "mode": "internal", "consent_confirmed": True, "project_id": 3,
                                          "participants": [{"employee_id": 5}]}).json()
        stream = c.post(f"/api/meetings/{s['id']}/live/streams",
                        json={"source_kind": "microphone", "speaker_policy": "unknown", "capture_consent": True}).json()["stream_id"]
        assert all(r.status_code == 200 for r in _push(c, s["id"], stream, _speech(1)))
        deadline, finals = time.time() + 15, []
        while time.time() < deadline and not finals:
            evs = c.get(f"/api/meetings/{s['id']}/live/streams/{stream}/events?after=0&wait_ms=1000").json()["events"]
            finals = [e for e in evs if e["type"] == "final"]
        assert finals, "no final before the restart"
        # speech in progress at the moment of the crash (never finalised)
        _push(c, s["id"], stream, _speech(1)[: SR * 2], seq0=100)
    finally:
        api.kill()

    api = Api(port)  # same port, new process: the in-memory stream registry is empty
    try:
        c = _client(port)
        r = c.post(f"/api/meetings/{s['id']}/live/streams/{stream}/chunks?seq=200&offset_ms=100000", content=b"\x00\x00" * 8000,
                   headers={"content-type": "application/octet-stream"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "stream_lost"
        r = c.get(f"/api/meetings/{s['id']}/live/streams/{stream}/events")
        assert r.status_code == 409 and r.json()["error"]["code"] == "stream_lost"
        with psycopg.connect(OWNER_URL) as o:
            row = o.execute("select state, stop_reason from ss.meeting_audio_streams where id = %s", (stream,)).fetchone()
            texts = [x[0] for x in o.execute("select text from ss.meeting_utterances where stream_id = %s order by id", (stream,))]
        assert row == ("stopped", "server_restart")
        assert texts == [finals[0]["text"]]  # what was recorded survives; the unfinished speech was not invented or duplicated
        listed = c.get(f"/api/meetings/{s['id']}/live/streams").json()["items"]
        assert [x["running"] for x in listed if x["id"] == stream] == [False]
        again = c.post(f"/api/meetings/{s['id']}/live/streams",
                       json={"source_kind": "microphone", "speaker_policy": "unknown", "capture_consent": True})
        assert again.status_code == 200 and again.json()["stream_id"] != stream
        c.post(f"/api/meetings/{s['id']}/live/streams/{again.json()['stream_id']}/stop")
    finally:
        api.kill()
