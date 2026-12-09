"""Clean up messy_sales.csv, log every change, and summarise the results.

Run it from the course folder:  python 01-sales-data\\scripts\\clean_sales.py
It creates output\\sales_report.xlsx with three tabs: Clean data, Issues log, Summary.

The rule throughout: FIX what we can fix safely, FLAG what needs a human,
DROP only exact duplicates. Every change goes in the issues log.
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "data" / "messy_sales.csv"
OUTPUT = ROOT / "output" / "sales_report.xlsx"

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]  # UK data, so the day comes first
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
TEXT_COLUMNS = ["Region", "Salesperson", "Product", "Category"]

issues = []  # one entry for every change or problem we find


def log(df, i, column, original, cleaned, action, note):
    """Record one change or problem in the issues log."""
    issues.append({
        "CSV line": df.at[i, "CSV line"],
        "Order_ID": df.at[i, "Order_ID"],
        "Column": column,
        "Original": original,
        "Cleaned": cleaned,
        "Action": action,
        "Note": note,
    })


def parse_date(text):
    """Try each known date format in turn. Returns None if none of them fit."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def load():
    # Read everything as plain values first, so nothing gets silently converted.
    # (dtype=object rather than str, so a column can hold dates or numbers once cleaned.)
    df = pd.read_csv(INPUT, dtype=object)
    df.insert(0, "CSV line", df.index + 2)  # +2: line 1 is the header row
    return df


def strip_spaces(df):
    for col in df.columns.drop("CSV line"):
        for i, value in df[col].items():
            if isinstance(value, str) and value != value.strip():
                log(df, i, col, value, value.strip(), "Fixed", "Removed extra spaces")
                df.at[i, col] = value.strip()


def standardise_spelling(df):
    """Make 'edinburgh', 'ABERDEEN', 'headset' etc. match the most common spelling."""
    for col in TEXT_COLUMNS:
        present = df[col].dropna()
        preferred = present.groupby(present.str.lower()).agg(lambda s: s.value_counts().index[0])
        for i, value in present.items():
            best = preferred[value.lower()]
            if value != best:
                log(df, i, col, value, best, "Fixed", "Matched the most common spelling")
                df.at[i, col] = best


def clean_dates(df):
    for i, value in df["Date"].items():
        if pd.isna(value):
            log(df, i, "Date", "", "", "Flagged", "Missing date - left blank")
            continue
        parsed = parse_date(value)
        if parsed is None:
            log(df, i, "Date", value, "", "Flagged", "Date not recognised - left blank")
        elif value != parsed.isoformat():
            log(df, i, "Date", value, parsed.isoformat(), "Fixed", "Converted to YYYY-MM-DD (read day first)")
        df.at[i, "Date"] = parsed


def clean_prices(df):
    for i, value in df["Unit_Price"].items():
        number = pd.to_numeric(str(value).replace("£", ""), errors="coerce")
        if pd.isna(number):
            log(df, i, "Unit_Price", value, "", "Flagged", "Price not recognised - left blank")
        elif "£" in str(value):
            log(df, i, "Unit_Price", value, number, "Fixed", "Removed £ sign")
        df.at[i, "Unit_Price"] = number
    df["Unit_Price"] = df["Unit_Price"].astype(float)


def clean_quantities(df):
    for i, value in df["Quantity"].items():
        if pd.isna(value):
            log(df, i, "Quantity", "", "", "Flagged", "Missing quantity - left blank, not counted in revenue")
            continue
        if value.lower() in NUMBER_WORDS:
            number = NUMBER_WORDS[value.lower()]
            log(df, i, "Quantity", value, number, "Fixed", "Converted word to number")
            df.at[i, "Quantity"] = number
        elif not value.isdigit():
            log(df, i, "Quantity", value, "", "Flagged", "Quantity not recognised - left blank")
            df.at[i, "Quantity"] = None
    df["Quantity"] = pd.to_numeric(df["Quantity"]).astype("Int64")


