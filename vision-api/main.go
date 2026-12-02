package main

import (
	"bytes"
	"container/list"
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash/fnv"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"log/slog"
	"math"
	"math/bits"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/gorilla/websocket"
	_ "golang.org/x/image/webp"
)

const (
	defaultMaxImageBytes    = 2097152
	defaultMaxConcurrent    = 8
	defaultInferenceTimeout = 8000 * time.Millisecond
	defaultDedupHammingMax  = 4
	defaultDedupMaxAgeMs    = int64(5000)
	defaultSessionTTL       = 120 * time.Second
	defaultSessionCap       = 10000
	maxClockSkewMs          = int64(60000)
)

var (
	errPayloadTooLarge  = errors.New("image payload too large")
	errUnsupportedMedia = errors.New("unsupported media type")
	errInvalidImage     = errors.New("invalid image")
	errSidecarDown      = errors.New("sidecar websocket disconnected")
	errSidecarClosed    = errors.New("sidecar client closed")
	pngMagic            = []byte{0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A}

	reSessionID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)
	reTabID     = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,64}$`)
	reRequestID = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,64}$`)
	reEmail     = regexp.MustCompile(`(?i)[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}`)
	reURL       = regexp.MustCompile(`(?i)https?://\S+`)
	reCard      = regexp.MustCompile(`(^|[^+\d])(\d{12,19}|\d{4}(?:[- ]\d{4}){2,3}(?:[- ]\d{1,3})?)\b`)
	rePhone     = regexp.MustCompile(`(?:\+\d{1,3}[ .\-]?(?:\d[ .\-]?){7,11}\d|\b0[35789](?:[ .\-]?\d){8}|\b\d{9,12})\b`)
	reOTP       = regexp.MustCompile(`(?i)((?:^|[^\p{L}\p{N}])(?:otp|code|mã|pin|verify|xác\s+nhận)(?:[^\p{L}\p{N}][^\d\n,.;!?]{0,20}?|))\d{4,8}\b`)
	reOTPPrefix = regexp.MustCompile(`(?i)\b\d{4,8}(\s+(?:is(?:\s+your)?|là)\s+(?:otp|code|mã|pin|verify|xác\s+nhận)(?:$|[^\p{L}\p{N}]))`)
)

type DOMBlock struct {
	Text string     `json:"text"`
	BBox [4]float64 `json:"bbox"`
}

type VisualRegion struct {
	ID   string     `json:"id,omitempty"`
	BBox [4]float64 `json:"bbox"`
	Kind string     `json:"kind,omitempty"`
	Hint string     `json:"hint,omitempty"`
}

type FrameMetadata struct {
	SessionID     string         `json:"session_id"`
	TabID         string         `json:"tab_id"`
	FrameSeq      int            `json:"frame_seq"`
	TimestampMs   int64          `json:"timestamp_ms"`
	SurfaceType   string         `json:"surface_type"`
	Locale        string         `json:"locale"`
	PageHost      string         `json:"page_host,omitempty"`
	DOMBlocks     []DOMBlock     `json:"dom_blocks,omitempty"`
	VisualRegions []VisualRegion `json:"visual_regions,omitempty"`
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
	RegionID         string     `json:"region_id,omitempty"`
	OCRTextAnchor    string     `json:"ocr_text_anchor,omitempty"`
	ReasonCode       string     `json:"reason_code"`
	HumanExplanation string     `json:"human_explanation"`
	AllowOverride    bool       `json:"allow_override"`
	TTLMs            int        `json:"ttl_ms"`
}

type AnalyzeResponse struct {
	Mode              string         `json:"mode"`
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
	RegionID   string     `json:"region_id,omitempty"`
}

type InferResponse struct {
	Mode        string
	VisionProbs [5]float64 `json:"vision_probs"`
	TextProbs   [5]float64 `json:"text_probs"`
	HasOCRText  bool       `json:"has_ocr_text"`
	OCRFullText string     `json:"ocr_full_text"`
	OCRBlocks   []OCRBlock `json:"ocr_blocks"`
}

type InferClient interface {
	Infer(ctx context.Context, imageBytes []byte, surface, historyText string, domBlocks []DOMBlock, visualRegions []VisualRegion) (InferResponse, error)
	Ready(ctx context.Context) bool
	Close() error
}

