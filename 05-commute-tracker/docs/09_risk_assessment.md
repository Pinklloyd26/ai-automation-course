# Risk assessment

Course module 8: "Identify risks associated with workplace automations" and "Recognise when human oversight
is required".

**Scoring:**
- **Likelihood:** Low, Medium or High.
- **Impact:** Low, Medium or High.
- **Rating:** the higher of the two, lowered by one level when a mitigation is in place.

## Risk register

| ID | Risk | Likelihood | Impact | Mitigation | Residual |
|---|---|---|---|---|---|
| R-01 | TfL API unavailable, or slow | Medium | Low | 10 s timeout; each feed handled separately; run marked partial or failed; dashboard shows the last good run with its time | Low |
| R-02 | TfL changes its data format | Low | Medium | Missing fields are logged and skipped, not crashed on (TC-26); fixed column order makes changes obvious | Low |
| R-03 | Rate limiting (no key) | Low | Low | 19 calls per 15 minutes (16 before D-46); 429 retried within the retry budget (1 retry a run since D-46); a free key is in the improvement plan | Low |
| R-04 | Wrong IDs in config, so a line is silently not monitored | Medium | Medium | Script checks every ID was returned and warns (FR-14, TC-19 to TC-21) | Low |
| R-05 | Staff rely on stale or wrong data | Medium | Medium | Dashboard shows "Last updated" prominently; data is labelled advisory; TfL remains the source of truth (see human oversight) | Low |
| R-06 | Gaps in history (PC off or asleep) | High | Low | `runs.csv` makes gaps visible; demo-day scope; server hosting in the improvement plan | Low |
| R-07 | History file locked by Excel | Medium | Low | Safe write (temp file, then swap); clear message; original untouched (TC-28). The dashboard only reads, and retries if a file is being swapped | Low |
| R-08 | Files grow without limit | Low | Low | 90-day retention (TC-11); log rotation in the improvement plan | Low |
| R-09 | Personal data captured | Low | High | Only public transport data and the HQ's public business postcode. No staff locations or journeys (kept out of scope on purpose) | Low |
| R-10 | Licence breach (TfL terms) | Low | Medium | "Powered by TfL Open Data" in the report and dashboard (NFR-10). Terms to be re-read before any use beyond the demo | Low |
| R-11 | Security: secrets or company data leaking | Low | High | No keys or credentials exist; generic User-Agent; postcode never sent; repo is private; secret checks before commit (CONTRIBUTING.md) | Low |
| R-12 | AI-generated code with hidden errors | Medium | Medium | Every part reviewed and tested before the next; 39 test cases (two found real bugs, B6 and B7); AI use recorded (06_ai_development_plan.md) | Low |
| R-13 | Only one person can support it | High | Medium | Full documentation, runbook and handover (11_support_and_handover.md); DG_08's "leave next week" test | Medium |
| R-14 | Third-party package vulnerability (`requests`) | Low | Medium | One well-maintained package, version pinned in `requirements.txt`; updated with the repo | Low |
| R-15 | The dashboard's web server is misused by another program or website (D-38) | Low | Medium | Listens on 127.0.0.1 only; read-only (GET only); serves only its own files; Host check against DNS rebinding; strict Content Security Policy; TfL text shown as text, never HTML (TC-38) | Low |
| R-16 | The map's one-off shape fetch (about 40 calls) collides with a monitor run and hits TfL's limit (D-39) | Low | Low | Calls spaced 1.2 s apart, once per 30 days; the monitor's retry budget covers a busy reply (D-37); a failed fetch keeps the old shapes (TC-39) | Low |
| R-17 | The street map's pictures come from OpenStreetMap (D-40): they see the area being viewed and the PC's address, and may withdraw access | Medium | Low | Only the tiles on screen, cached by the browser, within OSM's tile policy (credit shown, no bulk downloads). No names, emails or the postcode are sent. Without the pictures the dashboard and the overlays still work; Azure Maps under a company account is I-13 | Low |

R-13 stays at **Medium**: documentation reduces it, but a single owner is a real limit for anything beyond a demo.

## Human oversight

The course asks when a person must stay in the loop (DG_08):

| Decision | Who decides | Why |
|---|---|---|
| Which route to take today | **The traveller** | The dashboard only advises. TfL's own status and on-the-ground information win |
| Whether a "severe" status means don't travel | **The traveller / their manager** | Needs judgement about the person's situation |
| Changing which lines, stops or roads are watched | **Owner** | A config change; tested before use (configuration guide) |
| Acting on an AI log summary | **Owner**, after checking it against the log | AI can be wrong |
| Using it beyond the demo (sharing with staff) | **CAB / IT** | A new change request; see the improvement plan |

The automation never takes action on anyone's behalf. It reads public data and writes files. No messages,
calendar entries or bookings.

## Data protection

| Question | Answer |
|---|---|
| Personal data processed? | **None.** TfL line status, arrivals and road works are public, non-personal data |
| Location data? | The HQ's public business postcode and its centre-point coordinates only. No staff locations |
| Data sent outside? | Requests to TfL contain line, stop and road IDs and nothing else. The postcode is never sent by the script (looked up once at design time) |
| Data stored? | On the owner's PC, in the repo's git-ignored `output/` folder, kept 90 days |
| Shared with? | The course leader (demo). Wider sharing needs a new change |

## Security

| Area | Position |
|---|---|
| Credentials | None needed; none stored |
| Network | Outbound HTTPS to `api.tfl.gov.uk` only. No inbound connections, no web server |
| Code supply chain | Python standard library plus `requests` (pinned) |
| Integrity | Code and config are in a private git repo; all changes visible in its history |
| Least privilege | Runs as the owner's normal user account; writes only inside the project folder |

## Licensing

TfL publishes this data as open data, free to use with attribution. The requirement as understood at design
time: show **"Powered by TfL Open Data"** wherever the data is shown. The report and dashboard will. TfL's
current terms will be re-read before any use beyond the demo (R-10). The course PDFs used for reference are
not copied into this project.
