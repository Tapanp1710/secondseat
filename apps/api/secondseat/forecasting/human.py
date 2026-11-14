"""Human forecasts as head-to-head challenges to a model forecast.

A manager can challenge an open live model prediction with their own number. The human
row copies the model row's domain, entity, target window, data cutoff and frozen
baselines, so both are scored by the same evaluator against the same outcome; nobody
can pick an easier target. Human rows use model_version 'human:<email>' and go through
the same append-only, hash-chained ledger. One challenge per person per model forecast.
"""
from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .ledger import record_prediction

HUMAN_PREFIX = "human:"


class ChallengeError(ValueError):
    pass


def challenge(conn: Connection, user: dict, model_prediction_id: str, *, predicted_value: float | None,
              predicted_prob: float | None, rationale: str) -> dict:
    p = conn.execute(text("""
        select p.*, (e.id is not null) evaluated,
               (select value::date from ss.org_settings where key='sim_as_of') sim_as_of
        from ss.predictions p left join ss.prediction_evaluations e on e.prediction_id = p.id
        where p.id = cast(:i as uuid)"""), {"i": model_prediction_id}).mappings().first()
    if not p:
        raise ChallengeError("Unknown prediction.")
    if p["model_version"].startswith(HUMAN_PREFIX):
        raise ChallengeError("Challenge the model forecast, not another person's forecast.")
    if p["origin"] != "live" or p["evaluated"] or p["target_start"] <= p["sim_as_of"]:
        raise ChallengeError("Only open live forecasts whose target period has not started can be challenged.")
    mv = f"{HUMAN_PREFIX}{user['email']}"
    dup = conn.execute(text("""select 1 from ss.predictions where model_version = :mv and domain = :d and entity_id = :e
                               and target_start = :s and target_end = :t"""),
                       {"mv": mv, "d": p["domain"], "e": p["entity_id"], "s": p["target_start"], "t": p["target_end"]}).first()
    if dup:
        raise ChallengeError("You have already recorded a forecast for this target.")
    if p["domain"] in ("demand", "revenue"):
        if predicted_value is None or not (0 <= predicted_value <= 1_000_000_000):
            raise ChallengeError("Demand and revenue challenges need predicted_value (units or INR, ≥ 0).")
        predicted_prob = None
    else:
        if predicted_prob is None or not (0 <= predicted_prob <= 1):
            raise ChallengeError("Probability challenges need predicted_prob between 0 and 1.")
        if p["domain"] == "stockout":
            predicted_value = None
        elif predicted_value is not None and not (0 <= predicted_value <= 365):
            raise ChallengeError("predicted_value (expected delay days) must be 0–365.")
    evidence = [
        {"table": "predictions", "id": str(p["id"]), "label": "challenges model forecast", "value": p["model_version"]},
        {"table": "app_users", "id": user["id"], "label": "forecaster", "value": user["display_name"]},
        {"table": "human_rationale", "label": "rationale", "value": rationale[:500]},
    ]
    return record_prediction(
        conn, domain=p["domain"], entity_type=p["entity_type"], entity_id=p["entity_id"], origin="live",
        issued_as_of=p["issued_as_of"], data_cutoff=p["data_cutoff"], target_start=p["target_start"],
        target_end=p["target_end"], model_version=mv, predicted_value=predicted_value, predicted_prob=predicted_prob,
        baselines=p["baselines"] if isinstance(p["baselines"], dict) else json.loads(p["baselines"]),
        evidence=evidence)
