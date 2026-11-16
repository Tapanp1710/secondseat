"""A setting that fails validation must not echo its value: the startup error goes to logs and terminals."""
import traceback

import pytest
from pydantic import ValidationError

from secondseat.config import Settings

URL_SECRET = "Pw-not-for-logs-7Q"
SHORT_SECRET = "short-secret-9Z"


def test_invalid_settings_error_does_not_contain_secret_values(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"postgresql://ss_api:{URL_SECRET}@db.example:5432/postgres")
    monkeypatch.setenv("JWT_SECRET", SHORT_SECRET)            # below min_length=32: fails validation
    monkeypatch.setenv("LIVE_STT_THREADS", f"x{URL_SECRET}")  # not an int: fails validation
    with pytest.raises(ValidationError) as e:
        Settings()  # type: ignore[call-arg]
    # What reaches a terminal or a log: the formatted exception (as an uncaught startup error prints it).
    text = "".join(traceback.format_exception(e.value)) + repr(e.value)
    assert "JWT_SECRET" in text and "LIVE_STT_THREADS" in text  # the failing fields are still named
    assert SHORT_SECRET not in text
    assert URL_SECRET not in text
