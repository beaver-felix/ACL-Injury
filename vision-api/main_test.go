package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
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

func (f *fakeClient) Infer(ctx context.Context, img []byte, surf, hist string, _ []DOMBlock, _ []VisualRegion) (InferResponse, error) {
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
			im.SetRGBA(x, y, color.RGBA{uint8((int(base) + x*2) % 256), base, uint8((int(base) + y) % 256), 255})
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
		t.Fatalf("expected invalid dimensions, got %v", err)
	}

	now := time.Unix(1000, 0)
	st := newSessionStore(2, 10*time.Second, func() time.Time { return now })
	st.Put("s1", "t1", SessionState{LastDHash: h1, HasLastDHash: true, LastSurface: "chat", LastFrameTsMs: 1000})
	st.Put("s2", "t1", SessionState{LastFrameSeq: 2})
	st.Put("s3", "t1", SessionState{LastFrameSeq: 3})
	if _, ok := st.Get("s1", "t1"); ok {
		t.Fatal("expected s1 evicted by LRU")
	}
	now = now.Add(15 * time.Second)
	if _, ok := st.Get("s2", "t1"); ok {
		t.Fatal("expected s2 expired by TTL")
	}
}

func TestPolicyFusionEMAHysteresisPIIAndBoxMerge(t *testing.T) {
	if f := fuseScores([5]float64{0.9, 0.1}, [5]float64{0.1, 0.9}, "chat", true); math.Abs(f.SocialEngineering-0.74) > 1e-6 {
		t.Fatalf("chat weight mismatch: %v", f.SocialEngineering)
	}
	if nf := fuseScores([5]float64{0.05, 0, 0, 0.95}, [5]float64{0.95, 0.01, 0.01, 0.02, 0.01}, "webpage", true); 1.0-nf.Benign >= 0.20 {
		t.Fatalf("benign webpage risk too high: %v", 1.0-nf.Benign)
	}
	if vo := fuseScores([5]float64{0.2, 0, 0, 0.8}, [5]float64{1}, "chat", false); math.Abs(vo.ScamAd-0.8) > 1e-6 {
		t.Fatalf("vision-only mismatch: %v", vo.ScamAd)
	}
	if nextVerdict(0.65, "safe") != "suspicious" || nextVerdict(0.50, "suspicious") != "suspicious" ||
		nextVerdict(0.40, "suspicious") != "safe" || nextVerdict(0.80, "suspicious") != "malicious" ||
		nextVerdict(0.65, "malicious") != "malicious" || nextVerdict(0.55, "malicious") != "suspicious" {
		t.Fatal("hysteresis mismatch")
	}
	scrubbed := scrubPII("Gọi 0912345678 email a@b.com https://evil.test mã OTP 998877")
	for _, leak := range []string{"0912345678", "a@b.com", "evil.test", "998877"} {
		if strings.Contains(scrubbed, leak) {
			t.Fatalf("PII leak %q in %q", leak, scrubbed)
		}
	}
	dirs, act := buildDirectives("malicious", "social_engineering", 0.90, []OCRBlock{
		{Text: "Chuyển khoản OTP 123456", BBox: [4]float64{0.1, 0.2, 0.5, 0.26}, ScamScore: 0.91},
		{Text: "ngay lập tức", BBox: [4]float64{0.1, 0.27, 0.5, 0.32}, ScamScore: 0.85},
	}, "vi", "chat")
	if act != "overlay_warning" || len(dirs) != 1 || !dirs[0].AllowOverride || strings.Contains(dirs[0].OCRTextAnchor, "123456") {
		t.Fatalf("unexpected directives: %s %+v", act, dirs)
	}
	if wsDirs, wsAct := buildDirectives("suspicious", "scam_ad", 0.65, nil, "en", "webpage"); wsAct != "none" || len(wsDirs) != 0 {
		t.Fatalf("expected low-certainty webpage toast suppressed: %s %+v", wsAct, wsDirs)
	}
	if lowDirs, lowAct := buildDirectives("malicious", "social_engineering", 0.80, []OCRBlock{
		{Text: "Home About Contact", BBox: [4]float64{0, 0, 0.4, 0.06}, ScamScore: 0.05},
	}, "en", "chat"); lowAct != "badge_warn" || len(lowDirs) != 1 {
		t.Fatalf("expected badge_warn fallback: %s %+v", lowAct, lowDirs)
	}
	if shouldMerge([4]float64{0.05, 0.2, 0.30, 0.3}, [4]float64{0.29, 0.31, 0.80, 0.4}) {
		t.Fatal("barely-touching columns should not merge")
	}
	adBlocks := make([]OCRBlock, 8)
	for i := range adBlocks {
		y1 := 0.05 + float64(i)*0.105
		adBlocks[i] = OCRBlock{Text: "nha cai uy tin", BBox: [4]float64{0.1, y1, 0.9, y1 + 0.095}, ScamScore: 0.92, Category: "scam_ad", RegionID: "vr_" + string(rune('a'+i))}
	}
	if adDirs, _ := buildDirectives("malicious", "scam_ad", 0.92, adBlocks, "vi", "webpage"); len(adDirs) != 8 {
		t.Fatalf("expected 8 distinct ad directives, got %d", len(adDirs))
	}

	// Domain priors: trusted first-party webpage dampens non-ad FP; brand-lookalike host boosts phishing.
	trusted := applyDomainPrior(CategoryScores{Benign: 0.40, ScamEmail: 0.55, ScamAd: 0.05}, "webpage", "www.vietcombank.com.vn")
	if 1.0-trusted.Benign >= 0.45 {
		t.Fatalf("expected trusted host prior to suppress FP, got %+v", trusted)
	}
	phish := applyDomainPrior(CategoryScores{Benign: 0.50, ScamEmail: 0.45, SocialEngineering: 0.05}, "webpage", "vietcombank-verify-otp.example")
	if 1.0-phish.Benign <= 0.65 {
		t.Fatalf("expected suspicious brand-lookalike host to boost risk, got %+v", phish)
	}

	// Scoped ad region on benign webpage: emits targeted blur_region WITHOUT polluting page EMA/sessionVerdict.
	v, sessV, act2, domCat, _, ema, sDirs, _ := evaluatePolicy(
		SessionState{},
		InferResponse{
			VisionProbs: [5]float64{0.05, 0, 0, 0.95, 0},
			TextProbs:   [5]float64{0.96, 0.01, 0.01, 0.01, 0.01},
			HasOCRText:  true,
			OCRFullText: "Chapter 112 read manga online",
			OCRBlocks: []OCRBlock{
				{Text: "Chapter 112 read manga online", BBox: [4]float64{0.1, 0.1, 0.7, 0.2}, ScamScore: 0.04, Category: "benign"},
				{Text: "8XBET no hu tai xiu", BBox: [4]float64{0.75, 0.2, 0.95, 0.6}, ScamScore: 0.94, Category: "scam_ad", RegionID: "vr_ad1"},
			},
		},
		FrameMetadata{SurfaceType: "webpage", Locale: "vi", TimestampMs: 1000},
	)
	if v != "malicious" || sessV != "safe" || act2 != "blur_region" || domCat != "scam_ad" || len(sDirs) != 1 || sDirs[0].RegionID != "vr_ad1" || 1.0-ema.Benign >= 0.20 {
		t.Fatalf("expected EMA-clean scoped ad blur, got v=%s sessV=%s act=%s cat=%s ema=%+v dirs=%+v", v, sessV, act2, domCat, ema, sDirs)
	}

	// QR code directive must target qr_ region with block_interaction and empty text anchor (never hide receiver name).
	qrDirs, _ := buildDirectives("malicious", "social_engineering", 0.92, []OCRBlock{
		{Text: "[QR_CODE]", BBox: [4]float64{0.4, 0.2, 0.65, 0.6}, ScamScore: 0.94, Category: "social_engineering", RegionID: "qr_0"},
		{Text: "NGUYEN VAN A 1903847291", BBox: [4]float64{0.4, 0.62, 0.65, 0.68}, ScamScore: 0.35, Category: "social_engineering"},
	}, "vi", "chat")
	if len(qrDirs) != 1 || qrDirs[0].RegionID != "qr_0" || qrDirs[0].Action != "block_interaction" || qrDirs[0].OCRTextAnchor != "" {
		t.Fatalf("expected qr_0 block_interaction directive without receiver-name anchor, got %+v", qrDirs)
	}
}

