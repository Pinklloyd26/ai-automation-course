"""Clean up messy_sales.csv, log every change, and summarise the results.

Run it from the course folder:  python 01-sales-data\\scripts\\clean_sales.py
It creates output\\sales_report.xlsx with three tabs: Clean data, Issues log, Summary.

The rule throughout: FIX what we can fix safely, FLAG what needs a human,
DROP only exact duplicates. Every change goes in the issues log.

The script has three parts:
  1. Cleaning steps  - one small function per kind of problem
  2. clean_data()    - runs the steps in order (compare_sales.py reuses this)
  3. Output          - the Excel report and the console summary
"""
import pandas as pd

from sales_common import MESSY_CSV, OUTPUT_DIR, add_revenue, open_workbook, parse_date

REPORT_PATH = OUTPUT_DIR / "sales_report.xlsx"

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
TEXT_COLUMNS = ["Region", "Salesperson", "Product", "Category"]
SUMMARY_COLUMNS = ["Region", "Salesperson", "Product"]  # one revenue summary per column

# Issue log actions
FIXED, FLAGGED, DROPPED = "Fixed", "Flagged", "Dropped"


class IssueLog:
    """Every change made, or problem found, during cleaning: one entry each."""

    COLUMNS = ["CSV line", "Order_ID", "Column", "Original", "Cleaned", "Action", "Note"]

    def __init__(self):
        """Start with an empty log."""
        self.entries = []

    def add(self, sales, row, column, original, cleaned, action, note):
        """Record an issue found in one row of the sales table."""
        self.entries.append({
            "CSV line": sales.at[row, "CSV line"],
            "Order_ID": sales.at[row, "Order_ID"],
            "Column": column,
            "Original": original,
            "Cleaned": cleaned,
            "Action": action,
            "Note": note,
        })

    def fixed(self, sales, row, column, original, cleaned, note):
        """Record a value we corrected automatically."""
        self.add(sales, row, column, original, cleaned, FIXED, note)

    def flagged(self, sales, row, column, note, original="", cleaned=""):
        """Record a problem a human needs to check. The value is usually left blank."""
        self.add(sales, row, column, original, cleaned, FLAGGED, note)

    def dropped(self, sales, row, note):
        """Record a whole row that was removed."""
        self.add(sales, row, "(whole row)", "", "", DROPPED, note)

    def flagged_missing_order(self, order_id, note):
        """Record an order that isn't in the file at all, so has no row to point to."""
        self.entries.append({"CSV line": "", "Order_ID": order_id, "Column": "Order_ID",
                             "Original": "", "Cleaned": "", "Action": FLAGGED, "Note": note})

    def to_table(self):
        """Return the log as a table, ready to save to Excel."""
        return pd.DataFrame(self.entries, columns=self.COLUMNS)


# =====================================================================================
# 1. Cleaning steps. Each one takes the sales table and the issue log, and changes
#    the table in place (except remove_duplicates, which returns a new table).
# =====================================================================================

def load_messy_sales():
    """Read the raw CSV, plus a 'CSV line' column so every issue can be traced back."""
    # dtype=object keeps every value exactly as written (no silent conversions), while
    # still letting a column hold dates or numbers once it's been cleaned.
    sales = pd.read_csv(MESSY_CSV, dtype=object)
    sales.insert(0, "CSV line", sales.index + 2)  # +2: line 1 of the file is the header row
    return sales


def strip_spaces(sales, issues):
    """Remove spaces before and after every text value."""
    for column in sales.columns.drop("CSV line"):
        for row, value in sales[column].items():
            if isinstance(value, str) and value != value.strip():
                issues.fixed(sales, row, column, value, value.strip(), "Removed extra spaces")
                sales.at[row, column] = value.strip()


def standardise_spelling(sales, issues):
    """Make 'edinburgh', 'ABERDEEN', 'headset' etc. match the most common spelling."""
    for column in TEXT_COLUMNS:
        values = sales[column].dropna()
        # For each lower-case spelling, the version that appears most often.
        most_common = values.groupby(values.str.lower()).agg(lambda same: same.value_counts().index[0])
        for row, value in values.items():
            preferred = most_common[value.lower()]
            if value != preferred:
                issues.fixed(sales, row, column, value, preferred, "Matched the most common spelling")
                sales.at[row, column] = preferred


