"""Structured output the AI must return. Shared by every provider.

Range limits are enforced with validators rather than schema keywords, because
not every provider's structured-output mode supports minimum/maximum.
"""
from typing import Literal

from pydantic import BaseModel, field_validator


class CriterionScore(BaseModel):
    score: int
    rationale: str

    @field_validator("score")
    @classmethod
    def _clamp(cls, v: int) -> int:
        return max(1, min(10, v))


class Evaluation(BaseModel):
    feasibility: CriterionScore
    business_impact: CriterionScore
    cost_effort: CriterionScore
    strategic_alignment: CriterionScore
    summary: str
    recommendation: Literal["Approve", "Needs Revision", "Park"]
    recommendation_reason: str


class Suggestions(BaseModel):
    suggested_title: str
    mvp_scope: str
    risks_and_edge_cases: list[str]
    success_metrics: list[str]
    open_questions: list[str]


class DuplicateMatch(BaseModel):
    idea_id: str
    similarity: int
    relationship: Literal["duplicate", "overlapping", "related"]
    overlap: str
    recommendation: str

    @field_validator("similarity")
    @classmethod
    def _clamp(cls, v: int) -> int:
        return max(0, min(100, v))


class IdeaAnalysis(BaseModel):
    evaluation: Evaluation
    suggestions: Suggestions
    duplicates: list[DuplicateMatch]


class IdeaRole(BaseModel):
    idea_id: str
    contribution: str


class GroupSummary(BaseModel):
    """AI summary of a group of related ideas. Read by the reviewer AND the submitters."""
    suggested_title: str
    summary: str
    shared_problem: str
    idea_roles: list[IdeaRole]
    combined_approach: str
    next_steps: list[str]


class Milestone(BaseModel):
    title: str
    description: str
    done_when: str
    duration: str


class MilestonePlan(BaseModel):
    milestones: list[Milestone]
