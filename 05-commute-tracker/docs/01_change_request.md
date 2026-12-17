# Change request: Park Royal Commute Monitor

| | |
|---|---|
| **Reference** | CR-05-001 |
| **Title** | Park Royal Commute Monitor: TfL data automation and web dashboard (demo) |
| **Requested by / owner** | Nick Lloyd, IT Solutions Architect & AI Adoption Lead |
| **Date raised** | 2026-12-17 |
| **Change type** | Normal change, low risk (new, self-contained tool; no existing system is changed) |
| **Environment** | Owner's Windows PC only (demo). No servers, no shared systems |
| **Status** | Design complete, awaiting approval to build |
| **Changed since** | The Power BI dashboard became a local web dashboard with a live map (decision log D-38, D-39; [dashboard specification](15_dashboard_specification.md)) |

> This follows a generic CAB format. If the Bighams CAB uses its own template, copy the sections across.
> Each section points to the full detail in the other documents in this folder.

## 1. Summary

A Python automation that, every 15 minutes, reads public Transport for London (TfL) data for the routes into
Bighams HQ (Park Royal, NW10 7AW): tube, Overground, Elizabeth line, National Rail, buses and roads. It applies
simple business rules, writes a plain-English report and a history of every run, and logs what it did.
A local web dashboard reads the history to show what's happening now, on a live map of the area around HQ,
and how disruption varies by line and hour.

It is the workshop project for QA's "AI Assisted Scripting: Low-code Pathway" course (Exercise Guide 2,
section 2). The course's football monitor is swapped for a TfL commute monitor that covers the same learning
outcomes.

## 2. Business justification

| | |
|---|---|
| **Problem** | Staff check several TfL pages and apps to plan the journey to HQ. There's no single view, and no history of how reliable each route is |
| **Benefit** | One dashboard for every way into HQ. Over time it shows which lines and hours are least reliable, which is useful for travel advice, shift start times and hybrid-working decisions |
| **Course benefit** | Shows every course outcome: API integration, JSON processing, business rules, configuration, testing, logging, monitoring and workplace documentation |
| **Cost** | None beyond build time. The TfL API is free; Python and a web browser are already on the PC |

## 3. Scope

In scope: the automation script, its configuration, history files, report, log, tests, web dashboard
and documentation. Out of scope: alerts, staff-specific journeys, any system other than the owner's PC.
Full detail: [02_scope_and_requirements.md](02_scope_and_requirements.md).

## 4. Impact assessment

| Area | Impact |
|---|---|
| Existing systems | **None.** Nothing is installed on servers; no existing system, flow or data is changed |
| Users | None during the demo. The dashboard is shown to the course leader; no staff process depends on it |
| Network | Outbound HTTPS to `api.tfl.gov.uk` only: about 15 small requests every 15 minutes (about 1,400 a day) |
| Data protection | **No personal data.** The data is public transport data. The only location is the HQ's public business postcode |
| Security | No credentials or keys. No inbound connections. One third-party Python package (`requests`) |
| Licensing | TfL open data is free to use, with attribution ("Powered by TfL Open Data"). See the risk assessment |
| Support | The owner supports it during the demo. Handover notes are in [11_support_and_handover.md](11_support_and_handover.md) |

## 5. Risk

Overall risk: **Low.** No risk is rated above Medium. The main risks are the TfL API changing or being
unavailable, gaps in history while the PC is off, and people trusting stale data. Each has a mitigation.
Full register: [09_risk_assessment.md](09_risk_assessment.md).

## 6. Testing

39 test cases (30 planned, 7 added in Part 6, 2 added for the web dashboard) cover functional, input (normal, boundary, invalid), integration and failure scenarios, plus 6 non-functional checks. Each
has its expected result written *before* it's run, as the course requires. Results go in `test_results.txt`.
Plan: [07_test_plan.md](07_test_plan.md).

## 7. Implementation plan

1. Approval of this design.
2. Build the script in the workshop's order (Parts 2–8).
3. Run the test plan and record the results.
4. Run every 15 minutes for the demo day.
5. Build the web dashboard.
6. Final README and handover.

Detail and timings: [10_implementation_and_rollback.md](10_implementation_and_rollback.md).

## 8. Backout plan

Stop the scheduled task (or the running loop) and delete the `05-commute-tracker/output/` folder. Nothing
else was changed, so nothing else needs restoring. Takes under 5 minutes. Detail in
[10_implementation_and_rollback.md](10_implementation_and_rollback.md).

## 9. Success criteria

The course's workshop success criteria (EG_02, 2.10.1) plus this project's own. All are listed with their
evidence in [14_course_requirements_traceability.md](14_course_requirements_traceability.md).

## 10. Documents in this change

| # | Document | Purpose |
|---|---|---|
| 01 | This change request | CAB summary |
| 02 | [Scope and requirements](02_scope_and_requirements.md) | What's in and out, and every requirement, with an ID |
| 03 | [Automation definition](03_automation_definition.md) | The workshop's Part 1 worksheet |
| 04 | [Solution design](04_solution_design.md) | How it works: data flow, API calls, file layouts |
| 05 | [Configuration guide](05_configuration_guide.md) | Every setting, its valid values and its validation |
| 06 | [AI development plan](06_ai_development_plan.md) | How AI is used (workshop Part 2) and how its output is checked |
| 07 | [Test plan](07_test_plan.md) | Every test case, predicted before running |
| 08 | [Logging and monitoring](08_logging_and_monitoring.md) | What is logged and how failures are spotted |
| 09 | [Risk assessment](09_risk_assessment.md) | Risks, mitigations, human oversight, data and licensing |
| 10 | [Implementation and rollback](10_implementation_and_rollback.md) | Build steps, schedule, backout |
| 11 | [Support and handover](11_support_and_handover.md) | Runbook for whoever supports it next |
| 12 | [Decision log](12_decision_log.md) | Every design decision and why |
| 13 | [Improvement plan](13_improvement_plan.md) | What would make it production-grade, why, and who benefits |
| 14 | [Course requirements traceability](14_course_requirements_traceability.md) | Every course requirement, where it's met, and the evidence |
| 15 | [Dashboard specification](15_dashboard_specification.md) | The dashboard's pages, measures and visuals (web dashboard since D-38) |

## 11. Approval

| Role | Name | Decision | Date |
|---|---|---|---|
| Change owner | Nick Lloyd | Submitted | 2026-12-17 |
| Reviewer (course leader) | | | |
| CAB | | | |