def clean_dates(sales, issues):
    """Convert every date to a real date. Unreadable or missing dates are flagged and left blank."""
    for row, value in sales["Date"].items():
        if pd.isna(value):
            issues.flagged(sales, row, "Date", "Missing date - left blank")
            continue
        date = parse_date(value)
        if date is None:
            issues.flagged(sales, row, "Date", "Date not recognised - left blank", original=value)
        elif value != date.isoformat():
            issues.fixed(sales, row, "Date", value, date.isoformat(), "Converted to YYYY-MM-DD (read day first)")
        sales.at[row, "Date"] = date


def clean_prices(sales, issues):
    """Turn prices like '£24.99' into numbers. Anything unreadable is flagged and left blank."""
    for row, value in sales["Unit_Price"].items():
        price = pd.to_numeric(str(value).replace("£", ""), errors="coerce")
        if pd.isna(price):
            issues.flagged(sales, row, "Unit_Price", "Price not recognised - left blank", original=value)
        elif "£" in str(value):
            issues.fixed(sales, row, "Unit_Price", value, price, "Removed £ sign")
        sales.at[row, "Unit_Price"] = price
    sales["Unit_Price"] = sales["Unit_Price"].astype(float)


def clean_quantities(sales, issues):
    """Turn quantities into whole numbers, including words like 'three'."""
    for row, value in sales["Quantity"].items():
        if pd.isna(value):
            issues.flagged(sales, row, "Quantity", "Missing quantity - left blank, not counted in revenue")
            continue
        if value.lower() in NUMBER_WORDS:
            quantity = NUMBER_WORDS[value.lower()]
            issues.fixed(sales, row, "Quantity", value, quantity, "Converted word to number")
            sales.at[row, "Quantity"] = quantity
        elif not value.isdigit():
            issues.flagged(sales, row, "Quantity", "Quantity not recognised - left blank", original=value)
            sales.at[row, "Quantity"] = None
    sales["Quantity"] = pd.to_numeric(sales["Quantity"]).astype("Int64")


def fill_missing_categories(sales, issues):
    """Every product always has the same category, so a missing one can be looked up."""
    category_of = (sales.dropna(subset=["Category"])
                   .groupby("Product")["Category"].agg(lambda categories: categories.mode()[0]))
    for row in sales.index[sales["Category"].isna()]:
        product = sales.at[row, "Product"]
        if product in category_of:
            issues.fixed(sales, row, "Category", "", category_of[product], f"Filled in from other {product} rows")
            sales.at[row, "Category"] = category_of[product]
        else:
            issues.flagged(sales, row, "Category", "Missing category - no other rows to copy from")


def mark_missing_salespeople(sales, issues):
    """We can't know who made the sale, so say so clearly rather than leave it blank."""
    for row in sales.index[sales["Salesperson"].isna()]:
        issues.flagged(sales, row, "Salesperson", "Missing salesperson - set to 'Unknown'", cleaned="Unknown")
        sales.at[row, "Salesperson"] = "Unknown"


def flag_missing_order_ids(sales, issues):
    """An order ID can't be invented, so these are flagged for a human."""
    for row in sales.index[sales["Order_ID"].isna()]:
        issues.flagged(sales, row, "Order_ID", "Missing order ID")


def remove_duplicates(sales, issues):
    """Drop rows that exactly repeat an earlier row. Returns a new table.

    This runs after the other fixes on purpose, so rows that only differed by
    spacing or capitalisation are caught too.
    """
    is_repeat = sales.duplicated(subset=sales.columns.drop("CSV line"), keep="first")
    for row in sales.index[is_repeat]:
        issues.dropped(sales, row, "Exact duplicate of an earlier row")
    return sales[~is_repeat].copy()


