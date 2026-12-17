# Contributing

How to work on this repo: setting up, making changes, testing them and committing them safely. It's a
course workspace, so the rules are light, but the ones about secrets and testing matter.

For what each folder contains and how to run it, see the README in that folder.

## Setting up

1. Clone the repo and open the folder in VS Code.
2. Create the Python environment, if `.venv` doesn't exist yet:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. To send the TVmaze automation's results to Power Automate, copy
   `04-tvmaze/automation/.env.example` to `.env` in the same folder, and paste in the flow's URL.
   Ask the flow's owner for it. Without it, the automation still runs: use `--no-flow`.

If you add a package, record it: `pip freeze > requirements.txt`.

## Layout

Each task has its own numbered folder (`01-sales-data`, `02-...`) with the same layout:

| Subfolder | What goes in it |
|---|---|
| `data/` | Input files |
| `scripts/` | The Python scripts |
| `output/` | Anything the scripts produce. Not committed |
| `README.md` | What the task is and how to run it |

For a new task, add the next numbered folder with the same layout.

## Keeping secrets out of git

Some values work like passwords. The main one is the Power Automate flow URL: anyone who has it can
trigger the flow and send emails.

- Secrets go in a `.env` file, which git ignores. Commit a `.env.example` with a dummy value, so others
  know what to fill in.
- Never put a secret in code, config files, log messages, screenshots or AI chats.
- Before committing, look at what you're about to commit:
  ```powershell
  git diff --cached
  ```
  If you see `sig=` or `powerplatform.com`, a flow URL has slipped in. Remove it before committing.
- If a secret is exposed, regenerate it in its source system (for a flow URL, in the flow's trigger)
  and update `.env`. Deleting it from git afterwards doesn't undo the exposure.

These are never committed (see `.gitignore`): `.env`, `*.log`, `output/`, `.venv/`, and
`course-resources/` (QA course material, for personal learning only).

## How code is written here

- **Settings go in config files, not in the code.** Business settings go in `config.json`. App
  constants go in a settings module (e.g. `tvmaze_config.py`). To change what a script does, you should
  only need to edit the config.
- **Plain British English, written for learners.** Comments explain *why*, not just *what*.
- **Errors a person can act on.** When a script fails, it should:
  - show one clear sentence, with no traceback
  - write an ERROR line to the log
  - exit with code 1, so a scheduler knows the run failed
- **Log what happens.** Automations log each step with a time and a level: INFO, WARNING or ERROR.
- **Keep the logic in Python, and Power Automate flows simple.** The flow receives and delivers. Python
  does the fetching, filtering and formatting, where it can be tested.
- **Ask before acting on people's behalf.** For example, the briefing email offers "Add to Outlook"
  buttons. It never creates calendar events itself.
- **Web app (`04-tvmaze`).** No frameworks and no build step.
  - Use only Python's standard library on the server, and plain HTML/CSS/JavaScript on the page.
  - Show outside data as text, never as HTML.
  - Guard any request that changes something.

## Testing

- **Don't trigger real actions while testing.** Run the automation with `--no-flow`, or point it at a
  fake local flow, so no real emails are sent. Do a real send only once, when you mean to.
- **Test on copies.** If a test changes files (such as `config.json`), run it against a copy.
- **Test the failures too.** Try a missing config file, bad settings, no network, and a flow that's
  turned off. Each should fail with a clear message.
- **Write it down.** Record each test in the task's test log (e.g.
  `04-tvmaze/automation/test_log.md`): the scenario, what you expected, what actually happened, and
  ✅ / ❌. Mark anything not yet tested ⬜. Don't mark a test as passed unless you ran it.

## Documentation

When you change how something behaves, update the docs that describe it:

| Doc | Covers |
|---|---|
| The task's `README.md` | What it does and how to run it |
| `04-tvmaze/HOW_IT_WORKS.md` | Plain explanation of the app, API, automation and flow |
| `04-tvmaze/automation/power_automate.md` | The flow in detail, for whoever supports it next |
| The test log | What was tested and the results |

## Committing

- Work on `master` (this is a single-person course repo). For bigger or riskier changes, use a branch.
- Write commit messages that say what changed and why. Start with a short summary line, then add bullet points if needed.
- Check the staged changes for secrets before every commit (see above).

## Working with AI assistants

AI assistants are used on this repo. Their working rules are in [AGENTS.md](AGENTS.md), the one file every
AI tool should follow. Tool-specific files such as [CLAUDE.md](CLAUDE.md) only add that tool's specifics.
The rules in this file apply to AI assistants as well as to people. If you bring in a new AI tool, point it
at AGENTS.md rather than writing its rules again.
