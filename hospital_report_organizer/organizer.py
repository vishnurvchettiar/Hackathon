"""A small tool for organizing test records (not for making diagnoses)."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path


REQUIRED_FIELDS = ("patient_code", "test_name", "date", "result_value")


def read_records(file_path):
    """Read a list of records from a .csv or .json file."""
    path = Path(file_path)
    if path.suffix.lower() == ".csv":
        with path.open("r", newline="", encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))
    if path.suffix.lower() == ".json":
        with path.open("r", encoding="utf-8") as file:
            records = json.load(file)
        if not isinstance(records, list):
            raise ValueError("JSON input must contain a list of records.")
        return records
    raise ValueError("Choose a .csv or .json input file.")


def validate_records(records):
    """Return (valid records, invalid records) with clear reasons."""
    valid, invalid = [], []
    for row_number, original in enumerate(records, start=1):
        record = dict(original) if isinstance(original, dict) else {}
        errors = []
        for field in REQUIRED_FIELDS:
            if record.get(field) is None or str(record.get(field)).strip() == "":
                errors.append(f"Missing {field}")

        if not errors and str(record["patient_code"]).strip() and str(record["test_name"]).strip():
            try:
                date.fromisoformat(str(record["date"]).strip())
            except ValueError:
                errors.append("Date must use YYYY-MM-DD format")
            try:
                value = float(record["result_value"])
                if value != value or value in (float("inf"), float("-inf")):
                    raise ValueError
                record["result_value"] = value
            except (TypeError, ValueError):
                errors.append("Result must be a finite number")

        if errors:
            invalid.append({"row_number": row_number, "record": original, "errors": errors})
        else:
            record["patient_code"] = str(record["patient_code"]).strip()
            record["test_name"] = str(record["test_name"]).strip()
            record["date"] = str(record["date"]).strip()
            valid.append(record)
    return valid, invalid


def organize(records, ranges):
    """Group records, summarize them, and identify items for manual review."""
    valid, invalid = validate_records(records)
    groups = defaultdict(list)
    seen = set()
    duplicates, manual_review = [], []

    for record in valid:
        key = (record["patient_code"], record["test_name"], record["date"])
        if key in seen:
            duplicates.append({"record": record, "reason": "Duplicate patient, test, and date"})
            manual_review.append({"record": record, "reason": "Duplicate patient, test, and date"})
            continue
        seen.add(key)
        group_key = (record["patient_code"], record["test_name"])
        groups[group_key].append(record)

        bounds = ranges.get(record["test_name"])
        if bounds and (record["result_value"] < bounds["min"] or record["result_value"] > bounds["max"]):
            manual_review.append({"record": record, "reason": "Result is outside the supplied range"})

    summaries = []
    for (patient, test), items in sorted(groups.items()):
        values = [item["result_value"] for item in items]
        summaries.append({
            "patient_code": patient,
            "test_name": test,
            "count": len(values),
            "minimum": min(values),
            "maximum": max(values),
            "average": round(sum(values) / len(values), 2),
            "records": items,
        })

    return {
        "notice": "Organization and summary only. This tool does not make diagnoses.",
        "valid_record_count": len(valid) - len(duplicates),
        "invalid_records": invalid,
        "duplicates": duplicates,
        "groups": summaries,
        "manual_review": manual_review,
    }


def main():
    parser = argparse.ArgumentParser(description="Validate and summarize hospital test records.")
    parser.add_argument("input", help="Path to a CSV or JSON file")
    parser.add_argument("--ranges", default="ranges.json", help="JSON file containing test ranges")
    parser.add_argument("--output", default="report.json", help="Where to save the report")
    args = parser.parse_args()

    try:
        records = read_records(args.input)
        with open(args.ranges, encoding="utf-8") as file:
            ranges = json.load(file)
        report = organize(records, ranges)
        with open(args.output, "w", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
        print(f"Report saved to {args.output}")
        print(f"Valid records: {report['valid_record_count']}")
        print(f"Invalid records: {len(report['invalid_records'])}")
        print(f"Items for manual review: {len(report['manual_review'])}")
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
