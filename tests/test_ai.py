import pytest

from ideapool import ai, config, db
from ideapool.ai import evaluator


def test_analysis_is_stored_and_cleaned(temp_db, fake_ai):
    stored = evaluator.analyze_idea("IDEA-001")
    # Score clamped to 10; overall = .25*8 + .35*10 + .15*6 + .25*7 = 8.15 -> 8.2
    assert stored.analysis.evaluation.business_impact.score == 10
    assert stored.overall_score == 8.2
    # Self-match, invented id and weak match are dropped.
    assert [d.idea_id for d in stored.analysis.duplicates] == ["IDEA-002"]
    assert evaluator.get_analysis("IDEA-001").provider == "fake"
    row = next(i for i in db.list_ideas(["Submitter_1"]) if i["id"] == "IDEA-001")
    assert (row["ai_score"], row["ai_recommendation"]) == (8.2, "Approve")


def test_prompt_contains_idea_and_other_ideas(temp_db, fake_ai):
    evaluator.analyze_idea("IDEA-008")
    prompt = fake_ai.calls[0]
    assert "Title: App Idea" in prompt
    # IDEA-008 is Submitter_4's (Reviewer_2): only Reviewer_2's submitters' ideas are compared.
    assert '"id": "IDEA-004"' in prompt and '"id": "IDEA-003"' in prompt
    assert '"id": "IDEA-001"' not in prompt and '"id": "IDEA-008"' not in prompt


def test_candidates_prefiltered_for_large_pools():
    idea = {"id": "X", "title": "staging server booking", "description": "book staging servers",
            "expected_impact": "fewer clashes"}
    pool = [{"id": f"N{i}", "title": "coffee machine", "description": "espresso pantry",
             "expected_impact": "mood"} for i in range(5)]
    pool.append({"id": "S", "title": "staging scheduler", "description": "lock staging servers",
                 "expected_impact": "no clashes"})
    assert [c["id"] for c in evaluator.select_candidates(idea, pool, limit=1)] == ["S"]


def test_reverse_matches(temp_db):
    evaluator.analyze_idea("IDEA-001")
    assert [src for src, _ in evaluator.reverse_matches("IDEA-002")] == ["IDEA-001"]



@pytest.fixture
def clear_provider_cache():
    ai.get_provider.cache_clear()
    yield
    ai.get_provider.cache_clear()


def test_provider_selected_by_config(monkeypatch, clear_provider_cache):
    monkeypatch.setattr(config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    assert ai.get_provider().name == "gemini"
    ai.get_provider.cache_clear()
    monkeypatch.setattr(config, "AI_PROVIDER", "claude")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    assert ai.get_provider().name == "claude"


def test_missing_gemini_key_is_a_clear_error(monkeypatch, clear_provider_cache):
    monkeypatch.setattr(config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(ai.AINotConfiguredError, match="GEMINI_API_KEY"):
        ai.get_provider()


def test_unknown_provider(monkeypatch, clear_provider_cache):
    monkeypatch.setattr(config, "AI_PROVIDER", "nope")
    with pytest.raises(ai.AINotConfiguredError):
        ai.get_provider()


class _FakeGenAI:
    """Replaces genai.Client.models: fails per model according to a script."""
    def __init__(self, script):
        self.script, self.calls = script, []

    def generate_content(self, model, contents, config):
        from google.genai import errors
        self.calls.append(model)
        outcome = self.script[model].pop(0)
        if isinstance(outcome, int):
            raise errors.APIError(outcome, {"error": {"code": outcome, "message": "x", "status": "x"}})
        return outcome


def _gemini(monkeypatch, script):
    from types import SimpleNamespace
    from ideapool.ai import gemini_provider
    monkeypatch.setattr(gemini_provider, "RETRY_DELAY_S", 0)
    p = gemini_provider.GeminiProvider("k", "main", ["backup"])
    fake = _FakeGenAI(script)
    p._client = SimpleNamespace(models=fake)
    return p, fake


def test_gemini_retries_then_falls_back(monkeypatch):
    from types import SimpleNamespace
    from ideapool.ai.schemas import CriterionScore
    ok = SimpleNamespace(parsed=CriterionScore(score=5, rationale="r"), text="")
    p, fake = _gemini(monkeypatch, {"main": [503, 503], "backup": [ok]})
    assert p.generate("s", "p", CriterionScore).score == 5
    assert fake.calls == ["main", "main", "backup"]
    assert p.served_model == "backup"


def test_gemini_all_busy_gives_friendly_error(monkeypatch):
    from ideapool.ai.schemas import CriterionScore
    p, _ = _gemini(monkeypatch, {"main": [503, 503], "backup": [429]})
    with pytest.raises(ai.AIError, match="quota"):
        p.generate("s", "p", CriterionScore)


def test_gemini_network_error_falls_back(monkeypatch):
    from types import SimpleNamespace
    from ideapool.ai.schemas import CriterionScore
    ok = SimpleNamespace(parsed=CriterionScore(score=4, rationale="r"), text="")
    p, fake = _gemini(monkeypatch, {"main": [], "backup": [ok]})

    def generate_content(model, contents, config):
        fake.calls.append(model)
        if model == "main":
            raise ConnectionError("Server disconnected without sending a response.")
        return ok
    fake.generate_content = generate_content
    assert p.generate("s", "p", CriterionScore).score == 4
    assert fake.calls == ["main", "backup"]


def test_overlaps_only_across_submitters(temp_db):
    # The fake AI reports IDEA-002 (Submitter_2) and IDEA-001 (Submitter_1) as duplicates.
    evaluator.analyze_idea("IDEA-006")   # by Submitter_2
    overlaps = evaluator.cross_submitter_overlaps()
    assert overlaps["IDEA-006"] == ["IDEA-001"]        # IDEA-002 is the same submitter: no tag
    assert overlaps["IDEA-001"] == ["IDEA-006"]        # tagged both ways
    assert "IDEA-002" not in overlaps


def test_old_cross_team_matches_are_hidden(temp_db):
    """Analyses saved before the team rule may hold other teams' ideas: they are not shown."""
    from ideapool.ai.schemas import DuplicateMatch
    stored = evaluator.analyze_idea("IDEA-001")
    stored.analysis.duplicates.append(DuplicateMatch(
        idea_id="IDEA-003", similarity=70, relationship="overlapping", overlap="x", recommendation="y"))
    db.save_analysis("IDEA-001", "fake", "m", 8.2, "Approve", stored.analysis.model_dump_json())
    idea = db.get_idea("IDEA-001")
    assert [m.idea_id for m in evaluator.visible_matches(idea, evaluator.get_analysis("IDEA-001"))] == ["IDEA-002"]
    assert "IDEA-003" not in evaluator.cross_submitter_overlaps().get("IDEA-001", [])
    assert evaluator.reverse_matches("IDEA-003") == []


def test_overlap_clusters(temp_db):
    evaluator.analyze_idea("IDEA-001")    # fake AI: IDEA-002 duplicate
    evaluator.analyze_idea("IDEA-006")    # fake AI: IDEA-002 and IDEA-001 duplicates (same submitter counts)
    assert evaluator.overlap_clusters(["IDEA-001", "IDEA-002", "IDEA-005", "IDEA-006"]) == [
        ["IDEA-001", "IDEA-002", "IDEA-006"]]
    assert evaluator.overlap_clusters(["IDEA-001", "IDEA-005"]) == []
