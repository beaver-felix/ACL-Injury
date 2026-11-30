package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"image"
	"image/color"
	"image/jpeg"
	"image/png"
	"math"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

type fakeClient struct {
	ready atomic.Bool
	calls atomic.Int32
	fn    func(ctx context.Context, img []byte, surf, hist string) (InferResponse, error)
}

func (f *fakeClient) Infer(ctx context.Context, img []byte, surf, hist string) (InferResponse, error) {
	f.calls.Add(1)
	if f.fn != nil {
		return f.fn(ctx, img, surf, hist)
	}
	return InferResponse{VisionProbs: [5]float64{0.92, 0.02, 0.02, 0.02, 0.02}, TextProbs: [5]float64{0.94, 0.02, 0.02, 0.01, 0.01}, HasOCRText: true}, nil
}
func (f *fakeClient) Ready(context.Context) bool { return f.ready.Load() }
func (f *fakeClient) Close() error               { return nil }

func makePNG(t *testing.T, w, h int, base uint8) []byte {
	t.Helper()
	im := image.NewRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			im.SetRGBA(x, y, color.RGBA{R: uint8((int(base) + x*2) % 256), G: base, B: uint8((int(base) + y) % 256), A: 255})
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, im); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}

func makeAnalyzeReq(t *testing.T, imgBytes []byte, metaJSON string) *http.Request {
	t.Helper()
	var body bytes.Buffer
	mw := multipart.NewWriter(&body)
	if metaJSON != "" {
		_ = mw.WriteField("metadata", metaJSON)
	}
	if imgBytes != nil {
		fw, _ := mw.CreateFormFile("image", "frame.png")
		_, _ = fw.Write(imgBytes)
	}
	_ = mw.Close()
	req := httptest.NewRequest(http.MethodPost, "/v1/analyze", &body)
	req.Header.Set("Content-Type", mw.FormDataContentType())
	return req
}

func TestImageValidationDHashAndSession(t *testing.T) {
	p := makePNG(t, 128, 96, 80)
	h1, err := validateAndHash(p, defaultMaxImageBytes)
	if err != nil {
		t.Fatalf("valid png failed: %v", err)
	}
	var jbuf bytes.Buffer
	_ = jpeg.Encode(&jbuf, image.NewRGBA(image.Rect(0, 0, 80, 80)), nil)
	if _, err := validateAndHash(jbuf.Bytes(), defaultMaxImageBytes); err != nil {
		t.Fatalf("valid jpeg failed: %v", err)
	}
	if _, err := validateAndHash([]byte("plain text"), 1024); !errors.Is(err, errUnsupportedMedia) {
		t.Fatalf("expected unsupported media, got %v", err)
	}
	if _, err := validateAndHash(p, 10); !errors.Is(err, errPayloadTooLarge) {
		t.Fatalf("expected payload too large, got %v", err)
	}
	if _, err := validateAndHash(makePNG(t, 32, 32, 10), defaultMaxImageBytes); !errors.Is(err, errInvalidImage) {
		t.Fatalf("expected invalid dimensions for 32x32, got %v", err)
	}

	now := time.Unix(1000, 0)
	st := newSessionStore(2, 10*time.Second, func() time.Time { return now })
	st.Put("s1", "t1", SessionState{LastDHash: h1, HasLastDHash: true, LastSurface: "chat", LastFrameTsMs: 1000})
	st.Put("s2", "t1", SessionState{LastFrameSeq: 2})
	st.Put("s3", "t1", SessionState{LastFrameSeq: 3}) // evicts s1 (LRU)
	if _, ok := st.Get("s1", "t1"); ok {
		t.Fatal("expected s1 evicted by LRU")
	}
	now = now.Add(15 * time.Second)
	if _, ok := st.Get("s2", "t1"); ok {
		t.Fatal("expected s2 expired by TTL")
	}
}

