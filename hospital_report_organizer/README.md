# Hospital Report Organizer (Go)

A small Go web app for organizing hospital test records. It checks records, groups them by patient and test, calculates basic statistics, and flags records that need manual review. It does not make diagnoses.

## What it can do

- Upload a `.csv` or `.json` file in a browser.
- Check patient code, test name, date, and result value.
- Separate records with missing fields, bad dates, or non-numeric results.
- Detect duplicates by patient code + test name + date. Keep the first copy in summaries and flag later copies for review.
- Group results and show count, minimum, maximum, and average.
- Flag results outside the supplied test ranges. A value equal to either boundary is inside the range.

## Run on your computer

1. Install Go 1.21 or newer from [go.dev/dl](https://go.dev/dl/).
2. Open a terminal in this folder.
3. Start the app:

   ```bash
   go run .
   ```

4. Open [http://localhost:8080](http://localhost:8080) in your browser.
5. Choose a sample or your own CSV/JSON file, edit the range JSON if needed, then click **Analyze records**.
6. Stop the app with `Ctrl+C` in the terminal.

The server listens only on your own computer (`127.0.0.1`), so other computers cannot access it over the network. Uploaded files are processed in memory and are not saved by the app.

## Input examples

The CSV column names must be `patient_code`, `test_name`, `date`, and `result_value`. The date format is `YYYY-MM-DD`. See `sample_records.csv` and `sample_records.json`.

Range JSON uses the test name as the key:

```json
{
  "Glucose": {"min": 70, "max": 130},
  "Cholesterol": {"min": 100, "max": 200}
}
```

Tests without a supplied range are still grouped and summarized, but no range review is done for them. Review ranges are user supplied; the app does not interpret results as a diagnosis.

## How three people can divide the work

1. **Input and validation:** `parseRecords` and `validate` in `main.go`.
2. **Grouping and duplicates:** `organize` in `main.go`.
3. **Web page and documentation:** the HTML template near the top of `main.go`, plus this README and sample files.

Because this beginner version keeps the app in one Go file, coordinate edits to `main.go` or split the sections into separate files if you are working in parallel.

## GitHub

The project can be committed from the repository root:

```bash
git add hospital_report_organizer
git commit -m "Convert organizer to Go localhost app"
git push
```