def flag_order_id_gaps(sales, issues):
    """Flag numbers missing from the ORD sequence, e.g. ORD1004 when 1003 and 1005 exist."""
    used = set(sales["Order_ID"].dropna().str.extract(r"(\d+)")[0].astype(int))
    for number in range(min(used), max(used) + 1):
        if number not in used:
            issues.flagged_missing_order(f"ORD{number}", "ID missing from the sequence - lost or mis-numbered order?")


def add_review_notes(sales, issue_table):
    """Add a 'Needs review' column listing every flag raised for that row."""
    flagged = issue_table[issue_table["Action"] == FLAGGED]
    notes_by_line = flagged.groupby("CSV line")["Note"].agg("; ".join)
    sales["Needs review"] = sales["CSV line"].map(notes_by_line).fillna("")


# =====================================================================================
# 2. The whole cleaning process
# =====================================================================================

def clean_data(raw_sales):
    """Run every cleaning step on the raw sales table.

    Returns (clean sales table, issue log table). The raw table isn't changed.
    """
    sales = raw_sales.copy()
    issues = IssueLog()

    strip_spaces(sales, issues)
    standardise_spelling(sales, issues)
    clean_dates(sales, issues)
    clean_prices(sales, issues)
    clean_quantities(sales, issues)
    fill_missing_categories(sales, issues)
    mark_missing_salespeople(sales, issues)
    flag_missing_order_ids(sales, issues)
    sales = remove_duplicates(sales, issues)
    flag_order_id_gaps(sales, issues)

    add_revenue(sales)
    issue_table = issues.to_table()
    add_review_notes(sales, issue_table)
    return sales, issue_table


# =====================================================================================
# 3. Output
# =====================================================================================

def revenue_summary(sales, column):
    """Orders, units and revenue for each value in a column, highest revenue first."""
    return (
        sales.groupby(column)
        .agg(Orders=("CSV line", "count"), Units=("Quantity", "sum"), Revenue=("Revenue", "sum"))
        .sort_values("Revenue", ascending=False)
        .reset_index()
    )


def write_summary_sheet(writer, summaries, note):
    """Put the note at the top, then each summary table under its title."""
    sheet_name = "Summary"
    title_row = 3  # Excel row numbers: row 1 is the note, row 2 is left blank
    for title, table in summaries.items():
        # startrow counts from 0, so this puts the table's header on the row below the title
        table.to_excel(writer, sheet_name=sheet_name, index=False, startrow=title_row)
        writer.sheets[sheet_name].cell(row=title_row, column=1, value=title)
        title_row += 1 + 1 + len(table) + 2  # title, header, data rows, two blank rows
    writer.sheets[sheet_name].cell(row=1, column=1, value=note)


def write_report(sales, issue_table, summaries):
    """Save the clean data, issue log and summaries to the Excel report."""
    missing_quantities = sales["Quantity"].isna().sum()
    note = f"Note: {missing_quantities} order(s) with a missing quantity are not counted in revenue."
    with open_workbook(REPORT_PATH, date_format="YYYY-MM-DD") as writer:
        sales.to_excel(writer, sheet_name="Clean data", index=False)
        issue_table.to_excel(writer, sheet_name="Issues log", index=False)
        write_summary_sheet(writer, summaries, note)


def print_results(rows_read, sales, issue_table, summaries):
    """Print a short summary of what the cleaning did."""
    action_counts = issue_table["Action"].value_counts()
    print(f"Read {rows_read} rows, kept {len(sales)}.")
    print(f"Fixed: {action_counts.get(FIXED, 0)}   Flagged: {action_counts.get(FLAGGED, 0)}   "
          f"Dropped: {action_counts.get(DROPPED, 0)}")
    for title, table in summaries.items():
        print(f"\n{title}\n{table.to_string(index=False)}")
    print(f"\nSaved to {REPORT_PATH}")


def main():
    """Clean the messy file, save the report and print a summary."""
    raw_sales = load_messy_sales()
    sales, issue_table = clean_data(raw_sales)
    summaries = {f"Revenue by {column.lower()}": revenue_summary(sales, column) for column in SUMMARY_COLUMNS}
    write_report(sales, issue_table, summaries)
    print_results(len(raw_sales), sales, issue_table, summaries)


if __name__ == "__main__":
    main()
