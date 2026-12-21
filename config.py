"""Settings, read from .env."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED_USER_ID = int(os.getenv("ALLOWED_USER_ID", "0") or 0)

PROVIDER = os.getenv("AI_PROVIDER", "gemini").lower()            # gemini | claude
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
# Tried in order when the main model is overloaded ("high demand") or not available on your key
GEMINI_FALLBACKS = [m.strip() for m in os.getenv(
    "GEMINI_FALLBACKS", "gemini-3.5-flash-lite,gemini-flash-lite-latest").split(",") if m.strip()]
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

# Public https address of webapp/index.html (e.g. GitHub Pages). Empty = text-only /workout.
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Hong_Kong"))
KCAL = int(os.getenv("KCAL_TARGET", "2000"))
PROTEIN = int(os.getenv("PROTEIN_TARGET", "100"))
REMINDER = os.getenv("REMINDER_TIME", "21:30")    # empty = off
GOAL_DATE = os.getenv("GOAL_DATE", "").strip() or "not set"


# Personal details for the coach (height, goals, usual meals...). Kept out of git.
_profile_path = os.getenv("PROFILE_PATH", "profile.txt")
PROFILE = (open(_profile_path, encoding="utf-8").read().strip() if os.path.exists(_profile_path)
           else "No profile given. Ask for height, weight and goals if they matter for an answer.")


def today():
    return datetime.now(TZ).date().isoformat()
