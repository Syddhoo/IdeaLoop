"""Group discussion: comments shared by a group's reviewer and submitters.

The panel refreshes itself so members see each other's posts without clicking.
"""
import streamlit as st

from idealoop import auth, db
from idealoop.views.common import fmt_ts

REFRESH_EVERY = "15s"


def render(group: dict, user: str, read_only: bool = False) -> None:
    if read_only:
        _thread(group, user, read_only=True)
    else:
        _live_thread(group, user)


@st.fragment(run_every=REFRESH_EVERY)
def _live_thread(group: dict, user: str) -> None:
    _thread(group, user, read_only=False)


def _thread(group: dict, user: str, read_only: bool) -> None:
    gid = group["id"]
    comments = db.list_group_comments(gid)

    if not comments:
        st.caption("No comments yet." if read_only else "No comments yet. Start the discussion below.")
    for c in comments:
        avatar = "🧑‍⚖️" if auth.get_role(c["author"]) == auth.ROLE_REVIEWER else "🙋"
        with st.chat_message(c["author"], avatar=avatar):
            st.markdown(f"**{c['author']}** · {fmt_ts(c['created_at'])}")
            st.write(c["body"])

    if read_only:
        st.caption("🗄️ This group was ungrouped, so its discussion is read-only.")
        return

    with st.form(f"group_comment_{gid}", clear_on_submit=True, border=False):
        body = st.text_area(
            "Add a comment", height=80, key=f"group_comment_body_{gid}",
            placeholder="Share an update with the group…",
        )
        if st.form_submit_button("Post"):
            try:
                db.add_group_comment(gid, user, body)
            except db.GroupError as e:
                st.warning(str(e))
                return
            st.rerun()
