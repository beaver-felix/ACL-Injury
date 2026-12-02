package main

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"

	"path/filepath"
	"sync/atomic"
	"testing"
	"time"
)

func openTestStores(t *testing.T) *Stores {
	t.Helper()
	dir := t.TempDir()
	st, err := openStores(filepath.Join(dir, "users.duckdb"), filepath.Join(dir, "gateways.duckdb"))
	if err != nil {
		t.Fatalf("openStores: %v", err)
	}
	t.Cleanup(st.Close)
	if err := st.SeedSuperuser("admin", "admin123"); err != nil {
		t.Fatalf("seed superuser: %v", err)
	}
	return st
}

func doJSON(t *testing.T, h http.Handler, method, path, tok string, body any) *httptest.ResponseRecorder {
	t.Helper()
	var buf bytes.Buffer
	if body != nil {
		_ = json.NewEncoder(&buf).Encode(body)
	}
	req := httptest.NewRequest(method, path, &buf)
	req.Header.Set("Content-Type", "application/json")
	if tok != "" {
		req.Header.Set("Authorization", "Bearer "+tok)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestAuthCacheAndGatewaySelection(t *testing.T) {
	st := openTestStores(t)
	h := newRouter(st, "shared-gw-secret", time.Hour)

	r := doJSON(t, h, "POST", "/v1/auth/register", "", map[string]string{"username": "alice", "password": "password123"})
	if r.Code != 201 {
		t.Fatalf("register got %d: %s", r.Code, r.Body.String())
	}
	var reg struct{ Token string }
	_ = json.Unmarshal(r.Body.Bytes(), &reg)

	if rec := doJSON(t, h, "GET", "/v1/auth/me", reg.Token, nil); rec.Code != 200 {
		t.Fatalf("me got %d", rec.Code)
	}
	if rec := doJSON(t, h, "GET", "/v1/admin/gateways", reg.Token, nil); rec.Code != 403 {
		t.Fatalf("expected 403 for non-superuser, got %d", rec.Code)
	}
	if lr := doJSON(t, h, "POST", "/v1/auth/login", "", map[string]string{"username": "admin", "password": "admin123"}); lr.Code != 200 {
		t.Fatalf("admin login got %d", lr.Code)
	}

	gw1, _ := st.AddGateway("busy", "http://127.0.0.1:9001", "none", "")
	gw2, _ := st.AddGateway("idle", "http://127.0.0.1:9002", "none", "")
	gw1.Status, gw1.LoadRatio = "up", 0.85
	gw2.Status, gw2.LoadRatio = "up", 0.10
	_ = st.UpdateGatewayHealth(gw1)
	_ = st.UpdateGatewayHealth(gw2)

	gr := doJSON(t, h, "GET", "/v1/gateway", reg.Token, nil)
	var gwResp map[string]any
	_ = json.Unmarshal(gr.Body.Bytes(), &gwResp)
	if gr.Code != 200 || gwResp["gateway_url"] != "http://127.0.0.1:9002" || gwResp["gateway_token"] == "" {
		t.Fatalf("unexpected gateway response: %d %+v", gr.Code, gwResp)
	}

	doJSON(t, h, "POST", "/v1/auth/logout", reg.Token, nil)
	if rec := doJSON(t, h, "GET", "/v1/gateway", reg.Token, nil); rec.Code != 401 {
		t.Fatalf("expected 401 after logout, got %d", rec.Code)
	}
}

func TestMonitorHealthLoadRestartAndSuperuserAlert(t *testing.T) {
	st := openTestStores(t)
	var healthy atomic.Bool
	healthy.Store(true)

	fakeGW := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if !healthy.Load() {
			w.WriteHeader(503)
			_, _ = w.Write([]byte(`{"status":"degraded","sidecar_ready":false}`))
			return
		}
		_, _ = w.Write([]byte(`{"status":"ok","sidecar_ready":true,"in_flight":2,"max_concurrent":8,"load_ratio":0.25,"avg_latency_ms":42.5}`))
	}))
	defer fakeGW.Close()

	var webhookHits atomic.Int32
	fakeHook := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		webhookHits.Add(1)
		w.WriteHeader(200)
	}))
	defer fakeHook.Close()

	if _, err := st.AddGateway("unsafe", fakeGW.URL, "command", "disabled"); err == nil {
		t.Fatal("remote restart accepted")
	}
	if _, err := st.AddGateway("local", fakeGW.URL, "none", ""); err != nil {
		t.Fatalf("add gateway: %v", err)
	}

	mon := newMonitor(st, time.Second, 2, 10*time.Second, fakeHook.URL, "")
	mon.CheckOnce(context.Background())
	gws, _ := st.ListGateways()
	if gws[0].Status != "up" || gws[0].InFlight != 2 || gws[0].LoadRatio != 0.25 {
		t.Fatalf("expected healthy load metrics, got %+v", gws[0])
	}

	healthy.Store(false)
	mon.CheckOnce(context.Background())
	mon.CheckOnce(context.Background())

	if webhookHits.Load() != 1 {
		t.Fatalf("expected 1 webhook hit, got %d", webhookHits.Load())
	}
	if alerts, _ := st.ListAlerts(10); len(alerts) != 1 || !alerts[0].WebhookSent {
		t.Fatalf("expected 1 sent alert, got %+v", alerts)
	}
}

func TestDemoProxyRejectsOversizedBodyBeforeForwarding(t *testing.T) {
	h := newRouter(openTestStores(t), "fixture-secret-24-characters", time.Hour)
	request := httptest.NewRequest(http.MethodPost, "/v1/analyze", bytes.NewReader(make([]byte, (2<<20)+(64<<10)+1)))
	response := httptest.NewRecorder()
	h.ServeHTTP(response, request)
	if response.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("oversized analysis returned %d", response.Code)
	}
}
