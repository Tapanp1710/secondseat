"""Integration fixes found while merging the H2 workstreams.

A stored job error (sd.jobs.last_error, action errors) must not carry a database error's own message: Postgres quotes the
offending value ("invalid input syntax for type integer: "<transcript>""), and the engine's hide_parameters cannot hide
that. jobs.sanitise keeps only the exception type and SQLSTATE for database errors."""
import os

import psycopg
import pytest
from sqlalchemy import create_engine, text

from secondseat.sunday.jobs import sanitise

TRANSCRIPT = "do kilo pyaaz assi rupaye customer Meera phone 98480 22334"


def _url() -> str:
    return os.environ["DATABASE_URL"]


def _reachable() -> bool:
    try:
        with psycopg.connect(_url(), connect_timeout=3):
            return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _reachable(), reason="database not reachable")


@needs_db
def test_driver_error_quoting_a_transcript_is_stored_as_type_and_sqlstate_only():
    with psycopg.connect(_url()) as c, pytest.raises(psycopg.Error) as e:
        c.execute("select %s::integer", (TRANSCRIPT,))
    assert "pyaaz" in str(e.value)  # Postgres itself quotes the value
    out = sanitise(e.value)
    assert "pyaaz" not in out and "98480" not in out and "Meera" not in out
    assert "InvalidTextRepresentation" in out and "22P02" in out


@needs_db
def test_sqlalchemy_error_with_parameters_is_stored_without_message_or_parameters():
    eng = create_engine(_url().replace("postgresql://", "postgresql+psycopg://", 1))  # parameters NOT hidden
    try:
        with eng.connect() as c, pytest.raises(Exception) as e:
            c.execute(text("select cast(:t as integer)"), {"t": TRANSCRIPT})
    finally:
        eng.dispose()
    assert "pyaaz" in str(e.value)
    out = sanitise(e.value)
    assert "pyaaz" not in out and "[parameters" not in out and "[SQL" not in out
    assert "DataError" in out and "22P02" in out


def test_non_database_errors_keep_their_redacted_first_line():
    out = sanitise(RuntimeError("report builder failed: password=hunter2 for day 2026-11-15"))
    assert out.startswith("RuntimeError: report builder failed") and "hunter2" not in out
