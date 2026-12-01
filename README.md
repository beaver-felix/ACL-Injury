# antiscam

Low-latency browser anti-scam protection (RAM-only frames, localized reversible overlays).

```text
chrome-ext/ (MV3) ──auth/gw──▶ backend/ (Go :8081, 3 DuckDBs + monitor)
        │                                         │ /healthz + restart
        └────POST /v1/analyze (HMAC)───────────▶ ▼
                                  vision-api/ (Go :8080 ◀─WebSocket─▶ Python ONNX/RapidOCR :8090)
```

## Components

- `chrome-ext/` — MV3 extension: dynamic gateway discovery, DOM fast-path + visual ad crops, closed Shadow DOM overlays, click/submit hold-and-verify gate.
- `backend/` — Go control plane (`:8081`): 512MB in-memory DuckDB session cache + persistent `users.duckdb` & `gateways.duckdb`, gateway health/load monitor, auto-restart (`command`/`docker`), webhook alerts.
- `vision-api/` — Go HTTP gateway (`:8080`, dHash/DOM dedup, EMA + hysteresis, PII scrub, EN/VI directives) + `inference/` Python (`uv`) ONNX/RapidOCR WebSocket sidecar (`:8090`).

## Quickstart

```bash
./deploy.sh export-models             # One-time: export pretrained CLIP + multilingual-MiniLM ONNX
GATEWAY_SECRET=dev-secret ./deploy.sh # Run inference (:8090) + gateway (:8080) + backend (:8081)
./deploy.sh docker                    # Or build & run full stack via Docker Compose
./deploy.sh down                      # Stop Docker Compose stack
./deploy.sh test                      # Run all Go + Python checks
```

Load extension: `chrome://extensions` -> **Developer mode** -> **Load unpacked** -> select `chrome-ext/` -> log in (`admin` / `admin123` or register).

## API & Env

- **Backend (`:8081`)**: `GET /healthz`, `POST /v1/auth/{register,login,logout}`, `GET /v1/auth/me`, `GET /v1/gateway`, superuser `GET/POST /v1/admin/gateways`, `DELETE /v1/admin/gateways/{id}`, `GET /v1/admin/alerts`.
- **Gateway (`:8080`)**: `GET /healthz`, `POST /v1/analyze` (`multipart/form-data`: `image` + `metadata`).
- **Key env**: `GATEWAY_SECRET`, `DEVICE` (`auto`|`cuda`|`cpu`), `OCR_BACKEND` (`rapidocr`|`fixture`), `SUPERUSER_USERNAME`, `SUPERUSER_PASSWORD`, `LOCAL_GATEWAY_URL`, `SUPERUSER_WEBHOOK_URL`.
