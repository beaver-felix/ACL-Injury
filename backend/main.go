package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	_ "github.com/duckdb/duckdb-go/v2"
	"golang.org/x/crypto/bcrypt"
)

var (
	errUserExists   = errors.New("username already exists")
	errInvalidCreds = errors.New("invalid username or password")
	errNotFound     = errors.New("not found")
)

type User struct {
	ID        string `json:"id"`
	Username  string `json:"username"`
	Role      string `json:"role"`
	CreatedAt int64  `json:"created_at"`
}

type GatewayInfo struct {
	ID                  string  `json:"id"`
	Name                string  `json:"name"`
	URL                 string  `json:"url"`
	RestartMode         string  `json:"restart_mode"`
	RestartTarget       string  `json:"restart_target"`
	Status              string  `json:"status"`
	InFlight            int     `json:"in_flight"`
	MaxConcurrent       int     `json:"max_concurrent"`
	LoadRatio           float64 `json:"load_ratio"`
	AvgLatencyMs        float64 `json:"avg_latency_ms"`
	ConsecutiveFailures int     `json:"consecutive_failures"`
	LastCheckedAt       int64   `json:"last_checked_at"`
	LastRestartAt       int64   `json:"last_restart_at"`
}

type Alert struct {
	ID          string `json:"id"`
	GatewayID   string `json:"gateway_id"`
	Level       string `json:"level"`
	Message     string `json:"message"`
	WebhookSent bool   `json:"webhook_sent"`
	CreatedAt   int64  `json:"created_at"`
}

// --- DuckDB Stores (512MB in-memory cache + persistent users & gateways) ---

const gwCols = `id, name, url, restart_mode, restart_target, status, in_flight, max_concurrent,
	load_ratio, avg_latency_ms, consecutive_failures, last_checked_at, last_restart_at`

type Stores struct{ Cache, Users, Gateways *sql.DB }

func openDB(path, schema string) (*sql.DB, error) {
	if path != "" && path != ":memory:" {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			return nil, err
		}
	}
	db, err := sql.Open("duckdb", path)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	if _, err := db.Exec(schema); err != nil {
		_ = db.Close()
		return nil, err
	}
	return db, nil
}

func openStores(usersPath, gatewaysPath string) (*Stores, error) {
	cacheDB, err := openDB("", `SET memory_limit='512MB';
		CREATE TABLE IF NOT EXISTS auth_sessions (
			token_hash VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL,
			username VARCHAR NOT NULL, role VARCHAR NOT NULL, expires_at BIGINT NOT NULL);`)
	if err != nil {
		return nil, fmt.Errorf("cache duckdb: %w", err)
	}
	usersDB, err := openDB(usersPath, `CREATE TABLE IF NOT EXISTS users (
			id VARCHAR PRIMARY KEY, username VARCHAR UNIQUE NOT NULL,
			password_hash VARCHAR NOT NULL, role VARCHAR NOT NULL, created_at BIGINT NOT NULL);`)
	if err != nil {
		_ = cacheDB.Close()
		return nil, fmt.Errorf("users duckdb: %w", err)
	}
	gatewaysDB, err := openDB(gatewaysPath, `
		CREATE TABLE IF NOT EXISTS gateways (
			id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, url VARCHAR UNIQUE NOT NULL,
			restart_mode VARCHAR NOT NULL, restart_target VARCHAR NOT NULL, status VARCHAR NOT NULL,
			in_flight INTEGER NOT NULL, max_concurrent INTEGER NOT NULL, load_ratio DOUBLE NOT NULL,
			avg_latency_ms DOUBLE NOT NULL, consecutive_failures INTEGER NOT NULL,
			last_checked_at BIGINT NOT NULL, last_restart_at BIGINT NOT NULL);
		CREATE TABLE IF NOT EXISTS alerts (
			id VARCHAR PRIMARY KEY, gateway_id VARCHAR NOT NULL, level VARCHAR NOT NULL,
			message VARCHAR NOT NULL, webhook_sent BOOLEAN NOT NULL, created_at BIGINT NOT NULL);`)
	if err != nil {
		_ = cacheDB.Close()
		_ = usersDB.Close()
		return nil, fmt.Errorf("gateways duckdb: %w", err)
	}
	return &Stores{Cache: cacheDB, Users: usersDB, Gateways: gatewaysDB}, nil
}

