# CLAUDE.md

The shared AI rules for this repo are in AGENTS.md, imported here so Claude Code loads them automatically:

@AGENTS.md

## Claude Code specifics

Only what's specific to Claude Code. Everything else goes in AGENTS.md, so other tools follow it too.

- PowerShell mangles quotes in inline `python -c "..."`. Write a small script to the session scratchpad instead.
- Ad-hoc test scripts and temporary files go in the session scratchpad, never in the repo (the exception
  for a project's `tests/` folder is in AGENTS.md).
- Keep memory for facts about Nick and how he likes to work. Repo rules belong in AGENTS.md, not in memory.
