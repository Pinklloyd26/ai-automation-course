# Automation spec: clean and check a sales export (worked example)

> This morning's task (`01-sales-data/`), written up afterwards in the template, to show
> what a filled-in spec looks like. Some details are illustrative.

## 1. The task today

- **What happens now?** Someone opens the sales export in Excel, tidies spellings and
  dates by eye, deletes duplicates, chases missing values, then builds pivot tables.
- **Who and how often?** One analyst, weekly.
- **How long?** About an hour, longer when the export is messy.
- **What goes wrong?** Missed duplicates, guessed values, no record of what was changed.

## 2. Is it worth automating?

| Question | Answer |
|---|---|
| Often? | Yes, weekly |
| Rule or judgement? | Mostly rules (spaces, capitals, dates, £ signs). Judgement only for missing values |
| Consistent inputs? | Same columns every time; the contents are messy |
| Cost of a mistake? | Wrong revenue figures reported |
| Time vs effort | About 4 hours a month saved; built in an afternoon |
| Simplify instead? | Fixing the export at source would remove most of the cleaning, so it's worth raising too |

**Verdict:** automate the rule-based cleaning; send gaps to a person.

## 3. Inputs

| Input | Format | Where from | Trigger | Known problems |
|---|---|---|---|---|
| Sales export | CSV, 8 columns | Sales system | New file each week | Spaces, capitals, mixed date formats, £ signs, words for numbers, blanks, duplicates |

## 4. Outputs

| Output | Format | Who uses it | What for |
|---|---|---|---|
| Clean data and issues log | Excel | Analyst | Reporting; audit of what changed |
| Dashboard | HTML | Managers | Weekly sales review |

## 5. Processing steps

| # | Step | Rule or judgement? | Tool | If it fails |
|---|---|---|---|---|
| 1 | Check the file has the expected columns | Rule | Code | Stop and report |
| 2 | Strip spaces and match spellings | Rule | Code | n/a |
| 3 | Standardise dates (day first), prices, quantities | Rule | Code | Flag the cell |
| 4 | Fill gaps that have a certain answer (e.g. product → category) | Rule | Code | Flag |
| 5 | Remove exact duplicates | Rule | Code | n/a |
| 6 | Flag remaining gaps and missing IDs | Judgement | Person | Shown in the issues log |
| 7 | Summarise and publish | Rule | Code | n/a |

No AI was needed at all: every step is a rule. A person only sees the 5 flagged items, not 22 rows.

**What we'd cut on a second pass:** the pipeline re-runs the cleaning for each report
and reloads the CSV twice. Running once and reusing the result would remove the repeats.

## 6. Edge cases and checks

- Ambiguous dates (01/09): always read day first, because the data is from the UK.
- Missing quantity or salesperson: never guess. Flag the row and leave it out of revenue totals.
- Check: compared with a trusted copy. 98.5% of cells correct, 14 of 14 fixes right, 0 silent errors.

## 7. Brief for the AI

```
Build a Python script (pandas) that reads data/messy_sales.csv and writes an Excel
report with three tabs: clean data, an issues log, and revenue summaries by region,
salesperson and product. Strip spaces; standardise capitals to the most common
spelling; read dates day-first and write them as YYYY-MM-DD; remove £ signs; convert
number words to numbers; fill a missing category only from other rows with the same
product; drop exact duplicates. Never guess a missing date, quantity, salesperson or
order ID: flag it in the issues log instead. Log every change with the original value.
Never modify the input file.
```
