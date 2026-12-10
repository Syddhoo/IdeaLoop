"""Reviewer view: queue of ideas from assigned submitters, AI analysis, comments and decisions."""
import pandas as pd
import streamlit as st

from ideapool import ai, auth, db
from ideapool.ai import evaluator, milestones
from ideapool.ai.evaluator import CRITERIA, StoredAnalysis
from ideapool.models import COMMENT_REQUIRED, REVIEWER_DECISIONS, Status
from ideapool.views import groups as groups_view
from ideapool.views import milestones_view
from ideapool.views.common import fmt_ts, render_comments, render_history, show_flash, status_badge

NO_CHANGE = "Keep current status"
RECOMMENDATION_STYLE = {  # icon + label, never color alone
    "Approve": ("✅", "green"),
    "Needs Revision": ("✏️", "orange"),
    "Park": ("⏸️", "gray"),
}
RELATIONSHIP_STYLE = {"duplicate": "red", "overlapping": "orange", "related": "blue"}


def render(user: str) -> None:
    show_flash()
    assigned = auth.submitters_for_reviewer(user, auth.load_assignments())

    st.title("🧑‍⚖️ Review queue")
    if not assigned:
        st.warning(f"No submitters are assigned to {user}. Check data/reviewer_assignments.json.")
        return
    st.caption(
        "Reviewing ideas from: " + ", ".join(f"**{s}**" for s in assigned)
        + f" · AI: {ai.provider_label()}"
    )

    ideas = db.list_ideas(assigned)
    overlaps = evaluator.cross_submitter_overlaps()
    count = lambda *s: sum(i["status"] in s for i in ideas)  # noqa: E731
    cols = st.columns(5)
    cols[0].metric("Total", len(ideas))
    cols[1].metric("New", count(Status.SUBMITTED))
    cols[2].metric("Under review", count(Status.UNDER_REVIEW))
    cols[3].metric("Approved", count(Status.APPROVED))
    cols[4].metric("Needs revision / Parked", count(Status.NEEDS_REVISION, Status.PARKED))

    groups = db.list_groups([i["id"] for i in ideas])
    group_of = {m["id"]: g for g in groups for m in g["members"]}

    # Tab labels stay constant so the selected tab survives reruns.
    tab_queue, tab_groups = st.tabs(["📋 Queue", "🗂️ Groups"])
    with tab_queue:
        _queue(user, ideas, overlaps, group_of)
    with tab_groups:
        groups_view.render(user, ideas, groups)


def _queue(user: str, ideas: list[dict], overlaps: dict[str, list[str]], group_of: dict[str, dict]) -> None:
    f_col, b_col = st.columns([4, 1], vertical_alignment="bottom")
    with f_col:
        flt = st.segmented_control(
            "Filter by status", ["All", *Status], default="All", key="status_filter"
        ) or "All"
    pending = [i for i in ideas if i["ai_score"] is None]
    with b_col:
        if st.button(f"🤖 Analyze all ({len(pending)})", disabled=not pending, width="stretch",
                     help="Run the AI analysis for every idea in your queue that doesn't have one yet."):
            _analyze_many(pending)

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
                "Status": [i["status"] + (" ✏️" if i["revision_count"] else "") for i in shown],
                "Group": [group_of[i["id"]]["name"] if i["id"] in group_of else "" for i in shown],
                "Overlaps with": [overlaps.get(i["id"], []) for i in shown],
                "AI score": [i["ai_score"] for i in shown],
                "AI suggests": [i["ai_recommendation"] or "" for i in shown],
                "Submitted": [fmt_ts(i["created_at"]) for i in shown],
                "💬": [i["comment_count"] for i in shown],
            }
        )
        st.caption("Click a row to open the idea. The AI analysis runs the first time an idea is opened."
                   " ✏️ = revised by the submitter.")
        # The key changes with the filter and after each action, so a stale row
        # selection never points at a different idea.
        event = st.dataframe(
            df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            key=f"queue_{flt}_{st.session_state.get('queue_ver', 0)}",
            column_config={
                "Overlaps with": st.column_config.ListColumn(
                    "Overlaps with",
                    help="Ideas from other submitters that the AI found duplicate or overlapping.",
                ),
                "AI score": st.column_config.ProgressColumn(
                    "AI score", min_value=0, max_value=10, format="%.1f",
                    help="Weighted AI score out of 10. Empty until analyzed.",
                ),
            },
        )
        if event.selection.rows:
            st.session_state.selected_idea = df.iloc[event.selection.rows[0]]["ID"]

    selected = st.session_state.get("selected_idea")
    idea = next((i for i in ideas if i["id"] == selected), None)
    if idea:
        st.divider()
        _detail(idea, user, overlaps.get(idea["id"], []), group_of.get(idea["id"]))


