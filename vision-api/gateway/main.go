package main

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const (
	defaultMaxImageBytes    = 2097152
	defaultMaxConcurrent    = 8
	defaultInferenceTimeout = 1500 * time.Millisecond
	defaultDedupHammingMax  = 4
	defaultDedupMaxAgeMs    = int64(5000)
	defaultSessionTTL       = 120 * time.Second
	defaultSessionCap       = 10000
	maxClockSkewMs          = int64(60000)
)

var (
	reSessionID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)
	reTabID     = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,64}$`)
	reRequestID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)
)

type FrameMetadata struct {
	SessionID   string `json:"session_id"`
	TabID       string `json:"tab_id"`
	FrameSeq    int    `json:"frame_seq"`
	TimestampMs int64  `json:"timestamp_ms"`
	SurfaceType string `json:"surface_type"`
	Locale      string `json:"locale"`
}

type CategoryScores struct {
	Benign            float64 `json:"benign"`
	SocialEngineering float64 `json:"social_engineering"`
	ScamEmail         float64 `json:"scam_email"`
	ScamAd            float64 `json:"scam_ad"`
	ScamVideo         float64 `json:"scam_video"`
}

type Directive struct {
	DirectiveID      string     `json:"directive_id"`
	Action           string     `json:"action"`
	Severity         string     `json:"severity"`
	Category         string     `json:"category"`
	Confidence       float64    `json:"confidence"`
	BBox             [4]float64 `json:"bbox"`
	OCRTextAnchor    string     `json:"ocr_text_anchor,omitempty"`
	ReasonCode       string     `json:"reason_code"`
	HumanExplanation string     `json:"human_explanation"`
	AllowOverride    bool       `json:"allow_override"`
	TTLMs            int        `json:"ttl_ms"`
}

type AnalyzeResponse struct {
	RequestID         string         `json:"request_id"`
	SessionID         string         `json:"session_id"`
	TabID             string         `json:"tab_id"`
	FrameSeq          int            `json:"frame_seq"`
	Verdict           string         `json:"verdict"`
	RecommendedAction string         `json:"recommended_action"`
	DominantCategory  string         `json:"dominant_category"`
	RiskScore         float64        `json:"risk_score"`
	CategoryScores    CategoryScores `json:"category_scores"`
	Directives        []Directive    `json:"directives"`
	DedupHit          bool           `json:"dedup_hit"`
	LatencyMs         float64        `json:"latency_ms"`
}

type OCRBlock struct {
	Text       string     `json:"text"`
	BBox       [4]float64 `json:"bbox"`
	Confidence float64    `json:"confidence"`
	ScamScore  float64    `json:"scam_score"`
	Category   string     `json:"category"`
}

type InferResponse struct {
	VisionProbs [5]float64 `json:"vision_probs"`
	TextProbs   [5]float64 `json:"text_probs"`
	HasOCRText  bool       `json:"has_ocr_text"`
	OCRFullText string     `json:"ocr_full_text"`
	OCRBlocks   []OCRBlock `json:"ocr_blocks"`
}

type InferClient interface {
	Infer(ctx context.Context, imageBytes []byte, surface, historyText string) (InferResponse, error)
	Ready(ctx context.Context) bool
	Close() error
}

type Config struct {
	MaxImageBytes    int
	MaxConcurrent    int
	InferenceTimeout time.Duration
	DedupHammingMax  int
	DedupMaxAgeMs    int64
}

func (c Config) normalized() Config {
	if c.MaxImageBytes <= 0 {
		c.MaxImageBytes = defaultMaxImageBytes
	}
	if c.MaxConcurrent <= 0 {
		c.MaxConcurrent = defaultMaxConcurrent
	}
	if c.InferenceTimeout <= 0 {
		c.InferenceTimeout = defaultInferenceTimeout
	}
	if c.DedupHammingMax < 0 {
		c.DedupHammingMax = defaultDedupHammingMax
	}
	if c.DedupMaxAgeMs <= 0 {
		c.DedupMaxAgeMs = defaultDedupMaxAgeMs
	}
	return c
}

type gateway struct {
	cfg   Config
	store *SessionStore
	infer InferClient
	sem   chan struct{}
}

func newRouter(cfg Config, store *SessionStore, infer InferClient) http.Handler {
	cfg = cfg.normalized()
	g := &gateway{cfg: cfg, store: store, infer: infer, sem: make(chan struct{}, cfg.MaxConcurrent)}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", g.handleHealthz)
	mux.HandleFunc("POST /v1/analyze", g.handleAnalyze)
	return mux
}

func (g *gateway) handleHealthz(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("X-Request-Id", resolveReqID(r))
	if g.infer != nil && g.infer.Ready(r.Context()) {
		writeJSON(w, http.StatusOK, map[string]any{"status": "ok", "sidecar_ready": true})
		return
	}
	writeJSON(w, http.StatusServiceUnavailable, map[string]any{"status": "degraded", "sidecar_ready": false})
}

func (g *gateway) handleAnalyze(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	reqID := resolveReqID(r)
	w.Header().Set("X-Request-Id", reqID)

	select {
	case g.sem <- struct{}{}:
		defer func() { <-g.sem }()
	default:
		w.Header().Set("Retry-After", "1")
		writeErr(w, http.StatusServiceUnavailable, "OVERLOADED", "concurrency limit reached", reqID)
		return
	}

	r.Body = http.MaxBytesReader(w, r.Body, int64(g.cfg.MaxImageBytes)+64*1024)
	mr, err := r.MultipartReader()
	if err != nil {
		writeErr(w, http.StatusUnprocessableEntity, "INVALID_METADATA", "expected multipart/form-data", reqID)
		return
	}

	var imgBytes, metaRaw []byte
	for {
		part, err := mr.NextPart()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			var maxErr *http.MaxBytesError
			if errors.As(err, &maxErr) {
				writeErr(w, http.StatusRequestEntityTooLarge, "PAYLOAD_TOO_LARGE", "payload too large", reqID)
				return
			}
			writeErr(w, http.StatusUnprocessableEntity, "INVALID_METADATA", "malformed multipart", reqID)
			return
		}
		switch part.FormName() {
		case "image":
			data, rerr := readLimited(part, g.cfg.MaxImageBytes)
			_ = part.Close()
			if errors.Is(rerr, errPayloadTooLarge) {
				writeErr(w, http.StatusRequestEntityTooLarge, "PAYLOAD_TOO_LARGE", "image too large", reqID)
				return
			}
			if rerr != nil {
				var maxErr *http.MaxBytesError
				if errors.As(rerr, &maxErr) {
					writeErr(w, http.StatusRequestEntityTooLarge, "PAYLOAD_TOO_LARGE", "image too large", reqID)
					return
				}
				writeErr(w, http.StatusBadRequest, "INVALID_IMAGE", "failed to read image", reqID)
				return
			}
			imgBytes = data
		case "metadata":
			data, rerr := readLimited(part, 16*1024)
			_ = part.Close()
			if rerr != nil {
				writeErr(w, http.StatusUnprocessableEntity, "INVALID_METADATA", "metadata too large", reqID)
				return
			}
			metaRaw = data
		default:
			_, _ = io.Copy(io.Discard, io.LimitReader(part, 64*1024))
			_ = part.Close()
		}
	}

	meta, err := parseMetadata(metaRaw, time.Now().UnixMilli())
	if err != nil {
		writeErr(w, http.StatusUnprocessableEntity, "INVALID_METADATA", err.Error(), reqID)
		return
	}
	dhash, err := validateAndHash(imgBytes, g.cfg.MaxImageBytes)
	if err != nil {
		switch {
		case errors.Is(err, errPayloadTooLarge):
			writeErr(w, http.StatusRequestEntityTooLarge, "PAYLOAD_TOO_LARGE", err.Error(), reqID)
		case errors.Is(err, errUnsupportedMedia):
			writeErr(w, http.StatusUnsupportedMediaType, "UNSUPPORTED_MEDIA_TYPE", err.Error(), reqID)
		default:
			writeErr(w, http.StatusBadRequest, "INVALID_IMAGE", err.Error(), reqID)
		}
		return
	}

	prev, hasPrev := g.store.Get(meta.SessionID, meta.TabID)
	if hasPrev && isDedupHit(prev, dhash, meta.TimestampMs, meta.SurfaceType, g.cfg.DedupHammingMax, g.cfg.DedupMaxAgeMs) {
		imgBytes = nil
		prev.LastFrameSeq, prev.LastFrameTsMs = meta.FrameSeq, meta.TimestampMs
		g.store.Put(meta.SessionID, meta.TabID, prev)

		dirs := nonNilDirectives(prev.LastDirectives)
		act := "none"
		if len(dirs) > 0 {
			act = dirs[0].Action
		}
		writeJSON(w, http.StatusOK, AnalyzeResponse{
			RequestID: reqID, SessionID: meta.SessionID, TabID: meta.TabID, FrameSeq: meta.FrameSeq,
			Verdict: prev.LastVerdict, RecommendedAction: act,
			DominantCategory: dominantCategory(prev.LastVerdict, prev.EMAScores),
			RiskScore:        clamp(1.0-prev.EMAScores.Benign, 0, 1),
			CategoryScores:   prev.EMAScores, Directives: dirs, DedupHit: true, LatencyMs: elapsedMs(start),
		})
		return
	}

	hist := truncateRunes(strings.Join(prev.RecentExcerpts, " | "), 500)
	ctx, cancel := context.WithTimeout(r.Context(), g.cfg.InferenceTimeout)
	defer cancel()

	inf, err := g.infer.Infer(ctx, imgBytes, meta.SurfaceType, hist)
	imgBytes = nil
	if err != nil {
		if errors.Is(err, context.DeadlineExceeded) || errors.Is(ctx.Err(), context.DeadlineExceeded) {
			writeErr(w, http.StatusGatewayTimeout, "INFERENCE_TIMEOUT", "inference timed out", reqID)
			return
		}
		if errors.Is(err, errSidecarDown) || errors.Is(err, errSidecarClosed) {
			w.Header().Set("Retry-After", "1")
			writeErr(w, http.StatusServiceUnavailable, "OVERLOADED", "inference sidecar unavailable", reqID)
			return
		}
		slog.Error("sidecar infer failed", "request_id", reqID, "err", err.Error())
		writeErr(w, http.StatusInternalServerError, "INTERNAL_ERROR", "inference failed", reqID)
		return
	}

	verdict, action, domCat, risk, ema, dirs, excerpts := evaluatePolicy(prev, inf, meta)
	g.store.Put(meta.SessionID, meta.TabID, SessionState{
		LastFrameSeq: meta.FrameSeq, LastFrameTsMs: meta.TimestampMs, LastDHash: dhash,
		HasLastDHash: true, LastSurface: meta.SurfaceType, LastVerdict: verdict,
		EMAScores: ema, RecentExcerpts: excerpts, LastDirectives: dirs,
	})

	writeJSON(w, http.StatusOK, AnalyzeResponse{
		RequestID: reqID, SessionID: meta.SessionID, TabID: meta.TabID, FrameSeq: meta.FrameSeq,
		Verdict: verdict, RecommendedAction: action, DominantCategory: domCat, RiskScore: risk,
		CategoryScores: ema, Directives: nonNilDirectives(dirs), DedupHit: false, LatencyMs: elapsedMs(start),
	})
}

func parseMetadata(raw []byte, nowMs int64) (FrameMetadata, error) {
	if len(raw) == 0 {
		return FrameMetadata{}, errors.New("missing metadata")
	}
	var m FrameMetadata
	if err := json.Unmarshal(raw, &m); err != nil {
		return FrameMetadata{}, errors.New("malformed metadata JSON")
	}
	if !reSessionID.MatchString(m.SessionID) || !reTabID.MatchString(m.TabID) || m.FrameSeq < 0 || m.TimestampMs <= 0 {
		return FrameMetadata{}, errors.New("invalid session_id, tab_id, frame_seq, or timestamp_ms")
	}
	if skew := nowMs - m.TimestampMs; skew > maxClockSkewMs || skew < -maxClockSkewMs {
		m.TimestampMs = nowMs
	}
	if m.SurfaceType == "" {
		m.SurfaceType = "unknown"
	}
	switch m.SurfaceType {
	case "chat", "email", "ad", "short_video", "webpage", "unknown":
	default:
		return FrameMetadata{}, errors.New("invalid surface_type")
	}
	if m.Locale == "" {
		m.Locale = "en"
	}
	if m.Locale != "en" && m.Locale != "vi" {
		return FrameMetadata{}, errors.New("invalid locale")
	}
	return m, nil
}

func readLimited(r io.Reader, limit int) ([]byte, error) {
	b, err := io.ReadAll(io.LimitReader(r, int64(limit)+1))
	if err != nil {
		return nil, err
	}
	if len(b) > limit {
		return nil, errPayloadTooLarge
	}
	return b, nil
}

func resolveReqID(r *http.Request) string {
	if id := strings.TrimSpace(r.Header.Get("X-Request-Id")); reRequestID.MatchString(id) {
		return id
	}
	var b [12]byte
	_, _ = rand.Read(b[:])
	return hex.EncodeToString(b[:])
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, status int, code, msg, reqID string) {
	writeJSON(w, status, map[string]any{
		"error": map[string]string{"code": code, "message": msg, "request_id": reqID},
	})
}

func nonNilDirectives(d []Directive) []Directive {
	if d == nil {
		return []Directive{}
	}
	return d
}

func elapsedMs(start time.Time) float64 {
	return float64(time.Since(start).Microseconds()) / 1000.0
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
	port := envStr("PORT", "8080")
	wsURL := envStr("SIDECAR_WS_URL", "ws://127.0.0.1:8090/ws/infer")

	store := newSessionStore(defaultSessionCap, time.Duration(envInt("SESSION_TTL_SEC", 120))*time.Second, time.Now)
	sidecar := newSidecarClient(wsURL, 10*time.Second, 200*time.Millisecond, 2*time.Second)
	srv := &http.Server{
		Addr: ":" + port,
		Handler: newRouter(Config{
			MaxImageBytes:    envInt("MAX_IMAGE_BYTES", defaultMaxImageBytes),
			MaxConcurrent:    envInt("MAX_CONCURRENT", defaultMaxConcurrent),
			InferenceTimeout: time.Duration(envInt("INFERENCE_TIMEOUT_MS", 1500)) * time.Millisecond,
			DedupHammingMax:  envInt("DEDUP_HAMMING_MAX", defaultDedupHammingMax),
			DedupMaxAgeMs:    int64(envInt("DEDUP_MAX_AGE_MS", 5000)),
		}, store, sidecar),
		ReadHeaderTimeout: 5 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	sigCtx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	go func() {
		slog.Info("antiscam gateway listening", "addr", srv.Addr, "sidecar_ws", wsURL)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			slog.Error("http server error", "err", err.Error())
			stop()
		}
	}()

	<-sigCtx.Done()
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
	_ = sidecar.Close()
	fmt.Println("gateway stopped")
}
