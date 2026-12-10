import pytest

from idealoop import ai, db
from idealoop.ai import milestones
from idealoop.ai.schemas import Milestone, MilestonePlan
from tests.test_app import _login


def _approve(idea_id="IDEA-001"):
    db.update_status(idea_id, "Approved", "Reviewer_1")


def _open(user, idea_id):
    at = _login(user)
    at.session_state["selected_idea"] = idea_id
    at.run()
    assert not at.exception
    return at


def test_only_for_approved_ideas(temp_db):
    with pytest.raises(db.MilestoneError):
        milestones.define_milestones("IDEA-001", "Reviewer_1")
    with pytest.raises(db.MilestoneError):                                  # db layer guard too
        db.replace_milestones("IDEA-001", [], "Reviewer_1", "fake", "m")


def test_define_keeps_at_most_five_in_order(temp_db, fake_ai):
    _approve()
    items = milestones.define_milestones("IDEA-001", "Reviewer_1")
    assert [m["position"] for m in items] == [1, 2, 3, 4, 5]
    assert items[0]["title"] == "Step 1 for Automated QA Environment Booking Bot"
    assert items[0]["created_by"] == "Reviewer_1" and items[0]["provider"] == "fake"
    assert "Expected impact: Saves ~5 hours/week" in fake_ai.calls[-1]      # built from the idea


def test_regenerate_replaces(temp_db):
    _approve()
    milestones.define_milestones("IDEA-001", "Reviewer_1")
    milestones.define_milestones("IDEA-001", "Reviewer_1")
    assert len(db.list_milestones("IDEA-001")) == 5


def test_too_few_milestones_is_an_error(temp_db):
    class Short:
        name, model = "fake", "m"

        def generate(self, system, prompt, schema):
            return MilestonePlan(milestones=[Milestone(title="Only one", description="d",
                                                       done_when="w", duration="1 week")])
    _approve()
    with pytest.raises(ai.AIError, match="only 1"):
        milestones.define_milestones("IDEA-001", "Reviewer_1", provider=Short())
    assert db.list_milestones("IDEA-001") == []


def test_button_only_when_approved(temp_db):
    at = _open("Reviewer_1", "IDEA-001")
    assert not any(b.label == "🏁 Define Milestones" for b in at.button)
    _approve()
    at = _open("Reviewer_1", "IDEA-001")
    assert any(b.label == "🏁 Define Milestones" for b in at.button)


def _cards(at):
    return [e.label for e in at.expander if ". Step " in e.label]


def test_reviewer_defines_in_milestones_tab_and_both_roles_see_cards(temp_db):
    _approve()
    at = _open("Reviewer_1", "IDEA-001")
    assert any(t.label == "🏁 Milestones" for t in at.tabs)
    next(b for b in at.button if b.label == "🏁 Define Milestones").click().run()
    assert not at.exception
    assert len(db.list_milestones("IDEA-001")) == 5
    assert _cards(at)[0] == "⚪ 1. Step 1 for Automated QA Environment Booking Bot · ⏱ 1 week(s)"
    assert any(b.label == "🔄 Regenerate milestones" for b in at.button)

    sub = _login("Submitter_1")
    assert len(_cards(sub)) == 5
    assert any("Done when:" in m.value for m in sub.markdown)             # details inside the card
    assert not any("Regenerate" in b.label or "Define Milestones" in b.label for b in sub.button)


def test_status_dropdown_updates_from_both_sides(temp_db):
    _approve()
    items = milestones.define_milestones("IDEA-001", "Reviewer_1")
    first, second = items[0]["id"], items[1]["id"]

    sub = _login("Submitter_1")
    sub.selectbox(key=f"milestone_status_{first}").set_value("In progress").run()
    assert not sub.exception
    m = db.get_milestone(first)
    assert (m["status"], m["status_by"]) == ("In progress", "Submitter_1")

    rev = _open("Reviewer_1", "IDEA-001")
    assert rev.selectbox(key=f"milestone_status_{first}").value == "In progress"   # sees submitter's update
    rev.selectbox(key=f"milestone_status_{second}").set_value("Done").run()
    assert db.get_milestone(second)["status_by"] == "Reviewer_1"
    assert any("1 of 5 milestones done" in (p.text or "") for p in rev.get("progress"))
    assert _cards(rev)[0].startswith("🔵 1.") and _cards(rev)[1].startswith("✅ 2.")


def test_only_submitter_or_reviewer_can_update(temp_db):
    _approve()
    mid = milestones.define_milestones("IDEA-001", "Reviewer_1")[0]["id"]
    for outsider in ("Submitter_2", "Reviewer_2"):
        with pytest.raises(db.MilestoneError, match="submitter or reviewer"):
            milestones.update_status(mid, "Done", outsider)
    with pytest.raises(db.MilestoneError, match="Unknown milestone status"):
        milestones.update_status(mid, "Finished", "Submitter_1")
    milestones.update_status(mid, "Blocked", "submitter_1")                  # case-insensitive
    assert db.get_milestone(mid)["status"] == "Blocked"


def test_regenerate_disabled_once_work_started(temp_db):
    _approve()
    mid = milestones.define_milestones("IDEA-001", "Reviewer_1")[0]["id"]
    milestones.update_status(mid, "In progress", "Submitter_1")
    with pytest.raises(db.MilestoneError, match="can't be regenerated"):
        milestones.define_milestones("IDEA-001", "Reviewer_1")
    at = _open("Reviewer_1", "IDEA-001")
    assert next(b for b in at.button if b.label == "🔄 Regenerate milestones").disabled


def test_ai_failure_shows_error(temp_db, monkeypatch):
    def broken():
        raise ai.AIError("Gemini is busy")
    monkeypatch.setattr(milestones, "get_provider", broken)
    _approve()
    at = _open("Reviewer_1", "IDEA-001")
    next(b for b in at.button if b.label == "🏁 Define Milestones").click().run()
    assert not at.exception
    assert any("Gemini is busy" in e.value for e in at.error)


def test_approved_status_is_final(temp_db):
    _approve()
    with pytest.raises(db.StatusLockedError):
        db.update_status("IDEA-001", "Parked", "Reviewer_1")
    at = _open("Reviewer_1", "IDEA-001")
    assert not any(sb.label == "Move to" for sb in at.selectbox)             # no status choice
    assert any("can no longer be changed" in c.value for c in at.caption)
    at.text_area[0].input("Great, kicking off next sprint.")
    next(b for b in at.button if b.label == "Save").click().run()            # comments still work
    assert not at.exception
    assert db.list_comments("IDEA-001")[-1]["body"] == "Great, kicking off next sprint."
    assert db.get_idea("IDEA-001")["status"] == "Approved"


def test_milestones_tab_before_approval(temp_db):
    at = _open("Reviewer_1", "IDEA-001")
    assert any("once the idea is **Approved**" in i.value for i in at.info)
