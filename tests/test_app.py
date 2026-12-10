"""Drive the real Streamlit app headlessly."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from idealoop import db
from idealoop.views.common import fmt_ts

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
    assert not at.exception
    assert any("Submit ideas" in m.value for m in at.markdown)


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


def test_analyze_all(temp_db, fake_ai):
    at = _login("Reviewer_2")
    next(b for b in at.button if b.label.startswith("🤖 Analyze all (4)")).click().run()
    assert not at.exception
    assert len(fake_ai.calls) == 4
    assert all(v is not None for v in at.dataframe[0].value["AI score"])


def test_ai_failure_is_shown_not_crashing(temp_db, monkeypatch):
    from idealoop import ai
    from idealoop.ai import evaluator

    def broken():
        raise ai.AINotConfiguredError("GEMINI_API_KEY is not set")
    monkeypatch.setattr(evaluator, "get_provider", broken)
    at = _open_idea("Reviewer_1", "IDEA-001")
    assert any("GEMINI_API_KEY" in e.value for e in at.error)
    assert any(b.label == "🔄 Retry" for b in at.button)


def test_submitter_edits_and_resubmits(temp_db, fake_ai):
    from idealoop.ai import evaluator
    evaluator.analyze_idea("IDEA-001")
    db.update_status("IDEA-001", "Needs Revision", "Reviewer_1")
    fake_ai.calls.clear()

    at = _login("Submitter_1")
    assert at.text_area(key="revise_desc_IDEA-001").value.startswith("A Slack bot")
    resubmit = lambda: next(b for b in at.button if b.label == "Resubmit for review").click().run()  # noqa: E731

    resubmit()                                   # unchanged description is rejected
    assert any("Change the description" in w.value for w in at.warning)

    at.text_area(key="revise_desc_IDEA-001").input("Slack bot for 2-hour staging bookings; MVP for 1 squad.")
    at.text_area(key="revise_note_IDEA-001").input("Scoped down to one squad.")
    resubmit()
    assert not at.exception
    idea = db.get_idea("IDEA-001")
    assert idea["status"] == "Submitted" and idea["description"].startswith("Slack bot for 2-hour")
    assert len(fake_ai.calls) == 1 and "Slack bot for 2-hour" in fake_ai.calls[0]   # re-evaluated
    assert db.get_analysis("IDEA-001") is not None
    assert db.list_comments("IDEA-001")[-1]["body"] == "Scoped down to one squad."
    assert not any(b.label == "Resubmit for review" for b in at.button)            # form gone


def test_resubmit_when_ai_is_down(temp_db, monkeypatch):
    from idealoop import ai
    from idealoop.ai import evaluator

    def broken():
        raise ai.AIError("Gemini is busy")
    monkeypatch.setattr(evaluator, "get_provider", broken)
    db.update_status("IDEA-005", "Needs Revision", "Reviewer_1")
    at = _login("Submitter_1")
    at.text_area(key="revise_desc_IDEA-005").input("Clearer description of the leave sync check.")
    next(b for b in at.button if b.label == "Resubmit for review").click().run()
    assert not at.exception
    assert db.get_idea("IDEA-005")["status"] == "Submitted"


def test_reviewer_sees_revision(temp_db):
    db.update_status("IDEA-001", "Needs Revision", "Reviewer_1")
    db.revise_idea("IDEA-001", "Submitter_1", "Revised description text here.")
    at = _open_idea("Reviewer_1", "IDEA-001")
    assert "IDEA-001" in at.dataframe[0].value["ID"].tolist()
    assert any("✏️" in s for s in at.dataframe[0].value["Status"])
    assert any("revised by Submitter_1" in i.value for i in at.info)


def test_overlap_tags_for_reviewer_only(temp_db):
    from idealoop.ai import evaluator
    evaluator.analyze_idea("IDEA-001")

    at = _login("Reviewer_1")
    df = at.dataframe[0].value.set_index("ID")
    assert list(df.loc["IDEA-001", "Overlaps with"]) == ["IDEA-002"]
    assert list(df.loc["IDEA-002", "Overlaps with"]) == ["IDEA-001"]
    assert list(df.loc["IDEA-005", "Overlaps with"]) == []

    at.session_state["selected_idea"] = "IDEA-002"
    at.run()
    assert any("Overlaps with IDEA-001" in m.value for m in at.markdown)

    sub = _login("Submitter_1")
    assert not any("Overlaps" in m.value for m in sub.markdown)


def test_dropdown_shows_names_only(temp_db):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.selectbox[0].options[-1] == "Reviewer_2"                      # no "· Reviewer"


def test_cards_show_latest_status_change_time(temp_db):
    db.update_status("IDEA-001", "Under Review", "Reviewer_1")
    changed = fmt_ts(db.get_idea("IDEA-001")["updated_at"])
    sub = _login("Submitter_1")
    assert any("Under Review" in m.value and f"since {changed}" in m.value for m in sub.markdown)
    assert not any(" submitted " in m.value for m in sub.markdown)


def test_no_ai_status_recommendation(temp_db):
    at = _open_idea("Reviewer_1", "IDEA-001")
    assert not at.exception
    assert not any(m.label == "AI recommendation" for m in at.metric)
    assert any(m.label == "Overall score" for m in at.metric)


def test_refresh_keeps_user_until_switch(temp_db):
    at = _login("Reviewer_1")
    assert at.query_params["user"] == "Reviewer_1"
    fresh = AppTest.from_file(APP, default_timeout=30)                  # a browser refresh:
    fresh.query_params["user"] = "Reviewer_1"                           # new session, same URL
    fresh.run()
    assert not fresh.exception
    assert not any(s.label == "Who are you?" for s in fresh.selectbox)
    assert any("Reviewer_1" in m.value for m in fresh.sidebar.markdown)

    next(b for b in fresh.sidebar.button if b.label == "Switch user").click().run()
    assert any(s.label == "Who are you?" for s in fresh.selectbox)
    assert "user" not in fresh.query_params


def test_unknown_user_in_url_goes_to_landing(temp_db):
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["user"] = "Reviewer_99"
    at.run()
    assert any(s.label == "Who are you?" for s in at.selectbox)
