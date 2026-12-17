# AGENTS.md

Rules for any AI coding assistant working in this repo (Claude Code, GitHub Copilot, Cursor, Codex or others).
**This is the single source of AI rules.** Tool-specific files (e.g. `CLAUDE.md`) import or point to it and
only add what's specific to that tool. Keep it up to date: when a rule changes, change it here.

The repo is Nick Lloyd's workspace for QA's "AI Assisted Scripting: Low-code Pathway" course. Nick works
with Power Platform and is learning Python to use alongside it. Write for a learner: plain British English,
and explain *why*, not just *what*.

**Also follow [CONTRIBUTING.md](CONTRIBUTING.md)** (setup, secrets, code style, testing, docs, commits).
For each folder's contents, read its `README.md`.

## Environment

- Windows, PowerShell. One shared Python 3.11 environment: run Python as `.\.venv\Scripts\python.exe`.
- Packages go in `requirements.txt`.
- Each task has a numbered folder (`01-...` to `05-...`) with its own README.

## Hard rules

- **Secrets.** Never open, read, print, log, commit or quote any `.env` file, or the Power Automate flow URL
  in `04-tvmaze/automation/.env`. Before every commit, `git diff --cached` must not contain `sig=` or
  `powerplatform.com`. The only allowed matches are the rule text in this file, `CLAUDE.md` and
  `CONTRIBUTING.md`.
- **No real side effects in tests.** Never call the real Power Automate flow while testing (use `--no-flow`
  or a fake local flow). Ask Nick before any real send: it emails him.
- **No automatic calendar events**, ever. Emails offer buttons; the reader chooses.
- **Real config files are Nick's.** Tests use a copy in a temporary folder (e.g. `--config <temp>/config.json`), never the
  real `config.json`. Changes Nick makes through an app (e.g. Showfinder favourites) are real; keep them.
- **Course PDFs** (`course-resources/`, git-ignored): read for reference only. Never commit, publish or copy
  their content out.
- **Privacy.** Never put Nick's name, email or company details in requests to outside services. User-Agents
  are generic (e.g. `ai-automation-course-commute-monitor/1.0`). The HQ postcode is stored in config for
  reference and is never sent by code.
- **Don't fabricate.** Check API behaviour, IDs and facts against the real source before documenting or
  relying on them. If something is uncertain, say so.
- **Commits.** Don't commit or push unless Nick asks. "Commit and push" means: run the secret check above,
  commit with a clear message, push to `master`.

## Testing and evidence

- Record every test in the task's test log or `test_results.txt`: expected (written before running),
  actual, pass/fail. Mark untested items as not run. Never claim a test passed without running it.
- Ad-hoc, throwaway scripts go outside the repo (a scratchpad or temp folder).
- **Exception:** a project's repeatable tests and test data live in its `tests/` folder (see
  `05-commute-tracker` decision D-22), because the course and CAB need evidence others can re-run.

## Project-specific rules

### 04-tvmaze (Showfinder app and TVmaze automation)

- Python builds the email (subject and styled HTML). The flow stays two steps: HTTP trigger, then Send an
  email (V2).
- Showfinder:
  - Python standard library only on the server. Plain HTML/CSS/JS, no frameworks.
  - The Content Security Policy blocks inline scripts and styles.
  - Show TVmaze text as text (never `innerHTML`).
  - Every POST must pass `from_our_page()`.
- Favourites and the automation share `automation/config.json` (`briefing.watchlist`). Entries can be a
  name, an ID, or `{"id", "name"}`. Keep all three working.

### 05-commute-tracker (workshop project)

- **Design first.** The documents in `05-commute-tracker/docs/` are the agreed design. Build to them. Don't
  change scope, settings or rules without Nick agreeing, and record each change in
  `docs/12_decision_log.md` (add a row; never rewrite old ones).
- Use the IDs the documents define (FR-/NFR- requirements, TC- tests, R- risks, D- decisions, I-
  improvements) in code comments, test results and commit messages where they help.
- After each build step, update `test_results.txt` and the status column in
  `docs/14_course_requirements_traceability.md`.
- Follow the workshop's part order (EG_02 2.3–2.9). Part 2's starting script is AI-generated on purpose;
  record prompts and review notes in `docs/06_ai_development_plan.md`.
- Only `requests` and `tzdata` beyond the standard library.
- Demo history (D-49): `demo_history/` is a saved copy in git. Run `python demo_history.py load` only when
  Nick asks; it adds runs to the live history and never removes them. `save` replaces the saved copy: ask first.

## Open items

- Regenerate the TVmaze flow URL (it was pasted into a chat during setup), then update `.env`.
- Browser checks for the Showfinder favourites and briefing buttons: Run 4 in `04-tvmaze/automation/test_log.md`.
- 05-commute-tracker (built and tested, Parts 1–8): Nick to confirm the Part 2 review answers in his own words;
  run the checks only he can do (TC-25 bus status, TC-28 real Excel lock, a real Ctrl+C for TC-13); look over
  the web dashboard in his own browser; demo-day run; NC-06 handover test.