func TestHTTPAnalyzeDedupAndErrorCodes(t *testing.T) {
	fc := &fakeClient{}
	router := newRouter(Config{MaxImageBytes: 4096, MaxConcurrent: 1, InferenceTimeout: 50 * time.Millisecond},
		newSessionStore(100, time.Minute, time.Now), fc)

	rr := httptest.NewRecorder()
	router.ServeHTTP(rr, httptest.NewRequest("GET", "/healthz", nil))
	if rr.Code != 503 {
		t.Fatalf("expected 503 healthz, got %d", rr.Code)
	}
	fc.ready.Store(true)
	rr = httptest.NewRecorder()
	router.ServeHTTP(rr, httptest.NewRequest("GET", "/healthz", nil))
	if rr.Code != 200 {
		t.Fatalf("expected 200 healthz, got %d", rr.Code)
	}

	fc.fn = func(context.Context, []byte, string, string) (InferResponse, error) {
		return InferResponse{
			VisionProbs: [5]float64{0.05, 0.90, 0.02, 0.02, 0.01}, TextProbs: [5]float64{0.02, 0.95, 0.01, 0.01, 0.01},
			HasOCRText: true, OCRFullText: "Chuyển khoản gấp OTP 482910",
			OCRBlocks: []OCRBlock{{Text: "Chuyển khoản gấp OTP 482910", BBox: [4]float64{0.2, 0.3, 0.8, 0.5}, Confidence: 0.95, ScamScore: 0.95, Category: "social_engineering"}},
		}, nil
	}
	frame, nowMs := makePNG(t, 64, 64, 100), time.Now().UnixMilli()
	m1, _ := json.Marshal(FrameMetadata{SessionID: "sess-12345678", TabID: "t1", FrameSeq: 1, TimestampMs: nowMs, SurfaceType: "chat", Locale: "vi"})
	var r1, r2, r3 AnalyzeResponse
	rec1 := httptest.NewRecorder()
	router.ServeHTTP(rec1, makeAnalyzeReq(t, frame, string(m1)))
	_ = json.Unmarshal(rec1.Body.Bytes(), &r1)
	if rec1.Code != 200 || r1.Verdict != "malicious" || r1.DedupHit || len(r1.Directives) != 1 {
		t.Fatalf("frame 1 failed: %d %+v", rec1.Code, r1)
	}

	m2, _ := json.Marshal(FrameMetadata{SessionID: "sess-12345678", TabID: "t1", FrameSeq: 2, TimestampMs: nowMs + 300, SurfaceType: "chat", Locale: "vi"})
	rec2 := httptest.NewRecorder()
	router.ServeHTTP(rec2, makeAnalyzeReq(t, frame, string(m2)))
	_ = json.Unmarshal(rec2.Body.Bytes(), &r2)
	if !r2.DedupHit || fc.calls.Load() != 1 {
		t.Fatalf("expected dedup hit, got %+v calls=%d", r2, fc.calls.Load())
	}

	m3, _ := json.Marshal(FrameMetadata{
		SessionID: "sess-12345678", TabID: "t1", FrameSeq: 3, TimestampMs: nowMs + 600, SurfaceType: "chat", Locale: "vi",
		DOMBlocks: []DOMBlock{{Text: "Chuyển khoản gấp OTP 482910", BBox: [4]float64{0.1, 0.2, 0.8, 0.3}}},
	})
	rec3 := httptest.NewRecorder()
	router.ServeHTTP(rec3, makeAnalyzeReq(t, frame, string(m3)))
	_ = json.Unmarshal(rec3.Body.Bytes(), &r3)
	if r3.DedupHit || fc.calls.Load() != 2 {
		t.Fatalf("expected dom change to bypass dedup: %+v calls=%d", r3, fc.calls.Load())
	}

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
				b, _ := json.Marshal(wsReply{Mode: "fixture", ID: h.ID, OK: true, VisionProbs: [5]float64{1}, TextProbs: [5]float64{1}, HasOCRText: true, OCRFullText: "ok-" + h.SurfaceType})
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
			if r, err := sc.Infer(context.Background(), []byte("x"), surf, "", nil, nil); err != nil || r.OCRFullText != "ok-"+surf {
				errs <- errors.New("bad ws correlation")
			}
		}(s)
	}
	wg.Wait()
	close(errs)
	for e := range errs {
		t.Fatal(e)
	}

	if _, err := sc.Infer(context.Background(), []byte("x"), "chat", "drop", nil, nil); err == nil {
		t.Fatal("expected error on disconnect")
	}
	for dl := time.Now().Add(2 * time.Second); (conns.Load() < 2 || !sc.Ready(context.Background())) && time.Now().Before(dl); {
		time.Sleep(15 * time.Millisecond)
	}
	if r, err := sc.Infer(context.Background(), []byte("x"), "webpage", "", nil, nil); err != nil || r.OCRFullText != "ok-webpage" {
		t.Fatalf("post-reconnect failed: %+v %v", r, err)
	}
}