type Config struct {
	MaxImageBytes    int
	MaxConcurrent    int
	InferenceTimeout time.Duration
	DedupHammingMax  int
	DedupMaxAgeMs    int64
	GatewaySecret    string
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

// --- Image Validation, dHash, DOM Hash & LRU+TTL Session Store ---

func detectFormat(raw []byte) (string, error) {
	switch {
	case len(raw) >= 12 && string(raw[0:4]) == "RIFF" && string(raw[8:12]) == "WEBP":
		return "webp", nil
	case len(raw) >= 3 && raw[0] == 0xFF && raw[1] == 0xD8 && raw[2] == 0xFF:
		return "jpeg", nil
	case len(raw) >= 8 && bytes.Equal(raw[:8], pngMagic):
		return "png", nil
	default:
		return "", errUnsupportedMedia
	}
}

func validateAndHash(raw []byte, maxBytes int) (uint64, error) {
	if len(raw) == 0 {
		return 0, fmt.Errorf("%w: empty", errInvalidImage)
	}
	if len(raw) > maxBytes {
		return 0, errPayloadTooLarge
	}
	fmtName, err := detectFormat(raw)
	if err != nil {
		return 0, err
	}
	cfg, cfgFmt, err := image.DecodeConfig(bytes.NewReader(raw))
	if err != nil || cfgFmt != fmtName || cfg.Width < 64 || cfg.Width > 3840 || cfg.Height < 64 || cfg.Height > 2160 {
		return 0, fmt.Errorf("%w: bad config or dimensions", errInvalidImage)
	}
	decoded, decFmt, err := image.Decode(bytes.NewReader(raw))
	if err != nil || decFmt != fmtName {
		return 0, fmt.Errorf("%w: decode failed", errInvalidImage)
	}
	b := decoded.Bounds()
	w, h := b.Dx(), b.Dy()
	var gray [8][9]uint8
	for r := 0; r < 8; r++ {
		y0, y1 := b.Min.Y+(r*h)/8, max(b.Min.Y+((r+1)*h)/8, b.Min.Y+(r*h)/8+1)
		for c := 0; c < 9; c++ {
			x0, x1 := b.Min.X+(c*w)/9, max(b.Min.X+((c+1)*w)/9, b.Min.X+(c*w)/9+1)
			var sum, cnt uint64
			for y := y0; y < y1; y++ {
				for x := x0; x < x1; x++ {
					r16, g16, b16, _ := decoded.At(x, y).RGBA()
					sum += uint64(((19595*r16 + 38470*g16 + 7471*b16 + 1<<15) >> 16) >> 8)
					cnt++
				}
			}
			gray[r][c] = uint8((sum + cnt/2) / cnt)
		}
	}
	var hash uint64
	for r := 0; r < 8; r++ {
		for c := 0; c < 8; c++ {
			hash <<= 1
			if gray[r][c+1] > gray[r][c] {
				hash |= 1
			}
		}
	}
	return hash, nil
}

func computeDOMHash(blocks []DOMBlock, regions []VisualRegion) uint64 {
	payload, _ := json.Marshal([]any{blocks, regions})
	h := fnv.New64a()
	_, _ = h.Write(payload)
	return h.Sum64()
}

func isDedupHit(s SessionState, dhash, domHash uint64, tsMs int64, surface string, maxHamming int, maxAgeMs int64) bool {
	age := tsMs - s.LastFrameTsMs
	return s.HasLastDHash && s.LastSurface == surface && s.LastDOMHash == domHash &&
		age >= 0 && age <= maxAgeMs && bits.OnesCount64(dhash^s.LastDHash) <= maxHamming
}

type SessionState struct {
	ExactDigest    [32]byte
	LastFrameSeq   int
	LastFrameTsMs  int64
	LastDHash      uint64
	LastDOMHash    uint64
	HasLastDHash   bool
	LastSurface    string
	LastVerdict    string
	EMAScores      CategoryScores
	RecentExcerpts []string
	LastResult     AnalyzeResponse
}

type sessionEntry struct {
	key       string
	state     SessionState
	expiresAt time.Time
}

type SessionStore struct {
	mu      sync.Mutex
	maxCap  int
	ttl     time.Duration
	now     func() time.Time
	items   map[string]*list.Element
	lruList *list.List
}

func newSessionStore(maxCap int, ttl time.Duration, now func() time.Time) *SessionStore {
	if maxCap <= 0 {
		maxCap = defaultSessionCap
	}
	if ttl <= 0 {
		ttl = defaultSessionTTL
	}
	if now == nil {
		now = time.Now
	}
	return &SessionStore{maxCap: maxCap, ttl: ttl, now: now, items: make(map[string]*list.Element), lruList: list.New()}
}

func (s *SessionStore) Get(sessionID, tabID string) (SessionState, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := sessionID + "\x00" + tabID
	el, ok := s.items[key]
	if !ok {
		return SessionState{}, false
	}
	e := el.Value.(*sessionEntry)
	if !s.now().Before(e.expiresAt) {
		delete(s.items, key)
		s.lruList.Remove(el)
		return SessionState{}, false
	}
	s.lruList.MoveToFront(el)
	return cloneSession(e.state), true
}

func (s *SessionStore) Put(sessionID, tabID string, state SessionState) {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := sessionID + "\x00" + tabID
	exp, cloned := s.now().Add(s.ttl), cloneSession(state)
	if el, ok := s.items[key]; ok {
		e := el.Value.(*sessionEntry)
		e.state, e.expiresAt = cloned, exp
		s.lruList.MoveToFront(el)
		return
	}
	for s.lruList.Len() >= s.maxCap {
		tail := s.lruList.Back()
		delete(s.items, tail.Value.(*sessionEntry).key)
		s.lruList.Remove(tail)
	}
	s.items[key] = s.lruList.PushFront(&sessionEntry{key: key, state: cloned, expiresAt: exp})
}

func cloneSession(src SessionState) SessionState {
	dst := src
	if src.RecentExcerpts != nil {
		dst.RecentExcerpts = append([]string(nil), src.RecentExcerpts...)
	}
	dst.LastResult.Directives = append([]Directive(nil), src.LastResult.Directives...)
	return dst
}

// --- Policy Engine (Fusion, EMA, Hysteresis, PII Scrub, Directives) ---

var explanations = map[[2]string][3]string{
	{"social_engineering", "suspicious"}: {"SOCIAL_SUSPICIOUS",
		"Possible social engineering cues detected. Verify sender before sharing codes or money.",
		"Phát hiện dấu hiệu nghi ngờ lừa đảo. Hãy xác minh người gửi trước khi chia sẻ mã hoặc chuyển tiền."},
	{"social_engineering", "malicious"}: {"SOCIAL_URGENT_MONEY_TRANSFER",
		"High scam risk: resembles impersonation, OTP theft, or urgent money transfer scam. Verify via another channel.",
		"Nguy cơ lừa đảo cao: dấu hiệu giả mạo, đánh cắp mã OTP hoặc yêu cầu chuyển tiền khẩn cấp. Hãy xác minh qua kênh khác."},
	{"scam_email", "suspicious"}: {"EMAIL_SUSPICIOUS",
		"Email shows common phishing patterns. Check sender and links carefully.",
		"Email có dấu hiệu thường gặp của thư lừa đảo. Hãy kiểm tra kỹ người gửi và liên kết."},
	{"scam_email", "malicious"}: {"EMAIL_PHISHING_HARVEST",
		"High phishing risk: email appears designed to steal credentials or trigger fraudulent payment.",
		"Nguy cơ lừa đảo cao: email có dấu hiệu đánh cắp thông tin đăng nhập hoặc thanh toán giả mạo."},
	{"scam_ad", "suspicious"}: {"AD_SUSPICIOUS",
		"Ad contains unusually urgent or unrealistic claims. Proceed with caution.",
		"Quảng cáo có nội dung thúc giục hoặc ưu đãi bất thường. Hãy cẩn trọng."},
	{"scam_ad", "malicious"}: {"AD_FRAUDULENT_BAIT",
		"Likely scam ad blocked: matches fraudulent giveaways, fake investments, or click-bait.",
		"Dấu hiệu rủi ro cao trong quảng cáo: khớp mẫu tặng quà giả, đầu tư lừa đảo hoặc bẫy nhấp chuột."},
	{"scam_video", "suspicious"}: {"VIDEO_SUSPICIOUS",
		"Video shows suspicious promotional claims or overlays. Avoid scanning unknown QR codes.",
		"Video có nội dung hoặc lớp phủ đáng ngờ. Tránh quét mã QR lạ hoặc chuyển tiền."},
	{"scam_video", "malicious"}: {"VIDEO_IMPERSONATION_SCAM",
		"Interaction blocked: video matches impersonated endorsements, fake crypto giveaways, or QR bait.",
		"Dấu hiệu rủi ro cao trong video: video có dấu hiệu giả mạo người nổi tiếng, tặng tiền ảo giả hoặc bẫy mã QR."},
}

func scrubPII(text string) string {
	if text == "" {
		return ""
	}
	s := reEmail.ReplaceAllString(text, "[EMAIL]")
	s = reURL.ReplaceAllString(s, "[URL]")
	s = reCard.ReplaceAllString(s, "${1}[CARD]")
	s = rePhone.ReplaceAllString(s, "[PHONE]")
	s = reOTP.ReplaceAllString(s, "${1}[OTP]")
	return reOTPPrefix.ReplaceAllString(s, "[OTP]${1}")
}

func safeAnchor(text string) string {
	if strings.HasPrefix(text, "[AD_REGION:") || strings.HasPrefix(text, "[QR_CODE]") {
		return ""
	}
	s := truncateRunes(strings.Join(strings.Fields(scrubPII(text)), " "), 48)
	if len([]rune(s)) < 3 {
		return ""
	}
	return s
}

var (
	trustedHostSuffixes = []string{
		"google.com", "github.com", "githubusercontent.com", "stackoverflow.com", "wikipedia.org",
		"microsoft.com", "apple.com", "paypal.com", "amazon.com", "netflix.com", "spotify.com",
		"shopee.vn", "lazada.vn", "tiki.vn", "thegioididong.com", "fptshop.com.vn",
		"vnexpress.net", "tuoitre.vn", "thanhnien.vn", "dantri.com.vn", "bbc.com", "reuters.com",
		"vietcombank.com.vn", "techcombank.com.vn", "bidv.com.vn", "mbbank.com.vn",
		"acb.com.vn", "vpbank.com.vn", "tpb.vn", "momo.vn", "zalopay.vn",
		"localhost", "127.0.0.1",
	}
	brandTokens = []string{
		"paypal", "vietcombank", "techcombank", "bidv", "mbbank", "vpbank",
		"momo", "zalopay", "vneid", "icloud", "microsoft", "appleid", "dhl", "usps", "vnpost",
	}
	phishHostTokens = []string{
		"verify", "login", "secure", "unlock", "suspend", "account", "xacminh", "baomat",
		"hoantien", "trungthuong", "nhanthuong", "capnhat",
	}
	reHostname = regexp.MustCompile(`^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$`)
	reIPv4Host = regexp.MustCompile(`^\d{1,3}(?:\.\d{1,3}){3}$`)
)

func normalizeHost(raw string) string {
	h := strings.ToLower(strings.TrimSpace(raw))
	h = strings.TrimSuffix(h, ".")
	if len(h) > 253 || !reHostname.MatchString(h) {
		return ""
	}
	return h
}

func isTrustedHost(host string) bool {
	if host == "" {
		return false
	}
	for _, suf := range trustedHostSuffixes {
		if host == suf || strings.HasSuffix(host, "."+suf) {
			return true
		}
	}
	return false
}

func isSuspiciousHost(host string) bool {
	if host == "" || isTrustedHost(host) {
		return false
	}
	if strings.Contains(host, "xn--") {
		return true
	}
	if reIPv4Host.MatchString(host) && !strings.HasPrefix(host, "127.") && !strings.HasPrefix(host, "192.168.") && !strings.HasPrefix(host, "10.") {
		return true
	}
	for _, brand := range brandTokens {
		if strings.Contains(host, brand) {
			return true
		}
	}
	if strings.Count(host, "-") >= 2 {
		for _, tok := range phishHostTokens {
			if strings.Contains(host, tok) {
				return true
			}
		}
	}
	return false
}

func applyDomainPrior(s CategoryScores, surface, pageHost string) CategoryScores {
	if pageHost == "" || surface == "chat" || surface == "email" || surface == "short_video" || surface == "ad" {
		return s
	}
	if isTrustedHost(pageHost) && s.Benign >= 0.40 {
		// This weak context cue must never suppress a potentially actionable model verdict.
		v := [5]float64{
			min(1.0, s.Benign+0.25),
			s.SocialEngineering * 0.40,
			s.ScamEmail * 0.30,
			s.ScamAd * 0.70,
			s.ScamVideo * 0.50,
		}
		return norm5(v)
	}
	if isSuspiciousHost(pageHost) && (1.0-s.Benign) >= 0.35 {
		v := [5]float64{
			s.Benign * 0.55,
			s.SocialEngineering * 1.25,
			s.ScamEmail*1.35 + 0.12,
			s.ScamAd,
			s.ScamVideo,
		}
		return norm5(v)
	}
	return s
}

func fuseScores(vision, text [5]float64, surface string, hasOCR bool) CategoryScores {
	if !hasOCR {
		// On webpages and short videos with zero readable text, dampen vision-only noise so
		// silent photos/stories never false-positive unless vision is near-certain.
		if surface == "webpage" || surface == "short_video" {
			v := norm5(vision)
			if 1.0-v.Benign < 0.93 {
				return norm5([5]float64{v.Benign + 0.35, v.SocialEngineering * 0.55, v.ScamEmail * 0.55, v.ScamAd * 0.55, v.ScamVideo * 0.55})
			}
			return v
		}
		return norm5(vision)
	}
	wV, wT := 0.20, 0.80
	switch surface {
	case "chat", "email":
		wV, wT = 0.20, 0.80
	case "webpage":
		wV, wT = 0.15, 0.85
	case "ad", "short_video":
		wV, wT = 0.45, 0.55
	}
	if surface == "webpage" && (1.0-cleanProb(text[0])) < 0.35 {
		wV, wT = 0.05, 0.95
	}
	var out [5]float64
	for i := range out {
		out[i] = wV*cleanProb(vision[i]) + wT*cleanProb(text[i])
	}
	return norm5(out)
}

func updateEMA(prev SessionState, frame CategoryScores, tsMs int64) CategoryScores {
	dtMs := tsMs - prev.LastFrameTsMs
	if !prev.HasLastDHash || dtMs > 15000 {
		return frame
	}
	alpha := clamp(1.0-math.Pow(0.45, clamp(float64(dtMs)/1000.0, 0.5, 4.0)), 0.35, 0.85)
	if r := 1.0 - frame.Benign; (r >= 0.90 || r < 0.25) && alpha < 0.80 {
		alpha = 0.80
	}
	f := [5]float64{frame.Benign, frame.SocialEngineering, frame.ScamEmail, frame.ScamAd, frame.ScamVideo}
	p := [5]float64{prev.EMAScores.Benign, prev.EMAScores.SocialEngineering, prev.EMAScores.ScamEmail, prev.EMAScores.ScamAd, prev.EMAScores.ScamVideo}
	var out [5]float64
	for i := range out {
		out[i] = alpha*f[i] + (1-alpha)*cleanProb(p[i])
	}
	return norm5(out)
}

func nextVerdict(risk float64, prev string) string {
	switch prev {
	case "malicious":
		if risk < 0.42 {
			return "safe"
		}
		if risk < 0.62 {
			return "suspicious"
		}
		return "malicious"
	case "suspicious":
		if risk >= 0.78 {
			return "malicious"
		}
		if risk < 0.45 {
			return "safe"
		}
		return "suspicious"
	default:
		if risk >= 0.78 {
			return "malicious"
		}
		if risk >= 0.64 {
			return "suspicious"
		}
		return "safe"
	}
}

func dominantCategory(verdict string, s CategoryScores) string {
	if verdict == "safe" {
		return "benign"
	}
	best, bestV := "social_engineering", s.SocialEngineering
	for _, c := range []struct {
		k string
		v float64
	}{{"scam_email", s.ScamEmail}, {"scam_video", s.ScamVideo}, {"scam_ad", s.ScamAd}} {
		if c.v > bestV {
			best, bestV = c.k, c.v
		}
	}
	return best
}

func mapAction(verdict, cat string, risk float64) (string, string, int) {
	if verdict == "suspicious" {
		if cat == "scam_ad" {
			return "badge_warn", "low", 6000
		}
		return "badge_warn", "medium", 6000
	}
	sev := "high"
	if risk >= 0.88 && cat != "scam_ad" {
		sev = "critical"
	}
	switch cat {
	case "social_engineering":
		if risk >= 0.88 {
			return "overlay_warning", sev, 15000
		}
		return "blur_region", sev, 15000
	case "scam_email":
		return "overlay_warning", sev, 20000
	case "scam_ad":
		return "blur_region", "high", 15000
	case "scam_video":
		return "block_interaction", sev, 10000
	default:
		return "blur_region", sev, 15000
	}
}

type boxRegion struct {
	bbox     [4]float64
	conf     float64
	anchor   string
	regionID string
}

func buildDirectives(verdict, domCat string, risk float64, blocks []OCRBlock, locale, surface string) ([]Directive, string) {
	if verdict == "safe" {
		return []Directive{}, "none"
	}
	action, severity, ttl := mapAction(verdict, domCat, risk)
	entry, ok := explanations[[2]string{domCat, verdict}]
	if !ok {
		entry = explanations[[2]string{"social_engineering", "suspicious"}]
	}
	reason, expl := entry[0], entry[1]
	if locale == "vi" {
		expl = entry[2]
	}
	grounded := slices.ContainsFunc(blocks, func(block OCRBlock) bool {
		return block.ScamScore >= 0.76 && safeAnchor(block.Text) != ""
	})
	if action == "badge_warn" && surface == "webpage" && risk < 0.76 && !grounded {
		return []Directive{}, "none"
	}

	var regs []boxRegion
	if len(blocks) == 0 {
		if surface == "webpage" && risk < 0.85 {
			return []Directive{}, "none"
		}
		regs = []boxRegion{{bbox: [4]float64{0.05, 0.05, 0.95, 0.95}, conf: risk}}
	} else {
		for _, b := range blocks {
			minScore := 0.76
			if b.RegionID != "" {
				minScore = 0.75
			}
			if b.ScamScore >= minScore {
				box := b.BBox
				if b.RegionID == "" {
					box = padBox(box, 0.004)
				}
				regs = append(regs, boxRegion{box, clamp(b.ScamScore, 0, 1), safeAnchor(b.Text), b.RegionID})
			}
		}
		if len(regs) == 0 {
			ranked := append([]OCRBlock(nil), blocks...)
			sort.SliceStable(ranked, func(i, j int) bool { return ranked[i].ScamScore > ranked[j].ScamScore })
			if ranked[0].ScamScore < 0.55 {
				if surface == "webpage" {
					return []Directive{}, "none"
				}
				action, ttl = "badge_warn", 6000
				regs = []boxRegion{{bbox: [4]float64{0.05, 0.05, 0.95, 0.95}, conf: risk}}
			} else if surface == "webpage" && ranked[0].ScamScore < 0.68 {
				return []Directive{}, "none"
			} else {
				u, anc, rid := ranked[0].BBox, safeAnchor(ranked[0].Text), ranked[0].RegionID
				if rid == "" && len(ranked) > 1 && ranked[1].RegionID == "" && ranked[1].ScamScore >= 0.55 && shouldMerge(u, ranked[1].BBox) {
					u = unionBox(u, ranked[1].BBox)
					if anc == "" {
						anc = safeAnchor(ranked[1].Text)
					}
				}
				if rid == "" {
					u = padBox(u, 0.004)
				}
				regs = []boxRegion{{u, max(ranked[0].ScamScore, risk), anc, rid}}
			}
		} else {
			sort.SliceStable(regs, func(i, j int) bool { return regs[i].conf > regs[j].conf })
			for merged := true; merged; {
				merged = false
				for i := 0; i < len(regs) && !merged; i++ {
					if regs[i].regionID != "" {
						continue
					}
					for j := i + 1; j < len(regs); j++ {
						if regs[j].regionID == "" && shouldMerge(regs[i].bbox, regs[j].bbox) {
							regs[i].bbox = unionBox(regs[i].bbox, regs[j].bbox)
							if regs[j].conf > regs[i].conf {
								regs[i].conf = regs[j].conf
								if regs[j].anchor != "" {
									regs[i].anchor = regs[j].anchor
								}
							} else if regs[i].anchor == "" {
								regs[i].anchor = regs[j].anchor
							}
							regs = append(regs[:j], regs[j+1:]...)
							merged = true
							break
						}
					}
				}
			}
			if len(regs) > 12 {
				regs = regs[:12]
			}
		}
	}

	dirs := make([]Directive, 0, len(regs))
	for _, r := range regs {
		var idBuf [8]byte
		_, _ = rand.Read(idBuf[:])
		dAct, dSev, dReason, dExpl, dAnchor := action, severity, reason, expl, r.anchor
		if strings.HasPrefix(r.regionID, "qr_") {
			dAct, dAnchor, dReason = "block_interaction", "", "QR_SCAM_BLOCKED"
			if r.conf >= 0.90 {
				dSev = "critical"
			} else {
				dSev = "high"
			}
			if locale == "vi" {
				dExpl = "Đã che mã QR đáng ngờ để tránh quét nhầm. Hãy xác minh kỹ trước khi hiện mã."
			} else {
				dExpl = "Suspicious QR code hidden to prevent accidental scanning. Verify before revealing."
			}
		}
		dirs = append(dirs, Directive{
			DirectiveID: "dir_" + hex.EncodeToString(idBuf[:]), Action: dAct, Severity: dSev,
			Category: domCat, Confidence: r.conf, BBox: r.bbox, RegionID: r.regionID, OCRTextAnchor: dAnchor,
			ReasonCode: dReason, HumanExplanation: dExpl, AllowOverride: true, TTLMs: ttl,
		})
	}
	return dirs, action
}

func buildScopedAdDirectives(blocks []OCRBlock, locale string) ([]Directive, float64) {
	var hits []OCRBlock
	for _, b := range blocks {
<<<<<<< HEAD
		if b.RegionID != "" && b.ScamScore >= 0.78 && safeAnchor(b.Text) != "" {
=======
		if b.RegionID == "" {
			continue
		}
		minSc := 0.75
		if strings.HasPrefix(b.RegionID, "qr_") {
			minSc = 0.72
		}
		if b.ScamScore >= minSc {
>>>>>>> ea2f7d0 (tune models)
			hits = append(hits, b)
		}
	}
	if len(hits) == 0 {
		return nil, 0
	}
	sort.SliceStable(hits, func(i, j int) bool { return hits[i].ScamScore > hits[j].ScamScore })
	if len(hits) > 12 {
		hits = hits[:12]
	}
	entry := explanations[[2]string{"scam_ad", "malicious"}]
	adReason, adExpl := entry[0], entry[1]
	if locale == "vi" {
		adExpl = entry[2]
	}
	dirs := make([]Directive, 0, len(hits))
	for _, b := range hits {
		var idBuf [8]byte
		_, _ = rand.Read(idBuf[:])
		isQR := strings.HasPrefix(b.RegionID, "qr_")
		cat := b.Category
		if cat == "" || cat == "benign" {
			if isQR {
				cat = "scam_video"
			} else {
				cat = "scam_ad"
			}
		}
		act, reason, expl, anc := "blur_region", adReason, adExpl, safeAnchor(b.Text)
		if isQR {
			act, reason, anc = "block_interaction", "QR_SCAM_BLOCKED", ""
			if locale == "vi" {
				expl = "Đã che mã QR đáng ngờ để tránh quét nhầm. Hãy xác minh kỹ trước khi hiện mã."
			} else {
				expl = "Suspicious QR code hidden to prevent accidental scanning. Verify before revealing."
			}
		}
		dirs = append(dirs, Directive{
			DirectiveID: "dir_" + hex.EncodeToString(idBuf[:]), Action: act, Severity: "high",
			Category: cat, Confidence: clamp(b.ScamScore, 0, 1), BBox: b.BBox, RegionID: b.RegionID,
			OCRTextAnchor: anc, ReasonCode: reason, HumanExplanation: expl,
			AllowOverride: true, TTLMs: 15000,
		})
	}
	return dirs, clamp(hits[0].ScamScore, 0, 1)
}

func evaluatePolicy(prev SessionState, inf InferResponse, meta FrameMetadata) (string, string, string, string, float64, CategoryScores, []Directive, []string) {
	fused := applyDomainPrior(fuseScores(inf.VisionProbs, inf.TextProbs, meta.SurfaceType, inf.HasOCRText), meta.SurfaceType, meta.PageHost)
	ema := updateEMA(prev, fused, meta.TimestampMs)
	risk := clamp(1.0-ema.Benign, 0, 1)
	sessionVerdict := nextVerdict(risk, prev.LastVerdict)
	verdict := sessionVerdict
	domCat := dominantCategory(verdict, ema)
	dirs, action := buildDirectives(verdict, domCat, risk, inf.OCRBlocks, meta.Locale, meta.SurfaceType)
	if verdict == "safe" {
		if adDirs, adRisk := buildScopedAdDirectives(inf.OCRBlocks, meta.Locale); len(adDirs) > 0 {
			// Emit targeted ad-slot / QR shields without polluting page-level EMA or sessionVerdict.
			dirs, action, domCat, risk = adDirs, adDirs[0].Action, adDirs[0].Category, adRisk
			if adRisk >= 0.80 {
				verdict = "malicious"
			} else {
				verdict = "suspicious"
			}
		}
	}
	excerpts := append([]string(nil), prev.RecentExcerpts...)
	if s := truncateRunes(strings.Join(strings.Fields(scrubPII(inf.OCRFullText)), " "), 160); s != "" {
		excerpts = append(excerpts, s)
	}
	if len(excerpts) > 3 {
		excerpts = append([]string(nil), excerpts[len(excerpts)-3:]...)
	}
	return verdict, sessionVerdict, action, domCat, risk, ema, dirs, excerpts
}

func padBox(b [4]float64, p float64) [4]float64 {
	return [4]float64{clamp(b[0]-p, 0, 1), clamp(b[1]-p, 0, 1), clamp(b[2]+p, 0, 1), clamp(b[3]+p, 0, 1)}
}

func unionBox(a, b [4]float64) [4]float64 {
	return [4]float64{min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])}
}

