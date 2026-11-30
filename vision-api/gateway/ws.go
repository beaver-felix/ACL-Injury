package main

import (
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strconv"
	"sync"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
)

var (
	errSidecarDown   = errors.New("sidecar websocket disconnected")
	errSidecarClosed = errors.New("sidecar client closed")
)

type wsHeader struct {
	ID          string `json:"id"`
	SurfaceType string `json:"surface_type"`
	HistoryText string `json:"history_text"`
}

type wsReply struct {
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

// SidecarClient keeps a persistent multiplexed WebSocket to inference /ws/infer.
type SidecarClient struct {
	wsURL        string
	pingInterval time.Duration
	minBackoff   time.Duration
	maxBackoff   time.Duration

	stopCtx    context.Context
	stopCancel context.CancelFunc
	loopDone   chan struct{}
	closeOnce  sync.Once

	connMu    sync.Mutex
	writeMu   sync.Mutex
	conn      *websocket.Conn
	connected bool

	pendingMu sync.Mutex
	pending   map[string]chan inferOutcome
	reqSeq    atomic.Uint64
}

func newSidecarClient(wsURL string, pingInterval, minBackoff, maxBackoff time.Duration) *SidecarClient {
	stopCtx, stopCancel := context.WithCancel(context.Background())
	c := &SidecarClient{
		wsURL:        wsURL,
		pingInterval: pingInterval,
		minBackoff:   minBackoff,
		maxBackoff:   maxBackoff,
		stopCtx:      stopCtx,
		stopCancel:   stopCancel,
		loopDone:     make(chan struct{}),
		pending:      make(map[string]chan inferOutcome),
	}
	go c.runLoop()
	return c
}

func (c *SidecarClient) Ready(_ context.Context) bool {
	if c.stopCtx.Err() != nil {
		return false
	}
	c.connMu.Lock()
	ok := c.connected && c.conn != nil
	c.connMu.Unlock()
	return ok
}

func (c *SidecarClient) Infer(ctx context.Context, imageBytes []byte, surface, historyText string) (InferResponse, error) {
	if c.stopCtx.Err() != nil {
		return InferResponse{}, errSidecarClosed
	}
	c.connMu.Lock()
	conn, connected := c.conn, c.connected
	c.connMu.Unlock()
	if !connected || conn == nil {
		return InferResponse{}, errSidecarDown
	}

	id := "r" + strconv.FormatUint(c.reqSeq.Add(1), 16)
	hdr, err := json.Marshal(wsHeader{ID: id, SurfaceType: surface, HistoryText: historyText})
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
	stillActive := c.conn == conn && c.connected
	c.connMu.Unlock()
	if !stillActive {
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
		c.conn, c.connected = nil, false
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
	backoff := c.minBackoff
	dialer := websocket.Dialer{HandshakeTimeout: 2 * time.Second}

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
			backoff = min(backoff*2, c.maxBackoff)
			continue
		}

		backoff = c.minBackoff
		c.connMu.Lock()
		c.conn, c.connected = conn, true
		c.connMu.Unlock()
		slog.Info("sidecar ws connected", "url", c.wsURL)

		done := make(chan struct{})
		go c.pingLoop(conn, done)
		c.readLoop(conn)
		close(done)

		c.connMu.Lock()
		if c.conn == conn {
			c.conn, c.connected = nil, false
		}
		c.connMu.Unlock()
		_ = conn.Close()
		c.failPending(errSidecarDown)

		if !sleepCtx(c.stopCtx, backoff) {
			return
		}
		backoff = min(backoff*2, c.maxBackoff)
	}
}

func (c *SidecarClient) readLoop(conn *websocket.Conn) {
	pongWait := max(c.pingInterval*2+5*time.Second, 25*time.Second)
	_ = conn.SetReadDeadline(time.Now().Add(pongWait))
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
		if ok {
			delete(c.pending, rep.ID)
		}
		c.pendingMu.Unlock()
		if !ok {
			continue
		}
		if !rep.OK {
			ch <- inferOutcome{err: errors.New(rep.Error)}
			continue
		}
		ch <- inferOutcome{resp: InferResponse{
			VisionProbs: rep.VisionProbs, TextProbs: rep.TextProbs,
			HasOCRText: rep.HasOCRText, OCRFullText: rep.OCRFullText, OCRBlocks: rep.OCRBlocks,
		}}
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
