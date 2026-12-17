Workshop Part 8: README review, 2026-12-17
Every factual claim in README.md checked automatically against commute_monitor.py, config.json, the
output folder and the evidence files. Script kept outside the repo (an ad-hoc check, not a repeatable test).

ok   every config setting is in the README table (23)
ok   timeout_seconds value 10 = config 10
ok   road_radius_km value 5 = config 5
ok   arrivals_window_minutes value 30 = config 30
ok   arrivals_per_direction value 3 = config 3
ok   retention_days value 90 = config 90
ok   run_every_minutes value 15 = config 15
ok   rail_lines list matches config
ok   bus_routes list matches config
ok   rail_operators list matches config
ok   roads list matches config
ok   severe_statuses list matches config
ok   station Harlesden (Underground) named
ok   station Harlesden (Overground) named
ok   station North Acton named
ok   station Park Royal named
ok   station Willesden Junction (Overground) named
ok   station Acton Main Line named
ok   command-line options match the code: ['--arrivals-window', '--config', '--every', '--road-radius-km']
ok   16 planned calls
ok   20-call limit and User-Agent
ok   message in code: config file not found
ok   message in code: isn't valid JSON (line
ok   message in code: Couldn't reach TfL
ok   message in code: TfL busy (429)
ok   message in code: is open in another program (Excel?)
ok   message in code: Something unexpected went wrong
ok   message in code: NO DATA
ok   message in code: Run completed
ok   log sample line is real: INFO - Script started
ok   log sample line is real: INFO - Configuration loaded from config.json
ok   log sample line is real: INFO - Watching 6 rail lines, 7 bus routes, 2 op
ok   log sample line is real: INFO - Rail lines: 6 checked, 1 disrupted (Centr
ok   log sample line is real: INFO - Road works: 82 across London, 7 within 5 
ok   log sample line is real: INFO - History updated: 5 files, 98 rows added, 
ok   log sample line is real: INFO - Report written to output/commute_report.t
ok   log sample line is real: INFO - Run completed: ok, 16 calls, 0 failed, 0 
ok   report sample line is real: COMMUTE TO BIGHAMS HQ, PARK ROYAL (NW10 7AW): Thu 17 Dec 202
ok   report sample line is real: DISRUPTION
ok   report sample line is real: Central (tube): Minor Delays
ok   report sample line is real: Central Line: Minor delays between North Acton and Ealing Br
ok   report sample line is real: 226 (bus): Special Service
ok   report sample line is real: BRUNSWICK ROAD, W5: Route 226 is on diversion towards Golder
ok   report sample line is real: Roads: 7 works within 5 km of HQ (of 82 across London), 0 cl
ok   report sample line is real: 2.9 km  A4000: Moderate works
ok   report sample line is real: GOOD SERVICE
ok   report sample line is real: Rail: Bakerloo, Elizabeth line, Lioness, Mildmay, Piccadilly
ok   report sample line is real: Buses: 187, 224, 228, 260, 440, 487
ok   report sample line is real: National Rail: Chiltern Railways, Great Western Railway
ok   report sample line is real: PLANNED (not affecting services now)
ok   report sample line is real: 228: Special Service
ok   report sample line is real: NEXT DEPARTURES (next 30 minutes, up to 3 per line and direc
ok   report sample line is real: Run: ok, 16 calls, 0 failed, 0 warnings, 4.4 s. Powered by T
ok   runs.csv documented and produced
ok   line_status.csv documented and produced
ok   arrivals.csv documented and produced
ok   road_status.csv documented and produced
ok   road_disruptions.csv documented and produced
ok   anchor #testing
ok   anchor #purpose
ok   anchor #quick-start
ok   anchor #how-it-works
ok   anchor #inputs
ok   anchor #outputs
ok   anchor #configuration-settings
ok   anchor #dependencies
ok   anchor #did-it-work
ok   anchor #common-errors
ok   anchor #known-limitations-and-known-issues
ok   anchor #testing
ok   anchor #support-and-ownership
ok   anchor #project-files
ok   anchor #documents
ok   anchor #inputs
ok   anchor #configuration-settings
ok   anchor docs/11_support_and_handover.md#run-it-with-windows-task-scheduler-the-workplace-option
ok   anchor docs/04_solution_design.md#business-rules-in-detail
ok   anchor docs/04_solution_design.md#history-files-power-bi-data-model
ok   anchor docs/05_configuration_guide.md#changing-a-setting-safely
ok   anchor docs/05_configuration_guide.md#finding-tfl-ids
ok   anchor docs/11_support_and_handover.md#common-errors
ok   link docs/13_improvement_plan.md
ok   link docs/02_scope_and_requirements.md
ok   link evidence/part7_commute_report.txt
ok   link docs/08_logging_and_monitoring.md
ok   link docs/05_configuration_guide.md
ok   link docs/15_dashboard_specification.md
ok   link docs/07_test_plan.md
ok   link test_results.txt
ok   link docs/11_support_and_handover.md
ok   link docs/01_change_request.md
ok   link docs/02_scope_and_requirements.md
ok   link docs/03_automation_definition.md
ok   link docs/04_solution_design.md
ok   link docs/05_configuration_guide.md
ok   link docs/06_ai_development_plan.md
ok   link docs/07_test_plan.md
ok   link docs/08_logging_and_monitoring.md
ok   link docs/09_risk_assessment.md
ok   link docs/10_implementation_and_rollback.md
ok   link docs/11_support_and_handover.md
ok   link docs/12_decision_log.md
ok   link docs/13_improvement_plan.md
ok   link docs/14_course_requirements_traceability.md
ok   link docs/15_dashboard_specification.md

PROBLEMS: 0
