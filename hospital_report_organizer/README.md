# CarePoint Hospital Test Records

A local hospital-style records dashboard and a command-line report organizer. The Go dashboard supports adding, editing, deleting, importing, and reviewing records. The Python command-line tool adds demographic ranges, configurable boundary rules, trend flags, and detailed report output. Both tools organize records and request manual review; they do not make diagnoses.

## Run the dashboard from a terminal

Install Go 1.21 or newer, then open a terminal in this folder and run:

```bash
go run .
```

Or from the repository root:

```bash
go -C hospital_report_organizer run .
```

The app opens the dashboard in your browser and prints its local URL in the terminal. Keep the terminal open while using the app. Press `Ctrl+C` to stop it. In VS Code, the **Run Hospital Report Organizer** task is available with `Ctrl+Shift+B`.

The dashboard lets you add, edit, and delete test records, import CSV/JSON files, review invalid rows and duplicates, and see patient/test groups with count, minimum, maximum, and average. Saved records are stored in your operating system's user configuration folder. Set `CAREPOINT_DATA_DIR` to choose a different folder. The dashboard listens on `127.0.0.1`, so each person who wants to use it should run the app on their own computer.

## Run without installing Go

GitHub Actions builds ready-to-run dashboard binaries for Windows, macOS, and Linux (Intel/AMD and ARM64) after relevant pushes. From the repository's **Actions** tab, download the artifact matching your system, extract it, and run the executable. It will open a dashboard on that computer. No Go installation is needed to run a downloaded build.

## Run the Python report organizer

Python 3.8 or newer is required. No extra packages are needed. From this folder, run:

```bash
python organizer.py sample_records.csv
```

Or use JSON and configure input ranges/output:

```bash
python organizer.py sample_records.json --ranges ranges.json --config config.json --output my_report.json
```

The CLI prints a tabular report and writes JSON output (default: `report.json`).

## Input and validation

Required record fields are `patient_code`, `test_name`, `date` (`YYYY-MM-DD`), and numeric `result_value`. The Python CLI also accepts optional `age_group` (`pediatric`, `adult`, `senior`), `age`, and `sex`. See the sample CSV and JSON files. Missing fields, malformed dates, non-numeric or non-finite results, and invalid ages are separated into invalid records.

## Ranges and review options

The Go dashboard accepts simple user-supplied ranges, for example:

```json
{
  "Glucose": {"min": 70, "max": 130},
  "Cholesterol": {"min": 100, "max": 200}
}
```

The dashboard treats values on the minimum or maximum boundary as in range. The Python CLI supports flat ranges or demographic rules in `ranges.json`. Its `config.json` selects inclusive or exclusive boundaries and an optional percentage threshold for flagging changes between consecutive results. Duplicate records with the same patient, test, and date are separated: exact duplicates are counted separately and excluded from statistics; conflicting duplicates are listed for manual review.

All ranges and review settings are supplied by the user. A flag is a request for manual review, not a diagnosis or treatment recommendation.

## Suggested group split

1. **Input and validation:** Go `parseRecords` / `validate` and Python `read_records` / `validate_records`.
2. **Grouping and duplicates:** Go `organize` and the Python grouping/duplicate logic.
3. **Dashboard and reports:** Go HTML dashboard, Python tabular output, sample files, and README.

Coordinate changes to shared files when working in parallel.
