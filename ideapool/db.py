"""SQLite access layer: schema, seeding, and CRUD for ideas, comments and status history."""
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from ideapool import config
from ideapool.models import IdeaInput, Status

DATABASE_PATH = config.DATABASE_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    department      TEXT NOT NULL,
    description     TEXT NOT NULL,
    expected_impact TEXT NOT NULL,
    submitter       TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'Submitted',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ideas_submitter ON ideas (submitter);

CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id    TEXT NOT NULL REFERENCES ideas (id) ON DELETE CASCADE,
    author     TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_idea ON comments (idea_id);

CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id     TEXT NOT NULL REFERENCES ideas (id) ON DELETE CASCADE,
    from_status TEXT,
    to_status   TEXT NOT NULL,
    changed_by  TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_idea ON status_history (idea_id);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(seed: bool = True) -> None:
    """Create tables; load the sample ideas if the database is empty."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        if seed and conn.execute("SELECT COUNT(*) FROM ideas").fetchone()[0] == 0:
            ideas = json.loads(config.SAMPLE_IDEAS_FILE.read_text(encoding="utf-8"))
            for raw in ideas:
                data = IdeaInput(**{k: raw[k] for k in IdeaInput.model_fields})
                _insert_idea(conn, raw["id"], data, raw["submitter"])


def _insert_idea(conn: sqlite3.Connection, idea_id: str, data: IdeaInput, submitter: str) -> None:
    ts = _now()
    conn.execute(
        "INSERT INTO ideas (id, title, department, description, expected_impact, submitter,"
        " status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (idea_id, data.title, data.department, data.description, data.expected_impact,
         submitter, Status.SUBMITTED, ts, ts),
    )
    conn.execute(
        "INSERT INTO status_history (idea_id, from_status, to_status, changed_by, created_at)"
        " VALUES (?, NULL, ?, ?, ?)",
        (idea_id, Status.SUBMITTED, submitter, ts),
    )


def create_idea(submitter: str, data: IdeaInput) -> str:
    """Insert a new idea with the next IDEA-### id and return that id."""
    with get_conn() as conn:
        last = conn.execute(
            "SELECT COALESCE(MAX(CAST(SUBSTR(id, 6) AS INTEGER)), 0) FROM ideas"
            " WHERE id LIKE 'IDEA-%'"
        ).fetchone()[0]
        idea_id = f"IDEA-{last + 1:03d}"
        _insert_idea(conn, idea_id, data, submitter)
    return idea_id


def list_ideas(submitters: list[str]) -> list[dict]:
    """Ideas by any of the given submitters (case-insensitive), newest first."""
    if not submitters:
        return []
    marks = ",".join("?" * len(submitters))
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT i.*,
                       (SELECT COUNT(*) FROM comments c WHERE c.idea_id = i.id) AS comment_count
                FROM ideas i
                WHERE LOWER(i.submitter) IN ({marks})
                ORDER BY i.created_at DESC, i.id DESC""",
            [s.lower() for s in submitters],
        ).fetchall()
    return [dict(r) for r in rows]


def get_idea(idea_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM ideas WHERE id = ?", (idea_id,)).fetchone()
    return dict(row) if row else None


def list_comments(idea_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM comments WHERE idea_id = ? ORDER BY created_at, id", (idea_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def add_comment(idea_id: str, author: str, body: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO comments (idea_id, author, body, created_at) VALUES (?, ?, ?, ?)",
            (idea_id, author, body.strip(), _now()),
        )


def update_status(idea_id: str, new_status: Status, changed_by: str) -> bool:
    """Move an idea to a new status and record it. Returns False if nothing changed."""
    new_status = Status(new_status)
    with get_conn() as conn:
        row = conn.execute("SELECT status FROM ideas WHERE id = ?", (idea_id,)).fetchone()
        if row is None:
            raise ValueError(f"Unknown idea {idea_id}")
        if row["status"] == new_status:
            return False
        ts = _now()
        conn.execute(
            "UPDATE ideas SET status = ?, updated_at = ? WHERE id = ?", (new_status, ts, idea_id)
        )
        conn.execute(
            "INSERT INTO status_history (idea_id, from_status, to_status, changed_by, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (idea_id, row["status"], new_status, changed_by, ts),
        )
    return True


def list_status_history(idea_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM status_history WHERE idea_id = ? ORDER BY created_at, id", (idea_id,)
        ).fetchall()
    return [dict(r) for r in rows]
