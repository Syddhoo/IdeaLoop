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
For the AI features (Phase 2), copy `.env.example` to `.env` and run `ant auth login`
or set `ANTHROPIC_API_KEY`.

## Phase 1 (done)

- **Landing page**: pick a user from the dropdown and click **Enter**. The role comes from the
  username prefix (case-insensitive): `Submitter_*` or `Reviewer_*`.
- **Submitter**: submit an idea (title, department, description, expected impact); see own
  ideas with status, reviewer comments and status history.
- **Reviewer**: queue of ideas from assigned submitters only, filter by status, open an idea,
  comment, and move it through *Submitted → Under Review → Approved / Needs Revision / Parked*.
  "Needs Revision" and "Parked" require a comment.
- The 8 sample ideas from the problem statement are loaded on first run.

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
ideapool/ai_evaluator.py Phase 2: Claude evaluation (placeholder)
tests/                   pytest, including headless UI tests with Streamlit AppTest
```

## Tests

```powershell
.venv\Scripts\python.exe -m pytest
```
