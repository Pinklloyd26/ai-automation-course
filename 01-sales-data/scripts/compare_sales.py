"""Check our cleaned sales data against the trusted version (a reconciliation).

Run it from the course folder:  python 01-sales-data\\scripts\\compare_sales.py
It cleans data\\messy_sales.csv (using clean_sales.py), compares the result with
data\\sales.csv order by order and cell by cell, and saves output\\comparison_report.xlsx.
Neither CSV file is changed.
"""
from numbers import Number

import pandas as pd

from clean_sales import clean_data, load_messy_sales
from sales_common import OUTPUT_DIR, TRUSTED_CSV, add_revenue, open_workbook

OUTPUT = OUTPUT_DIR / "comparison_report.xlsx"

# The columns we check. Revenue isn't here: it's worked out from Quantity and Unit_Price.
COMPARE_COLUMNS = ["Date", "Region", "Salesperson", "Product", "Category", "Quantity", "Unit_Price"]


def load_trusted():
    """Read the trusted sales file and add its Revenue column."""
    return add_revenue(pd.read_csv(TRUSTED_CSV, parse_dates=["Date"]))


def same(a, b):
    """True if two values match. Blanks match blanks; numbers match to the penny."""
    if pd.isna(a) and pd.isna(b):
        return True
    if pd.isna(a) or pd.isna(b):
        return False
    if isinstance(a, Number) and isinstance(b, Number):
        return abs(a - b) < 0.005
    return a == b


def show(value):
    """Format a value for the report: blanks as empty, dates as YYYY-MM-DD."""
    if pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return value


