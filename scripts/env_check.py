"""Sunday environment check. Reports what is configured, ready, in demo mode or blocked, without printing any secret.

    python scripts/env_check.py                      # check the current process environment
    python scripts/env_check.py --env-file .env      # check a file (KEY=VALUE lines) layered over the environment
    python scripts/env_check.py --production         # also apply production rules (exit 1 on any problem)
    npm run env:check  (in apps/sunday; runs this script with --env-file ../../.env)

The variable list comes from the API's Settings class (apps/api/secondseat/config.py), so a new setting can never be
missed here; this file only adds a section, whether it is a secret, and the readiness rules for each service.
Exit code: 0 = no required variable missing and no invalid value; 1 = problems found (listed). Secret values are never
printed, not even partially: a secret is reported only as "set" or "missing".
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

SECRET_SUFFIXES = ("_KEY", "_SECRET", "_TOKEN", "_PASSWORD", "DATABASE_URL")
SECTIONS = [
    ("Application", ("APP_ENV", "ALLOWED_ORIGINS", "COOKIE_SECURE", "SESSION_HOURS", "RATE_LIMIT", "LOGIN_RATE")),
    ("Database", ("DATABASE_",)),
    ("Authentication", ("JWT_",)),
    ("Speech and audio", ("LIVE_", "SARVAM_", "STT_", "TTS_")),
    ("LLM", ("SUNDAY_LLM_", "SUNDAY_ASK", "LLM_", "XAI_", "GEMINI_", "LOCAL_LLM_")),
    ("Background processing", ("SUNDAY_WORKER", "SUNDAY_JOB", "SUNDAY_CRON", "SUNDAY_SCAN", "SUNDAY_MEMORY", "SUNDAY_DAILY",
                               "SUNDAY_PROPOSAL", "ALERT_")),
]
FRONTEND = {"API_ORIGIN": "Sunday web (Vercel): server-side rewrite target for /api/* (the API's public https URL)."}


def is_secret(name: str) -> bool:
    return name.endswith(SECRET_SUFFIXES)


def section_of(name: str) -> str:
    for title, prefixes in SECTIONS:
        if any(name.startswith(p) for p in prefixes):
            return title
    return "Other"


def settings_fields():
    from secondseat.config import Settings
    out = []
    for fname, f in Settings.model_fields.items():
        out.append((f.alias or fname.upper(), fname, f.is_required(), f.default))
    return out


def load_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        env[k.strip()] = v
    return env


def check(env: dict[str, str], production: bool) -> tuple[list[tuple[str, str, str]], list[str], list[tuple[str, str]]]:
    """Returns (variable rows [(section, name, state)], problems, services [(name, status)]). Never includes secret values."""
    problems: list[str] = []
    rows = []
    for alias, _f, required, default in settings_fields():
        val = env.get(alias)
        present = val is not None and val != ""
        if is_secret(alias):
            state = "set" if present else ("MISSING (required)" if required else "not set")
        else:
            state = (f"= {val}" if present else (f"default ({default})" if default not in (None, "") else "not set")) \
                if not required else (f"= {val}" if present else "MISSING (required)")
        if required and not present:
            problems.append(f"{alias} is required.")
        rows.append((section_of(alias), alias, state))

    # validate the whole configuration exactly as the API would load it (types, ranges, patterns), without printing values
    settings = None
    saved = dict(os.environ)
    try:
        os.environ.clear()
        os.environ.update({k: v for k, v in env.items() if v != ""})
        from secondseat.config import Settings
        from pydantic import ValidationError
        try:
            settings = Settings()  # type: ignore[call-arg]
        except ValidationError as e:
            for err in e.errors():
                loc = ".".join(str(x) for x in err["loc"])
                if err.get("type") == "missing":
                    continue  # already reported
                problems.append(f"{loc}: {err['msg']} (value not shown)")
    finally:
        os.environ.clear()
        os.environ.update(saved)

    services: list[tuple[str, str]] = []
    g = lambda k: env.get(k) or ""  # noqa: E731
    # Database
    db = g("DATABASE_URL")
    if not db:
        services.append(("Database", "BLOCKED: DATABASE_URL missing"))
    else:
        host = urlparse(db.replace("postgresql+psycopg", "postgresql")).hostname or ""
        local = host in ("localhost", "127.0.0.1", "::1")
        services.append(("Database", f"configured ({'local' if local else 'hosted'} host; role {urlparse(db).username or '?'})"))
        if production and local:
            problems.append("DATABASE_URL points at a local host in production.")
        if (urlparse(db).username or "").split(".")[0] not in ("ss_api", ""):
            problems.append("DATABASE_URL should use the ss_api role (never the owner).")
    # Auth
    jwt = g("JWT_SECRET")
    services.append(("Authentication", "ready" if len(jwt) >= 32 else "BLOCKED: JWT_SECRET missing or shorter than 32 characters"))
    # Speech
    stt = (g("LIVE_STT_PROVIDER") or "none").lower()
    if stt == "sarvam":
        services.append(("Speech-to-text", "ready: Sarvam (live provider; NOT verified until a real call succeeds)" if g("SARVAM_API_KEY")
                         else "BLOCKED: LIVE_STT_PROVIDER=sarvam but SARVAM_API_KEY is missing (live audio refused)"))
        if not g("SARVAM_API_KEY"):
            problems.append("SARVAM_API_KEY is required when LIVE_STT_PROVIDER=sarvam.")
    elif stt == "faster_whisper":
        services.append(("Speech-to-text", "local Whisper (English only; needs requirements-stt.txt and enough CPU)"))
    elif stt == "dev_fixture":
        services.append(("Speech-to-text", "DEMO MODE: development adapter (scripted lines, no recognition)"))
        if production or g("APP_ENV") == "production":
            problems.append("LIVE_STT_PROVIDER=dev_fixture is refused in production.")
    else:
        services.append(("Speech-to-text", "off (live audio refused; typed input and uploads of transcripts only)"))
    if g("SARVAM_API_KEY") and stt != "sarvam":
        services.append(("Sarvam", "key set but not selected (set LIVE_STT_PROVIDER=sarvam to use it)"))
    # LLM
    prov = (g("SUNDAY_LLM_PROVIDER") or "").lower()
    if prov in ("", "none"):
        services.append(("LLM (Sunday)", "deterministic mode (no LLM; answers computed from records)"))
    else:
        need_key = prov in ("openai_compatible", "anthropic", "xai", "gemini")
        has_key = bool(g("SUNDAY_LLM_API_KEY") or (prov == "xai" and g("XAI_API_KEY")) or (prov == "gemini" and g("GEMINI_API_KEY")))
        need_url = prov in ("openai_compatible", "local")
        has_url = bool(g("SUNDAY_LLM_BASE_URL") or (prov == "local" and g("LOCAL_LLM_BASE_URL")))
        if (need_key and not has_key) or (need_url and not has_url):
            missing = [x for x, bad in (("SUNDAY_LLM_API_KEY", need_key and not has_key), ("SUNDAY_LLM_BASE_URL", need_url and not has_url)) if bad]
            services.append(("LLM (Sunday)", f"BLOCKED: provider {prov} needs {', '.join(missing)}; falls back to deterministic answers"))
        else:
            services.append(("LLM (Sunday)", f"configured: {prov} (not verified until a real call succeeds)"))
        if g("SUNDAY_LLM_FALLBACK_PROVIDER"):
            services.append(("LLM fallback", f"configured: {g('SUNDAY_LLM_FALLBACK_PROVIDER')}"))
    # Worker + scheduler
    mode = (g("SUNDAY_WORKER_MODE") or "inline").lower()
    services.append(("Background worker", {"inline": "inline (runs inside the API process)",
                                            "external": "external (run `python -m secondseat.sunday.worker` as its own service)",
                                            "off": "off (jobs run only when the cron endpoint is called)"}.get(mode, f"invalid: {mode}")))
    tok = g("SUNDAY_CRON_TOKEN")
    services.append(("Scheduled jobs endpoint", "enabled (token set)" if len(tok) >= 24 else
                     "disabled (SUNDAY_CRON_TOKEN unset; a sleeping free instance will not run scheduled jobs on its own)"))
    if mode == "off" and len(tok) < 24:
        problems.append("SUNDAY_WORKER_MODE=off with no SUNDAY_CRON_TOKEN: background jobs would never run.")
    # Production rules
    if production:
        if g("APP_ENV") != "production":
            problems.append("APP_ENV must be production.")
        if g("COOKIE_SECURE").lower() not in ("true", "1"):
            problems.append("COOKIE_SECURE must be true in production.")
        origins = [o.strip() for o in g("ALLOWED_ORIGINS").split(",") if o.strip()]
        if not origins or any(not o.startswith("https://") for o in origins):
            problems.append("ALLOWED_ORIGINS must list the https web origin(s) in production.")
        if len(tok) < 24:
            problems.append("SUNDAY_CRON_TOKEN (>= 24 chars) is needed in production so scheduled jobs run on a sleeping instance.")
    return rows, problems, services


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env-file", type=Path)
    ap.add_argument("--production", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="services and problems only")
    a = ap.parse_args(argv)
    env = dict(os.environ)
    if a.env_file:
        if not a.env_file.exists():
            print(f"{a.env_file} not found. Copy .env.example to .env and fill it in.", file=sys.stderr)
            return 1
        env.update(load_file(a.env_file))
    rows, problems, services = check(env, a.production)
    if not a.quiet:
        cur = None
        for sec, name, state in sorted(rows, key=lambda r: ([s for s, _ in SECTIONS] + ["Other"]).index(r[0])):
            if sec != cur:
                print(f"\n[{sec}]")
                cur = sec
            print(f"  {name:32} {state}")
        print("\n[Sunday web (apps/sunday, set in Vercel)]")
        for k, why in FRONTEND.items():
            print(f"  {k:32} {'= ' + env[k] if env.get(k) else 'not set here'}  ({why})")
    print("\nServices")
    for name, status in services:
        print(f"  {name:26} {status}")
    if problems:
        print("\nProblems")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nNo problems found." + ("" if a.production else " (Run with --production to apply production rules.)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
