"""A small tool for organizing test records (not for making diagnoses)."""

import argparse
import csv
import json
import textwrap
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape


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


def _format_num(value):
    """Format numeric values cleanly without unnecessary trailing .0."""
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _format_table(headers, rows, max_widths=None, col_widths=None):
    """Format tabular data with fixed column widths, wrapped cells, and clear header borders."""
    max_widths = max_widths or {}
    str_rows = [[str(cell) for cell in row] for row in rows]
    if col_widths is not None:
        widths = list(col_widths)
    else:
        widths = []
        for index, header in enumerate(headers):
            natural = max([len(header)] + [len(row[index]) for row in str_rows])
            cap = max_widths.get(header)
            widths.append(max(len(header), min(natural, cap)) if cap else natural)

    def format_line(cells):
        return "| " + " | ".join(cell.ljust(widths[index]) for index, cell in enumerate(cells)) + " |"

    header_line = format_line(headers)
    header_border = "=" * len(header_line)
    row_border = "-" * len(header_line)
    body_lines = []
    for row in str_rows:
        wrapped_cols = [
            textwrap.wrap(row[index], width=widths[index], break_long_words=True, break_on_hyphens=False) or [""]
            for index in range(len(headers))
        ]
        row_height = max(len(col) for col in wrapped_cols)
        for line_idx in range(row_height):
            cells = [
                wrapped_cols[col_idx][line_idx] if line_idx < len(wrapped_cols[col_idx]) else ""
                for col_idx in range(len(headers))
            ]
            body_lines.append(format_line(cells))

    return [header_border, header_line, header_border, *body_lines, row_border]


def _range_status(value, bounds, boundary_rule):
    """Return a non-diagnostic range check label for a numeric test value."""
    within = is_within_range(value, bounds, boundary_rule)
    if within is None:
        return "No range supplied"
    range_str = f"{_format_num(bounds['min'])}-{_format_num(bounds['max'])}"
    if within:
        return f"Within {boundary_rule} range ({range_str})"
    return f"Outside {boundary_rule} range ({range_str})"


def _build_issue_rows(items, include_row=False):
    """Build standardized 5-column table rows for duplicate, review, or invalid records."""
    headers = ["Patient ID", "Test Name", "Date", "Result", "Details"]
    if not items:
        return headers, [["-" for _ in headers]]

    rows = []
    for item in items:
        record = item.get("record") if isinstance(item.get("record"), dict) else {}
        details = "; ".join(item["errors"]) if "errors" in item else item.get("reason", "")
        if include_row and item.get("row_number") is not None:
            details = f"Row {item['row_number']}: {details}"
        raw_val = record.get("result_value")
        rows.append([
            str(record.get("patient_code") or "").strip() or "-",
            str(record.get("test_name") or "").strip() or "-",
            str(record.get("date") or "").strip() or "-",
            "-" if raw_val in (None, "") else _format_num(raw_val),
            details,
        ])
    return headers, rows


def _build_trend_rows(trend_flags):
    """Build table headers and rows for consecutive-date trend alerts."""
    headers = ["Patient ID", "Test Name", "Dates", "Values", "Change", "Rule"]
    if not trend_flags:
        return headers, [["-" for _ in headers]]

    rows = [
        [
            flag["patient_code"],
            flag["test_name"],
            f"{flag['previous_date']} -> {flag['current_date']}",
            f"{_format_num(flag['previous_value'])} -> {_format_num(flag['current_value'])}",
            "N/A (from 0)" if flag["change_percent"] is None else f"{flag['change_percent']:+.2f}%",
            f">{_format_num(flag['threshold_percent'])}%",
        ]
        for flag in trend_flags
    ]
    return headers, rows


def _compute_record_col_widths(headers, tables_rows, details_cap=34):
    """Compute unified column widths across all 5-column record tables."""
    all_rows = [row for rows in tables_rows for row in rows]
    widths = []
    for index, header in enumerate(headers):
        natural = max([len(header)] + [len(str(row[index])) for row in all_rows])
        if header == "Details":
            widths.append(max(len(header), min(natural, details_cap)))
        else:
            widths.append(natural)
    return widths


