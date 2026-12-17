# AI development plan

How AI is used to build this automation, and how its output is checked. This covers workshop Part 2 ("Use
AI to generate a starting script"), and the AI steps in modules 6–8: designing config, test cases, log
review and documentation.

**Tool:** the course uses Microsoft Copilot. This project uses **Claude Code**, the AI assistant used across
this repo. The method is the same: AI drafts, a person reviews, tests and approves.

## Rules for using AI on this project

| Rule | Why | Course source |
|---|---|---|
| AI drafts; Nick reviews and approves every file before it's committed | The owner must be able to explain and support it | DG_08 "AI can draft documentation. Humans approve it." |
| Every piece of generated code is run and tested before it's trusted | Generated code can look right and be wrong | DG_07 "Do not assume AI is correct" |
| No secrets, personal data or company-sensitive data in prompts | Prompts go to an outside service | DG_08 "Remove sensitive information first" |
| Logs are cleaned before being given to AI | As above | DG_08 |
| AI suggests test cases; Nick decides which matter | Coverage needs judgement | DG_07 "Humans decide which tests matter" |
| Record which prompts were used and what was changed afterwards | Evidence for the course and audit trail | Workshop Part 2 review |

The repo-wide AI rules are in [CLAUDE.md](../../CLAUDE.md) and [CONTRIBUTING.md](../../CONTRIBUTING.md).

## Part 2: the starting script

### Starting prompt (deliberately small, as the workshop asks)

```
Write a short Python script using the requests library that calls the TfL Unified API
endpoint https://api.tfl.gov.uk/Line/bakerloo,lioness,central/Status, converts the JSON
reply into Python objects, and prints each line's name and its status description.
Add a comment on each step explaining what it does.
```

Expected result: about 15 lines that call one endpoint and print, for example, `Central: Minor Delays`.

### Review: questions the workshop asks, to be answered after generation

| Question (EG_02 2.3) | Answer (to fill in after Part 2) |
|---|---|
| Can you explain the API URL? | |
| Can you explain the `requests` library? | |
| Can you explain the JSON response? | |
| Can you explain the generated code? | |
| What prompt improvements could produce better code? | |

### Review checklist for the generated code

- [ ] It runs, and the output matches TfL's status page at the same time
- [ ] It has a timeout on the request (without one, it could hang forever)
- [ ] It checks the status code before using the reply
- [ ] It copes with a missing field rather than crashing
- [ ] It has no hard-coded values that belong in config (the URL, the line list)
- [ ] It sends no personal details (e.g. a User-Agent with a name or email)

Anything that fails a check is recorded, with the prompt change that fixed it. Those notes become the answer
to "what prompt improvements could produce better code?"

### Prompt improvements planned (the expected lessons)

| First prompt is missing | Improved prompt adds |
|---|---|
| Error handling | "Handle no network, timeouts and HTTP errors with a clear message" |
| Configuration | "Read the line IDs from config.json" |
| Validation | "Warn if TfL doesn't return a line that was asked for" |
| Logging | "Log to automation.log in the format ..." |
| Context | The full brief in section 7 of the automation definition |

## Later parts, step by step

Each part is built with a focused prompt, then reviewed and tested before the next one starts:

| Part | Prompt focus | Checked by |
|---|---|---|
| 3 Process data | Extract the fields in the solution design's data dictionary | TC-01, TC-25 |
| 4 Business rules | Rules 1–5 as specified in the solution design | TC-03 to TC-10 |
| 5 Configuration | Load and validate every setting in the configuration guide | TC-14 to TC-18, TC-30 |
| 6 Testing | "Suggest test cases, boundary values and invalid inputs for this script" (DG_07); compared with the test plan, and gaps added | Test plan review |
| 7 Logging | Events listed in the logging plan | TC-27, TC-28 |
| 8 Documentation | "Create documentation for this automation", "Create support notes"; checked against the code | README review |

## AI for log review (DG_08)

After the demo day, cleaned log extracts can be given to AI to:
- summarise the day
- find recurring warnings
- list failures

These logs hold no personal data, but each extract is still checked before sharing. The findings are
confirmed against the log itself before they're reported.

## Record of AI use

Filled in during the build.

| Date | Part | Prompt (summary) | What was changed after review |
|---|---|---|---|
| 2026-12-17 | 1 Define | Research TfL endpoints; draft documentation | IDs and behaviour checked against the live API; HQ location from the real postcode |
| | | | |
