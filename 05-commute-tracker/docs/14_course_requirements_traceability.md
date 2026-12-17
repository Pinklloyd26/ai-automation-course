# Course requirements traceability

Every requirement from the course documents, where this project meets it, and the evidence. Sources:
- **EG_02:** Exercise Guide 2, section 2 (the workshop)
- **DG_06 / DG_07 / DG_08:** the module 6–8 slides

**Status key:**
- ✅ Done (evidence exists)
- 🟡 Designed (documented; evidence comes from the build)
- ⬜ Not started

Updated as the build progresses. At the end, every row should be ✅.

## Workshop scenario (EG_02 2.1.3): "The automation should…"

| Requirement | Met by | Evidence | Status |
|---|---|---|---|
| Connect to the API | TfL Unified API: six feeds | TC-01: 6/6 feeds, 16 calls (`evidence/part6_live_tests.txt`); a seventh feed, station busyness, added by D-46 (TC-40) | ✅ |
| Retrieve fixture and result information | Line status, arrivals, road status and disruptions | TC-01; TC-25 rail statuses match tfl.gov.uk | ✅ |
| Filter information according to user requirements | Lines, routes, stops and roads from config; rules 1–5 | TC-06, TC-09, TC-19 to TC-22 passed live | ✅ |
| Create an output report | `commute_report.txt` | `evidence/part7_commute_report.txt`; `tests/test_output.py` (TC-01, TC-29) | ✅ |
| Record activity in a log file | `automation.log` | `evidence/part7_automation_log.txt`; `tests/test_output.py` (TC-01, TC-14, TC-23, TC-28) | ✅ |
| Be configurable without changing code | `config.json` plus command-line options | `evidence/part5_output.txt`; override run in `test_results.txt` | ✅ |

## Workshop parts (EG_02 2.2–2.9)

| Part | Requirement | Met by | Evidence | Status |
|---|---|---|---|---|
| 1 | Complete an Automation Definition Worksheet: inputs, processing, outputs, business rules | [03_automation_definition.md](03_automation_definition.md) | The worksheet | ✅ |
| 1 | Inputs: league, team filter, output file (or equivalents) | Worksheet mapping table | 03, "The brief's football fields map across" | ✅ |
| 1 | Business rule examples considered | Rules 1–5 | 03 and the solution design | ✅ |
| 2 | Use AI to generate code that calls the API, gets JSON, shows basic information | AI development plan: starting prompt | `evidence/part2_starting_script.py` and `part2_starting_output.txt` (2026-12-17) | ✅ |
| 2 | Explain the API URL, requests, the JSON, the generated code; suggest prompt improvements | Review table and 7 review findings in 06 | Answers drafted; **Nick to confirm in his own words** | 🟡 |
| 3 | Extract the fields and display them readably (home, away, status, score) | Line, status, reason; stop, line, destination, minutes; road, severity, distance | `evidence/part3_output.txt` (6 feeds, 142 arrivals); 18 development checks in `test_results.txt` | ✅ |
| 4 | At least one business rule (A team, B completed, C scheduled, D own) | Five rules, including filter by line (A-like), disrupted only (B-like), arrivals window (C-like), distance (D) | `tests/test_rules.py` 26/26; `evidence/part4_rule_tests.txt`, `part4_output.txt` | ✅ |
| 5 | JSON configuration file, read by the script | `config.json` | `tests/test_config.py` 37/37; `evidence/part5_*` | ✅ |
| 6 | Test: two leagues, valid team, invalid team, missing config | Two sites (TC-22); valid line (TC-01); invalid line/stop/road (TC-19 to TC-21); missing config (TC-14) | `test_results.txt` | ✅ |
| 6 | Record: API returned data, report created, team filter worked, config loaded, pass/fail | The workshop's table in `test_results.txt` | `test_results.txt`: all four PASS | ✅ |
| 7 | Log: script started, league selected, number processed, output file created, errors | Logging plan, "What each run logs" | `evidence/part7_automation_log.txt` | ✅ |
| 7 | Create `automation.log` | As above | As above | ✅ |
| 8 | Use AI to help with documentation | AI drafted the README; every claim checked against the code, config and evidence | Record of AI use (06, Part 8 row); `evidence/part8_readme_review.txt` (105 checks) | ✅ |
| 8 | README: purpose, configuration settings, dependencies, inputs, outputs, known limitations | [../README.md](../README.md): a section for each, plus quick start, errors, testing, support and ownership | README | ✅ |

## Final deliverables (EG_02 2.10)