func TestPolicyFusionEMAHysteresisPIIAndBoxMerge(t *testing.T) {
	fused := fuseScores([5]float64{0.9, 0.1, 0, 0, 0}, [5]float64{0.1, 0.9, 0, 0, 0}, "chat", true)
	if math.Abs(fused.SocialEngineering-0.70) > 1e-6 {
		t.Fatalf("expected chat text weight 0.75 -> 0.70, got %v", fused.SocialEngineering)
	}
	visOnly := fuseScores([5]float64{0.2, 0, 0, 0.8, 0}, [5]float64{1, 0, 0, 0, 0}, "chat", false)
	if math.Abs(visOnly.ScamAd-0.8) > 1e-6 {
		t.Fatalf("expected vision-only fallback 0.8, got %v", visOnly.ScamAd)
	}
	if nextVerdict(0.50, "safe") != "suspicious" || nextVerdict(0.35, "suspicious") != "suspicious" ||
		nextVerdict(0.30, "suspicious") != "safe" || nextVerdict(0.75, "suspicious") != "malicious" ||
		nextVerdict(0.60, "malicious") != "malicious" || nextVerdict(0.50, "malicious") != "suspicious" {
		t.Fatal("hysteresis state transition mismatch")
	}
	scrubbed := scrubPII("Gọi 0912345678 email a@b.com https://evil.test mã OTP 998877")
	for _, leak := range []string{"0912345678", "a@b.com", "evil.test", "998877"} {
		if strings.Contains(scrubbed, leak) {
			t.Fatalf("PII leak %q in %q", leak, scrubbed)
		}
	}
	dirs, act := buildDirectives("malicious", "social_engineering", 0.90, []OCRBlock{
		{Text: "Chuyển khoản OTP 123456", BBox: [4]float64{0.1, 0.2, 0.5, 0.26}, ScamScore: 0.91},
		{Text: "ngay lập tức", BBox: [4]float64{0.1, 0.27, 0.5, 0.32}, ScamScore: 0.85}, // vertical gap <= 0.02 -> merges!
	}, "vi")
	if act != "overlay_warning" || len(dirs) != 1 || !dirs[0].AllowOverride || strings.Contains(dirs[0].OCRTextAnchor, "123456") {
		t.Fatalf("unexpected directives: action=%s dirs=%+v", act, dirs)
	}
}

func TestHTTPAnalyzeDedupAndErrorCodes(t *testing.T) {
	fc := &fakeClient{}
	router := newRouter(Config{MaxImageBytes: 4096, MaxConcurrent: 1, InferenceTimeout: 50 * time.Millisecond},
		newSessionStore(100, time.Minute, time.Now), fc)

	rr := httptest.NewRecorder()
	router.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if rr.Code != http.StatusServiceUnavailable {
		t.Fatalf("expected 503 healthz, got %d", rr.Code)
	}
	fc.ready.Store(true)
	rr = httptest.NewRecorder()
	router.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if rr.Code != http.StatusOK {
		t.Fatalf("expected 200 healthz, got %d", rr.Code)
	}

	fc.fn = func(context.Context, []byte, string, string) (InferResponse, error) {
		return InferResponse{
			VisionProbs: [5]float64{0.05, 0.90, 0.02, 0.02, 0.01},
			TextProbs:   [5]float64{0.02, 0.95, 0.01, 0.01, 0.01},
			HasOCRText:  true, OCRFullText: "Chuyển khoản gấp OTP 482910",
			OCRBlocks: []OCRBlock{{Text: "Chuyển khoản gấp OTP 482910", BBox: [4]float64{0.2, 0.3, 0.8, 0.5}, Confidence: 0.95, ScamScore: 0.95, Category: "social_engineering"}},
		}, nil
	}
	frame := makePNG(t, 64, 64, 100)
	nowMs := time.Now().UnixMilli()
	m1, _ := json.Marshal(FrameMetadata{SessionID: "sess-12345678", TabID: "t1", FrameSeq: 1, TimestampMs: nowMs, SurfaceType: "chat", Locale: "vi"})
	rr1 := httptest.NewRecorder()
	router.ServeHTTP(rr1, makeAnalyzeReq(t, frame, string(m1)))
	if rr1.Code != http.StatusOK {
		t.Fatalf("frame 1 failed: %d %s", rr1.Code, rr1.Body.String())
	}
	var resp1 AnalyzeResponse
	_ = json.Unmarshal(rr1.Body.Bytes(), &resp1)
	if resp1.Verdict != "malicious" || resp1.DedupHit || len(resp1.Directives) != 1 {
		t.Fatalf("unexpected resp1: %+v", resp1)
	}

	// Identical frame -> Stage 0 dedup hit, sidecar NOT called a second time.
	m2, _ := json.Marshal(FrameMetadata{SessionID: "sess-12345678", TabID: "t1", FrameSeq: 2, TimestampMs: nowMs + 300, SurfaceType: "chat", Locale: "vi"})
	rr2 := httptest.NewRecorder()
	router.ServeHTTP(rr2, makeAnalyzeReq(t, frame, string(m2)))
	var resp2 AnalyzeResponse
	_ = json.Unmarshal(rr2.Body.Bytes(), &resp2)
	if !resp2.DedupHit || fc.calls.Load() != 1 {
		t.Fatalf("expected dedup hit with 1 sidecar call, got dedup=%v calls=%d", resp2.DedupHit, fc.calls.Load())
	}

	// Error codes: 422, 415, 413, 503, 504
	for _, tc := range []struct {
		name string
		img  []byte
		meta string
		fn   func(context.Context, []byte, string, string) (InferResponse, error)
		want int
	}{
		{"422", frame, `{"session_id":"x"}`, nil, 422},
		{"415", []byte("not-image"), string(m1), nil, 415},
		{"413", bytes.Repeat([]byte{0xFF}, 5000), string(m1), nil, 413},
		{"503", makePNG(t, 64, 64, 20), string(m1), func(context.Context, []byte, string, string) (InferResponse, error) {
			return InferResponse{}, errSidecarDown
		}, 503},
		{"504", makePNG(t, 64, 64, 40), string(m1), func(ctx context.Context, _ []byte, _, _ string) (InferResponse, error) {
			<-ctx.Done()
			return InferResponse{}, ctx.Err()
		}, 504},
	} {
		fc.fn = tc.fn
		rec := httptest.NewRecorder()
		router.ServeHTTP(rec, makeAnalyzeReq(t, tc.img, tc.meta))
		if rec.Code != tc.want {
			t.Fatalf("%s: got %d want %d", tc.name, rec.Code, tc.want)
		}
	}
}

