"""Regression tests for the Sunday security review (findings 1-4, 8, 10, 11)."""
import io
import time
import uuid
import wave

import numpy as np
import psycopg

from test_sunday_api import FOUNDER, OWNER_URL, RAVI, _enough_stock, k, login, open_decisions, pid, seeded, stock  # noqa: F401 (autouse fixture)


def soap_conversation(c, lines, end=False):
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    for role, text in lines:
        r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances", json={"text": text, "speaker_role": role, "client_key": k()})
        assert r.status_code == 200, r.text
    if end:
        assert c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/end").status_code == 200
    return conv["id"]


@seeded
def test_1_analysis_is_bounded_per_statement_and_per_conversation(app):
    c = login(app, RAVI)
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    t = time.perf_counter()
    r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances", json={"text": "1," * 1999, "speaker_role": "customer", "client_key": k()})
    assert r.status_code == 200 and time.perf_counter() - t < 1.0  # was 1.4 s of extractor time alone for this input
    with psycopg.connect(OWNER_URL) as o:  # fill the conversation to its limit directly
        for i in range(199):
            o.execute("""insert into sd.utterances(conversation_id, business_id, speaker_role, text, transcript_origin, idempotency_key)
                         values (%s, 'kirana', 'customer', 'hmm', 'typed', %s)""", (conv["id"], f"fill-{i}"))
    r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances", json={"text": "one more", "speaker_role": "customer", "client_key": k()})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conversation_full"


@seeded
def test_2_an_implausible_spoken_price_never_breaks_the_conversation(app):
    c = login(app, RAVI)
    cid = soap_conversation(c, [("customer", "soap 999999999999 rupees")], end=True)  # used to 500 on end, every time
    d = open_decisions(c, cid)
    assert len(d) == 1 and any("implausible" in u for u in d[0]["uncertainty"])
    assert d[0]["proposal"]["unit_price_paise"] <= 10_000_000
    cid2 = soap_conversation(c, [("customer", "soap 999999999999 rupees"), ("shopkeeper", "ok deal")])
    assert c.get(f"/api/sunday/b/kirana/conversations/{cid2}").status_code == 200


@seeded
def test_3_an_agreed_total_is_recorded_exactly_not_rounded(app):
    c = login(app, RAVI)
    soap = pid(c, "Soap")
    cid = soap_conversation(c, [("customer", "3 soap"), ("shopkeeper", "100 rupees"), ("customer", "ok deal")])
    d = open_decisions(c, cid)[0]
    assert d["proposal"]["qty_milli"] == 3000 and d["proposal"]["total_paise"] == 10000  # was ₹99.99
    s0 = stock(soap["id"])
    out = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]}).json()
    assert out["order"]["total_paise"] == 10000 and stock(soap["id"]) == s0 - 3000


@seeded
def test_8_pay_later_is_part_of_the_deal_not_a_defer_command(app):
    c = login(app, RAVI)
    cid = soap_conversation(c, [("customer", "1 soap for 35"), ("shopkeeper", "ok deal, pay later")])
    d = open_decisions(c, cid)
    assert len(d) == 1 and d[0]["status"] == "pending" and d[0]["proposal"]["unit_price_paise"] == 3500


@seeded
def test_10_idempotency_keys_are_bound_to_what_they_did(app):
    c = login(app, RAVI)
    salt, sugar = pid(c, "Salt"), pid(c, "Sugar")
    key = k()
    s_salt, s_sugar = stock(salt["id"]), stock(sugar["id"])
    c.post(f"/api/sunday/b/kirana/products/{salt['id']}/restock", json={"qty_milli": 1000, "idempotency_key": key})
    c.post(f"/api/sunday/b/kirana/products/{salt['id']}/restock", json={"qty_milli": 1000, "idempotency_key": key})  # replay: once
    c.post(f"/api/sunday/b/kirana/products/{sugar['id']}/restock", json={"qty_milli": 1000, "idempotency_key": key})  # other product
    assert stock(salt["id"]) == s_salt + 1000 and stock(sugar["id"]) == s_sugar + 1000
    okey = k()
    a = c.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": salt["id"], "qty_milli": 1000}], "idempotency_key": okey})
    b = c.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": sugar["id"], "qty_milli": 1000}], "idempotency_key": okey})
    assert a.status_code == 200 and b.status_code == 409 and b.json()["error"]["code"] == "key_reused"


@seeded
def test_11_voice_verification_is_rate_limited(app):
    c = login(app, FOUNDER)
    t = np.arange(16000 * 2) / 16000
    pcm = (np.sin(2 * np.pi * 140 * t) * 6000).astype("<i2").tobytes()
    codes = [c.post("/api/sunday/b/kirana/speaker/verify", content=pcm, headers={"content-type": "application/octet-stream"}).status_code
             for _ in range(12)]
    assert 429 in codes and codes.count(429) >= 1


