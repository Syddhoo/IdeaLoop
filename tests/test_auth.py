from ideapool import auth

ASSIGN = {"Reviewer_1": ["Submitter_1", "Submitter_2"], "Reviewer_2": ["Submitter_3"]}


def test_role_from_prefix_is_case_insensitive():
    assert auth.get_role("Submitter_1") == auth.ROLE_SUBMITTER
    assert auth.get_role("SUBMITTER_9") == auth.ROLE_SUBMITTER
    assert auth.get_role("reviewer_2") == auth.ROLE_REVIEWER
    assert auth.get_role("Admin_1") is None


def test_assignment_lookups():
    assert auth.submitters_for_reviewer("reviewer_1", ASSIGN) == ["Submitter_1", "Submitter_2"]
    assert auth.submitters_for_reviewer("Reviewer_9", ASSIGN) == []
    assert auth.reviewer_for_submitter("submitter_3", ASSIGN) == "Reviewer_2"
    assert auth.reviewer_for_submitter("Submitter_9", ASSIGN) is None


def test_bundled_data_files_load():
    users = auth.load_users()
    assert "Submitter_1" in users and "Reviewer_1" in users
    assert auth.load_assignments()["Reviewer_1"] == ["Submitter_1", "Submitter_2"]
