package main

import (
	"archive/zip"
	"bytes"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestExtensionDownloadFromConfiguredOrigin(t *testing.T) {
	handler := extensionDownload("../chrome-ext", "https://demo.example")
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "http://unrelated.example/downloads/extension.zip", nil)

	handler(response, request)
	if response.Code != http.StatusOK || response.Header().Get("Content-Type") != "application/zip" {
		t.Fatalf("unexpected download response %d", response.Code)
	}
	archive, err := zip.NewReader(bytes.NewReader(response.Body.Bytes()), int64(response.Body.Len()))
	if err != nil {
		t.Fatal(err)
	}
	found := make(map[string]string)
	for _, entry := range archive.File {
		reader, err := entry.Open()
		if err != nil {
			t.Fatal(err)
		}
		data, err := io.ReadAll(reader)
		reader.Close()
		if err != nil {
			t.Fatal(err)
		}
		found[entry.Name] = string(data)
	}
	if len(found) != 6 ||
		!strings.Contains(found["manifest.json"], "https://demo.example/*") ||
		!strings.Contains(found["scan.js"], `const LOCAL_BACKEND = "https://demo.example";`) {
		t.Fatalf("incorrect file list or configured origin")
	}
	for _, origin := range []string{"http://demo.example", "https://demo.example/suffix", "https://*.example", "https://demo.example?query=1"} {
		if _, err := extensionArchive("../chrome-ext", origin); err == nil {
			t.Errorf("accepted invalid extension origin %q", origin)
		}
	}
}
