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

The program prints the organized hospital report in the terminal, writes `report.json`, and creates a formatted Word document at `report.docx`. You can provide different range, config, JSON, and Word output files:

```bash
python organizer.py records.csv --ranges ranges.json --config config.json --output my_report.json --docx my_report.docx
```

## Input format

Each record must have `patient_code`, `test_name`, `date` in `YYYY-MM-DD` format, and `result_value` as a number. Records may also include optional demographic fields: `age_group` (e.g., `pediatric`, `adult`, `senior`), `age` (non-negative number), and `sex` (`M`/`F` or `Male`/`Female`). The CSV sample shows the column names. JSON input must be a list of objects with those same names.

## Ranges, boundary rules, and trend checks

- **Reference ranges (`ranges.json`)**: Supply either a flat `{"min": ..., "max": ...}` per test or demographic `rules` (by `age_group`, `age_min`/`age_max`, and/or `sex`) with a `default` fallback. The most specific matching rule is selected for each record. Tests without a supplied range are grouped and summarized, but are not range-checked.
- **Boundary rule (`config.json`)**: Set `"boundary_rule"` to `"inclusive"` (`min <= value <= max`) or `"exclusive"` (`min < value < max`). Values outside the configured boundary rule are listed in `manual_review`.
- **Trend check (`config.json`)**: Set `"trend_change_percent"` (e.g., `20.0`). For each patient and test, consecutive dates are compared chronologically; changes greater than `trend_change_percent`% are recorded in `trend_flags` and `manual_review`.

## Invalid records and duplicates

Missing fields, malformed dates, non-numeric/non-finite results, and invalid ages are listed in `invalid_records` with a reason. A duplicate is a repeated patient code, test name, and date; the first copy is kept in the summary, and later copies are handled separately:

- **Exact duplicates** (matching `result_value`): logged in `exact_duplicates` and deduplicated from statistics without triggering manual review.
- **Conflicting duplicates** (differing `result_value`): logged in both `conflicting_duplicates` and `manual_review`.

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
