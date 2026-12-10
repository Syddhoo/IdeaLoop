"""IdeaLoop - Streamlit entry point.

Run with:  streamlit run app.py

Shows the landing page until a user is chosen, then routes to the submitter or
reviewer view based on the username prefix.
"""
import streamlit as st

from idealoop import auth, config, db
from idealoop.views import landing, reviewer, submitter

st.set_page_config(page_title=config.APP_NAME, page_icon=str(config.LOGO_MARK_PATH), layout="wide")


@st.cache_resource
def _init_db() -> bool:
    db.init_db()
    return True


_init_db()

user = st.session_state.get("user")
role = auth.get_role(user) if user else None

if not role:
    st.session_state.pop("user", None)
    landing.render()
    st.stop()

with st.sidebar:
    st.image(str(config.LOGO_PATH), width=120)
    st.markdown(f"Signed in as **{user}**  \n:gray[{role.title()}]")
    assignments = auth.load_assignments()
    if role == auth.ROLE_REVIEWER:
        st.caption("Reviews: " + (", ".join(auth.submitters_for_reviewer(user, assignments)) or "nobody yet"))
    else:
        st.caption(f"Reviewer: {auth.reviewer_for_submitter(user, assignments) or 'not assigned'}")
    if st.button("Switch user", width="stretch"):
        st.session_state.clear()
        st.rerun()

if role == auth.ROLE_SUBMITTER:
    submitter.render(user)
else:
    reviewer.render(user)