def compare():
    """Clean the messy data and check it against the trusted data. Returns the result tables.

    Kept separate from main() so other scripts (like build_dashboard.py) can reuse it.
    """
    ours, issues = clean_data(load_messy_sales())
    ours["Date"] = pd.to_datetime(ours["Date"])
    trusted = load_trusted()

    # Everything the cleaning script flagged for a human, as (Order_ID, column) pairs.
    flagged = issues[issues["Action"] == "Flagged"]
    flagged_cells = set(zip(flagged["Order_ID"], flagged["Column"]))

    # Rows with no Order ID can't be matched, so they're handled separately.
    no_id = ours[ours["Order_ID"].isna()]
    ours_by_id = ours.dropna(subset=["Order_ID"]).set_index("Order_ID")
    trusted_by_id = trusted.set_index("Order_ID")
    in_both = sorted(set(ours_by_id.index) & set(trusted_by_id.index))

    # --- 1. Cell by cell, for orders that appear in both ---------------------------
    differences = []
    for order in in_both:
        for col in COMPARE_COLUMNS:
            our_value = ours_by_id.at[order, col]
            trusted_value = trusted_by_id.at[order, col]
            if not same(our_value, trusted_value):
                differences.append({
                    "Order_ID": order,
                    "Column": col,
                    "Our value": show(our_value),
                    "Trusted value": show(trusted_value),
                    "Flagged by cleaning?": "Yes" if (order, col) in flagged_cells else "No - silent error",
                })
    differences = pd.DataFrame(differences, columns=[
        "Order_ID", "Column", "Our value", "Trusted value", "Flagged by cleaning?"])

    # --- 2. Order by order ---------------------------------------------------------
    orders = []
    for order in sorted(set(ours_by_id.index) | set(trusted_by_id.index)):
        if order in in_both:
            n = (differences["Order_ID"] == order).sum()
            status = "Matched - all correct" if n == 0 else f"Matched - {n} difference(s)"
            was_flagged = bool(ours_by_id.at[order, "Needs review"])
        elif order in trusted_by_id.index:
            status = "Missing from our output"
            was_flagged = (order, "Order_ID") in flagged_cells
        else:
            status = "Extra in our output"
            was_flagged = bool(ours_by_id.at[order, "Needs review"])
        orders.append({
            "Order_ID": order,
            "Status": status,
            "Our revenue": ours_by_id.at[order, "Revenue"] if order in ours_by_id.index else None,
            "Trusted revenue": trusted_by_id.at[order, "Revenue"] if order in trusted_by_id.index else None,
            "Flagged by cleaning?": "Yes" if was_flagged else "No",
        })
    for _, row in no_id.iterrows():
        orders.append({
            "Order_ID": f"(no ID - CSV line {row['CSV line']})",
            "Status": "Extra in our output",
            "Our revenue": row["Revenue"],
            "Trusted revenue": None,
            "Flagged by cleaning?": "Yes" if row["Needs review"] else "No",
        })
    orders = pd.DataFrame(orders)

    # --- 3. Were the automatic fixes right? ----------------------------------------
    fixes = issues[issues["Action"] == "Fixed"][["Order_ID", "Column", "Original", "Cleaned", "Note"]].copy()

    def check_fix(row):
        """Say whether one automatic fix gave the same value as the trusted file."""
        if row["Order_ID"] not in in_both:
            return "Can't check - order not in trusted data"
        ok = same(ours_by_id.at[row["Order_ID"], row["Column"]],
                  trusted_by_id.at[row["Order_ID"], row["Column"]])
        return "Correct" if ok else "Wrong"

    fixes["Result"] = fixes.apply(check_fix, axis=1)

    # --- 4. Revenue by region, ours against trusted --------------------------------
    region = pd.DataFrame({
        "Our revenue": ours.groupby("Region")["Revenue"].sum(),
        "Trusted revenue": trusted.groupby("Region")["Revenue"].sum(),
    }).fillna(0)
    region.loc["Total"] = region.sum()
    region["Difference"] = region["Our revenue"] - region["Trusted revenue"]
    region = region.round(2).reset_index(names="Region")

    # --- 5. Scorecard --------------------------------------------------------------
    cells_checked = len(in_both) * len(COMPARE_COLUMNS)
    cells_correct = cells_checked - len(differences)
    silent = (differences["Flagged by cleaning?"] != "Yes").sum()
    checkable = fixes[fixes["Result"] != "Can't check - order not in trusted data"]
    status_counts = orders["Status"].str.split(" - ").str[0].value_counts()
    total = region.iloc[-1]

    scorecard = pd.DataFrame([
        ("Orders in trusted data", len(trusted)),
        ("Orders matched", len(in_both)),
        ("Orders missing from our output", status_counts.get("Missing from our output", 0)),
        ("Extra orders in our output", status_counts.get("Extra in our output", 0)),
        ("Cells checked (matched orders)", cells_checked),
        ("Cells correct", f"{cells_correct} ({cells_correct / cells_checked:.1%})"),
        ("Wrong cells that were flagged for review", len(differences) - silent),
        ("Wrong cells NOT flagged (silent errors)", silent),
        ("Automatic fixes verified correct", f"{(checkable['Result'] == 'Correct').sum()} of {len(checkable)}"),
        ("Our total revenue", f"£{total['Our revenue']:,.2f}"),
        ("Trusted total revenue", f"£{total['Trusted revenue']:,.2f}"),
        ("Difference", f"{'-' if total['Difference'] < 0 else '+'}£{abs(total['Difference']):,.2f}"),
    ], columns=["Measure", "Result"])

    return {"scorecard": scorecard, "orders": orders, "differences": differences,
            "fixes": fixes, "region": region}


def main():
    """Run the comparison, save the Excel report and print the results."""
    results = compare()
    scorecard, orders, differences = results["scorecard"], results["orders"], results["differences"]
    fixes, region = results["fixes"], results["region"]

    with open_workbook(OUTPUT) as writer:
        scorecard.to_excel(writer, sheet_name="Scorecard", index=False)
        orders.to_excel(writer, sheet_name="Order check", index=False)
        differences.to_excel(writer, sheet_name="Cell differences", index=False)
        fixes.to_excel(writer, sheet_name="Fix check", index=False)
        region.to_excel(writer, sheet_name="Revenue by region", index=False)

    print("SCORECARD\n" + scorecard.to_string(index=False, header=False))
    print("\nORDERS THAT DON'T MATCH\n"
          + orders[orders["Status"] != "Matched - all correct"].to_string(index=False))
    print("\nCELL DIFFERENCES\n" + differences.to_string(index=False))
    print("\nREVENUE BY REGION\n" + region.to_string(index=False))
    print(f"\nSaved to {OUTPUT}")


if __name__ == "__main__":
    main()
