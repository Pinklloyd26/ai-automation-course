# AI & Automation course: low code with Python

Workspace for the course on 9 December 2026.

## Folders

One shared Python environment (`.venv`), with a folder for each course task.

| Folder           | What's in it                                                         |
|------------------|----------------------------------------------------------------------|
| `00-scratch/`    | Scratchpad notebook and a hello-world script to test things work     |
| `01-sales-data/` | Morning task: clean, validate and compare sales data, plus dashboard |
| `02-automation-design/` | Afternoon task: spec an automation before building it         |
| `03-weather-forecast/`  | Script: 7-day weather forecast for a location you type in      |
| `04-tvmaze/`     | Web app: search any TV show on TVmaze for cast, ratings, episodes |
| `05-commute-tracker/` | Workshop project: TfL commute monitor for Park Royal HQ (built and tested, with a local web dashboard and live map) |
| `course-resources/` | QA course slides and exercise guides, one folder per live session. Kept on this machine only (git-ignored) |

Each task folder has the same layout:

| Subfolder  | What goes in it                                |
|------------|------------------------------------------------|
| `data/`    | Input files (CSV, Excel and so on)             |
| `scripts/` | The `.py` scripts for that task                |
| `output/`  | Anything the scripts produce (not committed)   |
| `README.md`| What the task is and how to run it             |

For a new task, add the next numbered folder (e.g. `02-...`) with the same layout.

## Getting started

Before changing anything, read [CONTRIBUTING.md](CONTRIBUTING.md): setup, keeping secrets out of git,
testing, and committing.

Open this folder in VS Code. It should pick up the `.venv` Python automatically.
If it doesn't, press `Ctrl+Shift+P`, choose **Python: Select Interpreter**, then pick `.venv`.

In a terminal (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1           # switch on the course environment
pip install <package>                  # add anything the course asks for
pip freeze > requirements.txt          # record what you've installed
```

## API keys

If the course uses an API key, copy `.env.example` to `.env` and put the key there.
`.env` is in `.gitignore`, so it won't end up in git. Don't paste keys into notebooks.

## Notes

- 