# --- AI runs ------------------------------------------------------------------------

def _ai_errors() -> dict[str, str]:
    return st.session_state.setdefault("ai_errors", {})


def _run_analysis(idea_id: str) -> StoredAnalysis | None:
    try:
        with st.spinner(f"🤖 Analyzing {idea_id} with {ai.provider_label()}…"):
            result = evaluator.analyze_idea(idea_id)
        _ai_errors().pop(idea_id, None)
        return result
    except ai.AIError as e:
        _ai_errors()[idea_id] = str(e)
        return None


def _analyze_many(ideas: list[dict]) -> None:
    bar = st.progress(0.0, text="Starting AI analysis…")
    done = 0
    for n, idea in enumerate(ideas, start=1):
        bar.progress((n - 1) / len(ideas), text=f"Analyzing {idea['id']} ({n}/{len(ideas)})…")
        try:
            evaluator.analyze_idea(idea["id"])
            _ai_errors().pop(idea["id"], None)
            done += 1
        except ai.AIError as e:
            st.error(f"Stopped at {idea['id']}: {e}")
            break
    bar.empty()
    if done:
        st.session_state.flash = f"AI analysis finished for {done} idea(s)."
        st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
        st.rerun()


# --- Idea detail --------------------------------------------------------------------

def _detail(idea: dict, user: str, overlaps_with: list[str], group: dict | None = None) -> None:
    st.subheader(idea["title"])
    st.markdown(
        f"`{idea['id']}` · by **{idea['submitter']}** · {idea['department']}"
        f" · submitted {fmt_ts(idea['created_at'])} · {status_badge(idea['status'])}"
    )
    badges = [f":orange-badge[🔁 Overlaps with {other}]" for other in overlaps_with]
    if group:
        others = ", ".join(m["id"] for m in group["members"] if m["id"] != idea["id"])
        badges.insert(0, f":violet-badge[🗂️ {group['name']}] :gray[grouped with {others}]")
    if badges:
        st.markdown(" ".join(badges))

    stored = evaluator.get_analysis(idea["id"])
    if stored is None and idea["id"] not in _ai_errors():
        if _run_analysis(idea["id"]):
            st.rerun()  # refresh the queue's AI score and overlap tags too

    left, right = st.columns([3, 2], gap="large")
    with left:
        _ai_header(idea, stored)
        t_idea, t_eval, t_dup, t_sugg, t_ms = st.tabs(
            ["📄 Idea", "🤖 AI evaluation", "🔁 Duplicates & overlap", "💡 Improvement suggestions",
             "🏁 Milestones"]
        )
        with t_idea:
            st.markdown(f"**Description**  \n{idea['description']}")
            st.markdown(f"**Expected impact**  \n{idea['expected_impact']}")
            _revisions(idea)
        if stored:
            with t_eval:
                _evaluation(stored, _score_before_revision(idea["id"], stored))
            with t_dup:
                _duplicates(idea, stored, user)
            with t_sugg:
                _suggestions(idea, stored)
        else:
            for tab in (t_eval, t_dup, t_sugg):
                with tab:
                    st.info("No AI analysis yet. See the message above.")
        with t_ms:
            _milestones(idea, user)

    with right:
        _decision_form(idea, user)
        st.markdown("##### 💬 Discussion")
        render_comments(db.list_comments(idea["id"]))
        with st.expander("🕓 Status history"):
            render_history(db.list_status_history(idea["id"]))


