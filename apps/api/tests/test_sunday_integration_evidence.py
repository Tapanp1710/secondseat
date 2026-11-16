"""Decision evidence carries each line's start time (found by the frontend review: cards showed "NaN:NaN" because evidence
had no start_ms). Typed lines have no time (null, not 0); audio lines keep the time they were said."""
from test_sunday_api import _enough_stock  # noqa: F401  (autouse)
from test_sunday_api import RAVI, counter, login, open_decisions, seeded
from test_sunday_kirana_pipeline import BASE, new_counter, stream_all
from test_sunday_voice_pipeline import sarvam, speech  # noqa: F401  (sarvam is a fixture)


@seeded
def test_typed_lines_give_evidence_without_a_time(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "do kilo pyaaz"), ("shopkeeper", "nabbe rupaye"), ("customer", "assi"),
                         ("shopkeeper", "theek hai, assi")])
    ds = open_decisions(c, cid)
    assert len(ds) == 1 and ds[0]["evidence"]
    assert all("start_ms" in e and e["start_ms"] is None for e in ds[0]["evidence"])


@seeded
def test_audio_lines_give_evidence_with_the_time_they_were_said(app, sarvam, monkeypatch):
    from secondseat.sunday import live as L
    lines = ["oka kilo uppu", "iravai aidu", "sare"]
    sarvam(lines)
    monkeypatch.setattr(L, "_profile", lambda conn, business_id: None)
    c = login(app, RAVI)
    cid = new_counter(c)
    stream_all(c, cid, speech(len(lines)), expect_finals=len(lines))
    times = {u["id"]: u["start_ms"] for u in c.get(f"{BASE}/{cid}").json()["utterances"]}
    assert all(t is not None for t in times.values())
    ds = open_decisions(c, cid)
    assert len(ds) == 1 and ds[0]["evidence"]
    assert all(e["start_ms"] == times[e["utterance_id"]] for e in ds[0]["evidence"])
