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

-- Latest AI analysis per idea (evaluation, suggestions, duplicates) as JSON.
CREATE TABLE IF NOT EXISTS ai_analyses (
    idea_id        TEXT PRIMARY KEY REFERENCES ideas (id) ON DELETE CASCADE,
    provider       TEXT NOT NULL,
    model          TEXT NOT NULL,
    overall_score  REAL NOT NULL,
    recommendation TEXT NOT NULL,
    result_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

-- Earlier versions of an idea's description, saved when the submitter revises it.
CREATE TABLE IF NOT EXISTS idea_revisions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id           TEXT NOT NULL REFERENCES ideas (id) ON DELETE CASCADE,
    old_description   TEXT NOT NULL,
    previous_ai_score REAL,
    edited_by         TEXT NOT NULL,
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_revisions_idea ON idea_revisions (idea_id);

-- AI-generated delivery milestones of an approved idea, in order. Regenerating replaces them.
CREATE TABLE IF NOT EXISTS idea_milestones (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id     TEXT NOT NULL REFERENCES ideas (id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    title       TEXT NOT NULL,
    description TEXT NOT NULL,
    done_when   TEXT NOT NULL,
    duration    TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'Not started',
    status_by   TEXT,
    status_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_milestones_idea ON idea_milestones (idea_id, position);

-- Reviewer-made groups of related ideas. Groups are never deleted: ungrouping sets
-- dissolved_at, so their discussion is kept as read-only history.
CREATE TABLE IF NOT EXISTS idea_groups (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    created_by   TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    dissolved_at TEXT,
    dissolved_by TEXT
);

-- Membership history. A row with removed_at NULL is an active membership; an idea can
-- have only one active membership (one group per idea).
CREATE TABLE IF NOT EXISTS group_memberships (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id   INTEGER NOT NULL REFERENCES idea_groups (id),
    idea_id    TEXT NOT NULL REFERENCES ideas (id),
    added_by   TEXT NOT NULL,
    added_at   TEXT NOT NULL,
    removed_at TEXT,
    removed_by TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_group_per_idea
    ON group_memberships (idea_id) WHERE removed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_memberships_group ON group_memberships (group_id);

-- Discussion shared by a group's reviewer and submitters.
CREATE TABLE IF NOT EXISTS group_comments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id     INTEGER NOT NULL REFERENCES idea_groups (id),
    author       TEXT NOT NULL,
    body         TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_group_comments_group ON group_comments (group_id);

-- Latest AI summary of a group. `signature` records which idea texts it was made from,
-- so the app can tell when the group changed and the summary must be refreshed.
CREATE TABLE IF NOT EXISTS group_summaries (
    group_id    INTEGER PRIMARY KEY REFERENCES idea_groups (id) ON DELETE CASCADE,
    signature   TEXT NOT NULL,
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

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
        _migrate(conn)
        if seed and conn.execute("SELECT COUNT(*) FROM ideas").fetchone()[0] == 0:
            ideas = json.loads(config.SAMPLE_IDEAS_FILE.read_text(encoding="utf-8"))
            for raw in ideas:
                data = IdeaInput(**{k: raw[k] for k in IdeaInput.model_fields})
                _insert_idea(conn, raw["id"], data, raw["submitter"])


def _migrate(conn: sqlite3.Connection) -> None:
    """Upgrade databases created by earlier versions of the app."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(idea_groups)")}
    for col in ("dissolved_at", "dissolved_by"):
        if col not in cols:
            conn.execute(f"ALTER TABLE idea_groups ADD COLUMN {col} TEXT")
    ms_cols = {r["name"] for r in conn.execute("PRAGMA table_info(idea_milestones)")}
    if "status" not in ms_cols:
        conn.execute("ALTER TABLE idea_milestones ADD COLUMN status TEXT NOT NULL DEFAULT 'Not started'")
    for col in ("status_by", "status_at"):
        if col not in ms_cols:
            conn.execute(f"ALTER TABLE idea_milestones ADD COLUMN {col} TEXT")
    # Old one-row-per-idea membership table -> membership history.
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'idea_group_members'"
    ).fetchone():
        conn.execute(
            "INSERT INTO group_memberships (group_id, idea_id, added_by, added_at)"
            " SELECT group_id, idea_id, added_by, added_at FROM idea_group_members"
        )
        conn.execute("DROP TABLE idea_group_members")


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
                       (SELECT COUNT(*) FROM comments c WHERE c.idea_id = i.id) AS comment_count,
                       (SELECT COUNT(*) FROM idea_revisions r WHERE r.idea_id = i.id) AS revision_count,
                       a.overall_score AS ai_score,
                       a.recommendation AS ai_recommendation
                FROM ideas i
                LEFT JOIN ai_analyses a ON a.idea_id = i.id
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


class StatusLockedError(ValueError):
    """The idea's status can no longer be changed (it is Approved)."""


def update_status(idea_id: str, new_status: Status, changed_by: str) -> bool:
    """Move an idea to a new status and record it. Returns False if nothing changed.
    Approved is final: raises StatusLockedError for any change away from it."""
    new_status = Status(new_status)
    with get_conn() as conn:
        row = conn.execute("SELECT status FROM ideas WHERE id = ?", (idea_id,)).fetchone()
        if row is None:
            raise ValueError(f"Unknown idea {idea_id}")
        if row["status"] == new_status:
            return False
        if row["status"] == Status.APPROVED:
            raise StatusLockedError(f"{idea_id} is approved; its status can no longer be changed.")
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


def revise_idea(idea_id: str, submitter: str, new_description: str) -> bool:
    """Submitter edits the description of an idea in Needs Revision and resubmits it.

    Saves the old description (and its AI score) as a revision, moves the idea back to
    Submitted, and deletes the now-outdated AI analysis. Returns False if the idea is not
    this submitter's or is no longer in Needs Revision (e.g. a stale page).
    """
    new_description = new_description.strip()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT i.description, i.status, i.submitter, a.overall_score FROM ideas i"
            " LEFT JOIN ai_analyses a ON a.idea_id = i.id WHERE i.id = ?",
            (idea_id,),
        ).fetchone()
        if (row is None or row["status"] != Status.NEEDS_REVISION
                or row["submitter"].lower() != submitter.lower()):
            return False
        ts = _now()
        conn.execute(
            "INSERT INTO idea_revisions (idea_id, old_description, previous_ai_score, edited_by, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (idea_id, row["description"], row["overall_score"], submitter, ts),
        )
        conn.execute(
            "UPDATE ideas SET description = ?, status = ?, updated_at = ? WHERE id = ?",
            (new_description, Status.SUBMITTED, ts, idea_id),
        )
        conn.execute(
            "INSERT INTO status_history (idea_id, from_status, to_status, changed_by, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (idea_id, Status.NEEDS_REVISION, Status.SUBMITTED, submitter, ts),
        )
        conn.execute("DELETE FROM ai_analyses WHERE idea_id = ?", (idea_id,))
    return True


def list_revisions(idea_id: str) -> list[dict]:
    """Earlier descriptions of an idea, newest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM idea_revisions WHERE idea_id = ? ORDER BY created_at DESC, id DESC",
            (idea_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_status_history(idea_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM status_history WHERE idea_id = ? ORDER BY created_at, id", (idea_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_all_ideas() -> list[dict]:
    """Every idea in the pool (used for duplicate detection)."""
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM ideas ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def count_ideas_created_after(ts: str, submitters: list[str]) -> int:
    """Ideas by these submitters (case-insensitive) created after `ts`."""
    if not submitters:
        return 0
    marks = ",".join("?" * len(submitters))
    with get_conn() as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM ideas WHERE created_at > ? AND LOWER(submitter) IN ({marks})",
            [ts, *(s.lower() for s in submitters)],
        ).fetchone()[0]


# --- AI analyses ---------------------------------------------------------------

def save_analysis(idea_id: str, provider: str, model: str, overall_score: float,
                  recommendation: str, result_json: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO ai_analyses (idea_id, provider, model, overall_score,"
            " recommendation, result_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (idea_id, provider, model, overall_score, recommendation, result_json, _now()),
        )


def get_analysis(idea_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM ai_analyses WHERE idea_id = ?", (idea_id,)).fetchone()
    return dict(row) if row else None


def list_analyses() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM ai_analyses").fetchall()
    return [dict(r) for r in rows]



# --- Groups ----------------------------------------------------------------------------

MIN_GROUP_SIZE = 2
ACTIVE = "removed_at IS NULL"


class GroupError(ValueError):
    """A grouping or group-comment request that breaks a rule; shown to the user."""


def _already_grouped(conn: sqlite3.Connection, idea_ids: list[str]) -> list[str]:
    marks = ",".join("?" * len(idea_ids))
    rows = conn.execute(
        f"SELECT idea_id FROM group_memberships WHERE {ACTIVE} AND idea_id IN ({marks}) ORDER BY idea_id",
        idea_ids,
    ).fetchall()
    return [r["idea_id"] for r in rows]


def _add_members(conn: sqlite3.Connection, group_id: int, idea_ids: list[str], added_by: str) -> None:
    taken = _already_grouped(conn, idea_ids)
    if taken:
        raise GroupError(f"Already in a group: {', '.join(taken)}. Remove them from that group first.")
    ts = _now()
    conn.executemany(
        "INSERT INTO group_memberships (group_id, idea_id, added_by, added_at) VALUES (?, ?, ?, ?)",
        [(group_id, i, added_by, ts) for i in idea_ids],
    )


def _active_count(conn: sqlite3.Connection, group_id: int) -> int:
    return conn.execute(
        f"SELECT COUNT(*) FROM group_memberships WHERE group_id = ? AND {ACTIVE}", (group_id,)
    ).fetchone()[0]


def _dissolve(conn: sqlite3.Connection, group_id: int, by: str) -> None:
    ts = _now()
    conn.execute(
        f"UPDATE group_memberships SET removed_at = ?, removed_by = ? WHERE group_id = ? AND {ACTIVE}",
        (ts, by, group_id),
    )
    conn.execute(
        "UPDATE idea_groups SET dissolved_at = ?, dissolved_by = ? WHERE id = ? AND dissolved_at IS NULL",
        (ts, by, group_id),
    )


def create_group(name: str, idea_ids: list[str], created_by: str) -> int:
    """Group two or more ungrouped ideas. An empty name becomes "Group <id>"."""
    ids = list(dict.fromkeys(idea_ids))
    if len(ids) < MIN_GROUP_SIZE:
        raise GroupError(f"Pick at least {MIN_GROUP_SIZE} ideas to make a group.")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO idea_groups (name, created_by, created_at) VALUES (?, ?, ?)",
            (name.strip(), created_by, _now()),
        )
        group_id = cur.lastrowid
        if not name.strip():
            conn.execute("UPDATE idea_groups SET name = ? WHERE id = ?", (f"Group {group_id}", group_id))
        _add_members(conn, group_id, ids, created_by)
    return group_id


def add_to_group(group_id: int, idea_ids: list[str], added_by: str) -> None:
    if idea_ids:
        with get_conn() as conn:
            _add_members(conn, group_id, list(dict.fromkeys(idea_ids)), added_by)


def rename_group(group_id: int, name: str) -> None:
    if name.strip():
        with get_conn() as conn:
            conn.execute("UPDATE idea_groups SET name = ? WHERE id = ?", (name.strip(), group_id))


def remove_from_group(idea_id: str, by: str) -> bool:
    """Take an idea out of its group. Returns True if that dissolved the group (a group
    needs at least two ideas). Nothing is deleted: history and discussion are kept."""
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT group_id FROM group_memberships WHERE idea_id = ? AND {ACTIVE}", (idea_id,)
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            f"UPDATE group_memberships SET removed_at = ?, removed_by = ? WHERE idea_id = ? AND {ACTIVE}",
            (_now(), by, idea_id),
        )
        if _active_count(conn, row["group_id"]) < MIN_GROUP_SIZE:
            _dissolve(conn, row["group_id"], by)
            return True
    return False


def dissolve_group(group_id: int, by: str) -> None:
    """Ungroup: the group is archived with its discussion; the ideas are untouched."""
    with get_conn() as conn:
        _dissolve(conn, group_id, by)


def _groups_with_members(conn: sqlite3.Connection, where: str, params: list, member_filter: str) -> list[dict]:
    groups = [dict(r) for r in conn.execute(
        f"SELECT * FROM idea_groups WHERE {where} ORDER BY created_at DESC, id DESC", params
    ).fetchall()]
    for g in groups:
        g["members"] = [dict(r) for r in conn.execute(
            f"""SELECT DISTINCT i.* FROM group_memberships m JOIN ideas i ON i.id = m.idea_id
                WHERE m.group_id = ? {member_filter} ORDER BY i.id""",
            (g["id"],),
        ).fetchall()]
    return groups


def list_groups(idea_ids: list[str]) -> list[dict]:
    """Active groups that currently contain any of these ideas, with their current members."""
    if not idea_ids:
        return []
    marks = ",".join("?" * len(idea_ids))
    with get_conn() as conn:
        return _groups_with_members(
            conn,
            f"dissolved_at IS NULL AND id IN (SELECT group_id FROM group_memberships"
            f" WHERE {ACTIVE} AND idea_id IN ({marks}))",
            idea_ids, f"AND m.{ACTIVE}",
        )


def list_archived_groups(idea_ids: list[str]) -> list[dict]:
    """Dissolved groups that ever contained any of these ideas, with all past members."""
    if not idea_ids:
        return []
    marks = ",".join("?" * len(idea_ids))
    with get_conn() as conn:
        return _groups_with_members(
            conn,
            f"dissolved_at IS NOT NULL AND id IN (SELECT group_id FROM group_memberships"
            f" WHERE idea_id IN ({marks}))",
            idea_ids, "",
        )


def group_id_of(idea_id: str) -> int | None:
    """The active group this idea is in, if any."""
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT group_id FROM group_memberships WHERE idea_id = ? AND {ACTIVE}", (idea_id,)
        ).fetchone()
    return row["group_id"] if row else None


def group_together(idea_id: str, other_id: str, user: str, name: str) -> str:
    """Put two ideas in the same group and return a message saying what happened.

    Neither grouped -> new group named `name`; one grouped -> the other joins that group;
    both in different groups -> GroupError (an idea can only be in one group).
    """
    g1, g2 = group_id_of(idea_id), group_id_of(other_id)
    if g1 is None and g2 is None:
        create_group(name, [idea_id, other_id], user)
        return f"New group created with {idea_id} and {other_id}."
    if g1 is not None and g1 == g2:
        return f"{idea_id} and {other_id} are already in the same group."
    if g1 is not None and g2 is not None:
        raise GroupError(
            f"{idea_id} and {other_id} are in different groups. Remove one of them from its group first."
        )
    target, joining = (g1, other_id) if g1 is not None else (g2, idea_id)
    add_to_group(target, [joining], user)
    return f"Added {joining} to the existing group."


def get_group_summary(group_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM group_summaries WHERE group_id = ?", (group_id,)).fetchone()
    return dict(row) if row else None


def save_group_summary(group_id: int, signature: str, provider: str, model: str, result_json: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO group_summaries (group_id, signature, provider, model, result_json,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (group_id, signature, provider, model, result_json, _now()),
        )


# --- Group discussion ---------------------------------------------------------------------

def group_participants(group_id: int) -> set[str]:
    """Who may read and post in an active group's discussion (lower-cased): the reviewer
    who owns the group and the submitters of the ideas currently in it."""
    with get_conn() as conn:
        group = conn.execute("SELECT created_by FROM idea_groups WHERE id = ?", (group_id,)).fetchone()
        if group is None:
            return set()
        rows = conn.execute(
            f"SELECT DISTINCT i.submitter FROM group_memberships m JOIN ideas i ON i.id = m.idea_id"
            f" WHERE m.group_id = ? AND m.{ACTIVE}",
            (group_id,),
        ).fetchall()
    return {group["created_by"].lower()} | {r["submitter"].lower() for r in rows}


def _require_active_participant(group_id: int, user: str) -> None:
    with get_conn() as conn:
        row = conn.execute("SELECT dissolved_at FROM idea_groups WHERE id = ?", (group_id,)).fetchone()
    if row is None or row["dissolved_at"] is not None:
        raise GroupError("This group has been ungrouped; its discussion is read-only.")
    if user.lower() not in group_participants(group_id):
        raise GroupError("Only members of this group can take part in its discussion.")


def add_group_comment(group_id: int, author: str, body: str) -> int:
    """Post to a group's discussion (active groups, members only)."""
    body = body.strip()
    if not body:
        raise GroupError("Write a comment first.")
    _require_active_participant(group_id, author)
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO group_comments (group_id, author, body, created_at) VALUES (?, ?, ?, ?)",
            (group_id, author, body, _now()),
        )
    return cur.lastrowid



def list_group_comments(group_id: int) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM group_comments WHERE group_id = ? ORDER BY created_at, id", (group_id,)
        ).fetchall()
    return [dict(r) for r in rows]


# --- Idea milestones ------------------------------------------------------------------------

MILESTONE_STATUSES = ["Not started", "In progress", "Blocked", "Done"]


class MilestoneError(ValueError):
    """A milestone request that breaks a rule; the message is shown to the user."""


def replace_milestones(idea_id: str, milestones: list[dict], created_by: str,
                       provider: str, model: str) -> None:
    """Store an approved idea's milestones (title, description, done_when, duration),
    replacing any earlier set."""
    with get_conn() as conn:
        row = conn.execute("SELECT status FROM ideas WHERE id = ?", (idea_id,)).fetchone()
        if row is None or row["status"] != Status.APPROVED:
            raise MilestoneError("Milestones can only be defined for approved ideas.")
        started = conn.execute(
            "SELECT COUNT(*) FROM idea_milestones WHERE idea_id = ? AND status != ?",
            (idea_id, MILESTONE_STATUSES[0]),
        ).fetchone()[0]
        if started:
            raise MilestoneError("Work has started on these milestones, so they can't be regenerated.")
        conn.execute("DELETE FROM idea_milestones WHERE idea_id = ?", (idea_id,))
        ts = _now()
        conn.executemany(
            "INSERT INTO idea_milestones (idea_id, position, title, description, done_when, duration,"
            " created_by, provider, model, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(idea_id, n, m["title"], m["description"], m["done_when"], m["duration"],
              created_by, provider, model, ts) for n, m in enumerate(milestones, start=1)],
        )


def list_milestones(idea_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM idea_milestones WHERE idea_id = ? ORDER BY position", (idea_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_milestone(milestone_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM idea_milestones WHERE id = ?", (milestone_id,)).fetchone()
    return dict(row) if row else None


def set_milestone_status(milestone_id: int, status: str, user: str) -> None:
    """Record a milestone's progress. Permission is checked by the caller
    (see ideapool.ai.milestones.update_status)."""
    if status not in MILESTONE_STATUSES:
        raise MilestoneError(f"Unknown milestone status '{status}'.")
    with get_conn() as conn:
        conn.execute(
            "UPDATE idea_milestones SET status = ?, status_by = ?, status_at = ? WHERE id = ?",
            (status, user, _now(), milestone_id),
        )
