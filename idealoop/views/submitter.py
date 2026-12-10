"""Submitter view: submit a new idea, and track own ideas, their status and reviewer comments."""
import streamlit as st
from pydantic import ValidationError

from idealoop import ai, auth, db
from idealoop.ai import evaluator
from idealoop.models import DEPARTMENTS, FIELD_LABELS, IdeaInput, Status
from idealoop.views import group_discussion, group_summary_view, milestones_view
from idealoop.views.common import fmt_ts, render_comments, render_history, show_flash, status_badge


def render(user: str) -> None:
    show_flash()
    reviewer = auth.reviewer_for_submitter(user, auth.load_assignments())
    ideas = db.list_ideas([user])

    st.title(f"👋 Welcome, {user}")
    st.caption(f"Your ideas are reviewed by **{reviewer}**." if reviewer else "No reviewer assigned to you yet.")

    groups = db.list_groups([i["id"] for i in ideas])
    tab_new, tab_mine, tab_groups = st.tabs(
        ["➕ Submit an idea", f"📋 My ideas ({len(ideas)})", f"🗂️ Groups ({len(groups)})"]
    )
    with tab_new:
        _submit_form(user)
    with tab_mine:
        _my_ideas(ideas)
    with tab_groups:
        _my_groups(user, groups)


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
            needs_revision = idea["status"] == Status.NEEDS_REVISION
            if needs_revision:
                st.warning("Your reviewer asked for changes. Read their comments, then edit and resubmit below.")
            if idea["revision_count"]:
                st.caption(f"✏️ Revised {idea['revision_count']} time(s)")
            with st.expander(f"Details & comments ({idea['comment_count']})", expanded=needs_revision):
                st.markdown(f"**Description**  \n{idea['description']}")
                st.markdown(f"**Expected impact**  \n{idea['expected_impact']}")
                st.markdown("**Comments**")
                render_comments(db.list_comments(idea["id"]))
                st.markdown("**Status history**")
                render_history(db.list_status_history(idea["id"]))
            items = db.list_milestones(idea["id"])
            if items:
                st.markdown("**🏁 Milestones**")
                milestones_view.render_list(items, idea["submitter"])
            if needs_revision:
                _revise_form(idea)


def _revise_form(idea: dict) -> None:
    """Edit the description of an idea in Needs Revision and send it back for review."""
    with st.form(f"revise_{idea['id']}", border=True):
        st.markdown("##### ✏️ Edit and resubmit")
        description = st.text_area(
            "Description *", value=idea["description"], height=180, max_chars=4000,
            key=f"revise_desc_{idea['id']}",
        )
        note = st.text_area(
            "Note to your reviewer (optional)", height=70, key=f"revise_note_{idea['id']}",
            placeholder="What did you change?",
        )
        if not st.form_submit_button("Resubmit for review", type="primary"):
            return

    description = description.strip()
    if description == idea["description"].strip():
        st.warning("Change the description before resubmitting.")
        return
    try:
        IdeaInput(title=idea["title"], department=idea["department"],
                  description=description, expected_impact=idea["expected_impact"])
    except ValidationError as e:
        for err in e.errors():
            st.error(f"**{FIELD_LABELS.get(str(err['loc'][0]), err['loc'][0])}**: {err['msg']}")
        return

    user = idea["submitter"]
    if not db.revise_idea(idea["id"], user, description):
        st.error("This idea can no longer be edited (its status changed). Refresh the page.")
        return
    if note.strip():
        db.add_comment(idea["id"], user, note)

    # Re-evaluate right away on the new description. If the AI is unavailable, the old
    # analysis is already cleared, so it is regenerated when the reviewer opens the idea.
    try:
        with st.spinner("Resubmitting and refreshing the AI evaluation…"):
            evaluator.analyze_idea(idea["id"])
        st.session_state.flash = f"{idea['id']} resubmitted for review."
    except ai.AIError:
        st.session_state.flash = (
            f"{idea['id']} resubmitted. The AI evaluation will be refreshed when your reviewer opens it."
        )
    st.rerun()


def _my_groups(user: str, groups: list[dict]) -> None:
    """Groups the reviewer put this submitter's ideas in, with the AI summary."""
    if not groups:
        st.info("None of your ideas are in a group yet. Your reviewer groups related ideas together.")
        return
    st.caption(
        "Your reviewer grouped these related ideas so they can be considered together. "
        "Each idea keeps its own status. Everyone in the group can use its discussion."
    )
    for g in groups:
        with st.container(border=True):
            st.markdown(f"#### 🗂️ {g['name']}")
            st.caption(f"Grouped by {g['created_by']} on {fmt_ts(g['created_at'])}")
            for m in g["members"]:
                who = "**you**" if m["submitter"].lower() == user.lower() else m["submitter"]
                st.markdown(f"- `{m['id']}` **{m['title']}** · {who} · {status_badge(m['status'])}")
            t_summary, t_chat = st.tabs(["🤖 AI summary", "💬 Discussion"])
            with t_summary:
                group_summary_view.render(g)
            with t_chat:
                group_discussion.render(g, user)
