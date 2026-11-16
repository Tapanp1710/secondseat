"""The environment templates and scripts/env_check.py stay in step with the API's Settings, and never leak secrets."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import env_check  # noqa: E402

NAMES = [a for a, *_ in env_check.settings_fields()]
KEYS = re.compile(r"^([A-Z][A-Z0-9_]+)=", re.M)


def _keys(path: Path) -> set[str]:
    return set(KEYS.findall(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("name", [".env.example", ".env.production.example"])
def test_every_setting_is_in_the_template(name):
    missing = sorted(set(NAMES) - _keys(ROOT / name))
    assert not missing, f"{name} lacks {missing}"


def test_templates_contain_no_unknown_variables():
    tooling = {"MIGRATE_DATABASE_URL", "SEED_DATABASE_URL", "DEMO_USER_PASSWORD"}
    for name in (".env.example", ".env.production.example"):
        extra = sorted(_keys(ROOT / name) - set(NAMES) - tooling)
        assert not extra, f"{name} has variables no code reads: {extra}"
    assert _keys(ROOT / "apps/sunday/.env.local.example") == {"API_ORIGIN"}


def test_templates_carry_no_secret_values():
    for name in (".env.example", ".env.production.example", "apps/sunday/.env.local.example"):
        for k, v in re.findall(r"^([A-Z0-9_]+)=(.*)$", (ROOT / name).read_text(encoding="utf-8"), re.M):
            if env_check.is_secret(k) and "DATABASE_URL" not in k:
                assert v.strip() == "", f"{name}: {k} must be blank in a template"


def test_env_files_are_ignored_and_templates_are_not():
    def ignored(p):
        return subprocess.run(["git", "check-ignore", "-q", p], cwd=ROOT).returncode == 0
    assert ignored(".env") and ignored(".env.production") and ignored("apps/sunday/.env.local")
    assert not ignored(".env.example") and not ignored(".env.production.example") and not ignored("apps/sunday/.env.local.example")


SECRET = "sk_live_" + "Q" * 40


def _env(**over):
    base = {"DATABASE_URL": "postgresql://ss_api:pw-not-shown@db.example.com:6543/postgres", "JWT_SECRET": "j" * 40,
            "APP_ENV": "production", "COOKIE_SECURE": "true", "ALLOWED_ORIGINS": "https://sunday.example.com",
            "LIVE_STT_PROVIDER": "sarvam", "SARVAM_API_KEY": SECRET, "SUNDAY_CRON_TOKEN": "t" * 30,
            "SUNDAY_LLM_PROVIDER": "anthropic", "SUNDAY_LLM_API_KEY": SECRET}
    base.update(over)
    return base


def test_ready_production_configuration_passes_and_prints_no_secret(capsys, monkeypatch):
    rows, problems, services = env_check.check(_env(), production=True)
    assert problems == []
    text = repr(rows) + repr(services)
    assert SECRET not in text and "pw-not-shown" not in text and "j" * 40 not in text
    assert dict(services)["Speech-to-text"].startswith("ready: Sarvam")
    f = Path(env_check.__file__).parent / "_tmp_env_check.env"
    try:
        f.write_text("\n".join(f"{k}={v}" for k, v in _env().items()), encoding="utf-8")
        for k in list(_env()):
            monkeypatch.delenv(k, raising=False)
        assert env_check.main(["--env-file", str(f), "--production"]) == 0
    finally:
        f.unlink(missing_ok=True)
    out = capsys.readouterr().out
    assert SECRET not in out and "pw-not-shown" not in out


def test_missing_and_invalid_values_are_reported():
    _r, problems, services = env_check.check(_env(SARVAM_API_KEY="", JWT_SECRET="", SUNDAY_WORKER_MODE="sometimes",
                                                    COOKIE_SECURE="false", ALLOWED_ORIGINS="http://x"), production=True)
    joined = " | ".join(problems)
    for needle in ("JWT_SECRET is required", "SARVAM_API_KEY is required", "sunday_worker_mode", "COOKIE_SECURE", "ALLOWED_ORIGINS"):
        assert needle.lower() in joined.lower(), needle
    assert "BLOCKED" in dict(services)["Speech-to-text"]


def test_dev_fixture_and_local_database_refused_in_production():
    _r, problems, services = env_check.check(_env(LIVE_STT_PROVIDER="dev_fixture",
                                                    DATABASE_URL="postgresql://ss_api:x@127.0.0.1:54330/postgres"), production=True)
    assert any("dev_fixture" in p for p in problems) and any("local host" in p for p in problems)
    assert dict(services)["Speech-to-text"].startswith("DEMO MODE")


def test_llm_and_cron_states():
    _r, _p, s = env_check.check(_env(SUNDAY_LLM_PROVIDER="none", SUNDAY_CRON_TOKEN=""), production=False)
    s = dict(s)
    assert s["LLM (Sunday)"].startswith("deterministic") and s["Scheduled jobs endpoint"].startswith("disabled")
    _r, _p, s = env_check.check(_env(SUNDAY_LLM_PROVIDER="openai_compatible", SUNDAY_LLM_BASE_URL=""), production=False)
    assert "BLOCKED" in dict(s)["LLM (Sunday)"]


def test_blank_values_mean_unset_for_the_api(monkeypatch):
    from secondseat.config import Settings
    monkeypatch.setenv("SUNDAY_CRON_TOKEN", "")
    monkeypatch.setenv("SARVAM_NUM_SPEAKERS", "")
    s = Settings()  # type: ignore[call-arg]
    assert s.sunday_cron_token is None and s.sarvam_num_speakers is None