def fill_missing_values(df):
    # Category: every product always has the same category, so we can look it up.
    known = df.dropna(subset=["Category"]).groupby("Product")["Category"].agg(lambda s: s.mode()[0])
    for i in df.index[df["Category"].isna()]:
        product = df.at[i, "Product"]
        if product in known:
            log(df, i, "Category", "", known[product], "Fixed", f"Filled in from other {product} rows")
            df.at[i, "Category"] = known[product]
        else:
            log(df, i, "Category", "", "", "Flagged", "Missing category - no other rows to copy from")

    # Salesperson: we can't know who it was, so mark it clearly.
    for i in df.index[df["Salesperson"].isna()]:
        log(df, i, "Salesperson", "", "Unknown", "Flagged", "Missing salesperson - set to 'Unknown'")
        df.at[i, "Salesperson"] = "Unknown"

    # Order ID: can't be invented.
    for i in df.index[df["Order_ID"].isna()]:
        log(df, i, "Order_ID", "", "", "Flagged", "Missing order ID")


def remove_duplicates(df):
    duplicates = df.duplicated(subset=df.columns.drop("CSV line"), keep="first")
    for i in df.index[duplicates]:
        log(df, i, "(whole row)", "", "", "Dropped", "Exact duplicate of an earlier row")
    return df[~duplicates].copy()


def check_id_gaps(df):
    numbers = df["Order_ID"].dropna().str.extract(r"(\d+)")[0].astype(int)
    for n in range(numbers.min(), numbers.max() + 1):
        if n not in set(numbers):
            issues.append({"CSV line": "", "Order_ID": f"ORD{n}", "Column": "Order_ID",
                           "Original": "", "Cleaned": "", "Action": "Flagged",
                           "Note": "ID missing from the sequence - lost or mis-numbered order?"})


def summarise(df, column):
    return (
        df.groupby(column)
        .agg(Orders=("CSV line", "count"), Units=("Quantity", "sum"), Revenue=("Revenue", "sum"))
        .sort_values("Revenue", ascending=False)
        .reset_index()
    )


def autofit(worksheet):
    for column in worksheet.columns:
        width = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column)
        worksheet.column_dimensions[column[0].column_letter].width = min(width + 2, 60)


def clean_data():
    """Run every cleaning step. Returns the clean table and the issues log.

    Kept separate from main() so other scripts (like compare_sales.py) can reuse it.
    """
    issues.clear()  # start a fresh log each time this runs
    df = load()

    strip_spaces(df)
    standardise_spelling(df)
    clean_dates(df)
    clean_prices(df)
    clean_quantities(df)
    fill_missing_values(df)
    df = remove_duplicates(df)
    check_id_gaps(df)

    df["Revenue"] = (df["Quantity"] * df["Unit_Price"]).round(2)

    issues_log = pd.DataFrame(issues)
    flagged = issues_log[issues_log["Action"] == "Flagged"]
    flag_notes = flagged.groupby("CSV line")["Note"].agg("; ".join)
    df["Needs review"] = df["CSV line"].map(flag_notes).fillna("")
    return df, issues_log


def main():
    rows_in = len(load())
    df, issues_log = clean_data()

    summaries = {
        "Revenue by region": summarise(df, "Region"),
        "Revenue by salesperson": summarise(df, "Salesperson"),
        "Revenue by product": summarise(df, "Product"),
    }

    OUTPUT.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUTPUT, engine="openpyxl", date_format="YYYY-MM-DD") as writer:
        df.to_excel(writer, sheet_name="Clean data", index=False)
        issues_log.to_excel(writer, sheet_name="Issues log", index=False)

        row = 2
        missing_qty = df["Quantity"].isna().sum()
        for title, table in summaries.items():
            table.to_excel(writer, sheet_name="Summary", index=False, startrow=row + 1)
            writer.sheets["Summary"].cell(row=row + 1, column=1, value=title)
            row += len(table) + 4
        writer.sheets["Summary"].cell(
            row=1, column=1,
            value=f"Note: {missing_qty} order(s) with a missing quantity are not counted in revenue.")

        for sheet in writer.sheets.values():
            autofit(sheet)

    counts = issues_log["Action"].value_counts()
    print(f"Read {rows_in} rows, kept {len(df)}.")
    print(f"Fixed: {counts.get('Fixed', 0)}   Flagged: {counts.get('Flagged', 0)}   "
          f"Dropped: {counts.get('Dropped', 0)}")
    for title, table in summaries.items():
        print(f"\n{title}\n{table.to_string(index=False)}")
    print(f"\nSaved to {OUTPUT}")


if __name__ == "__main__":
    main()
