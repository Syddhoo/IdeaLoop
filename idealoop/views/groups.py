"""Reviewer's Groups tab: group two or more of their submitters' ideas together.

Grouping only collects ideas; it does not change their status, comments or AI results.
"""
import streamlit as st

from idealoop import db
from idealoop.ai import evaluator
from idealoop.views import group_discussion, group_summary_view
from idealoop.views.common import fmt_ts, status_badge

# Cluster markers: color + letter, so overlap clusters never depend on color alone.
CLUSTER_STYLES = [("🔵", "blue"), ("🟠", "orange"), ("🟢", "green"),
                  ("🟣", "violet"), ("🔴", "red"), ("⚪", "gray")]


def _cluster_tags(idea_ids: list[str]) -> tuple[list[tuple[str, str, list[str]]], dict[str, str]]:
    """Overlap clusters among these ideas as (marker, badge color, ids), plus idea id -> marker."""
    clusters, tag_of = [], {}
    for n, ids in enumerate(evaluator.overlap_clusters(idea_ids)):
        emoji, color = CLUSTER_STYLES[n % len(CLUSTER_STYLES)]
        marker = f"{emoji}{chr(ord('A') + n % 26)}"
        clusters.append((marker, color, ids))
        tag_of.update({i: marker for i in ids})
    return clusters, tag_of


def render(user: str, ideas: list[dict], groups: list[dict]) -> None:
    by_id = {i["id"]: i for i in ideas}
    grouped = {m["id"] for g in groups for m in g["members"]}
    ungrouped = [i["id"] for i in ideas if i["id"] not in grouped]

    clusters, tag_of = _cluster_tags(list(by_id))
    group_name = {m["id"]: g["name"] for g in groups for m in g["members"]}

    def label(idea_id: str) -> str:
        i = by_id[idea_id]
        marker = f"{tag_of[idea_id]}  " if idea_id in tag_of else ""
        return f"{marker}{idea_id} · {i['title']} · {i['submitter']}"

    st.caption(
        "Group related ideas from your submitters so they are reviewed together. "
        "Grouping doesn't change an idea's status. Each idea can be in one group. "
        "The AI writes a summary of each group, which its submitters can also see."
    )

    ver = st.session_state.get("group_form_ver", 0)
    with st.form(f"new_group_{ver}", border=True):
        st.markdown("##### ➕ New group")
        name = st.text_input("Group name", placeholder="e.g. Staging environment booking")
        _legend(clusters, by_id, group_name)
        picked = st.multiselect(
            f"Ideas (at least {db.MIN_GROUP_SIZE})", ungrouped, format_func=label,
            placeholder="Choose ideas…" if len(ungrouped) >= db.MIN_GROUP_SIZE else "Not enough ungrouped ideas",
        )
        if st.form_submit_button("Create group", type="primary"):
            _guarded(lambda: db.create_group(name, _own(picked, by_id), user),
                     success=f"Group created with {len(picked)} ideas.", bump="group_form_ver")

    if not groups:
        st.info("No groups yet.")
    for g in groups:
        _group_card(g, user, ungrouped, label, tag_of)

    archived = db.list_archived_groups(list(by_id))
    if archived:
        with st.expander(f"🗄️ Archived groups ({len(archived)})"):
            st.caption("Ungrouped groups, kept with their discussion as read-only history.")
            for g in archived:
                with st.container(border=True):
                    st.markdown(f"**🗂️ {g['name']}**")
                    st.caption(
                        f"Ungrouped by {g['dissolved_by']} on {fmt_ts(g['dissolved_at'])} · past ideas: "
                        + ", ".join(f"{m['id']} ({m['submitter']})" for m in g["members"])
                    )
                    group_discussion.render(g, user, read_only=True)


def _legend(clusters: list, by_id: dict, group_name: dict[str, str]) -> None:
    """Explain the overlap markers shown in the idea pickers."""
    if not clusters:
        st.caption("No overlapping ideas detected yet. Overlaps come from the AI analysis "
                   "(open the ideas or use **Analyze all** in the Queue tab).")
        return
    lines = ["**Overlapping ideas** (same marker = the AI found them overlapping):"]
    for marker, color, ids in clusters:
        items = ", ".join(
            f"`{i}` {by_id[i]['title']}" + (f" :gray[(in group '{group_name[i]}')]" if i in group_name else "")
            for i in ids
        )
        lines.append(f"- :{color}-badge[{marker}] {items}")
    st.markdown("\n".join(lines))


def _group_card(group: dict, user: str, ungrouped: list[str], label, tag_of: dict[str, str]) -> None:
    gid = group["id"]
    with st.container(border=True):
        st.markdown(f"#### 🗂️ {group['name']}")
        st.caption(
            f"{len(group['members'])} ideas · created by {group['created_by']} on {fmt_ts(group['created_at'])}"
        )
        for m in group["members"]:
            text, btn = st.columns([6, 1], vertical_alignment="center")
            marker = f"{tag_of[m['id']]} " if m["id"] in tag_of else ""
            text.markdown(
                f"{marker}`{m['id']}` **{m['title']}** · {m['submitter']} · {status_badge(m['status'])}"
            )
            if btn.button("Remove", key=f"ungroup_{gid}_{m['id']}", width="stretch"):
                dissolved = db.remove_from_group(m["id"], user)
                st.session_state.flash = (
                    f"Removed {m['id']}. The group was archived (a group needs at least "
                    f"{db.MIN_GROUP_SIZE} ideas)." if dissolved else f"Removed {m['id']} from the group."
                )
                _refresh()

        with st.expander("Edit group"):
            with st.form(f"edit_group_{gid}", border=False):
                new_name = st.text_input("Name", value=group["name"], key=f"group_name_{gid}")
                to_add = st.multiselect("Add ideas", ungrouped, format_func=label, key=f"group_add_{gid}")
                if st.form_submit_button("Save changes"):
                    def save() -> None:
                        db.rename_group(gid, new_name)
                        db.add_to_group(gid, _own(to_add, {i: True for i in ungrouped}), user)
                    _guarded(save, success="Group updated.")
            if st.button("🗄️ Ungroup", key=f"delete_group_{gid}",
                         help="Archive the group. Its discussion is kept read-only; the ideas are not changed."):
                db.dissolve_group(gid, user)
                st.session_state.flash = f"Group '{group['name']}' ungrouped and archived."
                _refresh()

        t_summary, t_chat = st.tabs(["🤖 AI summary", "💬 Discussion"])
        with t_summary:
            group_summary_view.render(group)
        with t_chat:
            group_discussion.render(group, user)


def _own(idea_ids: list[str], allowed: dict) -> list[str]:
    """Defensive check: a reviewer can only group ideas from their own queue."""
    if not set(idea_ids) <= set(allowed):
        raise db.GroupError("You can only group ideas from your own submitters.")
    return idea_ids


def _guarded(action, success: str, bump: str | None = None) -> None:
    try:
        action()
    except db.GroupError as e:
        st.error(str(e))
        return
    st.session_state.flash = success
    if bump:
        st.session_state[bump] = st.session_state.get(bump, 0) + 1
    _refresh()


def _refresh() -> None:
    st.session_state.queue_ver = st.session_state.get("queue_ver", 0) + 1
    st.rerun()
