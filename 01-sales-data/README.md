# 01 · Sales data: clean, validate, compare and report

Morning task. A messy sales export (`data/messy_sales.csv`) is cleaned, checked against a
trusted version (`data/sales.csv`), and the results shown in an HTML dashboard.
Neither CSV is ever changed. Everything the scripts produce goes in `output/`.

## Scripts

Run from the course folder with the `.venv` switched on, or use VS Code's ▶ Run button.

| Script | What it does | Output |
|--------|--------------|--------|
| `clean_sales.py` | Fixes what it safely can, flags what needs a person, drops exact duplicates, and logs every change | `sales_report.xlsx` |
| `validate_csv.py` | Compares any CSV with a trusted one by a key column and labels each difference (spaces, capitals, date format...) | `validation_report.xlsx` |
| `compare_sales.py` | Checks the *cleaned* data against the trusted data: how accurate was the cleaning? | `comparison_report.xlsx` |
| `build_dashboard.py` | Builds a single-file HTML dashboard of the sales figures and the data quality results | `dashboard.html` |

```powershell
python 01-sales-data\scripts\clean_sales.py
python 01-sales-data\scripts\validate_csv.py
python 01-sales-data\scripts\compare_sales.py
python 01-sales-data\scripts\build_dashboard.py
```

The scripts build on each other: `compare_sales.py` reuses the cleaning, and
`build_dashboard.py` reuses the comparison and the validation.

## Headline results

- Raw file: 88.0% of cells match the trusted data. After cleaning: 98.5%.
- 14 of 14 automatic fixes correct; every remaining wrong value was flagged for review.
- Revenue after cleaning is £54.50 under the trusted figure: one order missing from the
  messy file (ORD1018), one with no quantity (ORD1006), and two extra rows not in the trusted data.