| Deliverable | File | Status |
|---|---|---|
| Main automation script | `commute_monitor.py` (the brief's `football_monitor.py`) | ✅ (Parts 2–7 built and tested) |
| Configuration settings | `config.json` | ✅ |
| Generated report | `commute_report.txt` (the brief's `football_report.txt`) | ✅ (`evidence/part7_commute_report.txt`) |
| Execution log | `automation.log` | ✅ (`evidence/part7_automation_log.txt`) |
| Test results | `test_results.txt` | ✅ (Part 6 run, plus the dashboard's TC-30, TC-38, TC-39, TC-40, TC-41; NC-06 waits for another person) |
| Support documentation | `README.md` (plus this `docs/` folder) | ✅ |

## Workshop success criteria (EG_02 2.10.1)

| Criterion | Evidence | Status |
|---|---|---|
| Retrieve data from the API | TC-01, TC-25 | ✅ |
| Apply at least one business rule | `tests/test_rules.py` 26/26 (TC-03 to TC-10); `evidence/part4_output.txt` | ✅ |
| Use a configuration file | `tests/test_config.py` 37/37 | ✅ |
| Generate an output report | `evidence/part7_commute_report.txt`, `evidence/part7_output.txt`; TC-01, TC-29 in `tests/test_output.py` | ✅ |
| Record activity in a log file | `evidence/part7_automation_log.txt`; `tests/test_output.py` 47/47 | ✅ |
| Be tested and validated | `test_results.txt`; `tests/run_all.py` 219/219 (`evidence/dashboard_all_tests.txt`) | 🟡 (all run except NC-06) |
| Include supporting documentation | README; `docs/` | ✅ |

## Workshop learning outcomes (EG_02 2.1.2)

| Outcome | Where shown | Status |
|---|---|---|
| Define an automation solution | 03, 02 | ✅ |
| Use AI to generate and improve code | 06; record of AI use (generate: Part 2; improve: Parts 3–7) | ✅ |
| Retrieve data from an API | TC-01 live | ✅ |
| Process JSON data | Data dictionary; `evidence/part3_output.txt`; TC-26, TC-33 | ✅ |
| Apply business rules | Rules 1–5; `tests/test_rules.py` 26/26 | ✅ |
| Use configuration files | Configuration guide; `tests/test_config.py` | ✅ |
| Test and validate automation | Test plan; `test_results.txt` (Part 6 run, dashboard tests) | 🟡 (NC-06 waits for another person) |
| Add logging and monitoring information | Logging ✅ (Part 7, `evidence/part7_automation_log.txt`); `runs.csv` records every run's status ✅; dashboard Data health page ✅ (`evidence/dashboard_screenshots/health.png`) | ✅ |
| Create workplace documentation | `docs/`, README | ✅ |

## Module 6: Building flexible automations (DG_06)

| Point | Where | Status |
|---|---|---|
| Configuration vs business logic | Configuration guide, first table | ✅ |
| No hard-coded values (URL, thresholds, folders) | Every setting in `config.json`; only retries and User-Agent stay in code (D-30) | ✅ |
| Config file / user input / command-line: choose the right approach | Configuration guide, "Why a configuration file" | ✅ |
| Command-line parameters (argparse) | `--config`, `--every`, `--road-radius-km`, `--arrivals-window`; TC-12 | ✅ |
| Use AI to design and review configuration | 06, Part 5 row | 🟡 |
| Integrate Python output with Power Automate | Not in this scope (D-07); done in the TVmaze project; alerting is improvement I-02/I-03 | ✅ (by reference) |

## Module 7: Testing (DG_07)

| Point | Where | Status |
|---|---|---|
| Functional, input and integration testing | Test plan sections | ✅ (planned) |
| Manual checklist: before, after, integration | Test plan "Manual checklist" | ✅ (planned) |
| Predict expected results before running | Every test case has its expected result | ✅ |
| Normal, unusual and invalid cases; boundary values | TC-10 (time boundaries), TC-17 (ranges), TC-19 to TC-22 | ✅ (planned) |
| Break the automation (network, config, invalid values) | TC-14 to TC-17, TC-23, TC-27, TC-28, TC-31 to TC-36 | ✅ |
| Validate output is correct, not just that it ran | TC-25: rail matches tfl.gov.uk; bus check for Nick (TfL's bus board was down) | ✅ |
| Validation of config values; try/except on API and file writing | Config validation ✅ (Part 5); API errors ✅ (Part 3); file writing ✅ (Part 7: locked file, wrong columns, TC-28) | ✅ |
| Record results: "If it isn't recorded, it didn't happen" | `test_results.txt`; `evidence/part6_*` | ✅ |
| Use AI to design test cases; humans decide | Test plan "AI test-design review"; 06, Part 6 row | ✅ |

## Module 8: Deploying for the workplace (DG_08)

| Point | Where | Status |
|---|---|---|
| Identify risks | [09_risk_assessment.md](09_risk_assessment.md) | ✅ |
| Logging and audit trail | Logging and monitoring, "Audit trail" | ✅ (designed) |
| Error logging | `evidence/part7_automation_log.txt` (TC-14 ERROR, TC-19 WARNING); `tests/test_output.py` (TC-23, TC-28, unexpected error with traceback) | ✅ |
| Monitoring automation health | `runs.csv` status, calls and warnings per run ✅; dashboard Data health page ✅ | ✅ |
| Recognise when human oversight is needed | Risk assessment, "Human oversight" | ✅ |
| Document assumptions and decisions | Scope (assumptions); [12_decision_log.md](12_decision_log.md) | ✅ |
| Documentation: purpose, config, dependencies, inputs/outputs, known issues, support and ownership | README (a section for each); support and handover | ✅ |
| Using AI to review logs (sensitive data removed first) | Logging and monitoring, last section | ✅ (designed) |
| Improvement plan: what, why, who benefits | [13_improvement_plan.md](13_improvement_plan.md) | ✅ |
| "Could someone else support it?" | Support and handover; handover checklist | ✅ (designed) |

## Module 8 lab deliverables (EG_02 1.4), applied here

| Deliverable | Where | Status |
|---|---|---|
| Log file | `automation.log` (git-ignored); reviewed copy `evidence/part7_automation_log.txt` | ✅ |
| README document | [../README.md](../README.md) | ✅ |
| Evidence that an error was logged successfully | `evidence/part7_automation_log.txt` (TC-14 ERROR, TC-19 WARNING); TC-23 and TC-28 in `evidence/part7_output_tests.txt` | ✅ |