func shouldMerge(a, b [4]float64) bool {
	iw, ih := min(a[2], b[2])-max(a[0], b[0]), min(a[3], b[3])-max(a[1], b[1])
	if iw > 0 && ih > 0 {
		inter := iw * ih
		union := max(0, a[2]-a[0])*max(0, a[3]-a[1]) + max(0, b[2]-b[0])*max(0, b[3]-b[1]) - inter
		if union > 0 && inter/union >= 0.30 {
			return true
		}
	}
	minW := min(max(0, a[2]-a[0]), max(0, b[2]-b[0]))
	return minW > 0 && iw >= 0.30*minW && max(a[1], b[1])-min(a[3], b[3]) <= 0.02
}

func norm5(v [5]float64) CategoryScores {
	var sum float64
	for i := range v {
		v[i] = cleanProb(v[i])
		sum += v[i]
	}
	if sum <= 0 {
		return CategoryScores{Benign: 1}
	}
	return CategoryScores{v[0] / sum, v[1] / sum, v[2] / sum, v[3] / sum, v[4] / sum}
}

func cleanProb(v float64) float64 {
	if math.IsNaN(v) || math.IsInf(v, 0) || v < 0 {
		return 0
	}
	return v
}

func clamp(v, lo, hi float64) float64 {
	if math.IsNaN(v) || v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}

