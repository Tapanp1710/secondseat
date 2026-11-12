"""Human-vs-model prediction tournament. DB writes run inside rolled-back transactions."""
import os

import pytest
from sqlalchemy import create_engine, text

from conftest import requires_db

pytestmark = requires_db
URL = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://")
USER = {"id": "00000000-0000-0000-0000-000000000000", "email": "tester@demo.secondseat.app", "display_name": "Tester"}


@pytest.fixture()
def conn():
    eng = create_engine(URL)
    with eng.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


def _open_live(conn, domain):
    return conn.execute(text("""select p.id::text from ss.predictions p
        where p.origin='live' and p.domain=:d and p.model_version not like 'human:%'
          and not exists (select 1 from ss.prediction_evaluations e where e.prediction_id=p.id) limit 1"""), {"d": domain}).scalar()


def test_challenge_copies_target_and_keeps_chain(conn):
    from secondseat.forecasting import human, summary
    pid = _open_live(conn, "stockout")
    before = summary.domain_summary(conn)
    res = human.challenge(conn, USER, pid, predicted_value=None, predicted_prob=0.7, rationale="Supplier called: dye house is down")
    row = conn.execute(text("select * from ss.predictions where id = cast(:i as uuid)"), {"i": res["id"]}).mappings().one()
    model = conn.execute(text("select * from ss.predictions where id = cast(:i as uuid)"), {"i": pid}).mappings().one()
    for k in ("domain", "entity_type", "entity_id", "target_start", "target_end", "data_cutoff", "baselines"):
        assert row[k] == model[k]
    assert row["model_version"] == "human:tester@demo.secondseat.app"
    assert conn.execute(text("select count(*) from ss.verify_ledger()")).scalar() == 0
    after = summary.domain_summary(conn)
    # The model's own track record is unchanged; the human appears in the tournament.
    assert [d["predictions"] for d in after["domains"]] == [d["predictions"] for d in before["domains"]]
    assert any(t["forecaster"] == USER["email"] and t["awaiting_outcome"] == 1 for t in after["tournament"])


def test_duplicate_and_invalid_challenges_rejected(conn):
    from secondseat.forecasting import human
    pid = _open_live(conn, "demand")
    human.challenge(conn, USER, pid, predicted_value=40, predicted_prob=None, rationale="Festive restock week")
    with pytest.raises(human.ChallengeError, match="already"):
        human.challenge(conn, USER, pid, predicted_value=41, predicted_prob=None, rationale="again")
    with pytest.raises(human.ChallengeError):
        human.challenge(conn, {**USER, "email": "other@demo.secondseat.app"}, pid, predicted_value=None, predicted_prob=0.5, rationale="wrong field")
    replay = conn.execute(text("select id::text from ss.predictions where origin='historical_replay' limit 1")).scalar()
    with pytest.raises(human.ChallengeError, match="open live"):
        human.challenge(conn, USER, replay, predicted_value=1, predicted_prob=None, rationale="too late")


def test_challenge_requires_manager(client_for):
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        pid = db.execute("select id::text from ss.predictions where origin='live' limit 1").fetchone()[0]
    r = client_for("analyst").post(f"/api/predictions/{pid}/challenge", json={"predicted_prob": 0.5, "rationale": "gut feel"})
    assert r.status_code == 403
    r = client_for("manager").post("/api/predictions/not-a-uuid/challenge", json={"predicted_prob": 0.5, "rationale": "gut feel"})
    assert r.status_code == 404