func TestSidecarWSMultiplexAndReconnect(t *testing.T) {
	up := websocket.Upgrader{CheckOrigin: func(*http.Request) bool { return true }}
	var conns atomic.Int32
	var dropOnce atomic.Bool
	dropOnce.Store(true)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		c, err := up.Upgrade(w, r, nil)
		if err != nil {
			return
		}
		defer c.Close()
		n := conns.Add(1)
		var mu sync.Mutex
		for {
			mt, data, err := c.ReadMessage()
			if err != nil || mt != websocket.BinaryMessage || len(data) < 4 {
				return
			}
			hLen := binary.BigEndian.Uint32(data[:4])
			var hdr wsHeader
			if json.Unmarshal(data[4:4+hLen], &hdr) != nil {
				continue
			}
			if hdr.HistoryText == "drop" && n == 1 && dropOnce.Swap(false) {
				_ = c.Close()
				return
			}
			go func(h wsHeader) {
				if h.SurfaceType == "email" {
					time.Sleep(15 * time.Millisecond)
				}
				b, _ := json.Marshal(wsReply{ID: h.ID, OK: true, VisionProbs: [5]float64{1}, TextProbs: [5]float64{1}, HasOCRText: true, OCRFullText: "ok-" + h.SurfaceType})
				mu.Lock()
				_ = c.WriteMessage(websocket.BinaryMessage, b)
				mu.Unlock()
			}(hdr)
		}
	}))
	defer srv.Close()

	sc := newSidecarClient("ws"+strings.TrimPrefix(srv.URL, "http"), 5*time.Second, 20*time.Millisecond, 100*time.Millisecond)
	defer func() { _ = sc.Close() }()
	for dl := time.Now().Add(2 * time.Second); !sc.Ready(context.Background()) && time.Now().Before(dl); {
		time.Sleep(10 * time.Millisecond)
	}
	if !sc.Ready(context.Background()) {
		t.Fatal("ws client never connected")
	}

	var wg sync.WaitGroup
	errs := make(chan error, 3)
	for _, s := range []string{"email", "chat", "ad"} {
		wg.Add(1)
		go func(surf string) {
			defer wg.Done()
			r, err := sc.Infer(context.Background(), []byte("x"), surf, "")
			if err != nil || r.OCRFullText != "ok-"+surf {
				errs <- errors.New("bad ws correlation")
			}
		}(s)
	}
	wg.Wait()
	close(errs)
	for e := range errs {
		t.Fatal(e)
	}

	if _, err := sc.Infer(context.Background(), []byte("x"), "chat", "drop"); err == nil {
		t.Fatal("expected error on disconnect")
	}
	for dl := time.Now().Add(2 * time.Second); (conns.Load() < 2 || !sc.Ready(context.Background())) && time.Now().Before(dl); {
		time.Sleep(15 * time.Millisecond)
	}
	if r, err := sc.Infer(context.Background(), []byte("x"), "webpage", ""); err != nil || r.OCRFullText != "ok-webpage" {
		t.Fatalf("post-reconnect failed: %+v %v", r, err)
	}
}
