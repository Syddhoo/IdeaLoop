"""Settings loaded from environment / .env (model name, DB path, data files)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
USERS_FILE = DATA_DIR / "users.json"
ASSIGNMENTS_FILE = DATA_DIR / "reviewer_assignments.json"
SAMPLE_IDEAS_FILE = DATA_DIR / "sample_ideas.json"

_db = Path(os.getenv("DATABASE_PATH", "data/idealoop.db"))
DATABASE_PATH = _db if _db.is_absolute() else ROOT / _db

APP_NAME = "IdeaLoop"
LOGO_PATH = ROOT / "assets" / "idealoop_logo.png"   # mark + wordmark
LOGO_MARK_PATH = ROOT / "assets" / "idealoop_mark.png"  # mark only (tab icon, sidebar)

# --- AI ---------------------------------------------------------------------
# Which provider analyzes ideas: "gemini" or "claude". Change it here or in .env.
AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Backups tried in order when the main model is busy or out of free quota.
GEMINI_FALLBACK_MODELS = [
    m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash,gemini-3.5-flash-lite").split(",") if m.strip()
]

# Leave the key empty to use the sign-in stored by `ant auth login`.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "medium")  # low | medium | high