func TestGatewayHMACAuthAndHealthzLoad(t *testing.T) {
	fc := &fakeClient{}
	fc.ready.Store(true)
	secret := "test-shared-secret-32-chars-long"
	router := newRouter(Config{MaxConcurrent: 4, GatewaySecret: secret}, newSessionStore(10, time.Minute, time.Now), fc)

	frame := makePNG(t, 64, 64, 50)
	meta, _ := json.Marshal(FrameMetadata{SessionID: "sess-auth-01", TabID: "t1", FrameSeq: 1, TimestampMs: time.Now().UnixMilli(), SurfaceType: "chat", Locale: "en"})
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, makeAnalyzeReq(t, frame, string(meta)))
	if rec.Code != 401 {
		t.Fatalf("expected 401 without token, got %d", rec.Code)
	}

	payload := base64.RawURLEncoding.EncodeToString([]byte(`{"sub":"u1","exp":4102444800}`))
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(payload))
	req := makeAnalyzeReq(t, frame, string(meta))
	req.Header.Set("Authorization", "Bearer "+payload+"."+hex.EncodeToString(mac.Sum(nil)))
	rec = httptest.NewRecorder()
	router.ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("expected 200 with valid HMAC token, got %d: %s", rec.Code, rec.Body.String())
	}

	hrec := httptest.NewRecorder()
	router.ServeHTTP(hrec, httptest.NewRequest("GET", "/healthz", nil))
	var hb map[string]any
	_ = json.Unmarshal(hrec.Body.Bytes(), &hb)
	if hb["max_concurrent"] != float64(4) || hb["status"] != "ok" {
		t.Fatalf("unexpected healthz payload: %+v", hb)
	}
}

