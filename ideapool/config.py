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

_db = Path(os.getenv("DATABASE_PATH", "data/ideapool.db"))
DATABASE_PATH = _db if _db.is_absolute() else ROOT / _db

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