@seeded
def test_4_different_recordings_with_the_same_start_and_length_are_both_kept(app, monkeypatch):
    from secondseat.live.stt import DevFixtureProvider
    from secondseat.sunday import live as L
    monkeypatch.setattr(L, "get_provider", lambda settings: DevFixtureProvider(["first recording", "second recording"]))

    def wav(f0):
        sr = 16000
        quiet = np.zeros(sr, dtype="<i2")
        tt = np.arange(int(sr * 1.5)) / sr
        voice = (np.sin(2 * np.pi * f0 * tt) * (0.55 + 0.45 * np.sin(2 * np.pi * 4 * tt)) * 8000).astype("<i2")
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(np.concatenate([quiet, voice, quiet]).tobytes())
        return b.getvalue()
    a, b = wav(140), wav(260)
    assert len(a) == len(b) and a[:4096] == b[:4096] and a != b  # identical length and first 4 KB (leading silence)
    c = login(app, FOUNDER)
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()
    for data in (a, b):
        r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=data, headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200 and len(r.json()["utterances"]) == 1
    assert len(c.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").json()["utterances"]) == 2
    again = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=a, headers={"content-type": "application/octet-stream"})
    assert again.status_code == 200
    assert len(c.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").json()["utterances"]) == 2  # the same file again adds nothing


@seeded
def test_5_the_api_role_cannot_create_businesses_or_memberships():
    with psycopg.connect(OWNER_URL) as o:
        r = o.execute("""select has_table_privilege('ss_api', 'sd.business_members', 'insert'), has_table_privilege('ss_api', 'sd.businesses', 'insert'),
                                has_table_privilege('anon', 'sd.products', 'select'), has_table_privilege('authenticated', 'sd.decisions', 'select')""").fetchone()
    assert r == (False, False, False, False)


@seeded
def test_bundle_price_becomes_flagged_decisions_that_sum_exactly_and_cancellation_is_explained(app):
    c = login(app, RAVI)
    cid = soap_conversation(c, [("customer", "1 kg potatoes and 2 kg onions for 150"), ("shopkeeper", "ok 150")])
    d = open_decisions(c, cid)
    assert sorted(x["proposal"]["product_name"] for x in d) == ["Onions", "Potatoes"]
    assert sum(x["proposal"]["total_paise"] for x in d) == 15000  # exactly the bundle price, no rounding drift
    assert all(any("bundle price" in u for u in x["uncertainty"]) for x in d)
    cid2 = soap_conversation(c, [("customer", "1 kg ginger for 150"), ("shopkeeper", "ginger stock nahi hai")])
    conv = c.get(f"/api/sunday/b/kirana/conversations/{cid2}").json()
    t = conv["transactions"][0]
    assert t["state"] == "CANCELLED" and any("not available" in u for u in t["uncertainty"]) and open_decisions(c, cid2) == []


@seeded
def test_a_human_correction_is_never_overwritten_by_later_speech(app):
    c = login(app, RAVI)
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    url = f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances"
    for role, text in [("customer", "1 kg onions for 45"), ("shopkeeper", "okay 45")]:
        c.post(url, json={"text": text, "speaker_role": role, "client_key": k()})
    d = open_decisions(c, conv["id"])[0]
    e = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/edit",
               json={"idempotency_key": k(), "expected_version": d["version"], "qty_milli": 2000}).json()["decision"]
    c.post(url, json={"text": "make it 3 kg", "speaker_role": "customer", "client_key": k()})  # later speech
    after = c.get(f"/api/sunday/b/kirana/decisions/{d['id']}").json()
    assert after["proposal"]["qty_milli"] == 2000 and after["version"] == e["version"]
    assert any("your corrected terms are kept" in u for u in after["uncertainty"])


@seeded
def test_confirm_can_be_bound_to_the_exact_displayed_terms_over_http(app):
    c = login(app, RAVI)
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    for role, text in [("customer", "1 kg onions for 45"), ("shopkeeper", "okay 45")]:
        c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances", json={"text": text, "speaker_role": role, "client_key": k()})
    d = open_decisions(c, conv["id"])[0]
    bad = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm",
                 json={"idempotency_key": k(), "expected_version": d["version"], "expected_total_paise": d["proposal"]["total_paise"] + 100})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "terms_mismatch"
    ok = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm",
                json={"idempotency_key": k(), "expected_version": d["version"], "expected_total_paise": d["proposal"]["total_paise"],
                      "expected_qty_milli": d["proposal"]["qty_milli"], "expected_product_id": d["proposal"]["product_id"]})
    assert ok.status_code == 200 and ok.json()["order"]["total_paise"] == d["proposal"]["total_paise"]
