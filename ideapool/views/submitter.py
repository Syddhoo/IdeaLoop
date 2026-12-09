"""Submitter view: submit a new idea, and track own ideas, their status and reviewer comments."""
import streamlit as st
from pydantic import ValidationError

from ideapool import auth, db
from ideapool.models import DEPARTMENTS, FIELD_LABELS, IdeaInput, Status
from ideapool.views.common import fmt_ts, render_comments, render_history, show_flash, status_badge


def render(user: str) -> None:
    show_flash()
    reviewer = auth.reviewer_for_submitter(user, auth.load_assignments())
    ideas = db.list_ideas([user])

    st.title(f"👋 Welcome, {user}")
    st.caption(f"Your ideas are reviewed by **{reviewer}**." if reviewer else "No reviewer assigned to you yet.")

    tab_new, tab_mine = st.tabs(["➕ Submit an idea", f"📋 My ideas ({len(ideas)})"])
    with tab_new:
        _submit_form(user)
    with tab_mine:
        _my_ideas(ideas)


def _submit_form(user: str) -> None:
    # Bumping the version gives fresh, empty widgets after a successful submit.
    ver = st.session_state.get("idea_form_ver", 0)
    with st.form(f"new_idea_{ver}"):
        title = st.text_input("Title *", max_chars=120, placeholder="A short, descriptive name")
        department = st.selectbox("Department *", DEPARTMENTS, index=None, placeholder="Select a department")
        description = st.text_area(
            "Description *", height=150, max_chars=4000,
            placeholder="What problem does it solve, and how would it work?",
        )
        impact = st.text_area(
            "Expected impact *", height=90, max_chars=1000,
            placeholder="e.g. Saves ~5 hours/week of blocked testing across 4 squads",
        )
        submitted = st.form_submit_button("Submit idea", type="primary")

    if not submitted:
        return
    try:
        data = IdeaInput(
            title=title, department=department or "", description=description, expected_impact=impact
        )
    except ValidationError as e:
        for err in e.errors():
            st.error(f"**{FIELD_LABELS.get(str(err['loc'][0]), err['loc'][0])}**: {err['msg']}")
        return

    idea_id = db.create_idea(user, data)
    st.session_state.idea_form_ver = ver + 1
    st.session_state.flash = f"{idea_id} submitted. Track it under My ideas."
    st.rerun()


def _my_ideas(ideas: list[dict]) -> None:
    if not ideas:
        st.info("You haven't submitted any ideas yet. Use the **Submit an idea** tab to add one.")
        return

    count = lambda *s: sum(i["status"] in s for i in ideas)  # noqa: E731
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", len(ideas))
    c2.metric("Awaiting review", count(Status.SUBMITTED, Status.UNDER_REVIEW))
    c3.metric("Approved", count(Status.APPROVED))
    c4.metric("Needs revision", count(Status.NEEDS_REVISION))

    for idea in ideas:
        with st.container(border=True):
            st.markdown(f"#### {idea['title']}")
            st.markdown(
                f"`{idea['id']}` · {idea['department']} · submitted {fmt_ts(idea['created_at'])}"
                f" · {status_badge(idea['status'])}"
            )
            if idea["status"] == Status.NEEDS_REVISION:
                st.warning("Your reviewer asked for changes. See their comments below.")
            with st.expander(f"Details & reviewer comments ({idea['comment_count']})"):
                st.markdown(f"**Description**  \n{idea['description']}")
                st.markdown(f"**Expected impact**  \n{idea['expected_impact']}")
                st.markdown("**Reviewer comments**")
                render_comments(db.list_comments(idea["id"]))
                st.markdown("**Status history**")
                render_history(db.list_status_history(idea["id"]))