func truncateRunes(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return strings.TrimSpace(string(r[:n]))
}

// --- Persistent Multiplexed Sidecar WebSocket Client ---

type wsHeader struct {
	ID            string         `json:"id"`
	SurfaceType   string         `json:"surface_type"`
	HistoryText   string         `json:"history_text"`
	DOMBlocks     []DOMBlock     `json:"dom_blocks,omitempty"`
	VisualRegions []VisualRegion `json:"visual_regions,omitempty"`
}

type wsReply struct {
	Mode        string     `json:"mode"`
	ID          string     `json:"id"`
	OK          bool       `json:"ok"`
	Error       string     `json:"error,omitempty"`
	VisionProbs [5]float64 `json:"vision_probs"`
	TextProbs   [5]float64 `json:"text_probs"`
	HasOCRText  bool       `json:"has_ocr_text"`
	OCRFullText string     `json:"ocr_full_text"`
	OCRBlocks   []OCRBlock `json:"ocr_blocks"`
}

type inferOutcome struct {
	resp InferResponse
	err  error
}

type SidecarClient struct {
	wsURL                            string
	pingInterval, minBackoff, maxBck time.Duration
	stopCtx                          context.Context
	stopCancel                       context.CancelFunc
	loopDone                         chan struct{}
	closeOnce                        sync.Once
	connMu, writeMu, pendingMu       sync.Mutex
	conn                             *websocket.Conn
	pending                          map[string]chan inferOutcome
	reqSeq                           atomic.Uint64
	epoch                            uint64
}

