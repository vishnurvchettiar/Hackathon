package main

import (
	"crypto/rand"
	"encoding/csv"
	"encoding/json"
	"errors"
	"fmt"
	"html/template"
	"io"
	"math"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

const maxUploadSize = 10 << 20 // 10 MB

type Record struct {
	ID          string  `json:"id"`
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
	Error       string
	Message     string
	Ranges      string
	Report      *Report
	Rows        []PageRecord
	EditRecord  *Record
	RecordCount int
	GroupCount  int
	ReviewCount int
}

type PageRecord struct {
	Record Record
	Status string
}

var savedRecords []Record
var recordsMu sync.Mutex

var recordsFile = "records.json"

var page = template.Must(template.New("page").Parse(`<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CarePoint | Test Records</title><style>
:root{--navy:#142b40;--teal:#087e80;--mint:#e6f5f2;--ink:#203345;--muted:#708090;--line:#e1e8ed;--paper:#f4f7f8;--red:#b42332}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 Inter,Segoe UI,Arial,sans-serif}
.topbar{height:70px;background:white;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;padding:0 34px;position:sticky;top:0;z-index:2}
.brand{font-size:20px;font-weight:750;color:var(--navy)}.brand span{color:var(--teal)}.user{color:var(--muted);font-size:14px}
.layout{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:calc(100vh - 70px)}.sidebar{background:var(--navy);padding:26px 14px;color:#d8e5ee}.navtitle{text-transform:uppercase;letter-spacing:.1em;font-size:11px;color:#8da4b4;padding:0 12px 10px}.navitem{display:block;padding:11px 12px;margin:4px 0;border-radius:7px;color:#e2edf3;text-decoration:none}.navitem.active,.navitem:hover{background:#25455d;color:#fff}.main{padding:32px;max-width:1440px;width:100%;margin:auto}.heading{display:flex;justify-content:space-between;align-items:start;gap:16px;margin-bottom:22px}.heading h1{font-size:27px;margin:0;color:var(--navy)}.muted{color:var(--muted)}.notice{background:#edf7f6;border-left:4px solid var(--teal);padding:10px 14px;border-radius:5px;margin:12px 0 20px}
.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:20px 0}.tile,.panel{background:white;border:1px solid var(--line);border-radius:10px;box-shadow:0 2px 7px #2033450a}.tile{padding:17px 20px}.tile .label{color:var(--muted);font-size:13px}.tile .number{font-size:28px;font-weight:700;color:var(--navy);margin-top:4px}.panel{padding:21px;margin:17px 0}.panel h2{font-size:18px;margin:0 0 14px;color:var(--navy)}.forms{display:grid;grid-template-columns:1fr 1fr 1fr 1fr auto;gap:10px;align-items:end}
label{display:block;font-size:13px;font-weight:650;margin-bottom:5px}input,textarea,button{font:inherit}input[type=text],input[type=date],input[type=number],input[type=file],textarea{border:1px solid #cbd6de;border-radius:6px;padding:9px 10px;width:100%;background:#fff;color:var(--ink)}textarea{min-height:105px;resize:vertical}.button{border:0;border-radius:6px;background:var(--teal);color:#fff;font-weight:650;padding:10px 15px;cursor:pointer;white-space:nowrap}.button:hover{background:#066567}.button.danger{background:#fff;color:var(--red);border:1px solid #f0c7cc;padding:6px 10px}.button.danger:hover{background:#fff0f1}.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:680px}th,td{text-align:left;border-bottom:1px solid var(--line);padding:11px 10px;vertical-align:middle}th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);background:#f9fbfc}.badge{display:inline-block;border-radius:20px;padding:3px 9px;font-size:12px;background:var(--mint);color:#08696b}.badge.review{background:#fff4db;color:#8b5b00}.message,.error{border-radius:6px;padding:10px 13px;margin:12px 0}.message{background:#e9f7ef;color:#19623a}.error{background:#fff0f0;color:#9c1c1c}.ranges{max-width:700px}.subgrid{display:grid;grid-template-columns:1.2fr .8fr;gap:17px}.empty{text-align:center;color:var(--muted);padding:28px}.small{font-size:13px;color:var(--muted)}
@media(max-width:850px){.layout{grid-template-columns:1fr}.sidebar{display:none}.main{padding:20px}.forms{grid-template-columns:1fr 1fr}.cards{grid-template-columns:1fr 1fr}.subgrid{grid-template-columns:1fr}}
@media(max-width:520px){.topbar{padding:0 17px}.user{display:none}.forms,.cards{grid-template-columns:1fr}.heading{display:block}}
</style></head><body>
<header class="topbar"><div class="brand">Care<span>Point</span> <span style="font-size:13px;color:#718392;font-weight:500">HOSPITAL</span></div><div class="user">Records desk &nbsp; • &nbsp; Local workstation</div></header>
<div class="layout"><aside class="sidebar"><div class="navtitle">Workspace</div><a class="navitem active" href="#dashboard">▦ &nbsp; Records dashboard</a><a class="navitem" href="#add-record">＋ &nbsp; Add test record</a><a class="navitem" href="#import">⇧ &nbsp; Import records</a><a class="navitem" href="#review">✓ &nbsp; Manual review</a></aside>
<main class="main" id="dashboard"><div class="heading"><div><h1>Test records</h1><div class="muted">Organize results, track records, and review flagged items.</div></div><a class="button" href="#add-record" style="text-decoration:none">＋ Add record</a></div>
<div class="notice">For record organization only. This tool does not make diagnoses.</div>
{{if .Error}}<div class="error">{{.Error}}</div>{{end}}{{if .Message}}<div class="message">{{.Message}}</div>{{end}}
<div class="cards"><div class="tile"><div class="label">Saved test records</div><div class="number">{{.RecordCount}}</div></div><div class="tile"><div class="label">Patient and test groups</div><div class="number">{{.GroupCount}}</div></div><div class="tile"><div class="label">Items for manual review</div><div class="number">{{.ReviewCount}}</div></div></div>
<section class="panel" id="add-record">{{if .EditRecord}}<h2>Edit test record</h2><form action="/edit" method="post"><input type="hidden" name="id" value="{{.EditRecord.ID}}"><div class="forms">
<div><label for="patient_code">Patient code</label><input id="patient_code" name="patient_code" type="text" value="{{.EditRecord.PatientCode}}" required></div>
<div><label for="test_name">Test name</label><input id="test_name" name="test_name" type="text" value="{{.EditRecord.TestName}}" required></div>
<div><label for="date">Test date</label><input id="date" name="date" type="date" value="{{.EditRecord.Date}}" required></div>
<div><label for="result_value">Result value</label><input id="result_value" name="result_value" type="number" step="any" value="{{.EditRecord.ResultValue}}" required></div>
<button class="button" type="submit">Update record</button></div></form><p class="small"><a href="/">Cancel editing</a></p>{{else}}<h2>Add a test record</h2><form action="/add" method="post"><div class="forms">
<div><label for="patient_code">Patient code</label><input id="patient_code" name="patient_code" type="text" required></div>
<div><label for="test_name">Test name</label><input id="test_name" name="test_name" type="text" required></div>
<div><label for="date">Test date</label><input id="date" name="date" type="date" required></div>
<div><label for="result_value">Result value</label><input id="result_value" name="result_value" type="number" step="any" required></div>
<button class="button" type="submit">Save record</button></div></form><p class="small">Dates and numeric results are checked before saving.</p>{{end}}</section>
<section class="panel"><h2>Saved records</h2>{{if .Rows}}<div class="tablewrap"><table><thead><tr><th>Patient code</th><th>Test name</th><th>Date</th><th>Result</th><th>Status</th><th>Actions</th></tr></thead><tbody>{{range .Rows}}<tr><td><strong>{{.Record.PatientCode}}</strong></td><td>{{.Record.TestName}}</td><td>{{.Record.Date}}</td><td>{{.Record.ResultValue}}</td><td>{{if .Status}}<span class="badge review">Manual review</span>{{else}}<span class="badge">Recorded</span>{{end}}</td><td><a href="/?edit={{.Record.ID}}#add-record" class="button" style="text-decoration:none;padding:6px 10px">Edit</a> <form style="display:inline" action="/delete" method="post" onsubmit="return confirm('Delete this test record?')"><input type="hidden" name="id" value="{{.Record.ID}}"><button class="button danger" type="submit">Delete</button></form></td></tr>{{end}}</tbody></table></div>{{else}}<div class="empty">No records yet. Add one above or import a CSV/JSON file.</div>{{end}}</section>
<section class="panel" id="import"><h2>Import and review a file</h2><p class="small">Upload CSV or JSON records to validate them. Valid records are added to the saved list. Invalid rows are shown below and are not saved.</p><form action="/analyze" method="post" enctype="multipart/form-data"><div class="subgrid"><div><label for="upload">CSV or JSON file</label><input id="upload" name="records" type="file" accept=".csv,.json" required></div><div class="ranges"><label for="ranges">Test ranges (JSON)</label><textarea id="ranges" name="ranges" spellcheck="false">{{.Ranges}}</textarea></div></div><p class="small">Values equal to the minimum or maximum are within range. Only values outside supplied ranges are flagged.</p><button class="button" type="submit">Import and validate</button></form></section>
{{if .Report}}<div class="cards"><div class="tile"><div class="label">Valid rows in upload</div><div class="number">{{.Report.ValidCount}}</div></div><div class="tile"><div class="label">Invalid rows</div><div class="number">{{len .Report.Invalid}}</div></div><div class="tile"><div class="label">Duplicates in upload</div><div class="number">{{len .Report.Duplicates}}</div></div></div>
<section class="panel" id="review"><h2>Manual review from latest upload</h2>{{if .Report.Review}}<div class="tablewrap"><table><tr><th>Patient</th><th>Test</th><th>Date</th><th>Value</th><th>Reason</th></tr>{{range .Report.Review}}<tr><td>{{.Record.PatientCode}}</td><td>{{.Record.TestName}}</td><td>{{.Record.Date}}</td><td>{{.Record.ResultValue}}</td><td>{{.Reason}}</td></tr>{{end}}</table></div>{{else}}<p class="small">No records require manual review.</p>{{end}}</section>
<section class="panel"><h2>Groups and statistics from latest upload</h2>{{if .Report.Groups}}{{range .Report.Groups}}<h3>{{.PatientCode}} — {{.TestName}}</h3><p class="small">Count: {{.Count}} · Minimum: {{printf "%.2f" .Minimum}} · Maximum: {{printf "%.2f" .Maximum}} · Average: {{printf "%.2f" .Average}}</p>{{end}}{{else}}<p class="small">No valid records to group.</p>{{end}}</section>
<section class="panel"><h2>Invalid rows from latest upload</h2>{{if .Report.Invalid}}<div class="tablewrap"><table><tr><th>Row</th><th>Record</th><th>Problem</th></tr>{{range .Report.Invalid}}<tr><td>{{.Row}}</td><td><code>{{printf "%v" .Record}}</code></td><td>{{range .Errors}}{{.}}<br>{{end}}</td></tr>{{end}}</table></div>{{else}}<p class="small">No invalid rows.</p>{{end}}</section>{{end}}
</main></div></body></html>`))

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
	if r.URL.Path != "/" {
		http.NotFound(w, r)
		return
	}
	data := dashboardData("", "", nil)
	data.EditRecord = findRecord(r.URL.Query().Get("edit"))
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_ = page.Execute(w, data)
}

