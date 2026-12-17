# Improvement plan

Course module 8 exercise: "Create a short improvement plan containing: what should be added? Why is it
needed? Who would benefit?" This lists what would take the demo to a production service for HQ staff.

## Issues identified

The demo is fit for its purpose (a working, documented automation run on one PC for a day). For use by
staff, it falls short in these areas:

| Area (DG_08) | Issue |
|---|---|
| Logging | The log grows without limit; no rotation |
| Error handling | Good for single runs, but nothing notices if the scheduler itself stops |
| Monitoring | Problems are seen only when someone looks at the dashboard |
| Documentation | Complete for the demo; would need a user guide for staff |
| Support arrangements | One owner (risk R-13) |
| Hosting | Runs only when the owner's PC is on |

## Improvements proposed

| # | What should be added? | Why is it needed? | Who would benefit? | Effort |
|---|---|---|---|---|
| I-01 | **Host it on an always-on machine** (a server, Azure Function or Azure Automation) | No gaps in history; doesn't depend on one PC | Everyone using the dashboard | Medium |
| I-02 | **Alert when it stops running**: Power Automate flow, triggered by the script (HTTP) or checking `runs.csv`, alerts if no run for 45 minutes or a run fails | Find problems before users do (DG_08) | Support team | Low (the HTTP pattern exists from the TVmaze project) |
| I-03 | **Severe disruption alert** to a Teams channel during peaks | Staff hear about severe problems without opening the dashboard | HQ staff | Low |
| I-04 | **Publish the dashboard** for others: host the web dashboard (D-38) on an internal server with sign-in, or build the Power BI version for the Power BI service, with history on SharePoint/OneDrive | Staff can open it from Teams or a browser | HQ staff, managers | Medium |
| I-05 | **Register a free TfL key** and keep it in `.env` | Higher rate limits, and TfL can contact the owner about changes | Support team | Low |
| I-06 | **Rotating log** (`TimedRotatingFileHandler`, keep 30 days) | Stops the log growing without limit | Support team | Low |
| I-07 | **Run the tests automatically** (pytest, on each change) | Catch regressions before deployment | Developers | Low |
| I-08 | **Second support person** trained with the handover checklist | Removes the single-person dependency (R-13) | The business | Low |
| I-09 | **National Rail live departures** (National Rail Darwin, needs a free registration) | Departure times for mainline commuters, not just operator status | Rail commuters | Medium |
| I-10 | **Facilities view**: weather and road closures for deliveries to HQ | Same data, another audience | Facilities, goods-in | Medium |
| I-11 | **Staff user guide** (one page: what the dashboard shows, how to read it, that TfL is the source of truth) | Correct use; reduces misreading (R-05) | HQ staff | Low |
| I-12 | **Other sites**: a config file per site | The design already supports it via `--config` | Other offices | Low |
| I-13 | **Company map service** for the street map (D-40 uses OpenStreetMap's public tiles): Azure Maps under the company's account, if the dashboard is shared beyond one PC | A supported service with an agreement, instead of a volunteer-run one that may withdraw access | HQ staff | Low |

**Recommended order:** I-06, I-05, I-01, I-02, I-08, I-04, I-11. That gets a reliable, supported, shareable
service. Then the extras (I-03, I-09, I-10, I-12) as demand shows.

## Workplace impact

With I-01, I-02, I-04 and I-11, HQ staff get one trusted view of their journey, and the business gets evidence of
how reliable each route is. That's useful for advice on start times, hybrid working and visitor directions. With
I-02 and I-08, it stops being "Nick's tool" and becomes a supported service.

Any of these beyond the demo would need a new change request (see the change request).
