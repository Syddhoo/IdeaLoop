from ideapool import db
from ideapool.models import IdeaInput, Status


def test_seed_loads_sample_ideas(temp_db):
    assert len(db.list_ideas(["Submitter_1", "Submitter_2", "Submitter_3", "Submitter_4"])) == 8
    assert {i["id"] for i in db.list_ideas(["submitter_1"])} == {"IDEA-001", "IDEA-005"}


def test_create_idea_gets_next_id(temp_db):
    data = IdeaInput(title="New idea", department="QA", description="A long enough description",
                     expected_impact="Big win")
    assert db.create_idea("Submitter_1", data) == "IDEA-009"
    assert db.get_idea("IDEA-009")["status"] == Status.SUBMITTED


def test_status_change_and_comments(temp_db):
    assert db.update_status("IDEA-001", Status.NEEDS_REVISION, "Reviewer_1")
    assert not db.update_status("IDEA-001", Status.NEEDS_REVISION, "Reviewer_1")
    db.add_comment("IDEA-001", "Reviewer_1", "  Please add metrics.  ")
    assert db.get_idea("IDEA-001")["status"] == Status.NEEDS_REVISION
    assert [c["body"] for c in db.list_comments("IDEA-001")] == ["Please add metrics."]
    assert [h["to_status"] for h in db.list_status_history("IDEA-001")] == ["Submitted", "Needs Revision"]
    counts = {i["id"]: i["comment_count"] for i in db.list_ideas(["Submitter_1"])}
    assert counts == {"IDEA-001": 1, "IDEA-005": 0}


def test_revise_only_in_needs_revision_and_by_owner(temp_db):
    new = "A much clearer description of the booking bot."
    assert not db.revise_idea("IDEA-001", "Submitter_1", new)          # still Submitted
    db.update_status("IDEA-001", Status.NEEDS_REVISION, "Reviewer_1")
    assert not db.revise_idea("IDEA-001", "Submitter_2", new)          # not the owner
    assert db.revise_idea("IDEA-001", "submitter_1", new)              # owner, any case
    idea = db.get_idea("IDEA-001")
    assert (idea["description"], idea["status"]) == (new, Status.SUBMITTED)
    rev = db.list_revisions("IDEA-001")[0]
    assert rev["old_description"].startswith("A Slack bot") and rev["edited_by"] == "submitter_1"
    assert db.list_status_history("IDEA-001")[-1]["from_status"] == Status.NEEDS_REVISION
    assert not db.revise_idea("IDEA-001", "Submitter_1", new)          # no longer editable


def test_revise_clears_old_analysis_and_keeps_its_score(temp_db):
    from ideapool.ai import evaluator
    evaluator.analyze_idea("IDEA-001")
    db.update_status("IDEA-001", Status.NEEDS_REVISION, "Reviewer_1")
    db.revise_idea("IDEA-001", "Submitter_1", "New description with more detail.")
    assert db.get_analysis("IDEA-001") is None
    assert db.list_revisions("IDEA-001")[0]["previous_ai_score"] == 8.2