func addRecord(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	if err := r.ParseForm(); err != nil {
		renderDashboard(w, "The record form could not be read.", "", nil)
		return
	}
	raw := RawRecord{
		"patient_code": strings.TrimSpace(r.FormValue("patient_code")),
		"test_name":    strings.TrimSpace(r.FormValue("test_name")),
		"date":         strings.TrimSpace(r.FormValue("date")),
		"result_value": strings.TrimSpace(r.FormValue("result_value")),
	}
	valid, invalid := validate([]RawRecord{raw})
	if len(invalid) > 0 {
		renderDashboard(w, strings.Join(invalid[0].Errors, "; "), "", nil)
		return
	}
	record := valid[0]
	record.ID = newID()
	recordsMu.Lock()
	previous := savedRecords
	savedRecords = append(savedRecords, record)
	err := saveRecordsLocked()
	if err != nil {
		savedRecords = previous
	}
	recordsMu.Unlock()
	if err != nil {
		renderDashboard(w, "Record could not be saved: "+err.Error(), "", nil)
		return
	}
	renderDashboard(w, "", "Test record saved.", nil)
}

func editRecord(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	if err := r.ParseForm(); err != nil {
		renderDashboard(w, "The edit form could not be read.", "", nil)
		return
	}
	id := strings.TrimSpace(r.FormValue("id"))
	raw := RawRecord{
		"patient_code": strings.TrimSpace(r.FormValue("patient_code")),
		"test_name":    strings.TrimSpace(r.FormValue("test_name")),
		"date":         strings.TrimSpace(r.FormValue("date")),
		"result_value": strings.TrimSpace(r.FormValue("result_value")),
	}
	valid, invalid := validate([]RawRecord{raw})
	if len(invalid) > 0 {
		renderDashboard(w, strings.Join(invalid[0].Errors, "; "), "", nil)
		return
	}
	updated := valid[0]
	updated.ID = id
	recordsMu.Lock()
	previous := append([]Record(nil), savedRecords...)
	found := false
	for i := range savedRecords {
		if savedRecords[i].ID == id && id != "" {
			savedRecords[i] = updated
			found = true
			break
		}
	}
	var err error
	if found {
		err = saveRecordsLocked()
		if err != nil {
			savedRecords = previous
		}
	}
	recordsMu.Unlock()
	if !found {
		renderDashboard(w, "That record was not found.", "", nil)
		return
	}
	if err != nil {
		renderDashboard(w, "Record could not be updated: "+err.Error(), "", nil)
		return
	}
	renderDashboard(w, "", "Test record updated.", nil)
}

