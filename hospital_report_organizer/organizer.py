"""A small tool for organizing test records (not for making diagnoses)."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path


REQUIRED_FIELDS = ("patient_code", "test_name", "date", "result_value")
DEFAULT_CONFIG = {
    "boundary_rule": "inclusive",
    "trend_change_percent": 20.0,
}


def _normalize_sex(value):
    """Normalize sex labels so M/Male and F/Female match consistently."""
    cleaned = str(value or "").strip().lower()
    if cleaned in ("m", "male"):
        return "M"
    if cleaned in ("f", "female"):
        return "F"
    return cleaned.upper() if cleaned else ""


def _derive_age_group(age):
    """Map a numeric age to a standard age group label when age_group is omitted."""
    if age < 18:
        return "pediatric"
    if age < 65:
        return "adult"
    return "senior"


def normalize_config(raw_config):
    """Validate and normalize boundary and trend check settings."""
    merged = dict(DEFAULT_CONFIG)
    if raw_config is not None:
        if not isinstance(raw_config, dict):
            raise ValueError("Config file must contain a JSON object.")
        merged.update(raw_config)

    boundary_rule = str(merged.get("boundary_rule", "")).strip().lower()
    if boundary_rule not in ("inclusive", "exclusive"):
        raise ValueError("Config 'boundary_rule' must be 'inclusive' or 'exclusive'.")

    try:
        trend_percent = float(merged.get("trend_change_percent"))
        if trend_percent != trend_percent or trend_percent in (float("inf"), float("-inf")) or trend_percent < 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Config 'trend_change_percent' must be a non-negative finite number.")

    return {
        "boundary_rule": boundary_rule,
        "trend_change_percent": trend_percent,
    }


def load_config(file_path):
    """Load and validate configuration settings from a JSON file."""
    with open(file_path, encoding="utf-8") as file:
        return normalize_config(json.load(file))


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

        if record.get("age") not in (None, "") and str(record.get("age")).strip() != "":
            try:
                age_value = float(record["age"])
                if age_value != age_value or age_value in (float("inf"), float("-inf")) or age_value < 0:
                    raise ValueError
                record["age"] = age_value
            except (TypeError, ValueError):
                errors.append("Age must be a non-negative finite number")

        if errors:
            invalid.append({"row_number": row_number, "record": original, "errors": errors})
        else:
            record["patient_code"] = str(record["patient_code"]).strip()
            record["test_name"] = str(record["test_name"]).strip()
            record["date"] = str(record["date"]).strip()
            if record.get("sex") not in (None, "") and str(record.get("sex")).strip() != "":
                record["sex"] = _normalize_sex(record["sex"])
            if record.get("age_group") not in (None, "") and str(record.get("age_group")).strip() != "":
                record["age_group"] = str(record["age_group"]).strip().lower()
            valid.append(record)
    return valid, invalid


def _rule_matches(rule, rec_age_group, rec_age, rec_sex):
    """Return match specificity score (>= 1) if rule matches record, or 0 if not."""
    score = 0
    matched_parts = []

    if "age_group" in rule and rule["age_group"] not in (None, ""):
        if rec_age_group != str(rule["age_group"]).strip().lower():
            return 0, ""
        score += 1
        matched_parts.append(f"age_group={rule['age_group']}")

    if "age_min" in rule or "age_max" in rule:
        if rec_age is None:
            return 0, ""
        if "age_min" in rule and rec_age < float(rule["age_min"]):
            return 0, ""
        if "age_max" in rule and rec_age > float(rule["age_max"]):
            return 0, ""
        score += 1
        matched_parts.append(f"age={rec_age:g}")

    if "sex" in rule and rule["sex"] not in (None, ""):
        if rec_sex != _normalize_sex(rule["sex"]):
            return 0, ""
        score += 1
        matched_parts.append(f"sex={_normalize_sex(rule['sex'])}")

    return score, ", ".join(matched_parts)


def resolve_range(ranges, record):
    """Resolve reference range for a record by test name, age/age_group, and sex."""
    entry = ranges.get(record["test_name"])
    if not isinstance(entry, dict):
        return None

    if "min" in entry and "max" in entry:
        return {"min": float(entry["min"]), "max": float(entry["max"]), "matched_by": "default"}

    rec_sex = _normalize_sex(record.get("sex"))
    rec_age = record.get("age") if isinstance(record.get("age"), (int, float)) else None
    rec_age_group = str(record.get("age_group") or "").strip().lower()
    if not rec_age_group and rec_age is not None:
        rec_age_group = _derive_age_group(rec_age)

    best_score = 0
    best_rule = None
    best_label = ""
    for rule in entry.get("rules", []):
        if not isinstance(rule, dict) or "min" not in rule or "max" not in rule:
            continue
        score, label = _rule_matches(rule, rec_age_group, rec_age, rec_sex)
        if score > best_score:
            best_score = score
            best_rule = rule
            best_label = label

    if best_rule is not None:
        return {
            "min": float(best_rule["min"]),
            "max": float(best_rule["max"]),
            "matched_by": best_label or "rule",
        }

    default_entry = entry.get("default")
    if isinstance(default_entry, dict) and "min" in default_entry and "max" in default_entry:
        return {
            "min": float(default_entry["min"]),
            "max": float(default_entry["max"]),
            "matched_by": "default",
        }
    return None


def is_within_range(value, bounds, boundary_rule):
    """Check whether value is inside bounds using inclusive or exclusive boundary rules."""
    if not bounds:
        return None
    if boundary_rule == "exclusive":
        return bounds["min"] < value < bounds["max"]
    return bounds["min"] <= value <= bounds["max"]


def organize(records, ranges, config=None):
    """Group records, summarize them, run trend/range checks, and separate duplicate types."""
    active_config = normalize_config(config)
    boundary_rule = active_config["boundary_rule"]
    trend_threshold = active_config["trend_change_percent"]

    valid, invalid = validate_records(records)
    groups = defaultdict(list)
    seen = {}
    exact_duplicates, conflicting_duplicates = [], []
    trend_flags, manual_review = [], []

    for record in valid:
        key = (record["patient_code"], record["test_name"], record["date"])
        if key in seen:
            existing = seen[key]
            if record["result_value"] == existing["result_value"]:
                exact_duplicates.append({
                    "record": record,
                    "reason": "Exact duplicate (matching patient, test, date, and value)",
                })
            else:
                reason = (
                    "Conflicting duplicate for patient, test, and date "
                    f"(existing={existing['result_value']}, new={record['result_value']})"
                )
                conflicting_duplicates.append({
                    "record": record,
                    "existing_value": existing["result_value"],
                    "reason": reason,
                })
                manual_review.append({"record": record, "reason": reason})
            continue

        seen[key] = record
        group_key = (record["patient_code"], record["test_name"])
        groups[group_key].append(record)

        bounds = resolve_range(ranges, record)
        within = is_within_range(record["result_value"], bounds, boundary_rule)
        if within is False:
            manual_review.append({
                "record": record,
                "reason": (
                    f"Result is outside the {boundary_rule} range "
                    f"({bounds['min']} to {bounds['max']}, {bounds['matched_by']})"
                ),
            })

    summaries = []
    for (patient, test), items in sorted(groups.items()):
        sorted_items = sorted(items, key=lambda item: item["date"])
        values = [item["result_value"] for item in sorted_items]
        sample_bounds = resolve_range(ranges, sorted_items[0])

        for prev_item, curr_item in zip(sorted_items, sorted_items[1:]):
            prev_val = prev_item["result_value"]
            curr_val = curr_item["result_value"]
            if prev_val == 0:
                if curr_val != 0:
                    reason = (
                        f"Trend change from 0 baseline on {prev_item['date']} to {curr_val} on "
                        f"{curr_item['date']} exceeds {trend_threshold}%"
                    )
                    flag = {
                        "patient_code": patient,
                        "test_name": test,
                        "previous_date": prev_item["date"],
                        "previous_value": prev_val,
                        "current_date": curr_item["date"],
                        "current_value": curr_val,
                        "change_percent": None,
                        "threshold_percent": trend_threshold,
                        "reason": reason,
                    }
                    trend_flags.append(flag)
                    manual_review.append({"record": curr_item, "reason": reason})
                continue

            change_pct = round((curr_val - prev_val) / abs(prev_val) * 100, 2)
            if abs(change_pct) > trend_threshold:
                reason = (
                    f"Trend change {change_pct:+.2f}% between {prev_item['date']} ({prev_val}) "
                    f"and {curr_item['date']} ({curr_val}) exceeds {trend_threshold}%"
                )
                flag = {
                    "patient_code": patient,
                    "test_name": test,
                    "previous_date": prev_item["date"],
                    "previous_value": prev_val,
                    "current_date": curr_item["date"],
                    "current_value": curr_val,
                    "change_percent": change_pct,
                    "threshold_percent": trend_threshold,
                    "reason": reason,
                }
                trend_flags.append(flag)
                manual_review.append({"record": curr_item, "reason": reason})

        summaries.append({
            "patient_code": patient,
            "test_name": test,
            "reference_range": sample_bounds,
            "count": len(values),
            "minimum": min(values),
            "maximum": max(values),
            "average": round(sum(values) / len(values), 2),
            "records": sorted_items,
        })

    unique_count = len(valid) - len(exact_duplicates) - len(conflicting_duplicates)
    return {
        "notice": "Organization and summary only. This tool does not make diagnoses.",
        "config": active_config,
        "valid_record_count": unique_count,
        "invalid_records": invalid,
        "exact_duplicates": exact_duplicates,
        "conflicting_duplicates": conflicting_duplicates,
        "trend_flags": trend_flags,
        "groups": summaries,
        "manual_review": manual_review,
    }


def _format_table(headers, rows):
    """Format tabular data with vertical column dividers and solid horizontal lines."""
    str_rows = [[str(cell) for cell in row] for row in rows]
    widths = [
        max([len(header)] + [len(row[index]) for row in str_rows])
        for index, header in enumerate(headers)
    ]

    def format_row(cells):
        return "| " + " | ".join(cell.ljust(widths[index]) for index, cell in enumerate(cells)) + " |"

    header_line = format_row(headers)
    body_lines = [format_row(row) for row in str_rows]
    border = "-" * len(header_line)
    return [border, header_line, border, *body_lines, border]


def _range_status(value, bounds, boundary_rule):
    """Return a non-diagnostic range check label for a numeric test value."""
    within = is_within_range(value, bounds, boundary_rule)
    if within is None:
        return "No range supplied"
    if within:
        return f"Within range ({boundary_rule})"
    return f"Outside range ({boundary_rule})"


def _format_record_issues(items, include_row=False):
    """Format duplicate, manual review, or invalid record entries as a table."""
    if not items:
        return ["None"]

    headers = ["Patient", "Test", "Date", "Result", "Details"]
    if include_row:
        headers = ["Row", *headers]

    rows = []
    for item in items:
        record = item.get("record") if isinstance(item.get("record"), dict) else {}
        details = "; ".join(item["errors"]) if "errors" in item else item.get("reason", "")
        row = [
            str(record.get("patient_code") or "").strip() or "-",
            str(record.get("test_name") or "").strip() or "-",
            str(record.get("date") or "").strip() or "-",
            "-" if record.get("result_value") in (None, "") else record.get("result_value"),
            details,
        ]
        if include_row:
            row = [item.get("row_number", "-"), *row]
        rows.append(row)

    return _format_table(headers, rows)


def _format_trend_flags(trend_flags):
    """Format consecutive-date trend alerts as a table."""
    if not trend_flags:
        return ["None"]

    rows = [
        [
            flag["patient_code"],
            flag["test_name"],
            f"{flag['previous_date']} -> {flag['current_date']}",
            f"{flag['previous_value']} -> {flag['current_value']}",
            "N/A (from 0)" if flag["change_percent"] is None else f"{flag['change_percent']:+.2f}%",
            f">{flag['threshold_percent']}%",
        ]
        for flag in trend_flags
    ]
    return _format_table(["Patient", "Test", "Dates", "Values", "Change", "Rule"], rows)


def format_hospital_report(report, ranges, output_path):
    """Render the complete organized report in a tabular hospital terminal layout."""
    title = "HOSPITAL TEST RECORDS REPORT"
    active_config = report["config"]
    boundary_rule = active_config["boundary_rule"]
    overview_rows = [
        ["Valid unique records", report["valid_record_count"]],
        ["Invalid records", len(report["invalid_records"])],
        ["Exact duplicates", len(report["exact_duplicates"])],
        ["Conflicting duplicates", len(report["conflicting_duplicates"])],
        ["Trend flags", len(report["trend_flags"])],
        ["Items for manual review", len(report["manual_review"])],
    ]

    lines = [
        "=" * 78,
        title,
        "=" * 78,
        f"Notice : {report['notice']}",
        f"Output : {output_path}",
        f"Config : boundary_rule={boundary_rule} | trend_change_percent>{active_config['trend_change_percent']}%",
        "",
        "OVERVIEW",
        *_format_table(["Metric", "Count"], overview_rows),
        "",
        "PATIENT TEST SUMMARIES",
    ]

    if not report["groups"]:
        lines.extend(["None", "", "PATIENT TEST RECORDS", "None", ""])
    else:
        summary_rows = []
        detail_rows = []
        for group in report["groups"]:
            first_rec = group["records"][0]
            age_label = first_rec.get("age_group") or (
                f"{first_rec['age']:g}" if first_rec.get("age") is not None else "-"
            )
            sex_label = first_rec.get("sex") or "-"
            bounds = resolve_range(ranges, first_rec)
            range_text = (
                f"{bounds['min']} to {bounds['max']} ({bounds['matched_by']})"
                if bounds
                else "Not supplied"
            )
            summary_rows.append([
                group["patient_code"],
                age_label,
                sex_label,
                group["test_name"],
                range_text,
                group["count"],
                group["minimum"],
                group["maximum"],
                group["average"],
            ])
            for item in group["records"]:
                detail_rows.append([
                    group["patient_code"],
                    group["test_name"],
                    item["date"],
                    item["result_value"],
                    _range_status(item["result_value"], resolve_range(ranges, item), boundary_rule),
                ])

        lines.extend([
            *_format_table(
                ["Patient", "Age/Group", "Sex", "Test", "Reference Range", "Count", "Min", "Max", "Avg"],
                summary_rows,
            ),
            "",
            "PATIENT TEST RECORDS",
            *_format_table(["Patient", "Test", "Date", "Result", "Range Status"], detail_rows),
            "",
        ])

    lines.extend([
        "TREND FLAGS",
        *_format_trend_flags(report["trend_flags"]),
        "",
        "MANUAL REVIEW QUEUE",
        *_format_record_issues(report["manual_review"]),
        "",
        "CONFLICTING DUPLICATES (VALUES DIFFER - REVIEW REQUIRED)",
        *_format_record_issues(report["conflicting_duplicates"]),
        "",
        "EXACT DUPLICATES (VALUES MATCH - DEDUPLICATED)",
        *_format_record_issues(report["exact_duplicates"]),
        "",
        "INVALID RECORDS",
        *_format_record_issues(report["invalid_records"], include_row=True),
    ])
    return "\n".join(lines)


def main():
    base_dir = Path(__file__).resolve().parent
    default_input = str(base_dir / "sample_records.csv")
    default_ranges = "ranges.json" if Path("ranges.json").exists() else str(base_dir / "ranges.json")
    default_config = "config.json" if Path("config.json").exists() else str(base_dir / "config.json")

    parser = argparse.ArgumentParser(description="Validate and summarize hospital test records.")
    parser.add_argument(
        "input",
        nargs="?",
        default=default_input,
        help="Path to a CSV or JSON file (defaults to sample_records.csv)",
    )
    parser.add_argument("--ranges", default=default_ranges, help="JSON file containing test ranges")
    parser.add_argument("--config", default=default_config, help="JSON file containing boundary and trend rules")
    parser.add_argument("--output", default="report.json", help="Where to save the report")
    args = parser.parse_args()

    try:
        records = read_records(args.input)
        with open(args.ranges, encoding="utf-8") as file:
            ranges = json.load(file)
        config = load_config(args.config)
        report = organize(records, ranges, config)
        with open(args.output, "w", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
        print(format_hospital_report(report, ranges, args.output))
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
