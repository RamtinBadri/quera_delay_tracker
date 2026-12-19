# Quera Delay Tracker

Reads student submissions for a Quera LMS course, calculates delays against assignment deadlines, and writes a Persian CSV summary. Only students (not TAs or teachers) are included, and each student's remaining allowed delay is reported in hours and minutes.

## Setup

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements.txt
playwright install chromium
```

## Run

```bash
python -m quera_delay_tracker
```

1. Click **Set Cookie** and log in to Quera in the browser window that opens.
2. Pick a course, uncheck any assignments you want to exclude, enter the total allowed delay in hours, and click **Make Delay Report**.
3. The summary CSV is written to the selected folder (defaults to this project folder).

The report is a UTF-8 CSV with Persian column headers, so it can be opened or imported directly into **Google Sheets** or **Excel** for viewing, sorting, and sharing.

CLI alternative (uses the `QUERA_COOKIE` environment variable):

```bash
python -m quera_delay_tracker.cli
```

## Project layout

```
quera_delay_tracker/
├── __init__.py
├── __main__.py      # launches the GUI
├── app.py           # Tkinter GUI
├── cli.py           # CLI entry point
├── quera.py         # session/cookie handling, HTTP fetching, parsing, role filtering
├── reports.py       # summary row building and CSV report generation
└── setup_cookie.py  # visible Playwright login that returns the session cookie
```

## Privacy

`browser-profile/` contains the browser login session, and generated `*.csv` files contain student data. Both are ignored by git.
