package main

import (
	"crypto/rand"
	"encoding/hex"
	"math"
	"regexp"
	"sort"
	"strings"
)

var (
	reEmail     = regexp.MustCompile(`(?i)[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}`)
	reURL       = regexp.MustCompile(`(?i)https?://\S+`)
	reCard      = regexp.MustCompile(`(^|[^+\d])(\d{12,19}|\d{4}(?:[- ]\d{4}){2,3}(?:[- ]\d{1,3})?)\b`)
	rePhone     = regexp.MustCompile(`(?:\+\d{1,3}[ .\-]?(?:\d[ .\-]?){7,11}\d|\b0[35789](?:[ .\-]?\d){8}|\b\d{9,12})\b`)
	reOTP       = regexp.MustCompile(`(?i)((?:^|[^\p{L}\p{N}])(?:otp|code|mã|pin|verify|xác\s+nhận)(?:[^\p{L}\p{N}][^\d\n,.;!?]{0,20}?|))\d{4,8}\b`)
	reOTPPrefix = regexp.MustCompile(`(?i)\b\d{4,8}(\s+(?:is(?:\s+your)?|là)\s+(?:otp|code|mã|pin|verify|xác\s+nhận)(?:$|[^\p{L}\p{N}]))`)
)

var explanations = map[[2]string][3]string{
	{"social_engineering", "suspicious"}: {
		"SOCIAL_SUSPICIOUS",
		"Possible social engineering cues detected. Verify sender before sharing codes or money.",
		"Phát hiện dấu hiệu nghi ngờ lừa đảo. Hãy xác minh người gửi trước khi chia sẻ mã hoặc chuyển tiền.",
	},
	{"social_engineering", "malicious"}: {
		"SOCIAL_URGENT_MONEY_TRANSFER",
		"High scam risk: resembles impersonation, OTP theft, or urgent money transfer scam. Verify via another channel.",
		"Nguy cơ lừa đảo cao: dấu hiệu giả mạo, đánh cắp mã OTP hoặc yêu cầu chuyển tiền khẩn cấp. Hãy xác minh qua kênh khác.",
	},
	{"scam_email", "suspicious"}: {
		"EMAIL_SUSPICIOUS",
		"Email shows common phishing patterns. Check sender and links carefully.",
		"Email có dấu hiệu thường gặp của thư lừa đảo. Hãy kiểm tra kỹ người gửi và liên kết.",
	},
	{"scam_email", "malicious"}: {
		"EMAIL_PHISHING_HARVEST",
		"High phishing risk: email appears designed to steal credentials or trigger fraudulent payment.",
		"Nguy cơ lừa đảo cao: email có dấu hiệu đánh cắp thông tin đăng nhập hoặc thanh toán giả mạo.",
	},
	{"scam_ad", "suspicious"}: {
		"AD_SUSPICIOUS",
		"Ad contains unusually urgent or unrealistic claims. Proceed with caution.",
		"Quảng cáo có nội dung thúc giục hoặc ưu đãi bất thường. Hãy cẩn trọng.",
	},
	{"scam_ad", "malicious"}: {
		"AD_FRAUDULENT_BAIT",
		"Likely scam ad blocked: matches fraudulent giveaways, fake investments, or click-bait.",
		"Đã chặn quảng cáo lừa đảo: khớp mẫu tặng quà giả, đầu tư lừa đảo hoặc bẫy nhấp chuột.",
	},
	{"scam_video", "suspicious"}: {
		"VIDEO_SUSPICIOUS",
		"Video shows suspicious promotional claims or overlays. Avoid scanning unknown QR codes.",
		"Video có nội dung hoặc lớp phủ đáng ngờ. Tránh quét mã QR lạ hoặc chuyển tiền.",
	},
	{"scam_video", "malicious"}: {
		"VIDEO_IMPERSONATION_SCAM",
		"Interaction blocked: video matches impersonated endorsements, fake crypto giveaways, or QR bait.",
		"Đã chặn tương tác: video có dấu hiệu giả mạo người nổi tiếng, tặng tiền ảo giả hoặc bẫy mã QR.",
	},
}

func lookupExplanation(cat, verdict, locale string) (string, string) {
	entry, ok := explanations[[2]string{cat, verdict}]
	if !ok {
		entry = explanations[[2]string{"social_engineering", "suspicious"}]
	}
	if locale == "vi" {
		return entry[0], entry[2]
	}
	return entry[0], entry[1]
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
	s := strings.Join(strings.Fields(scrubPII(text)), " ")
	r := []rune(s)
	if len(r) < 3 {
		return ""
	}
	if len(r) > 48 {
		s = strings.TrimSpace(string(r[:48]))
		if len([]rune(s)) < 3 {
			return ""
		}
	}
	return s
}