func deleteRecord(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	if err := r.ParseForm(); err != nil {
		renderDashboard(w, "The delete request could not be read.", "", nil)
		return
	}
	id := r.FormValue("id")
	recordsMu.Lock()
	kept := make([]Record, 0, len(savedRecords))
	found := false
	for _, record := range savedRecords {
		if record.ID == id && id != "" {
			found = true
			continue
		}
		kept = append(kept, record)
	}
	err := error(nil)
	if found {
		previous := savedRecords
		savedRecords = kept
		err = saveRecordsLocked()
		if err != nil {
			savedRecords = previous
		}
	}
	recordsMu.Unlock()
	if !found {
		renderDashboard(w, "That record was not found.", "", nil)
		return
	}
	if err != nil {
		renderDashboard(w, "Record could not be deleted: "+err.Error(), "", nil)
		return
	}
	renderDashboard(w, "", "Test record deleted.", nil)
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
	uploadRows, err := parseRecords(header.Filename, data)
	if err != nil {
		renderError(w, "Could not read the file: "+err.Error(), rangesText)
		return
	}
	report := organize(uploadRows, ranges)
	valid, _ := validate(uploadRows)
	recordsMu.Lock()
	previous := savedRecords
	for _, record := range valid {
		record.ID = newID()
		savedRecords = append(savedRecords, record)
	}
	saveErr := saveRecordsLocked()
	if saveErr != nil {
		savedRecords = previous
	}
	recordsMu.Unlock()
	message := fmt.Sprintf("Imported %d valid rows. Invalid rows remain in the report and were not saved.", len(valid))
	if saveErr != nil {
		renderDashboard(w, "Records were analyzed but could not be saved: "+saveErr.Error(), "", &report)
		return
	}
	renderDashboard(w, "", message, &report)
}

