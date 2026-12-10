"""AI group summary panel, shown to the reviewer (Groups tab) and to submitters (their Groups tab)."""
import streamlit as st

from ideapool import ai
from ideapool.ai import group_summary
from ideapool.views.common import fmt_ts


def render(group: dict) -> None:
    """Show the group's AI summary, generating it first if it is missing or outdated."""
    errors: dict[str, str] = st.session_state.setdefault("group_ai_errors", {})
    # Errors are remembered per group *content*, so a failed call isn't repeated on every
    # rerun, but a changed group gets a fresh attempt.
    key = f"{group['id']}:{group_summary.signature(group['members'])}"

    stored = group_summary.get_summary(group)
    if (stored is None or stored.stale) and key not in errors:
        try:
            with st.spinner("🤖 Writing the AI summary for this group…"):
                stored = group_summary.summarize_group(group)
        except ai.AIError as e:
            errors[key] = str(e)

    st.markdown("##### 🤖 AI group summary")
    if key in errors:
        st.warning(f"The AI summary couldn't be updated: {errors[key]}")
        if st.button("🔄 Retry summary", key=f"retry_group_summary_{group['id']}"):
            errors.pop(key, None)
            st.rerun()
        if stored is None:
            return
        st.caption("Showing the previous summary. The group has changed since it was written.")

    s = stored.summary
    titles = {m["id"]: m["title"] for m in group["members"]}
    st.markdown(f"**{s.suggested_title}**")
    st.markdown(s.summary)
    st.markdown(f"**Shared problem:** {s.shared_problem}")
    if s.idea_roles:
        st.markdown(
            "**What each idea adds**\n"
            + "\n".join(f"- `{r.idea_id}` {titles.get(r.idea_id, '')}: {r.contribution}" for r in s.idea_roles)
        )
    st.markdown(f"**How they could work together**  \n{s.combined_approach}")
    if s.next_steps:
        st.markdown("**Next steps**\n" + "\n".join(f"- {step}" for step in s.next_steps))
    st.caption(f"AI summary · {stored.provider.title()} · {stored.model} · {fmt_ts(stored.created_at)}")
