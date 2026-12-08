package main

import (
	"bytes"
	"encoding/json"
	"mime/multipart"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAnalyzeImportsAndPersistsValidRecords(t *testing.T) {
	oldFile, oldRecords := recordsFile, savedRecords
	recordsFile = filepath.Join(t.TempDir(), "data", "records.json")
	savedRecords = nil
	defer func() {
		recordsFile = oldFile
		savedRecords = oldRecords
	}()

	response := submitCSV(t, "patient_code,test_name,date,result_value\nP-1,Glucose,2026-01-02,95\n")
	if response.Code != 200 {
		t.Fatalf("got status %d, want 200", response.Code)
	}
	if len(savedRecords) != 1 || savedRecords[0].PatientCode != "P-1" {
		t.Fatalf("unexpected in-memory records: %#v", savedRecords)
	}

	data, err := os.ReadFile(recordsFile)
	if err != nil {
		t.Fatalf("read saved records: %v", err)
	}
	var persisted []Record
	if err := json.Unmarshal(data, &persisted); err != nil {
		t.Fatalf("decode saved records: %v", err)
	}
	if len(persisted) != 1 || persisted[0].TestName != "Glucose" {
		t.Fatalf("unexpected persisted records: %#v", persisted)
	}
}

func TestAnalyzeDoesNotKeepRecordsWhenSaveFails(t *testing.T) {
	oldFile, oldRecords := recordsFile, savedRecords
	recordsFile = t.TempDir()
	savedRecords = nil
	defer func() {
		recordsFile = oldFile
		savedRecords = oldRecords
	}()

	response := submitCSV(t, "patient_code,test_name,date,result_value\nP-1,Glucose,2026-01-02,95\n")
	if !strings.Contains(response.Body.String(), "could not be saved") {
		t.Fatalf("expected a save error in response; got %s", response.Body.String())
	}
	if len(savedRecords) != 0 {
		t.Fatalf("records should be rolled back after a failed save: %#v", savedRecords)
	}
}

func TestDataFilePathUsesConfiguredDirectory(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("CAREPOINT_DATA_DIR", dir)

	got, err := dataFilePath()
	if err != nil {
		t.Fatalf("get data path: %v", err)
	}
	want := filepath.Join(dir, "records.json")
	if got != want {
		t.Fatalf("got data path %q, want %q", got, want)
	}
}

func submitCSV(t *testing.T, csvData string) *httptest.ResponseRecorder {
	t.Helper()
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	if err := writer.WriteField("ranges", "{}"); err != nil {
		t.Fatalf("write ranges field: %v", err)
	}
	file, err := writer.CreateFormFile("records", "records.csv")
	if err != nil {
		t.Fatalf("create upload field: %v", err)
	}
	if _, err := file.Write([]byte(csvData)); err != nil {
		t.Fatalf("write CSV: %v", err)
	}
	if err := writer.Close(); err != nil {
		t.Fatalf("close multipart form: %v", err)
	}

	request := httptest.NewRequest("POST", "/analyze", &body)
	request.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	analyze(response, request)
	return response
}
