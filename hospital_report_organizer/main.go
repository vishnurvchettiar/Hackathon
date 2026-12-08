package main

import (
	"encoding/csv"
	"encoding/json"
	"fmt"
	"html/template"
	"io"
	"math"
	"net/http"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const maxUploadSize = 10 << 20 // 10 MB

type Record struct {
	PatientCode string  `json:"patient_code"`
	TestName    string  `json:"test_name"`
	Date        string  `json:"date"`
	ResultValue float64 `json:"result_value"`
}

type RawRecord map[string]any

type InvalidRecord struct {
	Row    int       `json:"row_number"`
	Record RawRecord `json:"record"`
	Errors []string  `json:"errors"`
}

type ReviewItem struct {
	Record Record `json:"record"`
	Reason string `json:"reason"`
}

type Group struct {
	PatientCode string   `json:"patient_code"`
	TestName    string   `json:"test_name"`
	Count       int      `json:"count"`
	Minimum     float64  `json:"minimum"`
	Maximum     float64  `json:"maximum"`
	Average     float64  `json:"average"`
	Records     []Record `json:"records"`
}

type Report struct {
	ValidCount int             `json:"valid_record_count"`
	Invalid    []InvalidRecord `json:"invalid_records"`
	Duplicates []ReviewItem    `json:"duplicates"`
	Groups     []Group         `json:"groups"`
	Review     []ReviewItem    `json:"manual_review"`
}

type PageData struct {
	Error  string
	Ranges string
	Report *Report
}

var page = template.Must(template.New("page").Parse(`<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hospital Report Organizer</title><style>
body{font:16px/1.5 system-ui,sans-serif;max-width:1050px;margin:32px auto;padding:0 18px;color:#17212b;background:#f6f8fa}
h1,h2{line-height:1.2} .card{background:white;border:1px solid #d9e0e6;border-radius:10px;padding:20px;margin:18px 0}
label{display:block;font-weight:600;margin:12px 0 5px}input,textarea,button{font:inherit}textarea{width:100%;min-height:115px;box-sizing:border-box}
button{background:#1458a6;color:white;border:0;border-radius:6px;padding:10px 16px;cursor:pointer;margin-top:12px}
table{border-collapse:collapse;width:100%;background:white}th,td{text-align:left;padding:9px;border:1px solid #d9e0e6;vertical-align:top}
.error{color:#9c1c1c;background:#fff0f0;padding:10px;border-radius:6px}.muted{color:#52606d}.stats{display:flex;gap:16px;flex-wrap:wrap}.stats strong{font-size:1.4em}
code{background:#eef2f5;padding:2px 5px;border-radius:3px}
</style></head><body>
<h1>Hospital Report Organizer</h1><p class="muted">Organizes test records and flags items for manual review. It does not make diagnoses.</p>
<section class="card"><h2>Upload records</h2><p>Choose a CSV or JSON file. Required fields: patient_code, test_name, date (YYYY-MM-DD), result_value.</p>
{{if .Error}}<p class="error">{{.Error}}</p>{{end}}
<form action="/analyze" method="post" enctype="multipart/form-data">
<label for="records">CSV or JSON file</label><input id="records" name="records" type="file" accept=".csv,.json" required>
<label for="ranges">Test ranges as JSON</label><textarea id="ranges" name="ranges" spellcheck="false">{{.Ranges}}</textarea>
<p class="muted">Values equal to a minimum or maximum are within range. Values outside a supplied range are flagged.</p>
<button type="submit">Analyze records</button></form></section>
{{if .Report}}<section class="card"><h2>Report</h2><div class="stats">
<p><strong>{{.Report.ValidCount}}</strong><br>valid records</p><p><strong>{{len .Report.Invalid}}</strong><br>invalid records</p>
<p><strong>{{len .Report.Duplicates}}</strong><br>duplicates</p><p><strong>{{len .Report.Review}}</strong><br>items for manual review</p></div></section>
<section class="card"><h2>Groups and statistics</h2>{{if .Report.Groups}}{{range .Report.Groups}}<h3>{{.PatientCode}} — {{.TestName}}</h3>
<p>Count: {{.Count}} · Minimum: {{printf "%.2f" .Minimum}} · Maximum: {{printf "%.2f" .Maximum}} · Average: {{printf "%.2f" .Average}}</p>
<table><tr><th>Date</th><th>Result</th></tr>{{range .Records}}<tr><td>{{.Date}}</td><td>{{.ResultValue}}</td></tr>{{end}}</table>{{end}}{{else}}<p>No valid records to group.</p>{{end}}</section>
<section class="card"><h2>Manual review</h2>{{if .Report.Review}}<table><tr><th>Patient</th><th>Test</th><th>Date</th><th>Value</th><th>Reason</th></tr>{{range .Report.Review}}<tr><td>{{.Record.PatientCode}}</td><td>{{.Record.TestName}}</td><td>{{.Record.Date}}</td><td>{{.Record.ResultValue}}</td><td>{{.Reason}}</td></tr>{{end}}</table>{{else}}<p>No records require manual review.</p>{{end}}</section>
<section class="card"><h2>Invalid records</h2>{{if .Report.Invalid}}<table><tr><th>Row</th><th>Record</th><th>Problem</th></tr>{{range .Report.Invalid}}<tr><td>{{.Row}}</td><td><code>{{printf "%v" .Record}}</code></td><td>{{range .Errors}}{{.}}<br>{{end}}</td></tr>{{end}}</table>{{else}}<p>No invalid records.</p>{{end}}</section>
<section class="card"><h2>Duplicates</h2>{{if .Report.Duplicates}}<table><tr><th>Patient</th><th>Test</th><th>Date</th><th>Value</th><th>Reason</th></tr>{{range .Report.Duplicates}}<tr><td>{{.Record.PatientCode}}</td><td>{{.Record.TestName}}</td><td>{{.Record.Date}}</td><td>{{.Record.ResultValue}}</td><td>{{.Reason}}</td></tr>{{end}}</table>{{else}}<p>No duplicate records.</p>{{end}}</section>{{end}}
</body></html>`))

func defaultRanges() string {
	return `{
  "Glucose": {"min": 70, "max": 130},
  "Cholesterol": {"min": 100, "max": 200}
}`
}

func home(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	_ = page.Execute(w, PageData{Ranges: defaultRanges()})
}

func analyze(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, maxUploadSize)
	if err := r.ParseMultipartForm(maxUploadSize); err != nil {
		renderError(w, "Upload could not be read. Files must be smaller than 10 MB.", r.FormValue("ranges"))
		return
	}
	rangesText := strings.TrimSpace(r.FormValue("ranges"))
	if rangesText == "" {
		rangesText = "{}"
	}
	ranges, err := parseRanges(rangesText)
	if err != nil {
		renderError(w, "Ranges must be valid JSON, with min and max numbers for each test.", rangesText)
		return
	}
	file, header, err := r.FormFile("records")
	if err != nil {
		renderError(w, "Choose a CSV or JSON file first.", rangesText)
		return
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, maxUploadSize+1))
	if err != nil || len(data) > maxUploadSize {
		renderError(w, "Could not read the uploaded file. Maximum size is 10 MB.", rangesText)
		return
	}
	records, err := parseRecords(header.Filename, data)
	if err != nil {
		renderError(w, "Could not read the file: "+err.Error(), rangesText)
		return
	}
	report := organize(records, ranges)
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_ = page.Execute(w, PageData{Ranges: rangesText, Report: &report})
}

