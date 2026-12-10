import pytest
from streamlit.testing.v1 import AppTest

from idealoop import db
from tests.test_app import APP, _login


def test_group_rules(temp_db):
    with pytest.raises(db.GroupError, match="at least 2"):
        db.create_group("Solo", ["IDEA-001"], "Reviewer_1")
    gid = db.create_group("", ["IDEA-001", "IDEA-005", "IDEA-002"], "Reviewer_1")  # same + different submitters
    [g] = db.list_groups(["IDEA-001"])
    assert g["name"] == f"Group {gid}"
    assert [m["id"] for m in g["members"]] == ["IDEA-001", "IDEA-002", "IDEA-005"]
    with pytest.raises(db.GroupError, match="IDEA-001"):
        db.create_group("Other", ["IDEA-001", "IDEA-006"], "Reviewer_1")   # one group per idea
    assert db.get_idea("IDEA-001")["status"] == "Submitted"               # status untouched


def test_remove_dissolves_small_group(temp_db):
    gid = db.create_group("Pair", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    db.add_to_group(gid, ["IDEA-005"], "Reviewer_1")
    assert db.remove_from_group("IDEA-005", "Reviewer_1") is False
    assert db.remove_from_group("IDEA-002", "Reviewer_1") is True         # only one left -> archived
    assert db.list_groups(["IDEA-001"]) == []


def test_delete_and_rename(temp_db):
    gid = db.create_group("Old", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    db.rename_group(gid, "New name")
    assert db.list_groups(["IDEA-002"])[0]["name"] == "New name"
    db.dissolve_group(gid, "Reviewer_1")
    assert db.list_groups(["IDEA-001", "IDEA-002"]) == []
    assert db.get_idea("IDEA-001") is not None


def _groups_tab_create(at: AppTest, name: str, ids: list[str]) -> AppTest:
    at.text_input[0].input(name)
    at.multiselect[0].set_value(ids)
    next(b for b in at.button if b.label == "Create group").click().run()
    assert not at.exception
    return at


def test_reviewer_creates_group_in_ui(temp_db):
    at = _login("Reviewer_1")
    ms = at.multiselect[0]
    assert "IDEA-001 · Automated QA Environment Booking Bot · Submitter_1" in ms.options
    assert not any("IDEA-003" in o for o in ms.options)                    # other reviewer's idea
    _groups_tab_create(at, "Staging booking", ["IDEA-001", "IDEA-002"])
    assert db.list_groups(["IDEA-001"])[0]["name"] == "Staging booking"
    df = at.dataframe[0].value.set_index("ID")
    assert df.loc["IDEA-002", "Group"] == "Staging booking"
    assert df.loc["IDEA-005", "Group"] == ""


def test_group_needs_two_ideas_in_ui(temp_db):
    at = _groups_tab_create(_login("Reviewer_1"), "Too small", ["IDEA-001"])
    assert any("at least 2" in e.value for e in at.error)
    assert db.list_groups(["IDEA-001"]) == []


def test_group_badge_on_idea_and_remove(temp_db):
    db.create_group("Staging booking", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    at = _login("Reviewer_1")
    at.session_state["selected_idea"] = "IDEA-001"
    at.run()
    assert any("Staging booking" in m.value and "grouped with IDEA-002" in m.value for m in at.markdown)
    next(b for b in at.button if b.key == "ungroup_1_IDEA-002").click().run()
    assert not at.exception
    assert db.list_groups(["IDEA-001"]) == []


def test_other_reviewer_does_not_see_group(temp_db):
    db.create_group("Staging booking", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    at = _login("Reviewer_2")
    assert not any("Staging booking" in m.value for m in at.markdown)


# --- Group with this idea (replaces linking) -------------------------------------------

def test_group_together_rules(temp_db):
    assert "New group" in db.group_together("IDEA-001", "IDEA-002", "Reviewer_1", "Staging")
    assert "Added IDEA-005" in db.group_together("IDEA-005", "IDEA-001", "Reviewer_1", "x")
    assert "already" in db.group_together("IDEA-002", "IDEA-005", "Reviewer_1", "x")
    db.create_group("Other", ["IDEA-004", "IDEA-008"], "Reviewer_2")
    with pytest.raises(db.GroupError, match="different groups"):
        db.group_together("IDEA-001", "IDEA-004", "Reviewer_1", "x")


def _open(user, idea_id):
    at = _login(user)
    at.session_state["selected_idea"] = idea_id
    at.run()
    assert not at.exception
    return at


def test_group_button_on_ai_match(temp_db):
    at = _open("Reviewer_1", "IDEA-001")        # fake AI: IDEA-002 duplicate
    next(b for b in at.button if b.label == "🗂️ Group with this idea").click().run()
    assert not at.exception
    [g] = db.list_groups(["IDEA-001"])
    assert [m["id"] for m in g["members"]] == ["IDEA-001", "IDEA-002"]
    assert g["name"] == "Automated QA Environment Booking Bot"
    assert any("Already in the same group" in c.value for c in at.caption)



# --- AI group summary ---------------------------------------------------------------

def test_group_summary_generated_and_refreshed(temp_db, fake_ai):
    from idealoop.ai import group_summary
    db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    [g] = db.list_groups(["IDEA-001"])
    s = group_summary.summarize_group(g)
    assert [r.idea_id for r in s.summary.idea_roles] == ["IDEA-001", "IDEA-002"]   # invented id dropped
    assert not group_summary.get_summary(g).stale

    db.update_status("IDEA-001", "Approved", "Reviewer_1")                          # status: not stale
    [g] = db.list_groups(["IDEA-001"])
    assert not group_summary.get_summary(g).stale

    db.add_to_group(g["id"], ["IDEA-005"], "Reviewer_1")                            # membership: stale
    [g] = db.list_groups(["IDEA-001"])
    assert group_summary.get_summary(g).stale


def test_reviewer_and_submitters_see_group_summary(temp_db, fake_ai):
    db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    at = _login("Reviewer_1")
    assert any("Unified staging booking" in m.value for m in at.markdown)
    calls = len(fake_ai.calls)

    for user in ("Submitter_1", "Submitter_2"):
        sub = _login(user)
        assert any(t.label == "🗂️ Groups (1)" for t in sub.tabs)
        text = " ".join(m.value for m in sub.markdown)
        assert "Unified staging booking" in text and "**you**" in text
    assert len(fake_ai.calls) == calls                                              # reused, not regenerated

    other = _login("Submitter_3")
    assert any(t.label == "🗂️ Groups (0)" for t in other.tabs)


def test_revision_refreshes_group_summary(temp_db, fake_ai):
    from idealoop.ai import group_summary
    db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    [g] = db.list_groups(["IDEA-001"])
    group_summary.summarize_group(g)
    db.update_status("IDEA-002", "Needs Revision", "Reviewer_1")
    db.revise_idea("IDEA-002", "Submitter_2", "A Teams calendar to lock staging, scoped to one squad.")
    [g] = db.list_groups(["IDEA-001"])
    assert group_summary.get_summary(g).stale
    sub = _login("Submitter_1")                                                     # viewing regenerates it
    [g] = db.list_groups(["IDEA-001"])
    assert not group_summary.get_summary(g).stale
    assert "scoped to one squad" in fake_ai.calls[-1]


def test_group_summary_ai_failure(temp_db, monkeypatch):
    from idealoop import ai
    from idealoop.ai import group_summary

    def broken():
        raise ai.AIError("Gemini is busy")
    monkeypatch.setattr(group_summary, "get_provider", broken)
    db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    sub = _login("Submitter_1")
    assert any("Gemini is busy" in w.value for w in sub.warning)
    assert any(b.label == "🔄 Retry summary" for b in sub.button)



def test_overlapping_ideas_share_a_marker_in_picker(temp_db):
    from idealoop.ai import evaluator
    evaluator.analyze_idea("IDEA-001")    # fake AI: IDEA-002 overlaps
    at = _login("Reviewer_1")
    options = at.multiselect[0].options
    tagged = [o for o in options if o.startswith("🔵A")]
    assert sorted(o.split()[1] for o in tagged) == ["IDEA-001", "IDEA-002"]
    assert any(o.startswith("IDEA-005") for o in options)            # no overlap -> no marker
    assert any(":blue-badge[🔵A]" in m.value and "IDEA-002" in m.value for m in at.markdown)  # legend


def test_cross_team_match_not_shown_to_reviewer(temp_db):
    from idealoop.ai import evaluator
    from idealoop.ai.schemas import DuplicateMatch
    stored = evaluator.analyze_idea("IDEA-001")
    stored.analysis.duplicates = [DuplicateMatch(idea_id="IDEA-003", similarity=70,
                                                 relationship="overlapping", overlap="x", recommendation="y")]
    db.save_analysis("IDEA-001", "fake", "m", 8.2, "Approve", stored.analysis.model_dump_json())
    at = _open("Reviewer_1", "IDEA-001")
    assert not any(b.label == "🗂️ Group with this idea" for b in at.button)
    assert any("No overlapping ideas found among your submitters" in s.value for s in at.success)



# --- Archiving and group discussion ------------------------------------------------------

def test_ungroup_archives_and_frees_ideas(temp_db):
    gid = db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    db.add_group_comment(gid, "Submitter_1", "Kick-off done")
    db.dissolve_group(gid, "Reviewer_1")
    assert db.list_groups(["IDEA-001"]) == []
    [arch] = db.list_archived_groups(["IDEA-001"])
    assert arch["dissolved_by"] == "Reviewer_1" and [m["id"] for m in arch["members"]] == ["IDEA-001", "IDEA-002"]
    assert db.list_group_comments(gid)[0]["body"] == "Kick-off done"       # history kept
    db.create_group("Again", ["IDEA-001", "IDEA-005"], "Reviewer_1")       # ideas are free again
    with pytest.raises(db.GroupError, match="read-only"):
        db.add_group_comment(gid, "Reviewer_1", "late comment")


def test_group_comment_permissions(temp_db):
    gid = db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    assert db.group_participants(gid) == {"reviewer_1", "submitter_1", "submitter_2"}
    db.add_group_comment(gid, "submitter_2", "Hello")                      # case-insensitive
    for outsider in ("Submitter_3", "Reviewer_2"):
        with pytest.raises(db.GroupError, match="Only members"):
            db.add_group_comment(gid, outsider, "Hi")
    with pytest.raises(db.GroupError, match="Write a comment"):
        db.add_group_comment(gid, "Submitter_1", "   ")


def test_removed_submitter_loses_access(temp_db):
    gid = db.create_group("Staging", ["IDEA-001", "IDEA-002", "IDEA-006"], "Reviewer_1")
    db.remove_from_group("IDEA-001", "Reviewer_1")
    with pytest.raises(db.GroupError, match="Only members"):
        db.add_group_comment(gid, "Submitter_1", "Can I still post?")
    db.add_group_comment(gid, "Submitter_2", "Still here")                 # owns IDEA-002 and IDEA-006
    sub = _login("Submitter_1")
    assert any(t.label == "🗂️ Groups (0)" for t in sub.tabs)


def test_post_comment_in_ui_visible_to_other_members(temp_db):
    db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    at = _login("Submitter_1")
    at.text_area(key="group_comment_body_1").input("Slack bot prototype is live for QA squad 1")
    next(b for b in at.button if b.label == "Post").click().run()
    assert not at.exception
    assert db.list_group_comments(1)[0]["author"] == "Submitter_1"
    for user in ("Submitter_2", "Reviewer_1"):
        other = _login(user)
        assert any("Slack bot prototype is live" in m.value for m in other.markdown)
    outsider = _login("Submitter_3")
    assert not any("Slack bot prototype is live" in m.value for m in outsider.markdown)


def test_archived_group_read_only_for_reviewer(temp_db):
    gid = db.create_group("Staging", ["IDEA-001", "IDEA-002"], "Reviewer_1")
    db.add_group_comment(gid, "Submitter_1", "Old discussion")
    at = _login("Reviewer_1")
    next(b for b in at.button if b.key == f"delete_group_{gid}").click().run()
    assert not at.exception
    assert any("Archived groups (1)" in e.label for e in at.expander)
    assert any("Old discussion" in m.value for m in at.markdown)
    assert any("read-only" in c.value for c in at.caption)
    sub = _login("Submitter_1")
    assert not any("Old discussion" in m.value for m in sub.markdown)      # submitters don't see archives


def test_migration_from_old_membership_table(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    monkeypatch.setattr(db, "DATABASE_PATH", path)
    db.init_db()
    with sqlite3.connect(path) as conn:                                    # recreate the old layout
        conn.executescript("""
            DROP TABLE group_memberships;
            DROP TABLE group_comments;
            DROP TABLE group_summaries;
            DROP TABLE idea_groups;
            CREATE TABLE idea_groups (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                                      created_by TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE idea_group_members (idea_id TEXT PRIMARY KEY, group_id INTEGER NOT NULL,
                                             added_by TEXT NOT NULL, added_at TEXT NOT NULL);
            INSERT INTO idea_groups VALUES (1, 'Legacy', 'Reviewer_1', '2026-12-09T10:00:00');
            INSERT INTO idea_group_members VALUES ('IDEA-001', 1, 'Reviewer_1', '2026-12-09T10:00:00'),
                                                  ('IDEA-002', 1, 'Reviewer_1', '2026-12-09T10:00:00');
        """)
    db.init_db()
    [g] = db.list_groups(["IDEA-001"])
    assert g["name"] == "Legacy" and [m["id"] for m in g["members"]] == ["IDEA-001", "IDEA-002"]
    db.add_group_comment(1, "Submitter_1", "works after migration")