func renderError(w http.ResponseWriter, message, ranges string) {
	if ranges == "" {
		ranges = defaultRanges()
	}
	w.WriteHeader(http.StatusBadRequest)
	data := dashboardData(message, "", nil)
	data.Ranges = ranges
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_ = page.Execute(w, data)
}

func renderDashboard(w http.ResponseWriter, message, success string, report *Report) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_ = page.Execute(w, dashboardData(message, success, report))
}

func findRecord(id string) *Record {
	if id == "" {
		return nil
	}
	recordsMu.Lock()
	defer recordsMu.Unlock()
	for _, record := range savedRecords {
		if record.ID == id {
			copy := record
			return &copy
		}
	}
	return nil
}

func dashboardData(message, success string, latest *Report) PageData {
	recordsMu.Lock()
	snapshot := append([]Record(nil), savedRecords...)
	recordsMu.Unlock()
	raw := make([]RawRecord, 0, len(snapshot))
	for _, record := range snapshot {
		raw = append(raw, RawRecord{"patient_code": record.PatientCode, "test_name": record.TestName, "date": record.Date, "result_value": record.ResultValue, "id": record.ID})
	}
	ranges, _ := parseRanges(defaultRanges())
	report := organize(raw, ranges)
	reviewStatus := map[string]string{}
	for _, item := range report.Review {
		if item.Record.ID == "" {
			continue
		}
		if reviewStatus[item.Record.ID] != "" {
			reviewStatus[item.Record.ID] += "; "
		}
		reviewStatus[item.Record.ID] += item.Reason
	}
	rows := make([]PageRecord, 0, len(snapshot))
	for _, record := range snapshot {
		rows = append(rows, PageRecord{Record: record, Status: reviewStatus[record.ID]})
	}
	return PageData{Error: message, Message: success, Ranges: defaultRanges(), Report: latest, Rows: rows, RecordCount: len(snapshot), GroupCount: len(report.Groups), ReviewCount: len(report.Review)}
}