def _build_report_sections(report, ranges, output_path, docx_path=None):
    """Build ordered report sections shared by terminal and Word formatters."""
    active_config = report["config"]
    boundary_rule = active_config["boundary_rule"]

    info_rows = [
        ["Notice", report["notice"]],
        ["JSON Output", str(output_path)],
    ]
    if docx_path:
        info_rows.append(["Word Output", str(docx_path)])
    info_rows.extend([
        ["Boundary Rule", boundary_rule],
        ["Trend Threshold", f">{_format_num(active_config['trend_change_percent'])}% consecutive change"],
    ])

    overview_rows = [
        ["Valid unique records", report["valid_record_count"]],
        ["Invalid records", len(report["invalid_records"])],
        ["Exact duplicates", len(report["exact_duplicates"])],
        ["Conflicting duplicates", len(report["conflicting_duplicates"])],
        ["Trend flags", len(report["trend_flags"])],
        ["Items for manual review", len(report["manual_review"])],
    ]

    summary_headers = ["Patient ID", "Group", "Sex", "Test Name", "Range", "Count", "Min", "Max", "Avg"]
    record_headers = ["Patient ID", "Test Name", "Date", "Result", "Details"]
    if not report["groups"]:
        summary_rows = [["-" for _ in summary_headers]]
        valid_rows = [["-" for _ in record_headers]]
    else:
        summary_rows = []
        valid_rows = []
        for group in report["groups"]:
            first_rec = group["records"][0]
            age_label = first_rec.get("age_group") or (
                _format_num(first_rec["age"]) if first_rec.get("age") is not None else "-"
            )
            sex_label = first_rec.get("sex") or "-"
            bounds = resolve_range(ranges, first_rec)
            range_text = (
                f"{_format_num(bounds['min'])}-{_format_num(bounds['max'])}"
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
                _format_num(group["minimum"]),
                _format_num(group["maximum"]),
                _format_num(group["average"]),
            ])
            for item in group["records"]:
                valid_rows.append([
                    group["patient_code"],
                    group["test_name"],
                    item["date"],
                    _format_num(item["result_value"]),
                    _range_status(item["result_value"], resolve_range(ranges, item), boundary_rule),
                ])

    trend_headers, trend_rows = _build_trend_rows(report["trend_flags"])
    _, review_rows = _build_issue_rows(report["manual_review"])
    _, conflict_rows = _build_issue_rows(report["conflicting_duplicates"])
    _, exact_rows = _build_issue_rows(report["exact_duplicates"])
    _, invalid_rows = _build_issue_rows(report["invalid_records"], include_row=True)

    shared_widths = _compute_record_col_widths(
        record_headers,
        [valid_rows, review_rows, conflict_rows, exact_rows, invalid_rows],
    )

    return [
        {"heading": None, "headers": ["Setting", "Value"], "rows": info_rows, "max_widths": {"Value": 60}},
        {"heading": "OVERVIEW", "headers": ["Metric", "Count"], "rows": overview_rows},
        {"heading": "PATIENT TEST SUMMARIES", "headers": summary_headers, "rows": summary_rows},
        {"heading": "VALID RECORDS", "headers": record_headers, "rows": valid_rows, "col_widths": shared_widths},
        {"heading": "TREND FLAGS", "headers": trend_headers, "rows": trend_rows},
        {"heading": "MANUAL REVIEW QUEUE", "headers": record_headers, "rows": review_rows, "col_widths": shared_widths},
        {
            "heading": "CONFLICTING DUPLICATES (VALUES DIFFER - REVIEW REQUIRED)",
            "headers": record_headers,
            "rows": conflict_rows,
            "col_widths": shared_widths,
        },
        {
            "heading": "EXACT DUPLICATES (VALUES MATCH - DEDUPLICATED)",
            "headers": record_headers,
            "rows": exact_rows,
            "col_widths": shared_widths,
        },
        {"heading": "INVALID RECORDS", "headers": record_headers, "rows": invalid_rows, "col_widths": shared_widths},
    ]


def format_hospital_report(report, ranges, output_path, docx_path=None):
    """Render the complete organized report in a uniformly aligned hospital terminal layout."""
    title = "HOSPITAL TEST RECORDS REPORT"
    lines = ["=" * 78, title, "=" * 78, ""]
    for section in _build_report_sections(report, ranges, output_path, docx_path):
        if section["heading"]:
            lines.extend(["", section["heading"]])
        lines.extend(
            _format_table(
                section["headers"],
                section["rows"],
                max_widths=section.get("max_widths"),
                col_widths=section.get("col_widths"),
            )
        )
    return "\n".join(lines)


def _xml_safe(text):
    """Escape text and strip XML-disallowed control characters."""
    cleaned = "".join(
        ch for ch in str(text) if ch in ("\t", "\n", "\r") or ord(ch) >= 0x20
    )
    return escape(cleaned)


def _word_paragraph(text, bold=False, size_half_pt=20, color="111827", space_before=0, space_after=80):
    """Build a WordprocessingML paragraph element."""
    bold_xml = "<w:b/>" if bold else ""
    return (
        f"<w:p><w:pPr><w:spacing w:before=\"{space_before}\" w:after=\"{space_after}\"/></w:pPr>"
        f"<w:r><w:rPr>{bold_xml}<w:color w:val=\"{color}\"/><w:sz w:val=\"{size_half_pt}\"/></w:rPr>"
        f"<w:t xml:space=\"preserve\">{_xml_safe(text)}</w:t></w:r></w:p>"
    )


