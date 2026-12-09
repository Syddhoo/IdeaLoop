"""Reviewer view: queue of ideas from assigned submitters, idea detail, comments and decisions."""
import pandas as pd
import streamlit as st

from ideapool import auth, db
from ideapool.models import COMMENT_REQUIRED, REVIEWER_DECISIONS, Status
from ideapool.views.common import fmt_ts, render_comments, render_history, show_flash, status_badge

NO_CHANGE = "Keep current status"


def render(user: str) -> None:
    show_flash()
    assigned = auth.submitters_for_reviewer(user, auth.load_assignments())

    st.title("🧑‍⚖️ Review queue")
    if not assigned:
        st.warning(f"No submitters are assigned to {user}. Check data/reviewer_assignments.json.")
        return
    st.caption("Reviewing ideas from: " + ", ".join(f"**{s}**" for s in assigned))

    ideas = db.list_ideas(assigned)
    count = lambda *s: sum(i["status"] in s for i in ideas)  # noqa: E731
    cols = st.columns(5)
    cols[0].metric("Total", len(ideas))
    cols[1].metric("New", count(Status.SUBMITTED))
    cols[2].metric("Under review", count(Status.UNDER_REVIEW))
    cols[3].metric("Approved", count(Status.APPROVED))
    cols[4].metric("Needs revision / Parked", count(Status.NEEDS_REVISION, Status.PARKED))

    flt = st.segmented_control(
        "Filter by status", ["All", *Status], default="All", key="status_filter"
    ) or "All"
    shown = [i for i in ideas if flt == "All" or i["status"] == flt]
    if not shown:
        st.info("No ideas with this status.")
    else:
        df = pd.DataFrame(
            {
                "ID": [i["id"] for i in shown],
                "Title": [i["title"] for i in shown],
                "Submitter": [i["submitter"] for i in shown],
                "Department": [i["department"] for i in shown],
                "Status": [i["status"] for i in shown],
                "Submitted": [fmt_ts(i["created_at"]) for i in shown],
                "💬": [i["comment_count"] for i in shown],
            }
        )
        st.caption("Click a row to open the idea.")
        # The key changes with the filter and after each action, so a stale row
        # selection never points at a different idea.
        event = st.dataframe(
            df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            key=f"queue_{flt}_{st.session_state.get('queue_ver', 0)}",
        )
        if event.selection.rows:
            st.session_state.selected_idea = df.iloc[event.selection.rows[0]]["ID"]

    selected = st.session_state.get("selected_idea")
    idea = next((i for i in ideas if i["id"] == selected), None)
    if idea:
        st.divider()
        _detail(idea, user)


def _detail(idea: dict, user: str) -> None:
    st.subheader(idea["title"])
    st.markdown(
        f"`{idea['id']}` · by **{idea['submitter']}** · {idea['department']}"
        f" · submitted {fmt_ts(idea['created_at'])} · {status_badge(idea['status'])}"
    )

    left, right = st.columns([3, 2], gap="large")
    with left:
        t_idea, t_eval, t_dup, t_sugg = st.tabs(
            ["📄 Idea", "🤖 AI evaluation", "🔁 Duplicates & overlap", "💡 Improvement suggestions"]
        )
        with t_idea:
            st.markdown(f"**Description**  \n{idea['description']}")
            st.markdown(f"**Expected impact**  \n{idea['expected_impact']}")
        with t_eval:
            st.info(
                "**Coming in Phase 2.** Scores for feasibility, business impact, cost/effort "
                "and strategic alignment, each with a short rationale."
            )
        with t_dup:
            st.info(
                "**Coming in Phase 2.** Similar or overlapping ideas, how they overlap, "
                "and options to merge or link them."
            )
        with t_sugg:
            st.info(
                "**Coming in Phase 2.** Suggested refinements: MVP scope, risks and edge cases, "
                "and success metrics."
            )

    with right:
        _decision_form(idea, user)
        st.markdown("##### 💬 Discussion")
        render_comments(db.list_comments(idea["id"]))
        with st.expander("🕓 Status history"):
            render_history(db.list_status_history(idea["id"]))


def _decision_form(idea: dict, user: str) -> None:
    options = [NO_CHANGE, *(s for s in REVIEWER_DECISIONS if s != idea["status"])]
    with st.form(f"decision_{idea['id']}", clear_on_submit=True, border=True):
        st.markdown("##### Review decision")
        decision = st.selectbox("Move to", options)
        comment = st.text_area("Comment for the submitter", height=100, placeholder="Your feedback…")
        if not st.form_submit_button("Save", type="primary"):
            return

    comment = comment.strip()
    if decision == NO_CHANGE and not comment:
        st.warning("Add a comment or choose a new status.")
        return
    if decision in COMMENT_REQUIRED and not comment:
        st.warning(f"Please add a comment explaining why the idea is **{decision}**.")
        return

    if comment:
        db.add_comment(idea["id"], user, comment)
    if decision != NO_CHANGE:
        db.update_status(idea["id"], Status(decision), user)
        st.session_state.flash = f"{idea['id']} moved to {decision}."
    else:
        st.session_state.flash = "Comment added."
    st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
    st.rerun()
