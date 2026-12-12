"""Env config. Loads repo-root .env. Never print values; `python -m backend.config` prints set/missing only."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "backend" / "data"
MEDIA_DIR = DATA_DIR / "media"
ASSETS_DIR = ROOT / "assets"
DB_PATH = Path(os.environ.get("HNN_DB_PATH") or (DATA_DIR / "hnn.db"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
MEDIA_DIR.mkdir(parents=True, exist_ok=True)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default) or default


MODEL_EDITOR = env("MODEL_EDITOR", "claude-fable-5-2")
MODEL_FAST = env("MODEL_FAST", "claude-sonnet-5-5")

ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
FAL_KEY = env("FAL_KEY")
FIRECRAWL_API_KEY = env("FIRECRAWL_API_KEY")

POLYAI_BASE_URL = env("POLYAI_BASE_URL", "https://api.uk-1.platform.polyai.app").rstrip("/")
POLYAI_CONVERSATIONS_BASE_URL = env("POLYAI_CONVERSATIONS_BASE_URL", "https://api.uk.poly.ai").rstrip("/")
POLYAI_AUTH_TOKEN = env("POLYAI_AUTH_TOKEN")
POLYAI_API_KEY = env("POLYAI_API_KEY")
POLYAI_AGENT_ID = env("POLYAI_AGENT_ID")
POLYAI_INBOUND_NUMBER = env("POLYAI_INBOUND_NUMBER")  # call-in backup: the number people dial to reach the agent

TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = env("TWILIO_FROM_NUMBER")

DEMO_PHONE_NUMBER = env("DEMO_PHONE_NUMBER")
EVENT_URL = env("EVENT_URL")
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL").rstrip("/")
TURINGDB_HOST = env("TURINGDB_HOST", "localhost")
TURINGDB_PORT = int(env("TURINGDB_PORT", "6666"))
# Set HNN_AUTO_INTERVIEW=1 to let the Reporter start interviews on its own (default: a human clicks).
AUTO_INTERVIEW = env("HNN_AUTO_INTERVIEW") == "1"

DEFAULT_OBJECTIVE = (
    "Cover Orchestra today. Find the most interesting projects, interview founders, investigate surprises, "
    "produce a funny evening bulletin. Never publish unsupported claims."
)

_KEYS = [
    "ANTHROPIC_API_KEY", "MODEL_EDITOR", "MODEL_FAST", "FAL_KEY", "FIRECRAWL_API_KEY",
    "POLYAI_BASE_URL", "POLYAI_CONVERSATIONS_BASE_URL", "POLYAI_AUTH_TOKEN", "POLYAI_API_KEY", "POLYAI_AGENT_ID", "POLYAI_INBOUND_NUMBER",
    "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "DEMO_PHONE_NUMBER", "EVENT_URL", "PUBLIC_BASE_URL",
]


def presence() -> dict:
    return {k: bool(os.environ.get(k)) for k in _KEYS}


if __name__ == "__main__":
    for k, ok in presence().items():
        print(f"{k:32s} {'set' if ok else 'MISSING'}")