func (s *Stores) Close() {
	for _, db := range []*sql.DB{s.Cache, s.Users, s.Gateways} {
		if db != nil {
			_ = db.Close()
		}
	}
}

func (s *Stores) SeedSuperuser(user, pass string) error {
	var n int
	if err := s.Users.QueryRow(`SELECT COUNT(*) FROM users WHERE username = ?`, user).Scan(&n); err != nil || n > 0 {
		return err
	}
	_, err := s.CreateUser(user, pass, "superuser")
	return err
}

func (s *Stores) SeedDefaultGateway(name, rawURL, mode, target string) error {
	var n int
	if err := s.Gateways.QueryRow(`SELECT COUNT(*) FROM gateways`).Scan(&n); err != nil || n > 0 {
		return err
	}
	_, err := s.AddGateway(name, rawURL, mode, target)
	return err
}

func (s *Stores) CreateUser(username, password, role string) (User, error) {
	username = strings.TrimSpace(strings.ToLower(username))
	if len(username) < 3 || len(password) < 6 {
		return User{}, errors.New("username (>=3) and password (>=6) required")
	}
	var exists int
	if err := s.Users.QueryRow(`SELECT COUNT(*) FROM users WHERE username = ?`, username).Scan(&exists); err != nil {
		return User{}, err
	}
	if exists > 0 {
		return User{}, errUserExists
	}
	hash, err := bcrypt.GenerateFromPassword([]byte(password), bcrypt.DefaultCost)
	if err != nil {
		return User{}, err
	}
	u := User{ID: randHex("usr_", 8), Username: username, Role: role, CreatedAt: time.Now().Unix()}
	_, err = s.Users.Exec(`INSERT INTO users (id, username, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)`,
		u.ID, u.Username, string(hash), u.Role, u.CreatedAt)
	return u, err
}

func (s *Stores) Authenticate(username, password string) (User, error) {
	var u User
	var hash string
	err := s.Users.QueryRow(`SELECT id, username, password_hash, role, created_at FROM users WHERE username = ?`,
		strings.TrimSpace(strings.ToLower(username))).Scan(&u.ID, &u.Username, &hash, &u.Role, &u.CreatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return User{}, errInvalidCreds
	}
	if err != nil {
		return User{}, err
	}
	if bcrypt.CompareHashAndPassword([]byte(hash), []byte(password)) != nil {
		return User{}, errInvalidCreds
	}
	return u, nil
}

func (s *Stores) PutSession(token string, u User, ttl time.Duration) error {
	now := time.Now().Unix()
	_, _ = s.Cache.Exec(`DELETE FROM auth_sessions WHERE expires_at <= ?`, now)
	_, err := s.Cache.Exec(`INSERT OR REPLACE INTO auth_sessions (token_hash, user_id, username, role, expires_at) VALUES (?, ?, ?, ?, ?)`,
		sha256Hex(token), u.ID, u.Username, u.Role, now+int64(ttl.Seconds()))
	return err
}

func (s *Stores) GetSession(token string) (User, bool) {
	var u User
	var exp int64
	h := sha256Hex(token)
	if s.Cache.QueryRow(`SELECT user_id, username, role, expires_at FROM auth_sessions WHERE token_hash = ?`, h).
		Scan(&u.ID, &u.Username, &u.Role, &exp) != nil {
		return User{}, false
	}
	if exp <= time.Now().Unix() {
		_, _ = s.Cache.Exec(`DELETE FROM auth_sessions WHERE token_hash = ?`, h)
		return User{}, false
	}
	return u, true
}

func (s *Stores) DeleteSession(token string) error {
	_, err := s.Cache.Exec(`DELETE FROM auth_sessions WHERE token_hash = ?`, sha256Hex(token))
	return err
}

func scanGateway(scan func(...any) error) (GatewayInfo, error) {
	var g GatewayInfo
	err := scan(&g.ID, &g.Name, &g.URL, &g.RestartMode, &g.RestartTarget, &g.Status,
		&g.InFlight, &g.MaxConcurrent, &g.LoadRatio, &g.AvgLatencyMs,
		&g.ConsecutiveFailures, &g.LastCheckedAt, &g.LastRestartAt)
	return g, err
}

