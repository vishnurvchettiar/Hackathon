# CarePoint Hospital Test Records

A beginner-friendly app with a local browser dashboard. Add or delete test records, import CSV/JSON, validate fields, group results, calculate basic statistics, and flag records for manual review. It does not make diagnoses.

## Run without installing Go

This repository builds ready-to-run binaries for Windows, macOS, and Linux (Intel/AMD and ARM64). After a push, open the repository's **Actions** tab, select the latest successful **Build portable app** run, and download the artifact matching your operating system and processor. Extract it and run the executable. No Go installation is needed.

The app opens your browser automatically. If that does not happen, use the local URL printed in the app's terminal window. Keep that window open while using the app; close it or press `Ctrl+C` to stop the server. If your friend cannot access the Actions tab, download the matching artifact and send them the extracted executable.

## Run from source

Install Go 1.21 or newer, open a terminal in this folder, and run:

```bash
go run .
```

From the repository root in VS Code, run the app directly in the integrated terminal with:

```bash
go -C hospital_report_organizer run .
```

The workspace also has a **Run Hospital Report Organizer** task (`Ctrl+Shift+B`). Stop the server with `Ctrl+C` in the terminal.

## Use the dashboard

- **Add a test record:** enter patient code, test name, date, and numeric result, then save.
- **Edit a test record:** use its Edit button, change the fields, then update.
- **Delete a record:** use its Delete button in the saved records table.
- **Import records:** upload a `.csv` or `.json` file. Valid records are added to the saved list; invalid rows are shown with reasons and are not saved.
- **Review records:** supplied ranges flag results below the minimum or above the maximum. Values exactly on a boundary are within range. Duplicate patient + test + date entries are flagged for review.
- **View groups:** records are grouped by patient code and test name with count, minimum, maximum, and average.

Records are saved in your operating system's user configuration folder, so the app does not need write access to its installation folder and can be launched from any working directory. To use another folder, set `CAREPOINT_DATA_DIR` before starting the app. The app listens only on `127.0.0.1` and chooses an available local port.

## Input file format

The CSV column names must be `patient_code`, `test_name`, `date`, and `result_value`. Use `YYYY-MM-DD` for dates. JSON input must be a list of objects with those same field names. See `sample_records.csv` and `sample_records.json`.

Edit the range JSON on the page before importing. Example:

```json
{
  "Glucose": {"min": 70, "max": 130},
  "Cholesterol": {"min": 100, "max": 200}
}
```

Ranges are user supplied. A review flag is only a request for manual review; it is not a diagnosis or treatment recommendation.

## How three people can divide the work

1. **Input and validation:** `parseRecords` and `validate` in `main.go`.
2. **Grouping and duplicates:** `organize` in `main.go`.
3. **Dashboard and documentation:** the page template in `main.go`, plus the sample files and this README.

This is a small learning prototype, so the app is kept in one Go file. Coordinate edits to `main.go` when working together.
