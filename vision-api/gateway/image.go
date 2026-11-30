package main

import (
	"bytes"
	"container/list"
	"errors"
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"math/bits"
	"sync"
	"time"

	_ "golang.org/x/image/webp"
)

var (
	errPayloadTooLarge  = errors.New("image payload too large")
	errUnsupportedMedia = errors.New("unsupported media type")
	errInvalidImage     = errors.New("invalid image")
	pngMagic            = []byte{0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A}
)

func detectFormat(raw []byte) (string, error) {
	if len(raw) >= 12 && string(raw[0:4]) == "RIFF" && string(raw[8:12]) == "WEBP" {
		return "webp", nil
	}
	if len(raw) >= 3 && raw[0] == 0xFF && raw[1] == 0xD8 && raw[2] == 0xFF {
		return "jpeg", nil
	}
	if len(raw) >= 8 && bytes.Equal(raw[:8], pngMagic) {
		return "png", nil
	}
	return "", errUnsupportedMedia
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
	return computeDHash(decoded), nil
}

func computeDHash(src image.Image) uint64 {
	b := src.Bounds()
	w, h := b.Dx(), b.Dy()
	var gray [8][9]uint8
	for r := 0; r < 8; r++ {
		y0, y1 := b.Min.Y+(r*h)/8, max(b.Min.Y+((r+1)*h)/8, b.Min.Y+(r*h)/8+1)
		for c := 0; c < 9; c++ {
			x0, x1 := b.Min.X+(c*w)/9, max(b.Min.X+((c+1)*w)/9, b.Min.X+(c*w)/9+1)
			var sum, cnt uint64
			for y := y0; y < y1; y++ {
				for x := x0; x < x1; x++ {
					r16, g16, b16, _ := src.At(x, y).RGBA()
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
	return hash
}

func isDedupHit(s SessionState, dhash uint64, tsMs int64, surface string, maxHamming int, maxAgeMs int64) bool {
	if !s.HasLastDHash || s.LastSurface != surface {
		return false
	}
	age := tsMs - s.LastFrameTsMs
	return age >= 0 && age <= maxAgeMs && bits.OnesCount64(dhash^s.LastDHash) <= maxHamming
}

// SessionState tracks sequential frame EMA, dedup dHash, and scrubbed OCR history.
type SessionState struct {
	LastFrameSeq   int
	LastFrameTsMs  int64
	LastDHash      uint64
	HasLastDHash   bool
	LastSurface    string
	LastVerdict    string
	EMAScores      CategoryScores
	RecentExcerpts []string
	LastDirectives []Directive
}

type sessionEntry struct {
	key       string
	state     SessionState
	expiresAt time.Time
}

// SessionStore is a bounded concurrency-safe LRU + TTL in-memory store.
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
	exp := s.now().Add(s.ttl)
	cloned := cloneSession(state)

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
	if src.LastDirectives != nil {
		dst.LastDirectives = append([]Directive(nil), src.LastDirectives...)
	}
	return dst
}
