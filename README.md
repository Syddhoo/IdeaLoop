# IdeaLoop

Hackathon demo (InnovateX 2026, IdeaLoop AI): employees submit ideas, AI evaluates them and flags
overlaps, and reviewers approve, group and plan them.

**Stack:** Python 3.12 · Streamlit · SQLite · Google Gemini (default) or Anthropic Claude

Repository: https://github.com/Syddhoo/IdeaLoop

## Run the project

Requires Python 3.12 and git. Commands are for Windows PowerShell; on macOS/Linux use
`source .venv/bin/activate` instead of the `Activate.ps1` line.

```powershell
git clone https://github.com/Syddhoo/IdeaLoop.git
cd IdeaLoop
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then put your GEMINI_API_KEY in .env
streamlit run app.py
```

The app opens at http://localhost:8501. Pick a user (for example `Submitter_1` or `Reviewer_1`)
and click **Enter**. The SQLite database `data/idealoop.db` and the sample ideas are created on the
first run; delete that file to reset the demo.

Next time, only the last two lines are needed: activate the environment and `streamlit run app.py`.
Without an API key the app still runs; only the AI features show an error.

## AI provider

The provider is one setting in `.env`:

| `AI_PROVIDER` | Also set |
|---|---|
| `gemini` (default) | `GEMINI_API_KEY` (free key: https://aistudio.google.com/apikey), optionally `GEMINI_MODEL` |
| `claude` | Run `ant auth login`, or set `ANTHROPIC_API_KEY`; optionally `CLAUDE_MODEL`, `CLAUDE_EFFORT` |

Restart the app after changing `.env`.

## Phase 1 (done)

- **Landing page**: pick a user from the dropdown and click **Enter**. The role comes from the
  username prefix (case-insensitive): `Submitter_*` or `Reviewer_*`.
  You stay signed in across browser refreshes (the user is kept in the URL, `?user=...`)
  until you click **Switch user**.
- **Submitter**: submit an idea (title, department, description, expected impact); see own
  ideas with status, reviewer comments and status history.
- **Reviewer**: queue of ideas from assigned submitters only, filter by status, open an idea,
  comment, and move it through *Submitted → Under Review → Approved / Needs Revision / Parked*. **Approved is final**:
  after approval the status can't be changed any more (only comments can be added).
  "Needs Revision" and "Parked" require a comment.
- The 8 sample ideas from the problem statement are loaded on first run.

## Phase 2 (done): AI analysis for reviewers

One AI call per idea returns all three results, stored in SQLite (`ai_analyses` table):

- **Evaluation**: feasibility, business impact, cost/effort and strategic alignment (1-10, each
  with a rationale) and a summary; the status decision is left to the reviewer. The
  overall score is a weighted average computed by the app (35% impact, 25% feasibility,
  25% alignment, 15% cost/effort), not a number the model invents.
- **Duplicates & overlap**: the idea is compared with the other ideas from the same reviewer's submitters,
  each match has a similarity %, a type (duplicate / overlapping / related), how they overlap,
  and a merge-or-group suggestion. Reviewers can **group** a match with the idea in one click.
  Ids the model invents are dropped.
- **Improvement suggestions**: clearer title, MVP scope, risks and edge cases, success metrics,
  open questions.

The analysis runs the first time a reviewer opens an idea (or use **Analyze all**), and can be
re-run. Submitters don't see AI output.

Code: `idealoop/ai/` - `base.py` (provider interface), `gemini_provider.py`, `claude_provider.py`,
`schemas.py` (output format), `evaluator.py` (prompt, scoring, duplicate candidates, storage).
To add another provider, implement `generate(system, prompt, schema)` and register it in
`idealoop/ai/__init__.py`.

## Revise and resubmit

When a reviewer moves an idea to **Needs Revision**, the submitter can edit its description
(with an optional note to the reviewer) and resubmit it. The idea goes back to **Submitted**,
the old description and its AI score are kept in `idea_revisions`, and a new AI analysis runs
on the new description straight away (or when the reviewer next opens it, if the AI is
unavailable). Reviewers see a ✏️ in the queue, the previous descriptions, and the score change.

## Groups

Reviewers can group two or more ideas from their own submitters (same or different
submitters) in the **Groups** tab. Grouping only collects ideas: status, comments and AI
results are unchanged. Each idea is in at most one group, and removing ideas until fewer
than two remain dissolves the group. The queue shows a **Group** column and the opened idea
shows which ideas it is grouped with. In the group pickers, ideas the AI found overlapping share a
color + letter marker (e.g. 🔵A), with a legend. On an AI duplicate match, **Group with this idea** creates a
group of the two or adds the idea to an existing group (only for the reviewer's own submitters).

Each group gets an **AI summary** (shared problem, what each idea adds, how they could be combined,
next steps). It is neutral (no scores) because the group's submitters see it too, in their own
**Groups** tab, alongside each idea's own status. The summary is regenerated automatically when
ideas are added or removed or a description is revised; status changes don't trigger it.

**Group discussion.** Each group has a discussion shared by its reviewer and the submitters of
the ideas currently in it (checked in the database layer). The panel refreshes every 15 seconds.

**Ungrouping archives, it doesn't delete.** Ungroup (or removing ideas until fewer than two are
left) archives the group: the reviewer can still read it under *Archived groups*, but nobody can
post. A submitter whose idea is removed loses access to the discussion. The ideas are free to
join other groups.

Tables: `idea_groups` (with `dissolved_at`), `group_memberships` (membership history; one active
group per idea), `group_summaries`, `group_comments`. Older databases are
migrated automatically on startup.

## Milestones for approved ideas

When an idea is **Approved**, the reviewer opens the **🏁 Milestones** tab (next to *Improvement
suggestions*) and clicks **🏁 Define Milestones**. The AI turns the idea's title, description and
expected impact into 4-5 delivery milestones (title, what it involves, a "done when" check, an
estimated duration), stored in `idea_milestones`.

- Each milestone is a one-line card (`⚪ 1. Title · ⏱ duration`); expand it for the details.
- Each card has a status dropdown: *Not started / In progress / Blocked / Done*. Both the idea's
  submitter and their reviewer can change it, and the card shows who changed it last. A progress bar
  shows "n of m milestones done".
- The submitter sees the milestones on the idea's card in **My ideas**.
- The reviewer can regenerate milestones until any of them leaves *Not started*; regenerating would
  then discard progress, so the button is disabled.

Code: `idealoop/ai/milestones.py`, `idealoop/views/milestones_view.py`.

## Data files

| File | Purpose |
|---|---|
| `data/users.json` | Hardcoded users shown in the dropdown |
| `data/reviewer_assignments.json` | Which submitters each reviewer reviews |
| `data/sample_ideas.json` | Seed ideas, each with a `submitter` |
| `data/idealoop.db` | SQLite database, created on first run (delete it to reset the demo) |

## Layout

```
app.py                   Entry point; routes to the landing, submitter or reviewer view
idealoop/config.py       Paths and settings (.env)
idealoop/auth.py         Users, roles by prefix, reviewer assignments
idealoop/models.py       Status workflow, idea validation (pydantic)
idealoop/db.py           SQLite schema and queries
idealoop/views/          landing.py, submitter.py, reviewer.py, common.py
idealoop/ai/              AI providers (Gemini, Claude) and the idea evaluator
tests/                   pytest, including headless UI tests with Streamlit AppTest
```

## Tests

```powershell
.venv\Scripts\python.exe -m pytest
```