def _ai_header(idea: dict, stored: StoredAnalysis | None) -> None:
    """One line above the tabs: who produced the analysis, plus a re-run button."""
    info, btn = st.columns([4, 1], vertical_alignment="center")
    error = _ai_errors().get(idea["id"])
    with info:
        if error:
            st.error(f"AI analysis failed: {error}")
        elif stored:
            icon, color = RECOMMENDATION_STYLE[stored.analysis.evaluation.recommendation]
            st.markdown(
                f"🤖 **AI score {stored.overall_score:.1f}/10** · "
                f":{color}-badge[{icon} {stored.analysis.evaluation.recommendation}]  \n"
                f":gray[{stored.provider.title()} · {stored.model} · {fmt_ts(stored.created_at)}]"
            )
    with btn:
        label = "Retry" if error or not stored else "Re-run AI"
        if st.button(f"🔄 {label}", key=f"rerun_{idea['id']}", width="stretch"):
            if _run_analysis(idea["id"]):
                st.session_state.flash = f"AI analysis updated for {idea['id']}."
            st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
            st.rerun()


def _score_before_revision(idea_id: str, stored: StoredAnalysis) -> float | None:
    """AI score of the previous description, if this analysis is of a revised description."""
    revisions = db.list_revisions(idea_id)
    if revisions and revisions[0]["previous_ai_score"] is not None \
            and stored.created_at >= revisions[0]["created_at"]:
        return revisions[0]["previous_ai_score"]
    return None


def _evaluation(stored: StoredAnalysis, previous_score: float | None = None) -> None:
    ev = stored.analysis.evaluation
    icon, _ = RECOMMENDATION_STYLE[ev.recommendation]
    c1, c2 = st.columns(2)
    delta = None if previous_score is None else round(stored.overall_score - previous_score, 1)
    c1.metric(
        "Overall score", f"{stored.overall_score:.1f} / 10", delta=delta,
        help=None if delta is None else f"Change since the revision (previous score {previous_score:.1f}).",
    )
    c2.metric("AI recommendation", f"{icon} {ev.recommendation}")
    st.markdown(ev.summary)
    st.caption(f"Why: {ev.recommendation_reason}")

    for key, (label, weight, high_means) in CRITERIA.items():
        crit = getattr(ev, key)
        st.markdown(f"**{label}** · {crit.score}/10 :gray[(weight {weight:.0%}; high = {high_means})]")
        st.progress(crit.score / 10)
        st.caption(crit.rationale)
    st.caption("Overall score = weighted average of the four criteria, computed by IdeaPool.")


def _duplicates(idea: dict, stored: StoredAnalysis, user: str) -> None:
    team = sorted(evaluator.team_of(idea["submitter"]))
    st.caption("Compared with ideas from your submitters only.")
    newer = db.count_ideas_created_after(stored.created_at, team)
    if newer:
        st.info(f"{newer} idea(s) were submitted after this analysis. Click **Re-run AI** to include them.")

    my_group = db.group_id_of(idea["id"])
    matches = evaluator.visible_matches(idea, stored)
    if not matches:
        st.success("No overlapping ideas found among your submitters' ideas.")
    for m in matches:
        other = db.get_idea(m.idea_id)
        if other is None:  # idea was deleted since the analysis
            continue
        with st.container(border=True):
            st.markdown(
                f"**{other['title']}**  \n`{other['id']}` · by {other['submitter']} · {other['department']}"
                f" · {status_badge(other['status'])} · "
                f":{RELATIONSHIP_STYLE[m.relationship]}-badge[{m.relationship.title()}]"
            )
            st.progress(m.similarity / 100, text=f"{m.similarity}% overlap")
            st.markdown(f"**How they overlap:** {m.overlap}")
            st.markdown(f"**Suggestion:** {m.recommendation}")
            if my_group is not None and db.group_id_of(m.idea_id) == my_group:
                st.caption("🗂️ Already in the same group")
            elif st.button("🗂️ Group with this idea", key=f"group_{idea['id']}_{m.idea_id}"):
                try:
                    st.session_state.flash = db.group_together(idea["id"], m.idea_id, user, idea["title"])
                except db.GroupError as e:
                    st.error(str(e))
                else:
                    st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
                    st.rerun()

    reverse = [(src, m) for src, m in evaluator.reverse_matches(idea["id"])
               if src not in {d.idea_id for d in matches}]
    if reverse:
        st.markdown("##### Also flagged by other ideas' analyses")
        for src, m in reverse:
            other = db.get_idea(src)
            if other:
                st.markdown(
                    f"- `{src}` **{other['title']}** · {m.similarity}% · "
                    f":{RELATIONSHIP_STYLE[m.relationship]}-badge[{m.relationship.title()}]  \n"
                    f"  {m.overlap}"
                )


