# 05 · Park Royal Commute Monitor

> **Status: build in progress.** Workshop Parts 1–5 and 7 are done: the script fetches all six feeds,
> applies the rules, reads `config.json`, logs to `automation.log`, writes the report and keeps the history
> files. Next: Part 6 (full testing) and Part 8 (this README, finished).

An automation that checks every 15 minutes how the journey to Bighams HQ (Park Royal, NW10 7AW) is running:
tube, Overground, Elizabeth line, National Rail, buses and roads. It uses Transport for London's open data.
It writes a plain-English report, keeps a history for a Power BI dashboard, and logs every run.

It's the workshop project for QA's *AI Assisted Scripting: Low-code Pathway* (Exercise Guide 2, section 2).
It replaces the brief's football monitor with a commute monitor that covers the same outcomes.

## Purpose

One view of every way into HQ, and a record of how reliable each route is by hour and day. See
[docs/02_scope_and_requirements.md](docs/02_scope_and_requirements.md).

## Configuration settings

All in `config.json`; nothing hard-coded. Every setting, its valid values and its checks:
[docs/05_configuration_guide.md](docs/05_configuration_guide.md).

## Dependencies

Python 3.11 (repo `.venv`), `requests`, `tzdata` (time zones on Windows). Power BI Desktop for the
dashboard. No TfL key needed.

## Inputs

`config.json`, plus six TfL feeds: rail line status, bus route status, National Rail status, road status,
road disruptions, live arrivals. See [docs/04_solution_design.md](docs/04_solution_design.md).

## Outputs

| File | What |
|---|---|
| `output/commute_report.txt` | The position right now, in plain English |
| `output/history/*.csv` | Five history files for the dashboard (90 days kept) |
| `automation.log` | What each run did |
| `test_results.txt` | Test evidence |
| `dashboard/commute_dashboard.pbix` | Power BI dashboard |

## Known limitations

- National Rail: operator status only (live departures need a separate key)
- Road status is for the whole road; the distance-filtered road works are the useful measure
- No TfL key: fine at this volume
- Runs only while the PC is on and awake; gaps show in `runs.csv`
- Power BI Desktop reads local files; sharing needs SharePoint/OneDrive or a gateway
- Distances are from the postcode's centre point

## Documents

| # | Document | What it's for |
|---|---|---|
| 01 | [Change request](docs/01_change_request.md) | CAB summary: impact, risk, testing, implementation, backout, approval |
| 02 | [Scope and requirements](docs/02_scope_and_requirements.md) | In and out of scope, assumptions, constraints, requirements with IDs, success criteria |
| 03 | [Automation definition](docs/03_automation_definition.md) | Workshop Part 1 worksheet |
| 04 | [Solution design](docs/04_solution_design.md) | Data flow, API calls, rules in detail, file layouts, command line |
| 05 | [Configuration guide](docs/05_configuration_guide.md) | Every setting and its validation |
| 06 | [AI development plan](docs/06_ai_development_plan.md) | Workshop Part 2; how AI output is checked; record of AI use |
| 07 | [Test plan](docs/07_test_plan.md) | 30 test cases with predicted results |
| 08 | [Logging and monitoring](docs/08_logging_and_monitoring.md) | What's logged, monitoring, audit trail |
| 09 | [Risk assessment](docs/09_risk_assessment.md) | Risks, human oversight, data protection, security, licensing |
| 10 | [Implementation and rollback](docs/10_implementation_and_rollback.md) | Build phases, demo-day plan, backout |
| 11 | [Support and handover](docs/11_support_and_handover.md) | Runbook and common errors |
| 12 | [Decision log](docs/12_decision_log.md) | Every decision and why |
| 13 | [Improvement plan](docs/13_improvement_plan.md) | From demo to production: what, why, who benefits |
| 14 | [Course requirements traceability](docs/14_course_requirements_traceability.md) | Every course requirement, where it's met, and the evidence |
| 15 | [Dashboard specification](docs/15_dashboard_specification.md) | Power BI pages and measures |

Powered by TfL Open Data.
