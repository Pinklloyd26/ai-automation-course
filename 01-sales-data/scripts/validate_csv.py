"""Validate one CSV file against a trusted one, and say what kind of difference each one is.

Usage (from the course folder):
    python 01-sales-data\\scripts\\validate_csv.py   (uses the course files)
    python 01-sales-data\\scripts\\validate_csv.py 01-sales-data\\data\\messy_sales.csv 01-sales-data\\data\\sales.csv --key Order_ID

The first file is the one being checked; the second is the trusted reference.
It works on any two CSVs that share a key column (an ID that identifies each row).
Neither file is changed. Saves output\\validation_report.xlsx.
"""
import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output" / "validation_report.xlsx"
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]  # UK data, so the day comes first


def as_number(text):
    try:
        return float(text.replace("£", "").replace(",", ""))
    except ValueError:
        return None


def as_date(text):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def classify(checked, trusted):
    """Describe how two cell values differ. Returns None if they're identical."""
    if checked == trusted:
        return None
    if checked.strip() == "":
        return "Missing value"
    if trusted.strip() == "":
        return "Unexpected value"
    a, b = checked.strip(), trusted.strip()
    if a == b:
        return "Extra spaces"
    if a.lower() == b.lower():
        return "Capitalisation" if checked == a else "Spaces and capitalisation"
    num_a, num_b = as_number(a), as_number(b)
    if num_a is not None and num_b is not None and abs(num_a - num_b) < 0.005:
        return "Number format"
    date_a, date_b = as_date(a), as_date(b)
    if date_a is not None and date_a == date_b:
        return "Date format"
    return "Different value"


def validate(checked_path, trusted_path, key):
    """Compare two CSV files. Returns a dictionary of result tables."""
    # Read everything as text, exactly as written, so every difference shows up.
    checked = pd.read_csv(checked_path, dtype=str, keep_default_na=False)
    trusted = pd.read_csv(trusted_path, dtype=str, keep_default_na=False)
    checked.insert(0, "CSV line", checked.index + 2)  # +2: line 1 is the header row

    for name, df in [("checked", checked), ("trusted", trusted)]:
        if key not in df.columns:
            raise SystemExit(f"The {name} file has no '{key}' column.")

    # --- Columns -------------------------------------------------------------------
    columns = [c for c in trusted.columns if c in checked.columns and c != key]
    only_checked = [c for c in checked.columns if c not in trusted.columns and c != "CSV line"]
    only_trusted = [c for c in trusted.columns if c not in checked.columns]

    # --- Rows ----------------------------------------------------------------------
    row_issues = []
    no_key = checked[checked[key].str.strip() == ""]
    for _, row in no_key.iterrows():
        row_issues.append({"Key": "", "CSV line": row["CSV line"], "Problem": f"No {key}"})

    has_key = checked[checked[key].str.strip() != ""]
    repeats = has_key[has_key.duplicated(subset=key, keep="first")]
    for _, row in repeats.iterrows():
        first = has_key[has_key[key] == row[key]].iloc[0]
        identical = all(first[c] == row[c] for c in checked.columns if c != "CSV line")
        row_issues.append({"Key": row[key], "CSV line": row["CSV line"],
                           "Problem": "Exact duplicate row" if identical else f"{key} used twice, different data"})

    first_rows = has_key.drop_duplicates(subset=key, keep="first").set_index(key)
    trusted_rows = trusted.drop_duplicates(subset=key, keep="first").set_index(key)
    for k in trusted_rows.index.difference(first_rows.index):
        row_issues.append({"Key": k, "CSV line": "", "Problem": "Missing - in trusted file only"})
    for k in first_rows.index.difference(trusted_rows.index):
        row_issues.append({"Key": k, "CSV line": first_rows.at[k, "CSV line"],
                           "Problem": "Extra - not in trusted file"})
    row_issues = pd.DataFrame(row_issues, columns=["Key", "CSV line", "Problem"])

    # --- Cells (rows in both files) ------------------------------------------------
    differences = []
    in_both = [k for k in trusted_rows.index if k in first_rows.index]
    for k in in_both:
        for col in columns:
            kind = classify(first_rows.at[k, col], trusted_rows.at[k, col])
            if kind:
                differences.append({"Key": k, "CSV line": first_rows.at[k, "CSV line"], "Column": col,
                                    "Checked value": first_rows.at[k, col],
                                    "Trusted value": trusted_rows.at[k, col], "Difference": kind})
    differences = pd.DataFrame(differences, columns=[
        "Key", "CSV line", "Column", "Checked value", "Trusted value", "Difference"])
    # Show spaces so they're visible in the report: " Glasgow " becomes "·Glasgow·"
    for col in ["Checked value", "Trusted value"]:
        differences[col] = differences[col].str.replace(" ", "·")

    by_type = (differences["Difference"].value_counts()
               .rename_axis("Difference").reset_index(name="Cells"))

    cells_checked = len(in_both) * len(columns)
    rows_matching = len(in_both) - differences["Key"].nunique()
    summary = pd.DataFrame([
        ("File checked", str(checked_path)),
        ("Trusted file", str(trusted_path)),
        ("Key column", key),
        ("Rows in checked file", len(checked)),
        ("Rows in trusted file", len(trusted)),
        ("Columns only in checked file", ", ".join(only_checked) or "None"),
        ("Columns only in trusted file", ", ".join(only_trusted) or "None"),
        ("Rows matched by key", len(in_both)),
        ("Rows that match exactly", rows_matching),
        ("Row problems (missing, extra, duplicate, no key)", len(row_issues)),
        ("Cells compared", cells_checked),
        ("Cells that differ", len(differences)),
        ("Cells that match", f"{cells_checked - len(differences)} "
                             f"({(cells_checked - len(differences)) / max(cells_checked, 1):.1%})"),
    ], columns=["Check", "Result"])

    return {"summary": summary, "row_issues": row_issues,
            "differences": differences, "by_type": by_type}


def main():
    parser = argparse.ArgumentParser(description="Validate a CSV file against a trusted one.")
    parser.add_argument("checked", nargs="?", default=ROOT / "data" / "messy_sales.csv",
                        help="the CSV file to check")
    parser.add_argument("trusted", nargs="?", default=ROOT / "data" / "sales.csv",
                        help="the trusted CSV file to check against")
    parser.add_argument("--key", default="Order_ID", help="the column that identifies each row")
    args = parser.parse_args()

    results = validate(args.checked, args.trusted, args.key)

    OUTPUT.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUTPUT, engine="openpyxl") as writer:
        results["summary"].to_excel(writer, sheet_name="Summary", index=False)
        results["row_issues"].to_excel(writer, sheet_name="Row problems", index=False)
        results["differences"].to_excel(writer, sheet_name="Cell differences", index=False)
        results["by_type"].to_excel(writer, sheet_name="Difference types", index=False)
        for sheet in writer.sheets.values():
            for column in sheet.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in column)
                sheet.column_dimensions[column[0].column_letter].width = min(width + 2, 60)

    print("SUMMARY\n" + results["summary"].to_string(index=False, header=False))
    print("\nROW PROBLEMS\n" + results["row_issues"].to_string(index=False))
    print("\nDIFFERENCES BY TYPE\n" + results["by_type"].to_string(index=False))
    print("\nCELL DIFFERENCES  (· = a space)\n" + results["differences"].to_string(index=False))
    print(f"\nSaved to {OUTPUT}")


if __name__ == "__main__":
    main()
