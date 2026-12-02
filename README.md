# ACL Injury
> Low-latency browser anti-scam protection.

## Architecture
```
chrome-ext/ (MV3) ────auth/gw────▶ backend/ (Go :8081, 3 Duck DBs, control plane)
    │                                  │
    │ POST /v1/analyze (HMAC)          │ /healthz || restart
    │                                  ▼
    └───────────────────────────▶ vision-api/ (Go :8080 ◀──WebSocket──▶ Python ONNX/RapidOCR :8090)
```
| component's name | description |
| ---- | ----------- |
| `chrome-ext/` | MV3 extension: request gateway address, DOM hot-path + ad crops, DOM overlays, click/submit hold-and-verify gate.|
| `backend/` | Golang control plane (`:8081`): 512MB in-memory DuckDB session cache, persistent `users.duckdb` & `gateways.duckdb`, gateway health/load monitor, auto-restart (`command`/`docker`), webhook alerts. |
| `vision-api/` | Golang HTTP gateway (`:8080`, dHash/DOM dedup, EMA + hysteresis, PII scrub, EN/VI directives) + `inference/` Python (`uv`) ONNX/RapidOCR WebSocket sidecar (`:8090`).|

## Quickstart

```bash
./deploy.sh export-models             # One-time: export pretrained SigLIP 2 + GLiClass Multilang ONNX
GATEWAY_SECRET=dev-secret ./deploy.sh # Run inference (:8090) + gateway (:8080) + backend (:8081)
./deploy.sh docker                    # Or build & run full stack via Docker Compose
./deploy.sh down                      # Stop Docker Compose stack
./deploy.sh test                      # Run all Go + Python checks
```
Load extension: `chrome://extensions` -> **Developer mode** -> **Load unpacked** -> select `chrome-ext/` -> log in 

## Mock Account
Register account, or used pre-fixed:
| USER | PASSWORD |
| -------- | -------- | 
| admin    | admin123 |

## API & Env
### APIs
| API | PORT | Requests |
| --- | --- | --- |
| Backend | 8081 | `GET /healthz`, `POST /v1/auth/{register,login,logout}`, `GET /v1/auth/me`, `GET /v1/gateway`, superuser `GET/POST /v1/admin/gateways`, `DELETE /v1/admin/gateways/{id}`, `GET /v1/admin/alerts`. |
| Gateway | 8080 | `GET /healthz`, `POST /v1/analyze` (`multipart/form-data`: `image` + `metadata`). |

### Environment variables
| Variable | Value | Default |
| --- | --- | --- |
| `GATEWAY_SECRET` | \<your-local-secrete\> | \<none\> (HMAC auth off) |
| `DEVICE` | `auto`\|`cuda`\|`cpu` | `auto` | `auto` |
| `OCR_BACKEND` | `rapidocr`\|`fixture` | `rapidocr` (`fixture` in deploy.sh when models missing) |
| `SUPERUSER_USERNAME` | \<username\> | "admin" |
| `SUPERUSER_PASSWORD` | \<password\> | "admin123" |
| `LOCAL_GATEWAY_URL` | \<gateway-url\> | http://localhost:8080 |
| `SUPERUSER_WEBHOOK_URL` | \<webhook-url\> | \<none\> disabled |
