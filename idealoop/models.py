"""Domain models: idea input validation and the review status workflow."""
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Status(StrEnum):
    SUBMITTED = "Submitted"
    UNDER_REVIEW = "Under Review"
    APPROVED = "Approved"
    NEEDS_REVISION = "Needs Revision"
    PARKED = "Parked"


# Colors usable in Streamlit markdown badges, e.g. ":green-badge[Approved]".
STATUS_COLORS = {
    Status.SUBMITTED: "blue",
    Status.UNDER_REVIEW: "orange",
    Status.APPROVED: "green",
    Status.NEEDS_REVISION: "red",
    Status.PARKED: "gray",
}

# Statuses a reviewer can move an idea to.
REVIEWER_DECISIONS = [Status.UNDER_REVIEW, Status.APPROVED, Status.NEEDS_REVISION, Status.PARKED]
# Decisions that must come with a comment so the submitter knows why.
COMMENT_REQUIRED = {Status.NEEDS_REVISION, Status.PARKED}

DEPARTMENTS = ["Admin", "DBA", "Dev", "DevOps", "Finance", "HR", "PMO", "QA", "Other"]


class IdeaInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=120)
    department: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=10, max_length=4000)
    expected_impact: str = Field(min_length=3, max_length=1000)


FIELD_LABELS = {
    "title": "Title",
    "department": "Department",
    "description": "Description",
    "expected_impact": "Expected impact",
}
