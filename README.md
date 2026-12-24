# Quera Delay Tracker

Reads student submissions for a Quera LMS course, calculates delays against assignment deadlines, and writes a Persian CSV summary. Only students (not TAs or teachers) are included, and each student's remaining allowed delay is reported in hours and minutes.

## Run

```bash
python -m qdt
```

On first run of the GUI or CLI, missing Python packages and the Playwright Chromium browser are installed automatically (requires internet access). Importing `qdt` alone does not install anything.

1. Click **Set Cookie** and log in to Quera in the browser window that opens.
2. Pick a course, uncheck any assignments you want to exclude, enter the total allowed delay in hours, and click **Make Delay Report**.
3. The summary CSV is written to the selected folder (defaults to this project folder).

The report is a UTF-8 CSV with Persian column headers, so it can be opened or imported directly into **Google Sheets** or **Excel** for viewing, sorting, and sharing.

To update the report when a new assignment is added, just run it again with the same output name/folder. Previously fetched assignments are reused from a `.cache.json` file next to the CSV, so only new assignments are fetched and the CSV is rebuilt from the full set. Tick **Refresh** next to an assignment to re-fetch it (e.g. deadline extended or late submissions arrived).

> [!TIP]
> Avoid doing a full fresh scan (selecting all assignments from scratch) on courses with many assignments — it sends many requests to Quera and can trigger `429 Too Many Requests`. Prefer incremental updates: generate the report once, then re-run with the same output to fetch only newly added assignments (or tick **Refresh** for specific ones).

CLI alternative (uses the `QUERA_COOKIE` environment variable):

```bash
python -m qdt.cli
```

The CLI lists the course's assignments (marking cached ones) and asks which assignment IDs to refresh before generating the report.

## Project layout

```
assets/
└── icon.ico         # app icon (replace with your own logo; must be .ico on Windows)

qdt/
├── __init__.py
├── __main__.py      # launches the GUI
├── app.py           # Tkinter GUI
├── cli.py           # CLI entry point
├── quera.py         # session/cookie handling, HTTP fetching, parsing, role filtering
├── reports.py       # summary row building and CSV report generation
└── setup_cookie.py  # visible Playwright login that returns the session cookie
```

## Privacy

`browser-profile/` contains the browser login session, and generated `*.csv` and `*.cache.json` files contain student data. All are ignored by git.