func newSidecarClient(wsURL string, pingInterval, minBackoff, maxBackoff time.Duration) *SidecarClient {
	ctx, cancel := context.WithCancel(context.Background())
	c := &SidecarClient{
		wsURL: wsURL, pingInterval: pingInterval, minBackoff: minBackoff, maxBck: maxBackoff,
		stopCtx: ctx, stopCancel: cancel, loopDone: make(chan struct{}),
		pending: make(map[string]chan inferOutcome),
	}
	go c.runLoop()
	return c
}

// CacheScope associates gateway state with a single live inference connection.
func (c *SidecarClient) CacheScope() (uint64, bool) {
	c.connMu.Lock()
	defer c.connMu.Unlock()
	return c.epoch, c.conn != nil && c.stopCtx.Err() == nil
}

func (c *SidecarClient) Ready(_ context.Context) bool {
	if c.stopCtx.Err() != nil {
		return false
	}
	c.connMu.Lock()
	ok := c.conn != nil
	c.connMu.Unlock()
	return ok
}

func (c *SidecarClient) Infer(ctx context.Context, imageBytes []byte, surface, historyText string, domBlocks []DOMBlock, visualRegions []VisualRegion) (InferResponse, error) {
	if c.stopCtx.Err() != nil {
		return InferResponse{}, errSidecarClosed
	}
	c.connMu.Lock()
	conn := c.conn
	c.connMu.Unlock()
	if conn == nil {
		return InferResponse{}, errSidecarDown
	}

	id := "r" + strconv.FormatUint(c.reqSeq.Add(1), 16)
	hdr, err := json.Marshal(wsHeader{id, surface, historyText, domBlocks, visualRegions})
	if err != nil {
		return InferResponse{}, err
	}
	frame := make([]byte, 4+len(hdr)+len(imageBytes))
	binary.BigEndian.PutUint32(frame[:4], uint32(len(hdr)))
	copy(frame[4:], hdr)
	copy(frame[4+len(hdr):], imageBytes)

	ch := make(chan inferOutcome, 1)
	c.pendingMu.Lock()
	c.pending[id] = ch
	c.pendingMu.Unlock()
	defer func() {
		c.pendingMu.Lock()
		delete(c.pending, id)
		c.pendingMu.Unlock()
	}()

	dl := time.Now().Add(2 * time.Second)
	if ctxDL, ok := ctx.Deadline(); ok && ctxDL.Before(dl) {
		dl = ctxDL
	}
	c.writeMu.Lock()
	c.connMu.Lock()
	active := c.conn == conn
	c.connMu.Unlock()
	if !active {
		c.writeMu.Unlock()
		return InferResponse{}, errSidecarDown
	}
	_ = conn.SetWriteDeadline(dl)
	werr := conn.WriteMessage(websocket.BinaryMessage, frame)
	c.writeMu.Unlock()
	if werr != nil {
		_ = conn.Close()
		return InferResponse{}, fmt.Errorf("%w: %v", errSidecarDown, werr)
	}

	select {
	case out := <-ch:
		return out.resp, out.err
	case <-ctx.Done():
		return InferResponse{}, ctx.Err()
	case <-c.stopCtx.Done():
		return InferResponse{}, errSidecarClosed
	}
}

