# CLAUDE.md

Working rules for Claude Code in this repo. The repo is Nick's workspace for QA's "AI Assisted Scripting:
Low-code Pathway" course. Nick works with Power Platform and is learning Python to use alongside it.
For each folder's contents, read its README.md.

## Environment

- Windows, PowerShell. One shared Python 3.11 environment in `.venv`. Run Python as `.\.venv\Scripts\python.exe`.
- PowerShell mangles quotes in inline `python -c "..."`. Write a small script file to the scratchpad instead.
- Packages go in `requirements.txt` (`pip freeze > requirements.txt`).
- Each task folder follows the layout in the root README: `data/`, `scripts/`, `output/` (git-ignored), `README.md`.

## Secrets: never leak them

- The Power Automate flow URL in `04-tvmaze/automation/.env` is a secret: anyone with it can trigger the flow.
  It lives only in `.env`, which is git-ignored. `.env.example` holds a dummy value.
- Never print, log, commit or echo the URL, and keep it out of error messages and chat replies.
- Before every commit, check the staged diff (`git diff --cached`) for `sig=` and `powerplatform.com`.
  Don't commit if either appears.
- Never commit `.env`, `*.log`, `output/` or `course-resources/`.

## Testing: never trigger real actions by accident

- Never call the real Power Automate flow while testing. Use `--no-flow`, or a fake local flow
  (an `HTTPServer` on 127.0.0.1, with `read_flow_url` patched to point at it).
- Ask Nick before any real send. A real send emails Nick.
- Tests that change files must use a copy (e.g. a temp copy of `config.json`), never the real file.
- Test scripts go in the scratchpad, not the repo.
- Record what was tested, and how it went, in the task's test log (e.g. `04-tvmaze/automation/test_log.md`).
  Mark anything not yet tested as ⬜. Never claim a test passed without running it.

## Design decisions to keep

- **No automatic calendar events.** The flow must never write to anyone's calendar. The email offers
  "Add to Outlook" / Google Calendar buttons, and the reader chooses.
- **The logic stays in Python, and the flow stays simple.** Python builds the subject and the styled HTML email.
  The flow is two steps: HTTP trigger, then Send an email (V2).
- **Settings go in config files, not code.** Automation business settings: `config.json`. App constants:
  `scripts/tvmaze_config.py`.
- **The Showfinder web app (`04-tvmaze`)** uses only Python's standard library, and the page uses plain
  HTML/CSS/JS (no frameworks, no build step).
  - Its Content Security Policy blocks inline scripts and styles. Put them in `app.js` / `styles.css`.
  - Show TVmaze text as text (never `innerHTML`).
  - Every request that changes something (POST) must pass `from_our_page()`.
- The app's favourites and the automation share `automation/config.json` (`briefing.watchlist`).
  Watchlist entries can be a name, an ID, or `{"id", "name"}`. Keep all three working.

## Privacy

- Don't put Nick's name, email or company details in requests to outside services. User-Agents stay
  generic (e.g. `ai-automation-course-tvmaze-automation/1.0`).
- The QA course PDFs in `course-resources/` are for Nick's personal learning only. Read them for
  reference, but never commit, publish or copy them out.
- Strip anything sensitive from logs before sharing them.

## Writing style

- Code comments, messages and docs use plain British English, aimed at a learner. Explain *why*, not
  just *what*.
- Error messages are one clear sentence a non-programmer can act on. Show no traceback to the user, write
  an ERROR line to the log, and exit with code 1.
- Docs worth keeping up to date when behaviour changes:
  - the task README
  - `04-tvmaze/HOW_IT_WORKS.md` (the course-facing explanation)
  - `04-tvmaze/automation/power_automate.md` (the flow handover)
  - the test log

## Git

- Branch `master`. Remote: private GitHub repo.
- "Commit and push" from Nick means: check the secret rules above, commit with a clear message, then push to `master`.
- Don't commit or push unless asked.

## Open items

- Regenerate the flow URL (it was pasted into a chat during setup), then update `.env`.
- Browser checks for the favourites and briefing buttons: see Run 4 in `04-tvmaze/automation/test_log.md`.
