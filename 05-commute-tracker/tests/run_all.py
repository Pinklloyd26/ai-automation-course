"""
Run every repeatable test in this folder and give one overall answer.

No TfL calls, and nothing real is changed: each test file uses known data, copies of the
config, a fake TfL and temporary folders. Run from the 05-commute-tracker folder:
    python tests/run_all.py

Exit code 0 means every check in every file passed.
"""
import os
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SUITES = ["test_rules.py", "test_config.py", "test_output.py",   # business rules, settings, outputs and logging
          "test_dashboard.py",                                      # the dashboard and its map (D-38, D-39)
          "test_demo_history.py"]                                   # saving and loading the demo history (D-49)

failed = []
for suite in SUITES:
    print(f"\n===== {suite} =====")
    # Each suite runs in its own Python, so one can't affect another. UTF-8 so "–" etc. print safely.
    result = subprocess.run([sys.executable, str(TESTS / suite)], env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if result.returncode != 0:
        failed.append(suite)

print("\n" + ("ALL PASSED" if not failed else f"FAILED: {', '.join(failed)}"))
sys.exit(1 if failed else 0)
