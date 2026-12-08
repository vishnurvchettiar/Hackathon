# Hospital Report Organizer

A beginner-friendly Python command-line prototype that reads test records from CSV or JSON, checks their fields, groups valid results, calculates basic statistics, and lists records for manual review. It organizes records only and does not make diagnoses.

## Requirements

- Python 3.8 or newer
- No extra packages are needed

## Run it

Open a terminal in this folder and run:

```bash
python organizer.py sample_records.csv
```

Or use the JSON sample:

```bash
python organizer.py sample_records.json
```

The program writes the summary to `report.json`. You can provide different range and output files:

```bash
python organizer.py records.csv --ranges ranges.json --output my_report.json
```

## Input format

Each record must have `patient_code`, `test_name`, `date` in `YYYY-MM-DD` format, and `result_value` as a number. The CSV sample shows the required column names. JSON input must be a list of objects with those same names.

## Ranges and review rules

Edit `ranges.json` to supply a minimum and maximum for each test. A result equal to either boundary is considered within range. A value below the minimum or above the maximum is listed for manual review. Tests without a supplied range are grouped and summarized, but are not range-checked.

## Invalid records and duplicates

Missing fields, malformed dates, and non-numeric or non-finite results are listed in `invalid_records` with a reason. A duplicate is a repeated patient code, test name, and date. The first copy is kept in the summary; later copies are listed in both `duplicates` and `manual_review`.

## Suggested three-person split

1. **Input and validation:** maintain `read_records` and `validate_records` in `organizer.py`.
2. **Grouping and duplicates:** maintain the grouping and duplicate section in `organize`.
3. **Statistics, ranges, and documentation:** maintain summaries, review rules, sample files, and this README.

Coordinate changes to `organizer.py` before editing the same file. For parallel Git work, each person can use a separate branch and open a pull request.

## Push to GitHub

From the parent project folder, add and commit this project:

```bash
git add hospital_report_organizer
git commit -m "Add hospital report organizer prototype"
git push
```

If this is the first push and no GitHub remote is configured, create an empty repository on GitHub, then connect it:

```bash
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
git push -u origin main
```