func (s *Stores) AddGateway(name, rawURL, mode, target string) (GatewayInfo, error) {
	rawURL = strings.TrimRight(strings.TrimSpace(rawURL), "/")
	if rawURL == "" {
		return GatewayInfo{}, errors.New("gateway url required")
	}
	if name == "" {
		name = rawURL
	}
	if (mode != "" && mode != "none") || target != "" {
		return GatewayInfo{}, errors.New("remote restart disabled")
	}
	if mode == "" {
		mode = "none"
	}
	gw := GatewayInfo{ID: randHex("gw_", 8), Name: name, URL: rawURL, RestartMode: mode, RestartTarget: target, Status: "unknown"}
	_, err := s.Gateways.Exec(`INSERT INTO gateways (`+gwCols+`) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 0, 0, 0, 0)`,
		gw.ID, gw.Name, gw.URL, gw.RestartMode, gw.RestartTarget, gw.Status)
	return gw, err
}

func (s *Stores) DeleteGateway(id string) error {
	res, err := s.Gateways.Exec(`DELETE FROM gateways WHERE id = ?`, id)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return errNotFound
	}
	return nil
}

func (s *Stores) ListGateways() ([]GatewayInfo, error) {
	rows, err := s.Gateways.Query(`SELECT ` + gwCols + ` FROM gateways ORDER BY name ASC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []GatewayInfo{}
	for rows.Next() {
		g, err := scanGateway(rows.Scan)
		if err != nil {
			return nil, err
		}
		out = append(out, g)
	}
	return out, rows.Err()
}

func (s *Stores) PickBestGateway() (GatewayInfo, bool) {
	g, err := scanGateway(s.Gateways.QueryRow(`SELECT ` + gwCols + ` FROM gateways
		ORDER BY CASE status WHEN 'up' THEN 0 WHEN 'unknown' THEN 1 WHEN 'degraded' THEN 2 ELSE 3 END ASC,
		load_ratio ASC, avg_latency_ms ASC LIMIT 1`).Scan)
	return g, err == nil
}

func (s *Stores) UpdateGatewayHealth(g GatewayInfo) error {
	_, err := s.Gateways.Exec(`UPDATE gateways SET status=?, in_flight=?, max_concurrent=?, load_ratio=?,
		avg_latency_ms=?, consecutive_failures=?, last_checked_at=?, last_restart_at=? WHERE id=?`,
		g.Status, g.InFlight, g.MaxConcurrent, g.LoadRatio, g.AvgLatencyMs,
		g.ConsecutiveFailures, g.LastCheckedAt, g.LastRestartAt, g.ID)
	return err
}

func (s *Stores) RecordAlert(gwID, level, msg string, sent bool) error {
	_, err := s.Gateways.Exec(`INSERT INTO alerts (id, gateway_id, level, message, webhook_sent, created_at) VALUES (?, ?, ?, ?, ?, ?)`,
		randHex("alt_", 8), gwID, level, msg, sent, time.Now().Unix())
	return err
}

func (s *Stores) ListAlerts(limit int) ([]Alert, error) {
	if limit <= 0 || limit > 200 {
		limit = 50
	}
	rows, err := s.Gateways.Query(`SELECT id, gateway_id, level, message, webhook_sent, created_at FROM alerts ORDER BY created_at DESC LIMIT ?`, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Alert{}
	for rows.Next() {
		var a Alert
		if err := rows.Scan(&a.ID, &a.GatewayID, &a.Level, &a.Message, &a.WebhookSent, &a.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, a)
	}
	return out, rows.Err()
}

// --- Health/Load Monitor, Auto-Restart & Superuser Alerts ---

type Monitor struct {
	stores        *Stores
	client        *http.Client
	dockerSocket  string
	webhookURL    string
	interval      time.Duration
	failThreshold int
	cooldown      time.Duration
}

func newMonitor(st *Stores, interval time.Duration, failThresh int, cooldown time.Duration, webhook, dockerSock string) *Monitor {
	if interval <= 0 {
		interval = 10 * time.Second
	}
	if failThresh <= 0 {
		failThresh = 3
	}
	if cooldown <= 0 {
		cooldown = 30 * time.Second
	}
	if dockerSock == "" {
		dockerSock = "/var/run/docker.sock"
	}
	return &Monitor{st, &http.Client{Timeout: 3 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}, dockerSock, webhook, interval, failThresh, cooldown}
}

func (m *Monitor) Run(ctx context.Context) {
	m.CheckOnce(ctx)
	t := time.NewTicker(m.interval)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			m.CheckOnce(ctx)
		}
	}
}

func (m *Monitor) CheckOnce(ctx context.Context) {
	gws, err := m.stores.ListGateways()
	if err != nil {
		slog.Error("monitor list gateways failed", "err", err.Error())
		return
	}
	now := time.Now().Unix()
	for _, gw := range gws {
		if pinned := os.Getenv("LOCAL_GATEWAY_URL"); pinned != "" && gw.URL != pinned {
			continue
		}
		m.checkGateway(ctx, gw, now)
	}
}

func (m *Monitor) checkGateway(ctx context.Context, gw GatewayInfo, now int64) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, gw.URL+"/healthz", nil)
	if err != nil {
		return
	}
	resp, err := m.client.Do(req)
	gw.LastCheckedAt = now
	if err == nil {
		var h struct {
			Status        string  `json:"status"`
			InFlight      int     `json:"in_flight"`
			MaxConcurrent int     `json:"max_concurrent"`
			LoadRatio     float64 `json:"load_ratio"`
			AvgLatencyMs  float64 `json:"avg_latency_ms"`
		}
		_ = json.NewDecoder(resp.Body).Decode(&h)
		_ = resp.Body.Close()
		gw.InFlight, gw.MaxConcurrent, gw.LoadRatio, gw.AvgLatencyMs = h.InFlight, h.MaxConcurrent, h.LoadRatio, h.AvgLatencyMs
		if resp.StatusCode == http.StatusOK && h.Status == "ok" {
			gw.Status, gw.ConsecutiveFailures = "up", 0
			_ = m.stores.UpdateGatewayHealth(gw)
			return
		}
		gw.Status = "degraded"
		gw.ConsecutiveFailures++
	} else {
		gw.Status, gw.InFlight, gw.LoadRatio = "down", 0, 0
		gw.ConsecutiveFailures++
	}

	if gw.ConsecutiveFailures >= m.failThreshold && (now-gw.LastRestartAt) >= int64(m.cooldown.Seconds()) {
		note := "operator recovery required"
		gw.LastRestartAt = now
		msg := fmt.Sprintf("gateway %s (%s) status=%s failures=%d; %s", gw.Name, gw.URL, gw.Status, gw.ConsecutiveFailures, note)
		sent := m.notifySuperuser(ctx, gw.ID, "critical", msg)
		_ = m.stores.RecordAlert(gw.ID, "critical", msg, sent)
	}
	_ = m.stores.UpdateGatewayHealth(gw)
}

func (m *Monitor) notifySuperuser(ctx context.Context, gwID, level, msg string) bool {
	slog.Error("SUPERUSER ALERT", "gateway_id", gwID, "level", level, "message", msg)
	if m.webhookURL == "" {
		return false
	}
	body, _ := json.Marshal(map[string]any{
		"gateway_id": gwID, "level": level, "message": msg,
		"text": "[antiscam] " + msg, "content": "[antiscam] " + msg, "timestamp": time.Now().Unix(),
	})
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, m.webhookURL, bytes.NewReader(body))
	if err != nil {
		return false
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := m.client.Do(req)
	if err != nil {
		slog.Warn("superuser webhook failed", "err", err.Error())
		return false
	}
	_ = resp.Body.Close()
	return resp.StatusCode >= 200 && resp.StatusCode < 300
}

// --- HTTP API ---

type server struct {
	stores        *Stores
	gatewaySecret string
	sessionTTL    time.Duration
	gwTokenTTL    time.Duration
}

func newRouter(stores *Stores, gatewaySecret string, sessionTTL time.Duration) http.Handler {
	if sessionTTL <= 0 {
		sessionTTL = 24 * time.Hour
	}
	s := &server{stores, gatewaySecret, sessionTTL, 15 * time.Minute}
	mux := http.NewServeMux()
	webDir := envStr("WEB_DIR", "../chrome-ext")
	mux.HandleFunc("GET /downloads/extension.zip", extensionDownload(webDir, envStr("EXTENSION_ORIGIN", localExtensionOrigin)))
	for route, file := range map[string]string{"/{$}": "scan.html", "/scan.js": "scan.js", "/scan.css": "scan.css"} {
		mux.HandleFunc("GET "+route, func(w http.ResponseWriter, r *http.Request) {
			http.ServeFile(w, r, filepath.Join(webDir, file))
		})
	}
	mux.HandleFunc("POST /v1/analyze", s.demoAnalyze)
	slots := make(chan struct{}, 4)
	var quotaMu sync.Mutex
	var minuteWindow int64
	var quota int
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) { writeJSON(w, 200, map[string]any{"status": "ok"}) })
	mux.HandleFunc("POST /v1/auth/register", func(w http.ResponseWriter, r *http.Request) { s.handleAuth(w, r, true) })
	mux.HandleFunc("POST /v1/auth/login", func(w http.ResponseWriter, r *http.Request) { s.handleAuth(w, r, false) })
	mux.HandleFunc("POST /v1/auth/logout", func(w http.ResponseWriter, r *http.Request) {
		if tok := bearerToken(r); tok != "" {
			_ = s.stores.DeleteSession(tok)
		}
		writeJSON(w, 200, map[string]any{"ok": true})
	})
	mux.HandleFunc("GET /v1/auth/me", s.withUser(false, func(w http.ResponseWriter, _ *http.Request, u User) {
		writeJSON(w, 200, map[string]any{"user": u})
	}))
	mux.HandleFunc("GET /v1/gateway", s.withUser(false, s.handleGetGateway))
	mux.HandleFunc("GET /v1/admin/gateways", s.withUser(true, func(w http.ResponseWriter, _ *http.Request, _ User) {
		gws, err := s.stores.ListGateways()
		if err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		writeJSON(w, 200, map[string]any{"gateways": gws})
	}))
	mux.HandleFunc("POST /v1/admin/gateways", s.withUser(true, s.handleAdminAddGateway))
	mux.HandleFunc("DELETE /v1/admin/gateways/{id}", s.withUser(true, func(w http.ResponseWriter, r *http.Request, _ User) {
		err := s.stores.DeleteGateway(r.PathValue("id"))
		if errors.Is(err, errNotFound) {
			writeErr(w, 404, "gateway not found")
			return
		}
		if err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		writeJSON(w, 200, map[string]any{"deleted": true})
	}))
	mux.HandleFunc("GET /v1/admin/alerts", s.withUser(true, func(w http.ResponseWriter, _ *http.Request, _ User) {
		alerts, err := s.stores.ListAlerts(50)
		if err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		writeJSON(w, 200, map[string]any{"alerts": alerts})
	}))

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; object-src 'none'")
		if r.Method == "POST" && (r.URL.Path == "/v1/analyze" || strings.HasPrefix(r.URL.Path, "/v1/auth/")) {
			minute := time.Now().Unix() / 60
			quotaMu.Lock()
			if minuteWindow != minute {
				minuteWindow, quota = minute, 0
			}
			quota++
			limited := quota > 60
			quotaMu.Unlock()
			if limited {
				w.Header().Set("Retry-After", "60")
				writeErr(w, 429, "try again later")
				return
			}
			select {
			case slots <- struct{}{}:
				defer func() { <-slots }()
			default:
				writeErr(w, 429, "busy")
				return
			}
		}
		w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type")
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		mux.ServeHTTP(w, r)
	})
}

func (s *server) withUser(super bool, fn func(http.ResponseWriter, *http.Request, User)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		tok := bearerToken(r)
		if tok == "" {
			writeErr(w, 401, "missing bearer token")
			return
		}
		u, ok := s.stores.GetSession(tok)
		if !ok {
			writeErr(w, 401, "invalid or expired session")
			return
		}
		if super && u.Role != "superuser" {
			writeErr(w, 403, "superuser role required")
			return
		}
		fn(w, r, u)
	}
}

func (s *server) handleAuth(w http.ResponseWriter, r *http.Request, register bool) {
	var body struct{ Username, Password string }
	if !decodeJSON(w, r, &body) {
		return
	}
	var (
		u   User
		err error
	)
	if register {
		u, err = s.stores.CreateUser(body.Username, body.Password, "user")
		if errors.Is(err, errUserExists) {
			writeErr(w, 409, err.Error())
			return
		}
		if err != nil {
			writeErr(w, 400, err.Error())
			return
		}
	} else {
		u, err = s.stores.Authenticate(body.Username, body.Password)
		if errors.Is(err, errInvalidCreds) {
			writeErr(w, 401, err.Error())
			return
		}
		if err != nil {
			writeErr(w, 500, "auth lookup failed")
			return
		}
	}
	tok := randHex("", 32)
	if err := s.stores.PutSession(tok, u, s.sessionTTL); err != nil {
		writeErr(w, 500, "session cache error")
		return
	}
	code := http.StatusOK
	if register {
		code = http.StatusCreated
	}
	writeJSON(w, code, map[string]any{"user": u, "token": tok})
}

func (s *server) handleGetGateway(w http.ResponseWriter, _ *http.Request, u User) {
	gw, ok := s.stores.PickBestGateway()
	if !ok || (os.Getenv("LOCAL_GATEWAY_URL") != "" && gw.URL != os.Getenv("LOCAL_GATEWAY_URL")) {
		writeErr(w, 503, "no available vision-api gateway")
		return
	}
	exp := time.Now().Add(s.gwTokenTTL).Unix()
	gwTok := s.signGateway(u.ID, exp)
	writeJSON(w, 200, map[string]any{
		"gateway_id": gw.ID, "gateway_url": gw.URL, "gateway_token": gwTok, "expires_at": exp,
		"status": gw.Status, "load_ratio": gw.LoadRatio, "in_flight": gw.InFlight, "max_concurrent": gw.MaxConcurrent,
	})
}

func (s *server) signGateway(sub string, exp int64) string {
	raw, _ := json.Marshal(map[string]any{"sub": sub, "exp": exp})
	payload := base64.RawURLEncoding.EncodeToString(raw)
	mac := hmac.New(sha256.New, []byte(s.gatewaySecret))
	mac.Write([]byte(payload))
	return payload + "." + hex.EncodeToString(mac.Sum(nil))
}

func (s *server) demoAnalyze(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 18*time.Second)
	defer cancel()
	const limit = (2 << 20) + (64 << 10)
	if r.ContentLength > limit {
		writeErr(w, http.StatusRequestEntityTooLarge, "analysis payload too large")
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, limit)
	upstream, err := http.NewRequestWithContext(ctx, "POST", envStr("LOCAL_GATEWAY_URL", "http://127.0.0.1:8080")+"/v1/analyze", r.Body)
	if err != nil {
		writeErr(w, 503, "gateway unavailable")
		return
	}
	upstream.Header.Set("Content-Type", r.Header.Get("Content-Type"))
	upstream.Header.Set("Authorization", "Bearer "+s.signGateway(randHex("demo_", 12), time.Now().Unix()+30))
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, err := client.Do(upstream)
	if err != nil {
		var maxBytes *http.MaxBytesError
		if errors.As(err, &maxBytes) {
			writeErr(w, http.StatusRequestEntityTooLarge, "analysis payload too large")
			return
		}
		writeErr(w, 503, "gateway unavailable")
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(resp.StatusCode)
	io.Copy(w, io.LimitReader(resp.Body, 1<<20))
}

func (s *server) handleAdminAddGateway(w http.ResponseWriter, r *http.Request, _ User) {
	var body struct {
		Name          string `json:"name"`
		URL           string `json:"url"`
		RestartMode   string `json:"restart_mode"`
		RestartTarget string `json:"restart_target"`
	}
	if !decodeJSON(w, r, &body) {
		return
	}
	if body.URL != os.Getenv("LOCAL_GATEWAY_URL") {
		writeErr(w, 400, "gateway must match configured endpoint")
		return
	}
	gw, err := s.stores.AddGateway(body.Name, body.URL, body.RestartMode, body.RestartTarget)
	if err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	writeJSON(w, 201, map[string]any{"gateway": gw})
}

func decodeJSON(w http.ResponseWriter, r *http.Request, dst any) bool {
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 16*1024)).Decode(dst) != nil {
		writeErr(w, 400, "invalid JSON")
		return false
	}
	return true
}

func bearerToken(r *http.Request) string {
	if h := r.Header.Get("Authorization"); strings.HasPrefix(h, "Bearer ") {
		return strings.TrimSpace(h[7:])
	}
	return ""
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, code int, msg string) {
	writeJSON(w, code, map[string]any{"error": msg})
}

func randHex(prefix string, n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return prefix + hex.EncodeToString(b)
}

func sha256Hex(v string) string {
	sum := sha256.Sum256([]byte(v))
	return hex.EncodeToString(sum[:])
}

func envStr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func envInt(k string, def int) int {
	if n, err := strconv.Atoi(os.Getenv(k)); err == nil && n > 0 {
		return n
	}
	return def
}

func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))
	usersDB, gatewaysDB := envStr("USERS_DB_PATH", "data/users.duckdb"), envStr("GATEWAYS_DB_PATH", "data/gateways.duckdb")
	stores, err := openStores(usersDB, gatewaysDB)
	if err != nil {
		slog.Error("open duckdb stores failed", "err", err.Error())
		os.Exit(1)
	}
	defer stores.Close()

	if len(os.Getenv("GATEWAY_SECRET")) < 24 {
		slog.Error("set GATEWAY_SECRET to at least 24 random characters")
		os.Exit(1)
	}
	if _, err := stores.Authenticate("admin", "admin123"); err == nil {
		slog.Error("legacy default account requires offline password rotation")
		os.Exit(1)
	}
	if pass := os.Getenv("SUPERUSER_PASSWORD"); pass != "" {
		if len(pass) < 12 {
			slog.Error("superuser password too short")
			os.Exit(1)
		}
		if err := stores.SeedSuperuser(envStr("SUPERUSER_USERNAME", "admin"), pass); err != nil {
			slog.Error("admin initialization failed")
			os.Exit(1)
		}
	}
	if os.Getenv("LOCAL_GATEWAY_URL") == "" {
		os.Setenv("LOCAL_GATEWAY_URL", "http://127.0.0.1:8080")
	}
	if err := stores.SeedDefaultGateway("local-mvp", envStr("LOCAL_GATEWAY_URL", "http://127.0.0.1:8080"),
		envStr("LOCAL_GATEWAY_RESTART_MODE", "none"), os.Getenv("LOCAL_GATEWAY_RESTART_TARGET")); err != nil {
		slog.Error("seed default gateway failed", "err", err.Error())
		os.Exit(1)
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	mon := newMonitor(stores, time.Duration(envInt("HEALTH_INTERVAL_SEC", 10))*time.Second,
		envInt("RESTART_FAIL_THRESHOLD", 3), time.Duration(envInt("RESTART_COOLDOWN_SEC", 30))*time.Second,
		os.Getenv("SUPERUSER_WEBHOOK_URL"), envStr("DOCKER_SOCKET", "/var/run/docker.sock"))
	go mon.Run(ctx)

	srv := &http.Server{
		Addr:              envStr("BIND_HOST", "127.0.0.1") + ":" + envStr("PORT", "8081"),
		Handler:           newRouter(stores, os.Getenv("GATEWAY_SECRET"), time.Duration(envInt("SESSION_TTL_HOURS", 24))*time.Hour),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       20 * time.Second, WriteTimeout: 25 * time.Second, IdleTimeout: 60 * time.Second,
	}
	go func() {
		slog.Info("antiscam backend listening", "addr", srv.Addr, "users_db", usersDB, "gateways_db", gatewaysDB)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			slog.Error("http server error", "err", err.Error())
			stop()
		}
	}()

	<-ctx.Done()
	sctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = srv.Shutdown(sctx)
	fmt.Println("backend stopped")
}
