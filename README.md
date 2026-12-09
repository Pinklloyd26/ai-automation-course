# AI & Automation course: low code with Python

Workspace for the course on 9 December 2026.

## Folders

| Folder       | What goes in it                                  |
|--------------|--------------------------------------------------|
| `notebooks/` | Jupyter notebooks for trying things step by step |
| `scripts/`   | Finished `.py` scripts you can run again          |
| `data/`      | Input files (CSV, Excel and so on)               |
| `output/`    | Anything your scripts produce (not committed)    |

## Getting started

Open this folder in VS Code. It should pick up the `.venv` Python automatically.
If it doesn't, press `Ctrl+Shift+P`, choose **Python: Select Interpreter**, then pick `.venv`.

In a terminal (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1           # switch on the course environment
python scripts\hello_automation.py     # check everything works
pip install <package>                  # add anything the course asks for
pip freeze > requirements.txt          # record what you've installed
```

## API keys

If the course uses an API key, copy `.env.example` to `.env` and put the key there.
`.env` is in `.gitignore`, so it won't end up in git. Don't paste keys into notebooks.

## Notes

- 
