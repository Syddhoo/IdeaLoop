import pytest

from ideapool import db
from ideapool.ai import evaluator
from ideapool.ai.schemas import (
    CriterionScore, DuplicateMatch, Evaluation, IdeaAnalysis, Suggestions,
)


class FakeProvider:
    """Stands in for Gemini/Claude: returns a canned analysis and records the prompts."""
    name = "fake"
    model = "fake-model"

    def __init__(self):
        self.calls = []

    def generate(self, system, prompt, schema):
        self.calls.append(prompt)
        return IdeaAnalysis(
            evaluation=Evaluation(
                feasibility=CriterionScore(score=8, rationale="Uses existing tools."),
                business_impact=CriterionScore(score=12, rationale="Saves hours."),  # clamped to 10
                cost_effort=CriterionScore(score=6, rationale="A few weeks."),
                strategic_alignment=CriterionScore(score=7, rationale="Improves delivery."),
                summary="Solid idea.",
                recommendation="Approve",
                recommendation_reason="Clear and valuable.",
            ),
            suggestions=Suggestions(
                suggested_title="Better title",
                mvp_scope="Start with one squad.",
                risks_and_edge_cases=["Idle detection may be wrong"],
                success_metrics=["Booking conflicts per week drop to 0"],
                open_questions=[],
            ),
            duplicates=[
                DuplicateMatch(idea_id="IDEA-002", similarity=85, relationship="duplicate",
                               overlap="Both book staging.", recommendation="Merge."),
                DuplicateMatch(idea_id="IDEA-003", similarity=10, relationship="related",
                               overlap="Weak.", recommendation="Keep separate."),
                DuplicateMatch(idea_id="IDEA-999", similarity=90, relationship="duplicate",
                               overlap="Invented.", recommendation="-"),
                DuplicateMatch(idea_id="IDEA-001", similarity=100, relationship="duplicate",
                               overlap="Itself.", recommendation="-"),
            ],
        )


@pytest.fixture(autouse=True)
def fake_ai(monkeypatch):
    """Never call a real AI provider from tests, even if .env has a key."""
    provider = FakeProvider()
    monkeypatch.setattr(evaluator, "get_provider", lambda: provider)
    return provider


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the app at a fresh, seeded database in a temp folder."""
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.init_db()
    return tmp_path / "test.db"