func (c *SidecarClient) Close() error {
	c.closeOnce.Do(func() {
		c.stopCancel()
		c.connMu.Lock()
		conn := c.conn
		c.conn = nil
		c.connMu.Unlock()
		if conn != nil {
			c.writeMu.Lock()
			_ = conn.WriteControl(websocket.CloseMessage,
				websocket.FormatCloseMessage(websocket.CloseNormalClosure, "shutdown"),
				time.Now().Add(200*time.Millisecond))
			c.writeMu.Unlock()
			_ = conn.Close()
		}
		c.failPending(errSidecarClosed)
	})
	<-c.loopDone
	return nil
}

func (c *SidecarClient) runLoop() {
	defer close(c.loopDone)
	backoff, dialer := c.minBackoff, websocket.Dialer{HandshakeTimeout: 2 * time.Second}
	for c.stopCtx.Err() == nil {
		conn, _, err := dialer.DialContext(c.stopCtx, c.wsURL, nil)
		if err != nil {
			if c.stopCtx.Err() != nil {
				return
			}
			slog.Warn("sidecar ws dial failed", "url", c.wsURL, "err", err.Error())
			if !sleepCtx(c.stopCtx, backoff) {
				return
			}
			backoff = min(backoff*2, c.maxBck)
			continue
		}
		backoff = c.minBackoff
		c.connMu.Lock()
		c.conn = conn
		c.epoch++
		c.connMu.Unlock()
		slog.Info("sidecar ws connected", "url", c.wsURL)

		done := make(chan struct{})
		go c.pingLoop(conn, done)
		c.readLoop(conn)
		close(done)

		c.connMu.Lock()
		if c.conn == conn {
			c.conn = nil
		}
		c.connMu.Unlock()
		_ = conn.Close()
		c.failPending(errSidecarDown)
		if !sleepCtx(c.stopCtx, backoff) {
			return
		}
		backoff = min(backoff*2, c.maxBck)
	}
}

func (c *SidecarClient) readLoop(conn *websocket.Conn) {
	pongWait := max(c.pingInterval*2+5*time.Second, 25*time.Second)
	_ = conn.SetReadDeadline(time.Now().Add(pongWait))
	conn.SetReadLimit(256 * 1024)
	conn.SetPongHandler(func(string) error { return conn.SetReadDeadline(time.Now().Add(pongWait)) })
	for {
		mt, payload, err := conn.ReadMessage()
		if err != nil {
			return
		}
		_ = conn.SetReadDeadline(time.Now().Add(pongWait))
		if mt != websocket.BinaryMessage && mt != websocket.TextMessage {
			continue
		}
		var rep wsReply
		if json.Unmarshal(payload, &rep) != nil || rep.ID == "" {
			continue
		}
		c.pendingMu.Lock()
		ch, ok := c.pending[rep.ID]
		delete(c.pending, rep.ID)
		c.pendingMu.Unlock()
		if !ok {
			continue
		}
		if !rep.OK || (rep.Mode != "model" && rep.Mode != "fixture") {
			ch <- inferOutcome{err: errors.New(rep.Error)}
			continue
		}
		ch <- inferOutcome{resp: InferResponse{rep.Mode, rep.VisionProbs, rep.TextProbs, rep.HasOCRText, rep.OCRFullText, rep.OCRBlocks}}
	}
}

func (c *SidecarClient) pingLoop(conn *websocket.Conn, done <-chan struct{}) {
	t := time.NewTicker(c.pingInterval)
	defer t.Stop()
	for {
		select {
		case <-done:
			return
		case <-c.stopCtx.Done():
			return
		case <-t.C:
			c.writeMu.Lock()
			err := conn.WriteControl(websocket.PingMessage, []byte("ping"), time.Now().Add(2*time.Second))
			c.writeMu.Unlock()
			if err != nil {
				_ = conn.Close()
				return
			}
		}
	}
}

