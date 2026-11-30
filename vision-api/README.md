# antiscam (`vision-api`)

A lightweight, low-latency anti-scam vision and OCR backend for real-time browser protection.

A Chrome extension (built separately) periodically sends viewport screenshots to this API. `antiscam` checks each frame for social engineering messages, phishing emails, scam ads, and scam videos, then returns safe, declarative blocking instructions (blur region, warning overlay, or click shield in English or Vietnamese) without sending raw JavaScript or saving screenshots to disk.

---

## How It Works

```text
Browser Extension ──HTTP──▶ Go Gateway (:8080) ──WebSocket──▶ Python ONNX Sidecar (:8090)
                            • Validation & dHash dedup         • RapidOCR (multilingual)
                            • Session EMA & hysteresis         • Vision ONNX classifier
                            • Box merging & MV3 directives     • Multilingual Text ONNX
```

- **Go Gateway (`gateway/`)** handles HTTP traffic, validates images, skips near-duplicate frames with 64-bit `dHash` in `< 20 ms`, tracks in-memory session history, fuses scores over time, scrubs PII, and builds localized blocking directives.
- **Python ONNX Sidecar (`inference/`)** runs ONNX Runtime (CPU or CUDA) over a persistent multiplexed WebSocket. For each fresh frame, it runs OCR and the vision model in parallel, scores the text with recent history, and localizes risky text blocks in one batched pass.

---

## Quickstart

Everything is automated through [`deploy.sh`](deploy.sh):

```bash
./deploy.sh          # Run locally (auto-generates offline test ONNX models if models/ is empty)
./deploy.sh docker   # Build and run with Docker Compose
./deploy.sh down     # Stop Docker Compose containers
./deploy.sh test     # Run all Go and Python checks
```

To use real weights instead of the generated test bundle, place `vision_scam.onnx`, `text_scam.onnx`, and `tokenizer.json` in `models/` and run `OCR_BACKEND=rapidocr ./deploy.sh`.

**Try a request once running:**

```bash
curl -s http://127.0.0.1:8080/healthz
# {"sidecar_ready":true,"status":"ok"}

curl -s -X POST http://127.0.0.1:8080/v1/analyze \
  -F "image=@screenshot.png" \
  -F 'metadata={"session_id":"sess-0001","tab_id":"tab-1","frame_seq":1,"timestamp_ms":1764350000000,"surface_type":"chat","locale":"en"}'
```

---

## Project Layout

```text
vision-api/
├── deploy.sh               # One-command local run, Docker deploy, and test runner
├── gateway/                # Go HTTP API & policy engine
│   ├── main.go             # HTTP routes (/healthz, /v1/analyze) & server entrypoint
│   ├── ws.go               # Persistent multiplexed WebSocket client with auto-reconnect
│   ├── image.go            # Format/size checks, 64-bit dHash, in-memory LRU+TTL sessions
│   ├── policy.go           # Score fusion, temporal EMA, hysteresis, PII scrub, directives
│   └── main_test.go        # Unit, HTTP, and WebSocket reconnect tests
├── inference/              # Thin Python (uv) ONNX & OCR sidecar
│   ├── app.py              # FastAPI WebSocket server (/ws/infer, /healthz)
│   ├── models.py           # RapidOCR / fixture OCR + Vision & Text ONNX models
│   ├── gen_test_onnx.py    # Deterministic ONNX test bundle generator
│   ├── test_infer.py       # Sidecar pytest suite
│   └── pyproject.toml      # Python dependencies (managed with uv)
├── Dockerfile.gateway
├── Dockerfile.inference
└── docker-compose.yml
```

---

## API Overview

### `GET /healthz`

Returns `200 OK` when the gateway's WebSocket to the sidecar is connected, or `503 Service Unavailable` otherwise.

### `POST /v1/analyze`

Accepts `multipart/form-data` streamed strictly in RAM:

| Field | Format | Notes |
|---|---|---|
| `image` | WebP, JPEG, or PNG | Max 2 MiB, `64×64` to `3840×2160` |
| `metadata` | JSON string | `session_id`, `tab_id`, `frame_seq`, `timestamp_ms`, `surface_type`, `locale` (`en` \| `vi`) |

Supported `surface_type` values: `chat`, `email`, `ad`, `short_video`, `webpage`, `unknown`.

**Response fields:** `verdict` (`safe` | `suspicious` | `malicious`), `recommended_action` (`none` | `badge_warn` | `blur_region` | `overlay_warning` | `block_interaction`), `dominant_category`, `risk_score`, `category_scores`, `directives[]` (normalized `[0, 1]` `bbox`, PII-scrubbed `ocr_text_anchor`, localized `human_explanation`, `allow_override: true`, `ttl_ms`), `dedup_hit`, and `latency_ms`.

### Internal Sidecar Link (`WS /ws/infer`)

- **Gateway → Sidecar (binary frame):** `[4-byte uint32 BE header_len][JSON {"id","surface_type","history_text"}][raw image bytes]`
- **Sidecar → Gateway (JSON bytes):** `{"id","ok","vision_probs","text_probs","has_ocr_text","ocr_full_text","ocr_blocks"}`
- Fixed class index order: `[benign, social_engineering, scam_email, scam_ad, scam_video]`.

---

## Configuration

| Variable | Default | Scope |
|---|---|---|
| `PORT` | `8080` | Gateway HTTP port |
| `INFERENCE_PORT` | `8090` | Sidecar port (`deploy.sh local`) |
| `SIDECAR_WS_URL` | `ws://127.0.0.1:8090/ws/infer` | Gateway → sidecar WS URL |
| `MAX_IMAGE_BYTES` | `2097152` | Max upload size (2 MiB) |
| `MAX_CONCURRENT` | `8` | Max concurrent analyses |
| `INFERENCE_TIMEOUT_MS` | `900` | Per-frame inference timeout |
| `DEDUP_HAMMING_MAX` / `DEDUP_MAX_AGE_MS` | `4` / `5000` | Stage 0 dedup window |
| `SESSION_TTL_SEC` | `120` | In-memory session TTL |
| `MODELS_DIR` | `models` | ONNX models directory |
| `DEVICE` | `auto` | `auto`, `cuda`, or `cpu` |
| `OCR_BACKEND` | `rapidocr` (`fixture` when auto-generating test models) | OCR engine |

---

## Cleanup History

Earlier planning docs and nested folders were removed and consolidated into this README and flat layout:

- **Removed docs & scripts:** `description.md`, `AGENTS.md`, `specs/01-ARCHITECTURE-AND-CONTRACT.md`, `specs/02-ML-TEMPORAL-POLICY.md`, `specs/03-PARALLEL-TASKS.md`, `scripts/check_invariants.py`.
- **Flattened Go packages (now `gateway/`):** `gateway/cmd/antiscam/main.go`, `gateway/internal/contract/types.go`, `gateway/internal/img/preprocess{,_test}.go`, `gateway/internal/session/store{,_test}.go`, `gateway/internal/policy/{explanations,engine,engine_test}.go`, `gateway/internal/client/sidecar.go`, `gateway/internal/server/handler{,_test}.go`.
- **Flattened Python modules (now `inference/`):** `inference/ocr.py` (merged into `inference/models.py`), `inference/scripts/gen_test_onnx.py`, `inference/tests/test_infer.py`.
