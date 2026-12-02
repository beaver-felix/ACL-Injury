package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const localExtensionOrigin = "http://127.0.0.1:8081"

func extensionArchive(webDir, origin string) ([]byte, error) {
	u, err := url.Parse(origin)
	if err != nil || u.Hostname() == "" || u.User != nil || u.Path != "" ||
		u.ForceQuery || u.RawQuery != "" || u.Fragment != "" || strings.ContainsAny(u.Host, "*%") ||
		(u.Scheme != "https" && !(u.Scheme == "http" && u.Hostname() == "127.0.0.1")) {
		return nil, errors.New("EXTENSION_ORIGIN must be an HTTPS origin or local 127.0.0.1 origin")
	}

	var buffer bytes.Buffer
	archive := zip.NewWriter(&buffer)
	for _, file := range []string{"background.js", "content.js", "manifest.json", "scan.css", "scan.html", "scan.js"} {
		body, err := os.ReadFile(filepath.Join(webDir, file))
		if err != nil {
			return nil, err
		}
		switch file {
		case "manifest.json":
			var manifest map[string]any
			if err := json.Unmarshal(body, &manifest); err != nil {
				return nil, err
			}
			manifest["host_permissions"] = []string{u.Scheme + "://" + u.Hostname() + "/*"}
			body, err = json.MarshalIndent(manifest, "", "  ")
			if err != nil {
				return nil, err
			}
		case "scan.js":
			old, _ := json.Marshal(localExtensionOrigin)
			updated, _ := json.Marshal(origin)
			if bytes.Count(body, old) != 1 {
				return nil, fmt.Errorf("expected one default extension origin in %s", file)
			}
			body = bytes.Replace(body, old, updated, 1)
		}
		entry, err := archive.Create(file)
		if err != nil {
			return nil, err
		}
		if _, err := entry.Write(body); err != nil {
			return nil, err
		}
	}

	if err := archive.Close(); err != nil {
		return nil, err
	}
	return buffer.Bytes(), nil
}

func extensionDownload(webDir, origin string) http.HandlerFunc {
	data, err := extensionArchive(webDir, origin)
	return func(w http.ResponseWriter, r *http.Request) {
		if err != nil {
			http.Error(w, "Extension package unavailable", http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/zip")
		w.Header().Set("Content-Disposition", `attachment; filename="scamlens-extension.zip"`)
		http.ServeContent(w, r, "scamlens-extension.zip", time.Time{}, bytes.NewReader(data))
	}
}