func (c *SidecarClient) failPending(err error) {
	c.pendingMu.Lock()
	for id, ch := range c.pending {
		delete(c.pending, id)
		select {
		case ch <- inferOutcome{err: err}:
		default:
		}
	}
	c.pendingMu.Unlock()
}

func sleepCtx(ctx context.Context, d time.Duration) bool {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-t.C:
		return true
	}
}

// --- HTTP Gateway ---

type gateway struct {
	cfg           Config
	store         *SessionStore
	infer         InferClient
	sem           chan struct{}
	totalReqs     atomic.Int64
	totalLatMicro atomic.Int64
}

func newRouter(cfg Config, store *SessionStore, infer InferClient) http.Handler {
	cfg = cfg.normalized()
	g := &gateway{cfg: cfg, store: store, infer: infer, sem: make(chan struct{}, cfg.MaxConcurrent)}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", g.handleHealthz)
	mux.HandleFunc("POST /v1/analyze", g.handleAnalyze)
	mux.HandleFunc("OPTIONS /v1/analyze", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(204) })
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type, X-Request-Id")
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		mux.ServeHTTP(w, r)
	})
}

func (g *gateway) handleHealthz(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("X-Request-Id", resolveReqID(r))
	inFlight, maxConc := len(g.sem), cap(g.sem)
	loadRatio, avgMs := 0.0, 0.0
	if maxConc > 0 {
		loadRatio = float64(inFlight) / float64(maxConc)
	}
	if n := g.totalReqs.Load(); n > 0 {
		avgMs = float64(g.totalLatMicro.Load()) / float64(n) / 1000.0
	}
	ready := g.infer != nil && g.infer.Ready(r.Context())
	status, code := "ok", 200
	if !ready {
		status, code = "degraded", 503
	}
	writeJSON(w, code, map[string]any{
		"status": status, "sidecar_ready": ready, "in_flight": inFlight,
		"max_concurrent": maxConc, "load_ratio": loadRatio, "avg_latency_ms": avgMs,
	})
}

func (g *gateway) handleAnalyze(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	reqID := resolveReqID(r)
	w.Header().Set("X-Request-Id", reqID)

	if g.cfg.GatewaySecret != "" && !verifyGatewayToken(r.Header.Get("Authorization"), g.cfg.GatewaySecret, time.Now().Unix()) {
		writeErr(w, 401, "UNAUTHORIZED", "invalid or expired gateway token", reqID)
		return
	}
	select {
	case g.sem <- struct{}{}:
		defer func() {
			<-g.sem
			g.totalReqs.Add(1)
			g.totalLatMicro.Add(time.Since(start).Microseconds())
		}()
	default:
		w.Header().Set("Retry-After", "1")
		writeErr(w, 503, "OVERLOADED", "concurrency limit reached", reqID)
		return
	}

	r.Body = http.MaxBytesReader(w, r.Body, int64(g.cfg.MaxImageBytes)+64*1024)
	mr, err := r.MultipartReader()
	if err != nil {
		writeErr(w, 422, "INVALID_METADATA", "expected multipart/form-data", reqID)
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
				writeErr(w, 413, "PAYLOAD_TOO_LARGE", "payload too large", reqID)
			} else {
				writeErr(w, 422, "INVALID_METADATA", "malformed multipart", reqID)
			}
			return
		}
		switch part.FormName() {
		case "image":
			data, rerr := readLimited(part, g.cfg.MaxImageBytes)
			_ = part.Close()
			if rerr != nil {
				var maxErr *http.MaxBytesError
				if errors.Is(rerr, errPayloadTooLarge) || errors.As(rerr, &maxErr) {
					writeErr(w, 413, "PAYLOAD_TOO_LARGE", "image too large", reqID)
				} else {
					writeErr(w, 400, "INVALID_IMAGE", "failed to read image", reqID)
				}
				return
			}
			if imgBytes != nil {
				writeErr(w, 422, "INVALID_METADATA", "duplicate image part", reqID)
				return
			}
			imgBytes = data
		case "metadata":
			data, rerr := readLimited(part, 64*1024)
			_ = part.Close()
			if rerr != nil {
				writeErr(w, 422, "INVALID_METADATA", "metadata too large", reqID)
				return
			}
			if metaRaw != nil {
				writeErr(w, 422, "INVALID_METADATA", "duplicate metadata part", reqID)
				return
			}
			metaRaw = data
		default:
			writeErr(w, 422, "INVALID_METADATA", "unexpected multipart part", reqID)
			return
		}
	}

	meta, err := parseMetadata(metaRaw, time.Now().UnixMilli())
	if err != nil {
		writeErr(w, 422, "INVALID_METADATA", err.Error(), reqID)
		return
	}
	var dhash uint64
	hasText := slices.ContainsFunc(meta.DOMBlocks, func(block DOMBlock) bool {
		return strings.TrimSpace(block.Text) != ""
	})
	textOnly := imgBytes == nil && hasText
	if !textOnly {
		dhash, err = validateAndHash(imgBytes, g.cfg.MaxImageBytes)
	}
	if err != nil {
		switch {
		case errors.Is(err, errPayloadTooLarge):
			writeErr(w, 413, "PAYLOAD_TOO_LARGE", err.Error(), reqID)
		case errors.Is(err, errUnsupportedMedia):
			writeErr(w, 415, "UNSUPPORTED_MEDIA_TYPE", err.Error(), reqID)
		default:
			writeErr(w, 400, "INVALID_IMAGE", err.Error(), reqID)
		}
		return
	}

	domHash := computeDOMHash(meta.DOMBlocks, meta.VisualRegions)
	epoch, connected := uint64(0), true
	if scoped, ok := g.infer.(interface{ CacheScope() (uint64, bool) }); ok {
		epoch, connected = scoped.CacheScope()
	}
	key := sha256.Sum256([]byte(r.Header.Get("Authorization") + "|" + meta.SessionID + "|" + meta.Locale + "|" + meta.PageHost + "|" + strconv.FormatUint(epoch, 10)))
	storeID := hex.EncodeToString(key[:])
	exact := sha256.Sum256(imgBytes)
	prev, hasPrev := g.store.Get(storeID, meta.TabID)
	if prev.ExactDigest != exact || prev.LastDOMHash != domHash || prev.LastSurface != meta.SurfaceType {
		prev = SessionState{}
		hasPrev = false
	}
	if connected && hasPrev && isDedupHit(prev, dhash, domHash, meta.TimestampMs, meta.SurfaceType, g.cfg.DedupHammingMax, g.cfg.DedupMaxAgeMs) {
		imgBytes = nil
		prev.LastFrameSeq, prev.LastFrameTsMs = meta.FrameSeq, meta.TimestampMs
		g.store.Put(storeID, meta.TabID, prev)
		result := prev.LastResult
		result.RequestID, result.FrameSeq, result.DedupHit, result.LatencyMs = reqID, meta.FrameSeq, true, elapsedMs(start)
		result.Directives = nonNilDirectives(result.Directives)
		writeJSON(w, 200, result)
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), g.cfg.InferenceTimeout)
	defer cancel()
	inf, err := g.infer.Infer(ctx, imgBytes, meta.SurfaceType, truncateRunes(strings.Join(prev.RecentExcerpts, " | "), 500), meta.DOMBlocks, meta.VisualRegions)
	imgBytes = nil
	if err != nil {
		switch {
		case errors.Is(err, context.DeadlineExceeded) || errors.Is(ctx.Err(), context.DeadlineExceeded):
			writeErr(w, 504, "INFERENCE_TIMEOUT", "inference timed out", reqID)
		case errors.Is(err, errSidecarDown) || errors.Is(err, errSidecarClosed):
			w.Header().Set("Retry-After", "1")
			writeErr(w, 503, "OVERLOADED", "inference sidecar unavailable", reqID)
		default:
			slog.Error("sidecar infer failed", "request_id", reqID)
			writeErr(w, 500, "INTERNAL_ERROR", "inference failed", reqID)
		}
		return
	}

	verdict, sessionVerdict, action, domCat, risk, ema, dirs, excerpts := evaluatePolicy(prev, inf, meta)
	flagged := verdict == "malicious" || verdict == "suspicious"
	grounded := slices.ContainsFunc(dirs, func(dir Directive) bool { return dir.OCRTextAnchor != "" })
	scoped := slices.ContainsFunc(dirs, func(dir Directive) bool {
		return dir.RegionID != "" && dir.OCRTextAnchor != ""
	})
	usable := inf.HasOCRText && len([]rune(strings.TrimSpace(inf.OCRFullText))) >= 8
	if (flagged && !grounded) || (!usable && !scoped) {
		verdict, sessionVerdict, action, domCat, dirs = "unknown", "unknown", "verify", "undetermined", nil
	}
	result := AnalyzeResponse{
		inf.Mode, reqID, meta.SessionID, meta.TabID, meta.FrameSeq, verdict, action, domCat, risk,
		ema, nonNilDirectives(dirs), false, elapsedMs(start),
	}
	g.store.Put(storeID, meta.TabID, SessionState{
		ExactDigest: exact, LastFrameSeq: meta.FrameSeq, LastFrameTsMs: meta.TimestampMs,
		LastDHash: dhash, LastDOMHash: domHash, HasLastDHash: true, LastSurface: meta.SurfaceType,
		LastVerdict: sessionVerdict, EMAScores: ema, RecentExcerpts: excerpts, LastResult: result,
	})
	writeJSON(w, 200, result)
}

