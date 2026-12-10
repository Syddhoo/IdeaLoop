# IdeaPool

Hackathon demo (InnovateX 2026, IdeaLoop AI): employees submit ideas, Claude evaluates them,
and reviewers discuss and decide on them.

**Stack:** Python 3.12 · Streamlit · SQLite · Anthropic Claude API

## Run

```powershell
.venv\Scripts\Activate.ps1
streamlit run app.py
```

First-time setup: `python -m venv .venv`, then `pip install -r requirements.txt`.

## AI provider

Copy `.env.example` to `.env`. The provider is one setting:

| `AI_PROVIDER` | Also set |
|---|---|
| `gemini` (default) | `GEMINI_API_KEY` (free key: https://aistudio.google.com/apikey), optionally `GEMINI_MODEL` |
| `claude` | Run `ant auth login`, or set `ANTHROPIC_API_KEY`; optionally `CLAUDE_MODEL`, `CLAUDE_EFFORT` |

Restart the app after changing `.env`.

## Phase 1 (done)

- **Landing page**: pick a user from the dropdown and click **Enter**. The role comes from the
  username prefix (case-insensitive): `Submitter_*` or `Reviewer_*`.
- **Submitter**: submit an idea (title, department, description, expected impact); see own
  ideas with status, reviewer comments and status history.
- **Reviewer**: queue of ideas from assigned submitters only, filter by status, open an idea,
  comment, and move it through *Submitted → Under Review → Approved / Needs Revision / Parked*.
  "Needs Revision" and "Parked" require a comment.
- The 8 sample ideas from the problem statement are loaded on first run.

## Phase 2 (done): AI analysis for reviewers

One AI call per idea returns all three results, stored in SQLite (`ai_analyses` table):

- **Evaluation**: feasibility, business impact, cost/effort and strategic alignment (1-10, each
  with a rationale), a summary and a recommendation (Approve / Needs Revision / Park). The
  overall score is a weighted average computed by the app (35% impact, 25% feasibility,
  25% alignment, 15% cost/effort), not a number the model invents.
- **Duplicates & overlap**: the idea is compared with the rest of the pool (all reviewers),
  each match has a similarity %, a type (duplicate / overlapping / related), how they overlap,
  and a merge-or-link suggestion. Reviewers can **link** ideas. Ids the model invents are dropped.
- **Improvement suggestions**: clearer title, MVP scope, risks and edge cases, success metrics,
  open questions.

The analysis runs the first time a reviewer opens an idea (or use **Analyze all**), and can be
re-run. Submitters don't see AI output.

Code: `ideapool/ai/` - `base.py` (provider interface), `gemini_provider.py`, `claude_provider.py`,
`schemas.py` (output format), `evaluator.py` (prompt, scoring, duplicate candidates, storage).
To add another provider, implement `generate(system, prompt, schema)` and register it in
`ideapool/ai/__init__.py`.

## Revise and resubmit

When a reviewer moves an idea to **Needs Revision**, the submitter can edit its description
(with an optional note to the reviewer) and resubmit it. The idea goes back to **Submitted**,
the old description and its AI score are kept in `idea_revisions`, and a new AI analysis runs
on the new description straight away (or when the reviewer next opens it, if the AI is
unavailable). Reviewers see a ✏️ in the queue, the previous descriptions, and the score change.

## Data files

| File | Purpose |
|---|---|
| `data/users.json` | Hardcoded users shown in the dropdown |
| `data/reviewer_assignments.json` | Which submitters each reviewer reviews |
| `data/sample_ideas.json` | Seed ideas, each with a `submitter` |
| `data/ideapool.db` | SQLite database, created on first run (delete it to reset the demo) |

## Layout

```
app.py                   Entry point; routes to the landing, submitter or reviewer view
ideapool/config.py       Paths and settings (.env)
ideapool/auth.py         Users, roles by prefix, reviewer assignments
ideapool/models.py       Status workflow, idea validation (pydantic)
ideapool/db.py           SQLite schema and queries
ideapool/views/          landing.py, submitter.py, reviewer.py, common.py
ideapool/ai/              AI providers (Gemini, Claude) and the idea evaluator
tests/                   pytest, including headless UI tests with Streamlit AppTest
```

## Tests

```powershell
.venv\Scripts\python.exe -m pytest
```