def _suggestions(idea: dict, stored: StoredAnalysis) -> None:
    s = stored.analysis.suggestions
    if s.suggested_title.strip().lower() != idea["title"].strip().lower():
        st.markdown(f"**Suggested title:** {s.suggested_title}")
    st.markdown(f"**🎯 MVP scope**  \n{s.mvp_scope}")
    for heading, items in (
        ("⚠️ Risks & edge cases", s.risks_and_edge_cases),
        ("📏 Success metrics", s.success_metrics),
        ("❓ Open questions for the submitter", s.open_questions),
    ):
        if items:
            st.markdown(f"**{heading}**\n" + "\n".join(f"- {item}" for item in items))
    st.caption("Tip: copy useful suggestions into a comment so the submitter sees them.")


def _revisions(idea: dict) -> None:
    revisions = db.list_revisions(idea["id"])
    if not revisions:
        return
    latest = revisions[0]
    st.info(
        f"✏️ Description revised by {latest['edited_by']} on {fmt_ts(latest['created_at'])}"
        + (f" ({len(revisions)} revisions)." if len(revisions) > 1 else ".")
    )
    with st.expander("Previous descriptions"):
        for n, r in enumerate(revisions):
            score = "" if r["previous_ai_score"] is None else f" · AI score then: {r['previous_ai_score']:.1f}"
            st.markdown(f"**Before revision {len(revisions) - n}** :gray[({fmt_ts(r['created_at'])}{score})]")
            st.markdown(f"> {r['old_description']}")



def _milestones(idea: dict, user: str) -> None:
    """Milestones tab: define AI milestones once the idea is approved, then track them."""
    if idea["status"] != Status.APPROVED:
        st.info("Milestones can be defined once the idea is **Approved**.")
        return
    items = db.list_milestones(idea["id"])
    if items:
        milestones_view.render_list(items, user)
        started = any(m["status"] != db.MILESTONE_STATUSES[0] for m in items)
        clicked = st.button(
            "🔄 Regenerate milestones", key=f"milestones_{idea['id']}", type="tertiary", disabled=started,
            help="Work has started, so the milestones can't be regenerated." if started
            else "Replace these milestones with a new AI-generated set.",
        )
    else:
        st.caption("The idea is approved. Let the AI break it into 4-5 delivery milestones.")
        clicked = st.button("🏁 Define Milestones", key=f"milestones_{idea['id']}", type="primary")
    if clicked:
        try:
            with st.spinner("🤖 Defining milestones…"):
                result = milestones.define_milestones(idea["id"], user)
        except (ai.AIError, db.MilestoneError) as e:
            st.error(f"Couldn't define milestones: {e}")
            return
        st.session_state.flash = f"{len(result)} milestones defined for {idea['id']}."
        st.rerun()


def _decision_form(idea: dict, user: str) -> None:
    locked = idea["status"] == Status.APPROVED  # Approved is final
    options = [NO_CHANGE, *(s for s in REVIEWER_DECISIONS if s != idea["status"])]
    with st.form(f"decision_{idea['id']}", clear_on_submit=True, border=True):
        st.markdown("##### Review decision")
        if locked:
            st.caption("🔒 This idea is approved, so its status can no longer be changed. "
                       "You can still add comments.")
            decision = NO_CHANGE
        else:
            decision = st.selectbox("Move to", options)
        comment = st.text_area("Comment for the submitter", height=100, placeholder="Your feedback…")
        if not st.form_submit_button("Save", type="primary"):
            return

    comment = comment.strip()
    if decision == NO_CHANGE and not comment:
        st.warning("Add a comment first." if locked else "Add a comment or choose a new status.")
        return
    if decision in COMMENT_REQUIRED and not comment:
        st.warning(f"Please add a comment explaining why the idea is **{decision}**.")
        return

    if decision != NO_CHANGE:
        try:
            db.update_status(idea["id"], Status(decision), user)
        except db.StatusLockedError as e:
            st.error(str(e))
            return
    if comment:
        db.add_comment(idea["id"], user, comment)
    st.session_state.flash = f"{idea['id']} moved to {decision}." if decision != NO_CHANGE else "Comment added."
    st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
    st.rerun()