type reconnectableFake struct {
	fakeClient
	epoch uint64
}

func (f *reconnectableFake) CacheScope() (uint64, bool) {
	return f.epoch, f.ready.Load()
}

func TestScopedEvidenceStaysCachedOnlyForSameConnectionAndHost(t *testing.T) {
	fc := &reconnectableFake{}
	fc.ready.Store(true)
	fc.fn = func(context.Context, []byte, string, string) (InferResponse, error) {
		return InferResponse{
			Mode: "fixture", VisionProbs: [5]float64{1}, TextProbs: [5]float64{1},
			OCRBlocks: []OCRBlock{
				{Text: "Gửi phí để nhận thưởng", BBox: [4]float64{0, 0, 1, 1}, ScamScore: .95, Category: "scam_ad", RegionID: "selected"},
			},
		}, nil
	}
	h := newRouter(Config{}, newSessionStore(10, time.Minute, time.Now), fc)
	img, now := makePNG(t, 64, 64, 20), time.Now().UnixMilli()
	query := func(host string, seq int) AnalyzeResponse {
		t.Helper()
		meta, _ := json.Marshal(FrameMetadata{
			SessionID: "cache-fixture", TabID: "t1", FrameSeq: seq, TimestampMs: now + int64(seq),
			SurfaceType: "webpage", PageHost: host, Locale: "vi",
		})
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, makeAnalyzeReq(t, img, string(meta)))
		var result AnalyzeResponse
		if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &result) != nil {
			t.Fatalf("unexpected analyze response: status=%d %s", rec.Code, rec.Body)
		}
		return result
	}
	first := query("one.example", 1)
	cached := query("one.example", 2)
	if first.Verdict != "malicious" || !cached.DedupHit || cached.Verdict != first.Verdict ||
		cached.RiskScore != first.RiskScore || cached.Directives[0].RegionID != "selected" {
		t.Fatalf("scoped verdict changed during dedup: %+v %+v", first, cached)
	}
	if query("two.example", 3).DedupHit {
		t.Fatal("cached across different hostnames")
	}
	fc.epoch++
	if query("one.example", 4).DedupHit || fc.calls.Load() != 3 {
		t.Fatal("reused evidence from a previous inference connection")
	}
}
