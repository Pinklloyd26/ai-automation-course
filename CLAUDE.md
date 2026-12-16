# CLAUDE.md

Working rules for Claude Code in this repo. The repo is Nick's workspace for QA's "AI Assisted Scripting:
Low-code Pathway" course. Nick works with Power Platform and is learning Python to use alongside it.

**Follow [CONTRIBUTING.md](CONTRIBUTING.md).** It holds the shared rules on secrets, testing, code style,
docs and commits. This file only adds what's specific to Claude. For each folder's contents, read
its README.md.

## Environment

- Windows, PowerShell. Run Python as `.\.venv\Scripts\python.exe`.
- PowerShell mangles quotes in inline `python -c "..."`. Write a small script to the scratchpad instead.
- Test scripts and temporary files go in the scratchpad, never in the repo.

## Hard rules

- **The flow URL** (in `04-tvmaze/automation/.env`): never read it out, print it, log it, commit it, or put
  it in a reply. Before every commit, `git diff --cached` must not contain `sig=` or `powerplatform.com`.
  The only allowed match is this file's and CONTRIBUTING.md's own rule text.
- **No real sends without asking.** Never call the real Power Automate flow during tests (use `--no-flow`
  or a fake local flow with `read_flow_url` patched). Ask Nick before any real send, because it emails him.
- **No automatic calendar events**, ever. The email offers buttons, and the reader chooses.
- **Real `config.json` is Nick's.** Tests use a temp copy. Changes Nick makes through the app's
  favourites are real and should be kept.
- **Course PDFs** in `course-resources/`: read them for reference only. Never commit, publish or copy them out.
- **Privacy:** never put Nick's name, email or company details in requests to outside services.
  User-Agents stay generic.

## Design decisions not to undo

- Python builds the email (subject and styled HTML). The flow stays two steps: HTTP trigger, then Send an email (V2).
- Showfinder (`04-tvmaze`):
  - Python standard library only on the server. Plain HTML/CSS/JS on the page.
  - The Content Security Policy blocks inline scripts and styles.
  - Show TVmaze text as text (never `innerHTML`).
  - Every POST must pass `from_our_page()`.
- The app's favourites and the automation share `automation/config.json` (`briefing.watchlist`). Entries
  can be a name, an ID, or `{"id", "name"}`. Keep all three working.

## Git

- "Commit and push" from Nick means: check for secrets, commit with a clear message, then push to `master`.
- Don't commit or push unless asked.

## Open items

- Regenerate the flow URL (it was pasted into a chat during setup), then update `.env`.
- Browser checks for the favourites and briefing buttons: see Run 4 in `04-tvmaze/automation/test_log.md`.