func newID() string {
	var id [16]byte
	if _, err := rand.Read(id[:]); err == nil {
		return fmt.Sprintf("%x", id[:])
	}
	return strconv.FormatInt(time.Now().UnixNano(), 10)
}

func loadRecords() error {
	data, err := os.ReadFile(recordsFile)
	if errors.Is(err, os.ErrNotExist) {
		if recordsFile != "records.json" {
			legacyData, legacyErr := os.ReadFile("records.json")
			if legacyErr == nil {
				if err := json.Unmarshal(legacyData, &savedRecords); err != nil {
					return fmt.Errorf("could not read existing records.json: %w", err)
				}
				if savedRecords == nil {
					savedRecords = []Record{}
				}
				assignMissingRecordIDs()
				if err := saveRecordsLocked(); err != nil {
					return fmt.Errorf("could not move existing records to the app data folder: %w", err)
				}
				return nil
			}
			if !errors.Is(legacyErr, os.ErrNotExist) {
				return legacyErr
			}
		}
		savedRecords = []Record{}
		return nil
	}
	if err != nil {
		return err
	}
	if err := json.Unmarshal(data, &savedRecords); err != nil {
		return err
	}
	if savedRecords == nil {
		savedRecords = []Record{}
	}
	assignMissingRecordIDs()
	return nil
}

func assignMissingRecordIDs() {
	for i := range savedRecords {
		if savedRecords[i].ID == "" {
			savedRecords[i].ID = newID()
		}
	}
}

func saveRecordsLocked() error {
	data, err := json.MarshalIndent(savedRecords, "", "  ")
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(recordsFile), 0700); err != nil {
		return err
	}
	return os.WriteFile(recordsFile, data, 0600)
}

func dataFilePath() (string, error) {
	if dir := os.Getenv("CAREPOINT_DATA_DIR"); dir != "" {
		return filepath.Join(dir, "records.json"), nil
	}
	configDir, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(configDir, "CarePoint", "Hospital Report Organizer", "records.json"), nil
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
		id, _ := recordValue(raw, "id")
		valid = append(valid, Record{ID: id, PatientCode: patient, TestName: test, Date: dateText, ResultValue: value})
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
	path, err := dataFilePath()
	if err != nil {
		fmt.Println("Could not determine the app data folder:", err)
		return
	}
	recordsFile = path
	if err := loadRecords(); err != nil {
		fmt.Println("Could not load saved records:", err)
		return
	}
	http.HandleFunc("/", home)
	http.HandleFunc("/analyze", analyze)
	http.HandleFunc("/add", addRecord)
	http.HandleFunc("/edit", editRecord)
	http.HandleFunc("/delete", deleteRecord)
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fmt.Println("Could not start the local server:", err)
		return
	}
	address := "http://" + listener.Addr().String()
	fmt.Println("Hospital Report Organizer is running at " + address)
	fmt.Println("Press Ctrl+C to stop it.")
	if err := openBrowser(address); err != nil {
		fmt.Println("Could not open a browser automatically. Visit " + address)
	}
	if err := http.Serve(listener, nil); err != nil {
		fmt.Println("Server error:", err)
	}
}

func openBrowser(address string) error {
	var command *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		command = exec.Command("rundll32", "url.dll,FileProtocolHandler", address)
	case "darwin":
		command = exec.Command("open", address)
	case "linux":
		command = exec.Command("xdg-open", address)
	default:
		return fmt.Errorf("unsupported operating system %q", runtime.GOOS)
	}
	return command.Start()
}
