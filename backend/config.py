"""Settings, read once from environment variables (and .env if present). Never log these values."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv() -> None:
    f = ROOT / ".env"
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


class Settings:
    env = os.environ.get("WARMIND_ENV", "dev")  # "dev" shows /docs; anything else hides it
    db_path = Path(os.environ.get("WARMIND_DB", ROOT / "data" / "warmind.db"))
    cors_origins = _list("WARMIND_CORS", "http://localhost:3000,http://127.0.0.1:3000")
    api_key = os.environ.get("WARMIND_API_KEY", "")  # if set, required on every write endpoint
    event_delay = float(os.environ.get("WARMIND_EVENT_DELAY", "0.8"))  # pacing of agent messages
    coc_token = os.environ.get("COC_API_TOKEN", "")
    coc_base = os.environ.get("COC_API_BASE", "https://cocproxy.royaleapi.dev/v1").rstrip("/")
    coc_fake = os.environ.get("COC_FAKE", "0") == "1"  # use data/fixtures instead of the real API


settings = Settings()
