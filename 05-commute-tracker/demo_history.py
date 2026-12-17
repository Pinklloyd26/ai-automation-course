"""
Demo history (D-49): a saved copy of the monitor's history, kept in git, that can be added to the
live history when it's wanted (for a demo on a new machine, or after the history was cleared).

The live history (output/history/) is git-ignored, because it changes every 15 minutes. This
script copies it to demo_history/ (which is in git), and back again when asked.

Run it from this folder:
    python demo_history.py save      copy the live history into demo_history/ (replaces the saved copy)
    python demo_history.py load      add the saved runs to the live history
    python demo_history.py status    show what's in each, without changing anything
    ... --config other.json          use a different settings file (the tests use a copy)

"load" never removes or changes a live row. It adds only the runs the live history doesn't already
have (matched by run_id), keeps every file in time order, and writes the same safe way as the
monitor: check nothing is locked, write .tmp files, then swap them all in (NFR-08).
The data keeps its real dates. It isn't moved to today, so on another day use the dashboard's
"Last 7 days", "Last 30 days" or "All" filter. The monitor removes rows older than retention_days
(90) at its next run, so a saved copy older than that won't stay.

Exit codes: 0 done, 1 couldn't (bad settings, a locked file, or nothing saved to load).
"""
import argparse
import csv
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import commute_monitor as cm

DEMO_FOLDER = cm.SCRIPT_FOLDER / "demo_history"


def read_options(arguments=None):
    parser = argparse.ArgumentParser(description="Save the monitor's history to demo_history/, or add it back.")
    parser.add_argument("action", choices=["save", "load", "status"], help="what to do")
    parser.add_argument("--config", default=str(cm.DEFAULT_CONFIG), help="settings file to use (default: config.json)")
    return parser.parse_args(arguments)


def live_folder(config):
    return cm.SCRIPT_FOLDER / config["history_folder"]


def read_all(folder):
    """{file name: rows} for the six history files in a folder (missing files are empty)."""
    return {name: cm.read_history(folder / name, columns) for name, columns in cm.HISTORY_COLUMNS.items()}


def run_ids(rows_by_file):
    return {row["run_id"] for row in rows_by_file["runs.csv"]}


def describe(rows_by_file):
    """'48 runs, Thu 17 Dec 10:28 to Thu 17 Dec 21:10' or 'no runs'."""
    ids = sorted(run_ids(rows_by_file))
    if not ids:
        return "no runs"
    first, last = (datetime.strptime(i, "%Y%m%d-%H%M%S").strftime("%a %d %b %H:%M") for i in (ids[0], ids[-1]))
    return f"{len(ids)} runs, {first} to {last}"


def write_all(folder, rows_by_file):
    """Write all six files, all or nothing (the same steps as cm.save_history)."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = {name: folder / name for name in cm.HISTORY_COLUMNS}
    for path in paths.values():
        cm.check_not_locked(path)
    temps = []
    try:
        for name, columns in cm.HISTORY_COLUMNS.items():
            temp = paths[name].with_name(name + ".tmp")
            temps.append(temp)
            with open(temp, "w", newline="", encoding=cm.CSV_ENCODING) as file:
                writer = csv.DictWriter(file, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows_by_file[name])
        for temp in temps:
            path = temp.with_suffix("")
            try:
                os.replace(temp, path)
            except PermissionError:
                raise cm.OutputError(cm.locked_message(path)) from None
    finally:
        for temp in temps:
            temp.unlink(missing_ok=True)


def save(config):
    live = read_all(live_folder(config))
    if not run_ids(live):
        raise cm.OutputError("the live history has no runs to save")
    write_all(DEMO_FOLDER, live)
    return f"Saved to demo_history/: {describe(live)}."


def load(config, now=None):
    demo = read_all(DEMO_FOLDER)
    if not run_ids(demo):
        raise cm.OutputError("demo_history/ has no runs to load (run 'save' first)")
    folder = live_folder(config)
    live = read_all(folder)
    new_ids = run_ids(demo) - run_ids(live)
    if not new_ids:
        return f"Nothing to add: the live history already has all {len(run_ids(demo))} saved runs."
    merged = {}
    for name in cm.HISTORY_COLUMNS:
        added = [row for row in demo[name] if row["run_id"] in new_ids]
        # sorted() keeps the order of rows within a run; run_id is the start time, so this is time order.
        merged[name] = sorted(live[name] + added, key=lambda row: row["run_id"])
    write_all(folder, merged)
    message = (f"Added {len(new_ids)} saved runs to the live history "
               f"({describe({'runs.csv': [{'run_id': i} for i in new_ids]})}). "
               f"Live history now: {describe(merged)}.")
    cutoff = ((now or datetime.now()) - timedelta(days=config["retention_days"])).strftime("%Y%m%d-%H%M%S")
    too_old = sum(1 for i in new_ids if i < cutoff)
    if too_old:
        message += (f"\nNote: {too_old} of them are older than retention_days ({config['retention_days']}), "
                    "so the monitor will remove them at its next run.")
    return message


def status(config):
    return (f"Live history ({config['history_folder']}): {describe(read_all(live_folder(config)))}\n"
            f"Saved demo history (demo_history/): {describe(read_all(DEMO_FOLDER))}")


def main(arguments=None):
    options = read_options(arguments)
    try:
        config = cm.check_config(cm.load_config(options.config), Path(options.config).name)
        print({"save": save, "load": load, "status": status}[options.action](config))
    except (cm.ConfigError, cm.OutputError) as error:
        print(f"Couldn't {options.action}: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
