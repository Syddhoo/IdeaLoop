"""Milestones of an approved idea: one-line cards that expand for details, each with a
status dropdown the idea's submitter and reviewer can both update."""
import streamlit as st

from idealoop import db
from idealoop.ai import milestones as milestone_service
from idealoop.views.common import fmt_ts

# Icon + text for every status, so status never depends on color alone.
STATUS_ICONS = {"Not started": "⚪", "In progress": "🔵", "Blocked": "🔴", "Done": "✅"}


def _status_label(status: str) -> str:
    return f"{STATUS_ICONS.get(status, '')} {status}"


def _on_status_change(milestone_id: int, key: str, user: str) -> None:
    try:
        milestone_service.update_status(milestone_id, st.session_state[key], user)
        st.session_state.flash = f"Milestone marked {st.session_state[key]}."
    except db.MilestoneError as e:
        st.session_state.flash_error = str(e)


def render_list(milestones: list[dict], user: str, editable: bool = True) -> None:
    done = sum(m["status"] == "Done" for m in milestones)
    st.progress(done / len(milestones), text=f"{done} of {len(milestones)} milestones done")

    for m in milestones:
        card, status_col = st.columns([5, 2], vertical_alignment="top")
        with card:
            with st.expander(f"{STATUS_ICONS.get(m['status'], '')} {m['position']}. {m['title']} · ⏱ {m['duration']}"):
                st.markdown(m["description"])
                st.markdown(f":green[✓ Done when:] {m['done_when']}")
                if m["status_by"]:
                    st.caption(f"Status set to {m['status']} by {m['status_by']} on {fmt_ts(m['status_at'])}")
        with status_col:
            key = f"milestone_status_{m['id']}"
            st.session_state[key] = m["status"]  # always show the saved value (others may change it)
            st.selectbox(
                "Status", db.MILESTONE_STATUSES, key=key, format_func=_status_label,
                label_visibility="collapsed", disabled=not editable,
                on_change=_on_status_change, args=(m["id"], key, user),
            )

    first = milestones[0]
    st.caption(
        f"Defined by {first['created_by']} on {fmt_ts(first['created_at'])} · "
        f"AI: {first['provider'].title()} · {first['model']}"
    )
