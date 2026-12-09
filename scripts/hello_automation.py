"""A first automation: read a CSV, summarise it, and save the result to Excel.

Run it from the course folder with:  python scripts/hello_automation.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "sample_orders.csv"
OUTPUT = ROOT / "output"


def main() -> None:
    orders = pd.read_csv(DATA, parse_dates=["date"])
    orders["revenue"] = orders["quantity"] * orders["unit_price"]

    summary = (
        orders.groupby("product", as_index=False)[["quantity", "revenue"]]
        .sum()
        .sort_values("revenue", ascending=False)
    )
    print(summary.to_string(index=False))

    OUTPUT.mkdir(exist_ok=True)
    out_file = OUTPUT / "product_summary.xlsx"
    summary.to_excel(out_file, index=False)
    print(f"\nSaved to {out_file}")


if __name__ == "__main__":
    main()