func parseMetadata(raw []byte, nowMs int64) (FrameMetadata, error) {
	if len(raw) == 0 {
		return FrameMetadata{}, errors.New("missing metadata")
	}
	var m FrameMetadata
	if json.Unmarshal(raw, &m) != nil {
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
	if m.PageHost != "" {
		m.PageHost = normalizeHost(m.PageHost)
		if m.PageHost == "" {
			return FrameMetadata{}, errors.New("invalid page_host")
		}
	}
	if len(m.DOMBlocks) > 24 {
		return FrameMetadata{}, errors.New("too many text blocks")
	}
	for i := range m.DOMBlocks {
		m.DOMBlocks[i].Text = truncateRunes(strings.TrimSpace(scrubPII(m.DOMBlocks[i].Text)), 300)
	}
	if len(m.VisualRegions) > 16 {
		m.VisualRegions = m.VisualRegions[:16]
	}
	for i := range m.VisualRegions {
		m.VisualRegions[i].ID = truncateRunes(strings.TrimSpace(m.VisualRegions[i].ID), 24)
		m.VisualRegions[i].Kind = truncateRunes(strings.TrimSpace(m.VisualRegions[i].Kind), 24)
		m.VisualRegions[i].Hint = "" // Client hints are not observed OCR evidence.
	}
	return m, nil
}

func verifyGatewayToken(authHeader, secret string, nowUnix int64) bool {
	if !strings.HasPrefix(authHeader, "Bearer ") {
		return false
	}
	tok := strings.TrimSpace(authHeader[7:])
	payloadB64, sigHex, ok := strings.Cut(tok, ".")
	if !ok || payloadB64 == "" || sigHex == "" {
		return false
	}
	gotSig, err := hex.DecodeString(sigHex)
	if err != nil {
		return false
	}
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(payloadB64))
	if !hmac.Equal(gotSig, mac.Sum(nil)) {
		return false
	}
	raw, err := base64.RawURLEncoding.DecodeString(payloadB64)
	if err != nil {
		return false
	}
	var claims struct {
		Sub string `json:"sub"`
		Exp int64  `json:"exp"`
	}
	return json.Unmarshal(raw, &claims) == nil && claims.Sub != "" && claims.Exp > nowUnix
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
	writeJSON(w, status, map[string]any{"error": map[string]string{"code": code, "message": msg, "request_id": reqID}})
}

func nonNilDirectives(d []Directive) []Directive {
	if d == nil {
		return []Directive{}
	}
	return d
}

func elapsedMs(start time.Time) float64 { return float64(time.Since(start).Microseconds()) / 1000.0 }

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
	if len(os.Getenv("GATEWAY_SECRET")) < 24 {
		slog.Error("set GATEWAY_SECRET to at least 24 random characters")
		os.Exit(1)
	}
	wsURL := envStr("SIDECAR_WS_URL", "ws://127.0.0.1:8090/ws/infer")
	store := newSessionStore(defaultSessionCap, time.Duration(envInt("SESSION_TTL_SEC", 120))*time.Second, time.Now)
	sidecar := newSidecarClient(wsURL, 10*time.Second, 200*time.Millisecond, 2*time.Second)
	srv := &http.Server{
		Addr: envStr("BIND_HOST", "127.0.0.1") + ":" + envStr("PORT", "8080"),
		Handler: newRouter(Config{
			MaxImageBytes:    envInt("MAX_IMAGE_BYTES", defaultMaxImageBytes),
			MaxConcurrent:    envInt("MAX_CONCURRENT", defaultMaxConcurrent),
			InferenceTimeout: time.Duration(envInt("INFERENCE_TIMEOUT_MS", 5000)) * time.Millisecond,
			DedupHammingMax:  envInt("DEDUP_HAMMING_MAX", defaultDedupHammingMax),
			DedupMaxAgeMs:    int64(envInt("DEDUP_MAX_AGE_MS", 5000)),
			GatewaySecret:    os.Getenv("GATEWAY_SECRET"),
		}, store, sidecar),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       20 * time.Second, WriteTimeout: 25 * time.Second, IdleTimeout: 60 * time.Second,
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
