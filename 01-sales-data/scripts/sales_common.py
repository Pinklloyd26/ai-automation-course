"""Paths and helpers shared by the sales-data scripts.

Anything more than one script needs lives here, so it's written (and fixed) once.
"""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

# --- Where the files are -----------------------------------------------------------
SALES_FOLDER = Path(__file__).resolve().parent.parent  # the 01-sales-data folder
DATA_DIR = SALES_FOLDER / "data"
OUTPUT_DIR = SALES_FOLDER / "output"
MESSY_CSV = DATA_DIR / "messy_sales.csv"   # the raw file we clean
TRUSTED_CSV = DATA_DIR / "sales.csv"       # the correct version we check against

# UK data, so the day comes before the month.
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]

EXCEL_MAX_COLUMN_WIDTH = 60


def parse_date(text):
    """Read a date written in any of DATE_FORMATS.

    Returns a datetime.date, or None if the text doesn't match any format.
    """
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            pass  # not this format; try the next one
    return None


def add_revenue(sales):
    """Add a Revenue column (Quantity x Unit_Price, to the penny). Changes the table in place."""
    sales["Revenue"] = (sales["Quantity"] * sales["Unit_Price"]).round(2)
    return sales


def autofit_columns(worksheet):
    """Widen each column to fit its longest value, up to EXCEL_MAX_COLUMN_WIDTH."""
    for column in worksheet.columns:
        longest = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column)
        worksheet.column_dimensions[column[0].column_letter].width = min(longest + 2, EXCEL_MAX_COLUMN_WIDTH)


@contextmanager
def open_workbook(path, **writer_options):
    """Open an Excel file for writing, and autofit every sheet when it's closed.

    Use it like this:
        with open_workbook(path) as writer:
            table.to_excel(writer, sheet_name="Data", index=False)
    """
    path.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl", **writer_options) as writer:
        yield writer
        for worksheet in writer.sheets.values():
            autofit_columns(worksheet)