func renderError(w http.ResponseWriter, message, ranges string) {
	if ranges == "" {
		ranges = defaultRanges()
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.WriteHeader(http.StatusBadRequest)
	_ = page.Execute(w, PageData{Error: message, Ranges: ranges})
}

func parseRanges(text string) (map[string]struct{ Min, Max float64 }, error) {
	var raw map[string]map[string]float64
	if err := json.Unmarshal([]byte(text), &raw); err != nil {
		return nil, err
	}
	ranges := make(map[string]struct{ Min, Max float64 })
	for name, bounds := range raw {
		min, hasMin := bounds["min"]
		max, hasMax := bounds["max"]
		if strings.TrimSpace(name) == "" || !hasMin || !hasMax || math.IsNaN(min) || math.IsNaN(max) || math.IsInf(min, 0) || math.IsInf(max, 0) || min > max {
			return nil, fmt.Errorf("invalid range for %q", name)
		}
		ranges[strings.ToLower(strings.TrimSpace(name))] = struct{ Min, Max float64 }{min, max}
	}
	return ranges, nil
}

func parseRecords(filename string, data []byte) ([]RawRecord, error) {
	extension := strings.ToLower(filepath.Ext(filename))
	if extension == ".json" {
		var rows []RawRecord
		if err := json.Unmarshal(data, &rows); err != nil {
			return nil, err
		}
		if rows == nil {
			return nil, fmt.Errorf("JSON must contain a list of records")
		}
		return rows, nil
	}
	if extension != ".csv" {
		return nil, fmt.Errorf("please upload a .csv or .json file")
	}
	reader := csv.NewReader(strings.NewReader(string(data)))
	reader.FieldsPerRecord = -1
	rows, err := reader.ReadAll()
	if err != nil {
		return nil, err
	}
	if len(rows) == 0 {
		return nil, fmt.Errorf("CSV is empty")
	}
	headers := rows[0]
	for i := range headers {
		headers[i] = strings.TrimSpace(strings.TrimPrefix(headers[i], "\ufeff"))
	}
	result := make([]RawRecord, 0, len(rows)-1)
	for _, row := range rows[1:] {
		record := RawRecord{}
		for i, header := range headers {
			if i < len(row) {
				record[header] = row[i]
			} else {
				record[header] = ""
			}
		}
		result = append(result, record)
	}
	return result, nil
}

func recordValue(record RawRecord, key string) (string, bool) {
	value, exists := record[key]
	if !exists || value == nil {
		return "", false
	}
	return strings.TrimSpace(fmt.Sprint(value)), true
}

func validate(records []RawRecord) ([]Record, []InvalidRecord) {
	valid := make([]Record, 0, len(records))
	invalid := []InvalidRecord{}
	for i, raw := range records {
		if raw == nil {
			raw = RawRecord{}
		}
		patient, hasPatient := recordValue(raw, "patient_code")
		test, hasTest := recordValue(raw, "test_name")
		dateText, hasDate := recordValue(raw, "date")
		valueText, hasValue := recordValue(raw, "result_value")
		errors := []string{}
		if !hasPatient || patient == "" {
			errors = append(errors, "Missing patient_code")
		}
		if !hasTest || test == "" {
			errors = append(errors, "Missing test_name")
		}
		if !hasDate || dateText == "" {
			errors = append(errors, "Missing date")
		}
		if !hasValue || valueText == "" {
			errors = append(errors, "Missing result_value")
		}
		if dateText != "" {
			parsed, err := time.Parse("2006-01-02", dateText)
			if err != nil || parsed.Format("2006-01-02") != dateText {
				errors = append(errors, "Date must use YYYY-MM-DD format")
			}
		}
		value, err := strconv.ParseFloat(valueText, 64)
		if valueText != "" && (err != nil || math.IsNaN(value) || math.IsInf(value, 0)) {
			errors = append(errors, "Result must be a finite number")
		}
		if len(errors) > 0 {
			invalid = append(invalid, InvalidRecord{Row: i + 1, Record: raw, Errors: errors})
			continue
		}
		valid = append(valid, Record{PatientCode: patient, TestName: test, Date: dateText, ResultValue: value})
	}
	return valid, invalid
}

func organize(rawRecords []RawRecord, ranges map[string]struct{ Min, Max float64 }) Report {
	valid, invalid := validate(rawRecords)
	groups := map[string][]Record{}
	seen := map[string]bool{}
	duplicates, review := []ReviewItem{}, []ReviewItem{}
	accepted := 0
	for _, record := range valid {
		key := strings.ToLower(record.PatientCode) + "\x00" + strings.ToLower(record.TestName) + "\x00" + record.Date
		if seen[key] {
			item := ReviewItem{Record: record, Reason: "Duplicate patient, test, and date"}
			duplicates = append(duplicates, item)
			review = append(review, item)
			continue
		}
		seen[key] = true
		accepted++
		groupKey := record.PatientCode + "\x00" + record.TestName
		groups[groupKey] = append(groups[groupKey], record)
		if bounds, ok := ranges[strings.ToLower(record.TestName)]; ok && (record.ResultValue < bounds.Min || record.ResultValue > bounds.Max) {
			review = append(review, ReviewItem{Record: record, Reason: "Result is outside the supplied range"})
		}
	}
	resultGroups := []Group{}
	for _, records := range groups {
		minimum, maximum, total := records[0].ResultValue, records[0].ResultValue, 0.0
		for _, record := range records {
			if record.ResultValue < minimum {
				minimum = record.ResultValue
			}
			if record.ResultValue > maximum {
				maximum = record.ResultValue
			}
			total += record.ResultValue
		}
		resultGroups = append(resultGroups, Group{PatientCode: records[0].PatientCode, TestName: records[0].TestName, Count: len(records), Minimum: minimum, Maximum: maximum, Average: math.Round(total/float64(len(records))*100) / 100, Records: records})
	}
	// Stable ordering makes the report easier to compare between runs.
	for i := 0; i < len(resultGroups); i++ {
		for j := i + 1; j < len(resultGroups); j++ {
			if resultGroups[j].PatientCode < resultGroups[i].PatientCode || (resultGroups[j].PatientCode == resultGroups[i].PatientCode && resultGroups[j].TestName < resultGroups[i].TestName) {
				resultGroups[i], resultGroups[j] = resultGroups[j], resultGroups[i]
			}
		}
	}
	return Report{ValidCount: accepted, Invalid: invalid, Duplicates: duplicates, Groups: resultGroups, Review: review}
}

func main() {
	http.HandleFunc("/", home)
	http.HandleFunc("/analyze", analyze)
	address := "http://localhost:8080"
	fmt.Println("Hospital Report Organizer is running at " + address)
	fmt.Println("Press Ctrl+C to stop it.")
	if err := http.ListenAndServe("127.0.0.1:8080", nil); err != nil {
		fmt.Println("Server error:", err)
	}
}
