"""Drive the real Streamlit app headlessly."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ideapool import db

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _login(user: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    at.selectbox[0].select(user)
    at.button[0].click().run()
    assert not at.exception
    return at


def test_landing_lists_users(temp_db):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.title[0].value == "💡 IdeaPool"
    assert "Reviewer_2" in at.selectbox[0].options[-1]


def test_submitter_submits_idea(temp_db):
    at = _login("Submitter_1")
    assert "Welcome, Submitter_1" in at.title[0].value
    at.text_input[0].input("Self-service test data refresh")
    at.selectbox[0].select("QA")
    at.text_area[0].input("Let QA refresh masked test data on demand from a portal.")
    at.text_area[1].input("Saves 3 hours/week per squad")
    next(b for b in at.button if b.label == "Submit idea").click().run()
    assert not at.exception
    assert db.get_idea("IDEA-009")["submitter"] == "Submitter_1"
    assert any("My ideas (3)" in t.label for t in at.tabs)


def test_submitter_validation_errors(temp_db):
    at = _login("Submitter_2")
    next(b for b in at.button if b.label == "Submit idea").click().run()
    assert len(at.error) == 4


def test_reviewer_sees_only_assigned_ideas(temp_db):
    at = _login("Reviewer_1")
    assert at.title[0].value == "🧑‍⚖️ Review queue"
    ids = set(at.dataframe[0].value["ID"])
    assert ids == {"IDEA-001", "IDEA-002", "IDEA-005", "IDEA-006"}


def test_reviewer_decision_flow(temp_db):
    at = _login("Reviewer_2")
    at.session_state["selected_idea"] = "IDEA-003"
    at.run()
    at.selectbox[0].select("Needs Revision")
    next(b for b in at.button if b.label == "Save").click().run()
    assert "add a comment" in at.warning[0].value  # comment required
    at.selectbox[0].select("Approved")
    at.text_area[0].input("Great cost saving, go ahead.")
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception
    assert db.get_idea("IDEA-003")["status"] == "Approved"
    assert db.list_comments("IDEA-003")[0]["author"] == "Reviewer_2"


def _open_idea(user: str, idea_id: str) -> AppTest:
    at = _login(user)
    at.session_state["selected_idea"] = idea_id
    at.run()
    assert not at.exception
    return at


def test_reviewer_sees_ai_analysis(temp_db):
    at = _open_idea("Reviewer_1", "IDEA-001")
    text = " ".join(m.value for m in at.markdown)
    assert "AI score 8.2/10" in text
    assert "Shared Staging Server Scheduler in Teams" in text      # duplicate tab
    assert "Start with one squad." in text                          # suggestions tab
    assert any(mt.value == "8.2 / 10" for mt in at.metric)


def test_reviewer_links_duplicate(temp_db):
    at = _open_idea("Reviewer_1", "IDEA-001")
    next(b for b in at.button if b.label == "🔗 Link these ideas").click().run()
    assert not at.exception
    assert db.list_links("IDEA-001")[0]["other_id"] == "IDEA-002"


def test_analyze_all(temp_db, fake_ai):
    at = _login("Reviewer_2")
    next(b for b in at.button if b.label.startswith("🤖 Analyze all (4)")).click().run()
    assert not at.exception
    assert len(fake_ai.calls) == 4
    assert all(v is not None for v in at.dataframe[0].value["AI score"])


def test_ai_failure_is_shown_not_crashing(temp_db, monkeypatch):
    from ideapool import ai
    from ideapool.ai import evaluator

    def broken():
        raise ai.AINotConfiguredError("GEMINI_API_KEY is not set")
    monkeypatch.setattr(evaluator, "get_provider", broken)
    at = _open_idea("Reviewer_1", "IDEA-001")
    assert any("GEMINI_API_KEY" in e.value for e in at.error)
    assert any(b.label == "🔄 Retry" for b in at.button)