func fuseScores(vision, text [5]float64, surface string, hasOCR bool) CategoryScores {
	if !hasOCR {
		return norm5(vision)
	}
	wV, wT := 0.40, 0.60
	switch surface {
	case "chat", "email":
		wV, wT = 0.25, 0.75
	case "ad", "short_video":
		wV, wT = 0.55, 0.45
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
	dtSec := clamp(float64(dtMs)/1000.0, 0.5, 4.0)
	alpha := clamp(1.0-math.Pow(0.45, dtSec), 0.35, 0.85)
	if 1.0-frame.Benign >= 0.90 && alpha < 0.80 {
		alpha = 0.80
	}
	f, p := toArr(frame), toArr(prev.EMAScores)
	var out [5]float64
	for i := range out {
		out[i] = alpha*f[i] + (1-alpha)*cleanProb(p[i])
	}
	return norm5(out)
}

func nextVerdict(risk float64, prev string) string {
	switch prev {
	case "malicious":
		if risk < 0.32 {
			return "safe"
		}
		if risk < 0.58 {
			return "suspicious"
		}
		return "malicious"
	case "suspicious":
		if risk >= 0.72 {
			return "malicious"
		}
		if risk < 0.32 {
			return "safe"
		}
		return "suspicious"
	default:
		if risk >= 0.72 {
			return "malicious"
		}
		if risk >= 0.45 {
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
		name string
		v    float64
	}{{"scam_email", s.ScamEmail}, {"scam_video", s.ScamVideo}, {"scam_ad", s.ScamAd}} {
		if c.v > bestV {
			best, bestV = c.name, c.v
		}
	}
	return best
}

func mapAction(verdict, cat string, risk float64) (string, string, int) {
	if verdict == "suspicious" {
		if cat == "scam_ad" {
			return "badge_warn", "low", 10000
		}
		return "badge_warn", "medium", 10000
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
	bbox   [4]float64
	conf   float64
	anchor string
}

func buildDirectives(verdict, domCat string, risk float64, blocks []OCRBlock, locale string) ([]Directive, string) {
	if verdict == "safe" {
		return []Directive{}, "none"
	}
	action, severity, ttl := mapAction(verdict, domCat, risk)
	reason, expl := lookupExplanation(domCat, verdict, locale)

	var regs []boxRegion
	if len(blocks) == 0 {
		regs = []boxRegion{{bbox: [4]float64{0.05, 0.05, 0.95, 0.95}, conf: risk}}
	} else {
		for _, b := range blocks {
			if b.ScamScore >= 0.45 {
				regs = append(regs, boxRegion{bbox: padBox(b.BBox, 0.015), conf: clamp(b.ScamScore, 0, 1), anchor: safeAnchor(b.Text)})
			}
		}
		if len(regs) == 0 {
			ranked := append([]OCRBlock(nil), blocks...)
			sort.SliceStable(ranked, func(i, j int) bool { return ranked[i].ScamScore > ranked[j].ScamScore })
			u := ranked[0].BBox
			anc := safeAnchor(ranked[0].Text)
			if len(ranked) > 1 {
				u = unionBox(u, ranked[1].BBox)
				if anc == "" {
					anc = safeAnchor(ranked[1].Text)
				}
			}
			regs = []boxRegion{{bbox: padBox(u, 0.015), conf: max(ranked[0].ScamScore, risk), anchor: anc}}
		} else {
			sort.SliceStable(regs, func(i, j int) bool { return regs[i].conf > regs[j].conf })
			for merged := true; merged; {
				merged = false
				for i := 0; i < len(regs) && !merged; i++ {
					for j := i + 1; j < len(regs); j++ {
						if shouldMerge(regs[i].bbox, regs[j].bbox) {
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
			if len(regs) > 4 {
				regs = regs[:4]
			}
		}
	}

	dirs := make([]Directive, 0, len(regs))
	for _, r := range regs {
		var idBuf [8]byte
		_, _ = rand.Read(idBuf[:])
		dirs = append(dirs, Directive{
			DirectiveID: "dir_" + hex.EncodeToString(idBuf[:]), Action: action, Severity: severity,
			Category: domCat, Confidence: r.conf, BBox: r.bbox, OCRTextAnchor: r.anchor,
			ReasonCode: reason, HumanExplanation: expl, AllowOverride: true, TTLMs: ttl,
		})
	}
	return dirs, action
}

func updateExcerpts(prev []string, fullText string) []string {
	out := append([]string(nil), prev...)
	if s := truncateRunes(strings.Join(strings.Fields(scrubPII(fullText)), " "), 160); s != "" {
		out = append(out, s)
	}
	if len(out) > 3 {
		out = append([]string(nil), out[len(out)-3:]...)
	}
	return out
}

func evaluatePolicy(prev SessionState, inf InferResponse, meta FrameMetadata) (string, string, string, float64, CategoryScores, []Directive, []string) {
	frame := fuseScores(inf.VisionProbs, inf.TextProbs, meta.SurfaceType, inf.HasOCRText)
	ema := updateEMA(prev, frame, meta.TimestampMs)
	risk := clamp(1.0-ema.Benign, 0, 1)
	verdict := nextVerdict(risk, prev.LastVerdict)
	domCat := dominantCategory(verdict, ema)
	dirs, action := buildDirectives(verdict, domCat, risk, inf.OCRBlocks, meta.Locale)
	excerpts := updateExcerpts(prev.RecentExcerpts, inf.OCRFullText)
	return verdict, action, domCat, risk, ema, dirs, excerpts
}

func padBox(b [4]float64, pad float64) [4]float64 {
	return [4]float64{clamp(b[0]-pad, 0, 1), clamp(b[1]-pad, 0, 1), clamp(b[2]+pad, 0, 1), clamp(b[3]+pad, 0, 1)}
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
	return min(a[2], b[2]) > max(a[0], b[0]) && max(a[1], b[1])-min(a[3], b[3]) <= 0.02
}

func toArr(s CategoryScores) [5]float64 {
	return [5]float64{s.Benign, s.SocialEngineering, s.ScamEmail, s.ScamAd, s.ScamVideo}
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