def _word_table(headers, rows, total_width_dxa=14400):
    """Build a styled WordprocessingML table with header shading and cell borders."""
    str_rows = [[str(cell) for cell in row] for row in rows]
    col_weights = [
        max([len(header)] + [min(len(row[index]), 45) for row in str_rows]) + 2
        for index, header in enumerate(headers)
    ]
    total_weight = sum(col_weights)
    col_widths = [max(700, int(total_width_dxa * weight / total_weight)) for weight in col_weights]
    col_widths[-1] += total_width_dxa - sum(col_widths)

    grid_xml = "".join(f"<w:gridCol w:w=\"{width}\"/>" for width in col_widths)
    borders_xml = (
        "<w:tblBorders>"
        "<w:top w:val=\"single\" w:sz=\"6\" w:space=\"0\" w:color=\"CBD5E1\"/>"
        "<w:left w:val=\"single\" w:sz=\"6\" w:space=\"0\" w:color=\"CBD5E1\"/>"
        "<w:bottom w:val=\"single\" w:sz=\"6\" w:space=\"0\" w:color=\"CBD5E1\"/>"
        "<w:right w:val=\"single\" w:sz=\"6\" w:space=\"0\" w:color=\"CBD5E1\"/>"
        "<w:insideH w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"E2E8F0\"/>"
        "<w:insideV w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"E2E8F0\"/>"
        "</w:tblBorders>"
    )
    margins_xml = (
        "<w:tblCellMar>"
        "<w:top w:w=\"70\" w:type=\"dxa\"/><w:left w:w=\"100\" w:type=\"dxa\"/>"
        "<w:bottom w:w=\"70\" w:type=\"dxa\"/><w:right w:w=\"100\" w:type=\"dxa\"/>"
        "</w:tblCellMar>"
    )
    tbl_pr = (
        f"<w:tblPr><w:tblW w:w=\"{total_width_dxa}\" w:type=\"dxa\"/>"
        f"<w:tblLayout w:type=\"fixed\"/>{borders_xml}{margins_xml}</w:tblPr>"
    )

    def build_row(cells, is_header=False, shade=None):
        tr_pr = "<w:trPr><w:cantSplit/>" + ("<w:tblHeader/>" if is_header else "") + "</w:trPr>"
        fill_xml = f"<w:shd w:val=\"clear\" w:color=\"auto\" w:fill=\"{shade}\"/>" if shade else ""
        color = "FFFFFF" if is_header else "111827"
        cells_xml = []
        for index, cell in enumerate(cells):
            tc_pr = f"<w:tcPr><w:tcW w:w=\"{col_widths[index]}\" w:type=\"dxa\"/>{fill_xml}</w:tcPr>"
            para = _word_paragraph(cell, bold=is_header, size_half_pt=18, color=color, space_after=0)
            cells_xml.append(f"<w:tc>{tc_pr}{para}</w:tc>")
        return f"<w:tr>{tr_pr}{''.join(cells_xml)}</w:tr>"

    rows_xml = [build_row(headers, is_header=True, shade="1F4E79")]
    for idx, row in enumerate(str_rows):
        rows_xml.append(build_row(row, shade="F8FAFC" if idx % 2 == 1 else None))

    return f"<w:tbl>{tbl_pr}<w:tblGrid>{grid_xml}</w:tblGrid>{''.join(rows_xml)}</w:tbl>"


def write_word_report(report, ranges, output_path, docx_path):
    """Write the complete organized hospital report to a formatted .docx Word document."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/>'
        '<w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="20"/></w:rPr>'
        "</w:style></w:styles>"
    )

    body_parts = [
        _word_paragraph("HOSPITAL TEST RECORDS REPORT", bold=True, size_half_pt=32, color="1F4E79", space_after=120),
    ]
    for section in _build_report_sections(report, ranges, output_path, docx_path):
        if section["heading"]:
            body_parts.append(
                _word_paragraph(section["heading"], bold=True, size_half_pt=22, color="1F4E79", space_before=180, space_after=60)
            )
        body_parts.append(_word_table(section["headers"], section["rows"]))

    sect_pr = (
        '<w:sectPr>'
        '<w:pgSz w:w="15840" w:h="12240" w:orient="landscape"/>'
        '<w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720" w:header="360" w:footer="360" w:gutter="0"/>'
        '</w:sectPr>'
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_parts)}{sect_pr}</w:body></w:document>"
    )

    target = Path(docx_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as docx_zip:
        docx_zip.writestr("[Content_Types].xml", content_types)
        docx_zip.writestr("_rels/.rels", root_rels)
        docx_zip.writestr("word/_rels/document.xml.rels", doc_rels)
        docx_zip.writestr("word/styles.xml", styles_xml)
        docx_zip.writestr("word/document.xml", document_xml)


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
    parser.add_argument("--output", default="report.json", help="Where to save the JSON report")
    parser.add_argument("--docx", default=None, help="Where to save the Word (.docx) report")
    args = parser.parse_args()

    docx_path = args.docx or str(Path(args.output).with_suffix(".docx"))

    try:
        records = read_records(args.input)
        with open(args.ranges, encoding="utf-8") as file:
            ranges = json.load(file)
        config = load_config(args.config)
        report = organize(records, ranges, config)
        with open(args.output, "w", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
        write_word_report(report, ranges, args.output, docx_path)
        print(format_hospital_report(report, ranges, args.output, docx_path))
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
