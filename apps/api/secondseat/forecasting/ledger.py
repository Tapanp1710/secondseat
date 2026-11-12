"""Append-only, hash-chained prediction ledger.

The database owns integrity: the BEFORE INSERT triggers assign ``seq``, ``prev_hash``,
``hash`` and ``recorded_at`` (any client-supplied values are overwritten), UPDATE /
DELETE / TRUNCATE are rejected, an evaluation is refused before its prediction's target
window has ended, and each prediction can be evaluated once. This module only inserts.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Connection

PREDICTION_FIELDS = (
    "id", "domain", "entity_type", "entity_id", "origin", "issued_as_of", "data_cutoff",
    "target_start", "target_end", "model_version", "predicted_value", "predicted_prob",
    "interval_low", "interval_high", "interval_level", "baselines", "evidence", "supersedes",
)
# Assigned by the database; silently dropped if a caller passes them.
DB_ASSIGNED = {"seq", "prev_hash", "hash", "recorded_at"}

_INSERT_PREDICTION = text("""
    insert into ss.predictions (id, domain, entity_type, entity_id, origin, issued_as_of, data_cutoff,
        target_start, target_end, model_version, predicted_value, predicted_prob, interval_low,
        interval_high, interval_level, baselines, evidence, supersedes,
        seq, prev_hash, hash, recorded_at)
    values (:id, :domain, :entity_type, :entity_id, :origin, :issued_as_of, :data_cutoff,
        :target_start, :target_end, :model_version, :predicted_value, :predicted_prob, :interval_low,
        :interval_high, :interval_level, cast(:baselines as jsonb), cast(:evidence as jsonb), :supersedes,
        0, '', '', now())""")
# seq/prev_hash/hash/recorded_at placeholders satisfy NOT NULL; the trigger replaces them.

_INSERT_EVALUATION = text("""
    insert into ss.prediction_evaluations (id, prediction_id, evaluator_version, actual_value,
        actual_outcome, metrics, observed_through, seq, prev_hash, hash, recorded_at)
    values (:id, :prediction_id, :evaluator_version, :actual_value, :actual_outcome,
        cast(:metrics as jsonb), :observed_through, 0, '', '', now())""")
_RETURNING = " returning id, seq, hash, prev_hash, recorded_at"
_INSERT_PREDICTION_RETURNING = text(_INSERT_PREDICTION.text + _RETURNING)
_INSERT_EVALUATION_RETURNING = text(_INSERT_EVALUATION.text + _RETURNING)


def _json_default(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    if hasattr(o, "item"):  # numpy scalar
        return o.item()
    raise TypeError(f"not JSON serialisable: {type(o)}")


def to_json(v) -> str:
    return json.dumps(v, default=_json_default, ensure_ascii=False, separators=(",", ":"))


def _num(v):
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    return float(v) if not isinstance(v, Decimal) else v


def _prediction_params(fields: dict) -> dict:
    unknown = set(fields) - set(PREDICTION_FIELDS) - DB_ASSIGNED
    if unknown:
        raise ValueError(f"unknown prediction fields: {sorted(unknown)}")
    p = {k: fields.get(k) for k in PREDICTION_FIELDS}
    p["id"] = str(p["id"] or uuid.uuid4())
    for k in ("predicted_value", "predicted_prob", "interval_low", "interval_high", "interval_level"):
        p[k] = _num(p[k])
    p["baselines"] = to_json(p["baselines"] if p["baselines"] is not None else {})
    p["evidence"] = to_json(p["evidence"] if p["evidence"] is not None else [])
    p["supersedes"] = str(p["supersedes"]) if p["supersedes"] else None
    p["entity_id"] = str(p["entity_id"])
    return p


def record_prediction(conn: Connection, **fields) -> dict:
    """Insert one prediction; returns {id, seq, hash, prev_hash, recorded_at}."""
    p = _prediction_params(fields)
    row = conn.execute(_INSERT_PREDICTION_RETURNING, p).mappings().one()
    return {"id": str(row["id"]), "seq": row["seq"], "hash": row["hash"],
            "prev_hash": row["prev_hash"], "recorded_at": row["recorded_at"]}


def record_predictions(conn: Connection, rows: list[dict]) -> list[str]:
    """Batch insert (executemany → pipelined by psycopg). Ids are generated client-side
    so no RETURNING is needed; returns the ids in input order."""
    if not rows:
        return []
    params = [_prediction_params(r) for r in rows]
    conn.execute(_INSERT_PREDICTION, params)
    return [p["id"] for p in params]


def _evaluation_params(prediction_id, evaluator_version, actual_value, actual_outcome, metrics,
                       observed_through, id=None) -> dict:
    return {"id": str(id or uuid.uuid4()), "prediction_id": str(prediction_id),
            "evaluator_version": evaluator_version, "actual_value": _num(actual_value),
            "actual_outcome": None if actual_outcome is None else bool(actual_outcome),
            "metrics": to_json(metrics), "observed_through": observed_through}


def record_evaluation(conn: Connection, prediction_id, *, evaluator_version: str, metrics: dict,
                      observed_through: date, actual_value=None, actual_outcome=None) -> dict:
    p = _evaluation_params(prediction_id, evaluator_version, actual_value, actual_outcome, metrics,
                           observed_through)
    row = conn.execute(_INSERT_EVALUATION_RETURNING, p).mappings().one()
    return {"id": str(row["id"]), "seq": row["seq"], "hash": row["hash"],
            "prev_hash": row["prev_hash"], "recorded_at": row["recorded_at"]}


def record_evaluations(conn: Connection, rows: list[dict]) -> int:
    """Batch insert of dicts with the keyword arguments of :func:`record_evaluation`."""
    if not rows:
        return 0
    conn.execute(_INSERT_EVALUATION, [_evaluation_params(**r) for r in rows])
    return len(rows)


def verify(conn: Connection) -> dict:
    """Recompute every hash and link via ss.verify_ledger(); zero problems = intact chain."""
    problems = [dict(r) for r in conn.execute(text("select ledger, seq, problem from ss.verify_ledger()")).mappings()]
    counts = conn.execute(text(
        "select (select count(*) from ss.predictions), (select count(*) from ss.prediction_evaluations)")).one()
    return {"verified": not problems, "problems": problems, "predictions": int(counts[0]),
            "evaluations": int(counts[1]), "verified_at": datetime.now(timezone.utc).isoformat()}
