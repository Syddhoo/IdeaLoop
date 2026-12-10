"""UI helpers shared by the submitter and reviewer views."""
from datetime import datetime

import streamlit as st

from ideapool import auth
from ideapool.models import STATUS_COLORS


def status_badge(status: str) -> str:
    """Markdown for a colored status badge."""
    color = STATUS_COLORS.get(status, "gray")
    return f":{color}-badge[{status}]"


def fmt_ts(ts: str) -> str:
    return datetime.fromisoformat(ts).strftime("%d %b %Y, %H:%M")


def show_flash() -> None:
    """Show a message queued before the last st.rerun()."""
    if msg := st.session_state.pop("flash", None):
        st.toast(msg, icon="✅")
    if msg := st.session_state.pop("flash_error", None):
        st.toast(msg, icon="⚠️")


def render_comments(comments: list[dict]) -> None:
    if not comments:
        st.caption("No comments yet.")
        return
    for c in comments:
        avatar = "🧑‍⚖️" if auth.get_role(c["author"]) == auth.ROLE_REVIEWER else "🙋"
        with st.chat_message(c["author"], avatar=avatar):
            st.markdown(f"**{c['author']}** · {fmt_ts(c['created_at'])}")
            st.write(c["body"])


def render_history(history: list[dict]) -> None:
    for h in history:
        change = (
            status_badge(h["to_status"]) if not h["from_status"]
            else f"{status_badge(h['from_status'])} → {status_badge(h['to_status'])}"
        )
        st.markdown(f"{change}  \n:gray[by {h['changed_by']} · {fmt_ts(h['created_at'])}]")
