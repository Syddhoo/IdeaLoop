"""Landing page: pick a hardcoded user from a dropdown and enter."""
import streamlit as st

from idealoop import auth, config


def render() -> None:
    users = [u for u in auth.load_users() if auth.get_role(u)]

    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        _, logo, _ = st.columns([1, 1, 1])
        logo.image(str(config.LOGO_PATH), width="stretch")
        st.markdown(
            "Submit ideas, get AI-powered evaluation, and move the best ones from "
            "**submission → review → approval**."
        )
        with st.form("login", border=True):
            user = st.selectbox(
                "Who are you?",
                users,
                index=None,
                placeholder="Select a user…",
                format_func=lambda u: f"{u}  ·  {auth.get_role(u).title()}",
            )
            if st.form_submit_button("Enter", type="primary", width="stretch"):
                if user:
                    st.session_state.user = user
                    st.rerun()
                st.warning("Please select a user first.")
        st.caption("Demo mode: no password. Submitters submit ideas; reviewers review them.")
