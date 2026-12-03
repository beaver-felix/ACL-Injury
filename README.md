<p align="center">
  <img src="assets/banner.png" alt="ScamLens VN — Kiểm tra dấu hiệu lừa đảo bằng AI cục bộ" width="100%">
</p>

<p align="center">
  <a href="#chạy-nhanh">Chạy nhanh</a> &nbsp;·&nbsp;
  <a href="#kiến-trúc">Kiến trúc</a> &nbsp;·&nbsp;
  <a href="#công-nghệ-sử-dụng">Công nghệ</a> &nbsp;·&nbsp;
  <a href="#tài-khoản-có-sẵn">Tài khoản</a> &nbsp;·&nbsp;
  <a href="#thư-viện-mã-nguồn-mở-và-mô-hình">Mã nguồn mở</a> &nbsp;·&nbsp;
  <a href="#công-cụ-ai-đã-dùng-và-dữ-liệu">Công cụ AI</a> &nbsp;·&nbsp;
  <a href="#kiểm-thử-và-đánh-giá">Đánh giá</a>
</p>

**ScamLens VN** giúp bạn kiểm tra nhanh tin nhắn, ảnh chụp màn hình hoặc trang web đáng ngờ bằng tiếng Việt trước khi chuyển tiền hay đọc mã OTP. Cùng một giao diện chạy cả trên **Web Demo** lẫn tiện ích **Chrome Manifest V3**.

Thay vì quét ngầm mọi tab hay đẩy ảnh sang API bên ngoài, tiện ích chỉ xin quyền `activeTab` + `scripting`: bạn tự chụp tab, cắt bớt phần riêng tư ngay trên máy, rồi tick đồng ý mới gửi. Toàn bộ AI (**GLiClass Multilingual** + **SigLIP 2** + **OCR**) chạy cục bộ qua ONNX Runtime trong mạng nội bộ.

> [!NOTE]
> Kết quả rủi ro chỉ để tham khảo và hỗ trợ bạn dừng lại kiểm tra, **không phải bảo chứng an toàn**. Kể cả khi hệ thống báo rủi ro thấp, vẫn nên xác minh lại qua ứng dụng hoặc số tổng đài chính thức trước khi giao dịch. Đây là dự án độc lập, không trực thuộc ngân hàng hay ví điện tử nào.

## Chạy nhanh

### Cách 1 — Docker Compose (khuyên dùng)

Cần cài sẵn **Docker Compose v2**, **`uv` (`0.13.9+`)**, **Python `3.12`** và **OpenSSL**. Lệnh export model dưới đây dùng gói PyTorch CPU wheel cho **Linux x86-64** và tải trọng số từ Hugging Face ở lần chạy đầu (~1,51 GB trên đĩa; container sidecar dùng ~1,94 GiB RAM sau khi warmup, giới hạn Compose là `5g`).

```bash
# 1. Tải và export bộ model ONNX FP32 đã ghim revision (chạy 1 lần)
bash deploy.sh export-models

# 2. Tạo khóa HMAC dùng chung (>= 24 ký tự) và bật cả 3 dịch vụ
export GATEWAY_SECRET="$(openssl rand -hex 32)"
docker compose config --quiet
docker compose up --build --wait
```

Khi stack sẵn sàng, thử nhanh bằng `curl` hoặc mở thẳng **`http://127.0.0.1:8081/`**:

```bash
curl -fsS http://127.0.0.1:8081/healthz
# {"status":"ok"}

curl -fsS -X POST http://127.0.0.1:8081/v1/analyze \
  --form-string 'metadata={"session_id":"demo_sess_001","tab_id":"t1","frame_seq":1,"timestamp_ms":1764720000000,"surface_type":"chat","locale":"vi","dom_blocks":[{"text":"Chuyển khoản gấp 5 triệu để xác minh tài khoản ngay.","bbox":[0,0,1,1]}]}'
```

Trên Web Demo, bạn dán tin nhắn hoặc tải ảnh PNG/JPEG/WebP (trên trình duyệt nhận tối đa 8 MiB, nén JPEG ≤ 1600×1200; server nhận ≤ 2 MiB), cắt ảnh nếu cần, tick đồng thuận rồi bấm **Phân tích**. Dừng toàn bộ bằng `docker compose down`.

### Cài tiện ích Chrome (Manifest V3)

- **Nạp từ mã nguồn:** Mở `chrome://extensions` → bật **Developer mode** → chọn **Load unpacked** → trỏ vào thư mục [`chrome-ext/`](chrome-ext/manifest.json) rồi ghim **ScamLens VN** lên thanh công cụ.
- **Hoặc tải bản ZIP theo đúng domain triển khai:** Khi Backend đang chạy, bấm **Tải tiện ích Chrome** ở trang chủ (hoặc tải `GET /downloads/extension.zip`). [`backend/extension_download.go`](backend/extension_download.go) tự đóng gói đúng 6 tệp cho phép (`manifest.json`, `background.js`, `content.js`, `scan.html`, `scan.js`, `scan.css`) với `host_permissions` và endpoint khớp theo `EXTENSION_ORIGIN`.

Trên một tab HTTP(S), bấm biểu tượng tiện ích để **Chụp tab hiện tại**, cắt phần nhạy cảm, tùy chọn bật/tắt **Gửi thêm tên miền** (mặc định tắt) rồi xác nhận gửi. Nếu bật **Chặn để xác minh trên tab**, tiện ích sẽ dừng lại hỏi bạn trước khi gửi nhãn của nút/form rủi ro (chuyển tiền, thanh toán, nhập OTP/CVV...) và không bao giờ tự gửi lại biểu mẫu.

<details>
<summary><strong>Cách 2 — Chạy trực tiếp trên máy local (hỗ trợ CUDA / RapidOCR) hoặc chế độ Fixture offline</strong></summary>

<br>

**Chạy trực tiếp với model thật** (cần Go `1.26` có `gcc`/`g++` cho CGO DuckDB, `uv`, Python `3.12`, `curl`):

```bash
bash deploy.sh export-models
export GATEWAY_SECRET="$(openssl rand -hex 32)"
bash deploy.sh local
```

Các lệnh phụ trong [`deploy.sh`](deploy.sh): `vision` (chỉ chạy inference `:8090` + gateway `:8080`), `backend` (chỉ chạy backend `:8081`), `docker`, `down`, `test`.

**Chạy chế độ Fixture offline** (không cần tải 1,5 GB model từ Hugging Face — giống luồng smoke trên [`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

> `deploy.sh local` kiểm tra `model-bundle.json` nên sẽ từ chối thư mục fixture. Để chạy thử hoàn toàn offline, sinh bundle test rồi mở 3 tiến trình:

```bash
uv sync --project vision-api/inference --locked --group dev
bash deploy.sh models
export GATEWAY_SECRET="$(openssl rand -hex 32)"

# Terminal 1 — Inference Sidecar (:8090, bắt buộc APP_ENV=test)
MODELS_DIR="$PWD/tmp/fixture-models" APP_ENV=test OCR_BACKEND=fixture DEVICE=cpu \
  uv run --project vision-api/inference --locked python -m uvicorn --app-dir vision-api/inference app:app --host 127.0.0.1 --port 8090

# Terminal 2 — Vision API Gateway (:8080)
(cd vision-api && GATEWAY_SECRET="$GATEWAY_SECRET" SIDECAR_WS_URL=ws://127.0.0.1:8090/ws/infer go run .)

# Terminal 3 — Backend Control Plane (:8081)
(cd backend && CGO_ENABLED=1 GATEWAY_SECRET="$GATEWAY_SECRET" LOCAL_GATEWAY_URL=http://127.0.0.1:8080 go run .)
```

Kết quả ở chế độ này luôn gắn `"mode": "fixture"` (*Mô phỏng kiểm thử*) và không khởi chạy được nếu thiếu `APP_ENV=test`.

</details>

<details>
<summary><strong>Biến môi trường, triển khai HTTPS, Rollback và lỗi hay gặp</strong></summary>

<br>

Mẫu cơ bản nằm ở [`.env.example`](.env.example). Bảng dưới ghi rõ biến nào được [`docker-compose.yml`](docker-compose.yml) chuyển tiếp sẵn từ shell/file `.env` và biến nào chỉ dùng khi chạy local hoặc override Compose:

| Biến | Dịch vụ | Mặc định | Trong `docker-compose.yml` | Ghi chú |
|---|---|---|---|---|
| `GATEWAY_SECRET` | Backend, Gateway | *(Bắt buộc)* | Chuyển tiếp từ host | Chuỗi ngẫu nhiên **≥ 24 ký tự** ký/xác thực HMAC-SHA256 |
| `EXTENSION_ORIGIN` | Backend | `http://127.0.0.1:8081` | Chuyển tiếp từ host | Origin nhúng vào `/downloads/extension.zip` (`https://...` hoặc `http://127.0.0.1`, không kèm path) |
| `MODELS_DIR` | Sidecar, `deploy.sh` | `./vision-api/models-siglip2` | Mount `:ro` vào `/app/models` | Thư mục chứa ONNX FP32 và `model-bundle.json` |
| `SUPERUSER_USERNAME` / `SUPERUSER_PASSWORD` | Backend | `admin` / *(trống)* | Chỉ local / override | Đặt mật khẩu **≥ 12 ký tự** để tự khởi tạo tài khoản `superuser` |
| `BIND_HOST` / `PORT` | Backend, Gateway | `127.0.0.1` / `8081`, `8080` | Cố định `0.0.0.0` (chỉ mở `127.0.0.1:8081`) | Địa chỉ lắng nghe |
| `LOCAL_GATEWAY_URL` / `SIDECAR_WS_URL` | Backend / Gateway | `http://127.0.0.1:8080` / `ws://127.0.0.1:8090/ws/infer` | `http://gateway:8080` / `ws://inference:8090/ws/infer` | Địa chỉ kết nối nội bộ giữa 3 dịch vụ |
| `WEB_DIR` | Backend | `../chrome-ext` | `/app/web` | Nguồn Web UI và 6 tệp đóng gói extension ZIP |
| `USERS_DB_PATH` / `GATEWAYS_DB_PATH` | Backend | `data/users.duckdb`, `data/gateways.duckdb` | `/data/*.duckdb` (volume `users_db`) | Kho DuckDB lưu tài khoản, gateway và cảnh báo |
| `SESSION_TTL_HOURS` | Backend | `24` | Chỉ local / override | Thời hạn phiên đăng nhập API (giờ) |
| `HEALTH_INTERVAL_SEC` / `RESTART_FAIL_THRESHOLD` / `RESTART_COOLDOWN_SEC` | Backend | `10` / `3` / `30` | Chỉ local / override | Chu kỳ kiểm tra `/healthz` Gateway và ngưỡng ghi cảnh báo `critical` |
| `SUPERUSER_WEBHOOK_URL` | Backend | *(trống)* | Chỉ local / override | Webhook JSON tùy chọn nhận cảnh báo khi Gateway lỗi liên tiếp |
| `MAX_IMAGE_BYTES` / `MAX_CONCURRENT` / `INFERENCE_TIMEOUT_MS` | Gateway | `2097152` / `8` / `5000` | `MAX_CONCURRENT=2`, `INFERENCE_TIMEOUT_MS=15000` | Giới hạn 2 MiB/ảnh, luồng đồng thời (`503`) và timeout (`504`) |
| `SESSION_TTL_SEC` / `DEDUP_HAMMING_MAX` / `DEDUP_MAX_AGE_MS` | Gateway | `120` / `4` / `5000` | Chỉ local / override | Bộ nhớ đệm phiên LRU+TTL và khử trùng lặp dHash |
| `DEVICE` / `OCR_BACKEND` / `APP_ENV` | Sidecar | `auto` / `rapidocr` / *(trống)* | `cpu` / `tesseract` | `DEVICE=auto\|cpu\|cuda`; `OCR_BACKEND=tesseract\|rapidocr\|fixture` (`fixture` cần `APP_ENV=test`) |

**Đưa lên môi trường public & Rollback:** Đặt reverse proxy HTTPS (Nginx/Caddy/Cloudflare) đứng trước `127.0.0.1:8081`, bật giới hạn kích thước request và rate limit ở lớp ngoài, giữ `gateway` và `inference` trong mạng nội bộ. Đặt `EXTENSION_ORIGIN=https://<domain>` rồi chạy lại Compose để phân phối `/downloads/extension.zip`. Khi cần rollback, giữ sẵn image digest cũ, thư mục `MODELS_DIR` tương ứng và bản backup volume `users_db`, sau đó kiểm tra lại `/healthz` cùng các ca synthetic.

**Lỗi hay gặp:**
- `set GATEWAY_SECRET to at least 24 random characters` → chưa `export GATEWAY_SECRET` hoặc chuỗi quá ngắn.
- `Export pretrained models first` / `bundle checksum mismatch` → chưa chạy `bash deploy.sh export-models` hoặc thư mục model bị lệch phiên bản.
- `legacy default account requires offline password rotation` → file `users.duckdb` cũ vẫn còn tài khoản `admin` / `admin123`, cần xóa hoặc xoay mật khẩu trước khi bật lại.
- `HTTP 503` ngay sau khi khởi chạy → sidecar đang warmup ONNX (~10–25 giây trên CPU), dùng `docker compose up --build --wait` để đợi sẵn sàng.
- `504 INFERENCE_TIMEOUT` trên máy CPU chậm → tăng `INFERENCE_TIMEOUT_MS` (ví dụ `20000`) hoặc chạy local với `DEVICE=cuda`.

</details>

## Kiến trúc

<p align="center">
  <img src="assets/architecture.png" alt="Kiến trúc 3 dịch vụ của ScamLens VN: Client, Backend Control Plane, Vision Gateway và AI Inference Sidecar" width="100%">
</p>

Hệ thống tách làm 3 tiến trình nhỏ để giữ gọn biên bảo mật: [`backend/main.go`](backend/main.go) lo giao diện, đóng gói extension ZIP và ký token HMAC ngắn hạn (30 giây); [`vision-api/main.go`](vision-api/main.go) kiểm tra ảnh, che PII và áp chính sách tổng hợp điểm kèm điều kiện bắt buộc có trích đoạn bằng chứng; còn [`vision-api/inference/app.py`](vision-api/inference/app.py) chỉ làm đúng một việc là giải mã ảnh trên RAM và chạy OCR + ONNX qua WebSocket nhị phân.

Khi ảnh bị mờ, trống hoặc không đủ bằng chứng quan sát được, gateway trả về **`unknown`** (*Chưa đủ bằng chứng*) thay vì đoán bừa — còn mọi cảnh báo Trung bình/Cao bắt buộc kèm trích đoạn `ocr_text_anchor` đã lọc số điện thoại, email, số thẻ, URL và mã OTP.

## Công nghệ sử dụng

| Lớp | Công nghệ & phiên bản | Vai trò |
|---|---|---|
| **Web & Extension** | Chrome Manifest V3 (`0.2.0`), Vanilla JS (ES2022+), Canvas API, CSS3 | Giao diện dùng chung cho Web Demo và Popup; chụp tab (`activeTab`), cắt ảnh, che PII sơ bộ, chặn thao tác rủi ro (`scripting`) |
| **Control Plane** | Go `1.26.0`, `net/http`, `archive/zip`, `crypto/hmac`, `bcrypt`, `slog` | Phục vụ Web UI, đóng gói `/downloads/extension.zip`, proxy `POST /v1/analyze` (60 req/phút, 4 đồng thời), auth API và theo dõi Gateway |
| **Lưu trữ & Cache** | DuckDB (`duckdb-go/v2 v2.20001.0`, CGO) | Lưu `users`, `gateways`, `alerts` trên đĩa (`/data/*.duckdb`) và cache phiên SHA-256 trên RAM (tối đa `512MB`) |
| **Vision Gateway** | Go `1.26.0` (tĩnh `CGO_ENABLED=0`), `gorilla/websocket`, `x/image/webp` | Kiểm tra ảnh/metadata, dHash dedup, che PII bằng regex, fusion + EMA + hysteresis và kiểm tra bằng chứng |
| **AI Inference Sidecar** | Python `3.12`, FastAPI `0.165.0`, Uvicorn `0.55.0`, `orjson 3.13.0`, Pillow `11.3.0`, NumPy | Suy luận qua WebSocket nhị phân `/ws/infer`, kiểm SHA-256 bundle lúc khởi động ([`model_bundle.py`](vision-api/inference/model_bundle.py)), giải mã ảnh trên RAM |
| **Mô hình AI cục bộ** | ONNX Runtime (`1.32.0`, CPU/CUDA), `tokenizers 0.23.3`, **GLiClass Multilang Mini**, **SigLIP 2 Base** | Phân loại 5 lớp (`benign`, `social_engineering`, `scam_email`, `scam_ad`, `scam_video`); export offline từ PyTorch `2.6.0+cpu` sang ONNX FP32 |
| **OCR** | **Tesseract OCR** + `tessdata_fast 4.1.0` (`vie` + `eng`, kiểm SHA-256) và **RapidOCR** `1.4.4` | Đọc chữ tiếng Việt có dấu và tiếng Anh từ ảnh (Tesseract mặc định trong Docker; RapidOCR hỗ trợ chạy local) |
| **Container & CI/CD** | Docker Multi-stage ([`Dockerfile`](Dockerfile)), `distroless:nonroot`, `uv 0.13.9`, GitHub Actions, Playwright `1.65.2` | Chạy hoàn toàn bằng non-root user, mount model chỉ đọc (`:ro`), kiểm thử tự động Go race / pytest / schema / Chromium |

## Tài khoản có sẵn

> [!IMPORTANT]
> **Không có tài khoản hay mật khẩu nào được cài cứng trong mã nguồn (0 tài khoản hardcode).** Người dùng Web Demo và Chrome Extension **mở lên là dùng ngay không cần đăng nhập**.

| Luồng / Tài khoản | Thông tin & cách tạo | Quyền sử dụng |
|---|---|---|
| **Web Demo & Chrome Extension** | Không cần tài khoản. Backend tự ký token HMAC-SHA256 ngắn hạn (hiệu lực 30 giây) để chuyển tiếp sang Gateway. | `GET /`, `GET /downloads/extension.zip`, `POST /v1/analyze` |
| **Quản trị (`superuser`)** | Không cài mặc định. Nếu cần, đặt biến môi trường `SUPERUSER_PASSWORD` (**≥ 12 ký tự**) và tùy chọn `SUPERUSER_USERNAME` (mặc định `admin`) khi chạy Backend — hệ thống sẽ tự seed vào `users.duckdb` bằng `bcrypt`. | Toàn bộ quyền `user` + `GET/POST/DELETE /v1/admin/gateways`, `GET /v1/admin/alerts` |
| **Tài khoản API (`user`)** | Tự đăng ký qua `POST /v1/auth/register` (`username` ≥ 3 ký tự, `password` ≥ 6 ký tự) rồi đăng nhập tại `POST /v1/auth/login` (session TTL mặc định 24 giờ, lưu SHA-256 trên RAM). | `GET /v1/auth/me`, `POST /v1/auth/logout`, `GET /v1/gateway` (nhận HMAC token 15 phút) |
| **Tài khoản cũ (`admin` / `admin123`)** | **Đã loại bỏ và chủ động chặn.** [`backend/main.go`](backend/main.go) kiểm tra lúc khởi động; nếu DB cũ vẫn còn cặp này, server sẽ từ chối chạy cho đến khi xoay mật khẩu. | Không còn hiệu lực |

<details>
<summary><strong>Ví dụ curl đăng ký tài khoản API và lấy token Gateway</strong></summary>

```bash
# 1. Tạo tài khoản API mới
curl -fsS -X POST http://127.0.0.1:8081/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username":"demo_reviewer","password":"demo-password-2026"}'

# 2. Lấy URL Gateway tốt nhất cùng HMAC token (thay <TOKEN> bằng token ở bước 1)
curl -fsS http://127.0.0.1:8081/v1/gateway \
  -H "Authorization: Bearer <TOKEN>"
```

</details>

## Thư viện mã nguồn mở và mô hình

Dự án phát hành theo giấy phép **Apache-2.0** ([`LICENSE`](LICENSE)). Toàn bộ phiên bản phụ thuộc được khóa cố định trong [`backend/go.mod`](backend/go.mod), [`vision-api/go.mod`](vision-api/go.mod), [`uv.lock`](uv.lock), [`vision-api/inference/uv.lock`](vision-api/inference/uv.lock), [`deploy.sh`](deploy.sh) và [`Dockerfile`](Dockerfile).

### Mô hình tiền huấn luyện & công cụ OCR/hệ thống

| Thành phần | Phiên bản / Revision đã ghim | Giấy phép | Dùng làm gì |
|---|---|---|---|
| [`knowledgator/gliclass-multilang-mini`](https://huggingface.co/knowledgator/gliclass-multilang-mini) | `0bd888b6c3ef9fca5f0a9d407bddfbbc7623486b` | Apache-2.0 | Phân loại văn bản tiếng Việt/Anh (`text_scam.onnx` FP32, đầu phân loại tinh chỉnh trên mẫu tổng hợp) |
| [`google/siglip2-base-patch16-224`](https://huggingface.co/google/siglip2-base-patch16-224) | `75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2` | Apache-2.0 | Mã hóa ảnh 224×224 (`vision_scam.onnx` FP32, `letterbox-rgb-siglip2-224`) |
| [`Tesseract OCR`](https://github.com/tesseract-ocr/tesseract) + [`tessdata_fast`](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) | `4.1.0` (`vie` + `eng`, kiểm SHA-256) | Apache-2.0 | OCR mặc định trong Docker Compose |
| [`uv`](https://github.com/astral-sh/uv) / [`Playwright`](https://github.com/microsoft/playwright) | `0.13.9` / `1.65.2` | Apache-2.0 / MIT | Quản lý môi trường Python khóa checksum và kiểm thử Chromium |
| [`Noto Sans`](https://github.com/notofonts/latin-greek-cyrillic) (`NotoSans-Regular.ttf`) | Phông hệ thống Linux | SIL OFL 1.1 | Vẽ ảnh kiểm thử tổng hợp cục bộ trong `evaluation/run.py` |

### Thư viện Go & Python đã khóa phiên bản

| Nhóm | Thư viện | Phiên bản | Giấy phép |
|---|---|---|---|
| **Go Backend** | [`duckdb-go/v2`](https://github.com/duckdb/duckdb-go) · [`golang.org/x/crypto`](https://pkg.go.dev/golang.org/x/crypto) | `v2.20001.0` · `v0.59.0` | MIT · BSD-3-Clause |
| **Go Gateway** | [`gorilla/websocket`](https://github.com/gorilla/websocket) · [`golang.org/x/image`](https://pkg.go.dev/golang.org/x/image) | `v1.5.3` · `v0.48.0` | BSD-2-Clause · BSD-3-Clause |
| **Python Sidecar** | [`fastapi`](https://github.com/fastapi/fastapi) (`starlette`) · [`uvicorn`](https://github.com/encode/uvicorn) (`websockets 17.4`) | `0.165.0` (`1.10.0`) · `0.55.0` | MIT · BSD-3-Clause |
| **Python Sidecar** | [`onnxruntime-gpu`](https://github.com/microsoft/onnxruntime) · [`tokenizers`](https://github.com/huggingface/tokenizers) · [`orjson`](https://github.com/ijl/orjson) | `1.32.0` · `0.23.3` · `3.13.0` | MIT · Apache-2.0 · Apache-2.0/MIT |
| **Python Sidecar** | [`pillow`](https://github.com/python-pillow/Pillow) · [`numpy`](https://github.com/numpy/numpy) · [`rapidocr-onnxruntime`](https://github.com/RapidAI/RapidOCR) (`opencv-python 5.1.0.95`) | `11.3.0` · `2.4.6`/`2.5.5` · `1.4.4` | MIT-CMU · BSD-3-Clause · Apache-2.0 |
| **Export Offline** (`deploy.sh`) | [`torch`](https://github.com/pytorch/pytorch) (`+cpu`) · [`transformers`](https://github.com/huggingface/transformers) · [`gliclass`](https://github.com/Knowledgator/GLiClass) | `2.6.0+cpu` · `4.57.6` · `0.1.17` | BSD-3-Clause · Apache-2.0 · Apache-2.0 |
| **Export Offline** (`deploy.sh`) | [`onnx`](https://github.com/onnx/onnx) · [`onnxruntime`](https://github.com/microsoft/onnxruntime) · [`sentencepiece`](https://github.com/google/sentencepiece) | `1.23.2` · `1.32.0` · `0.2.1` | Apache-2.0 · MIT · Apache-2.0 |
| **Contracts & Test** | [`pydantic`](https://github.com/pydantic/pydantic) · [`jsonschema`](https://github.com/python-jsonschema/jsonschema) · [`pytest`](https://github.com/pytest-dev/pytest) · [`httpx`](https://github.com/encode/httpx) · [`ruff`](https://github.com/astral-sh/ruff) | `2.14.4` · `4.26.0` · `9.2.0` (`8.4.2`) · `0.29.0` · `0.17.6` | MIT · MIT · MIT · BSD-3-Clause · MIT |

> Các gói gián tiếp (như `apache/arrow-go/v18`, `goccy/go-json`, `google/uuid`, `klauspost/compress`) và SHA-256 của bộ model có đầy đủ trong [`backend/go.sum`](backend/go.sum), [`uv.lock`](uv.lock) và [`evaluation/upstream-model-bundle.json`](evaluation/upstream-model-bundle.json).

## Công cụ AI đã dùng và dữ liệu

Trong dự án này, công cụ AI hỗ trợ viết code được tách bạch hẳn với AI chạy khi người dùng quét nội dung:

| Vai trò | Công cụ / Mô hình | Cách sử dụng thực tế |
|---|---|---|
| **Hỗ trợ phát triển** *(Dev-time)* | **OpenAI Codex** | Hỗ trợ lập kế hoạch tích hợp, viết mã Go/Python/JS, viết test hồi quy (Go race, pytest, Playwright), rà soát lỗi bảo mật và tạo ca kiểm thử tổng hợp. Mọi PR đều chạy kiểm tra tự động và do người phụ trách tích hợp (`Member B`) rà soát ([`mvp-integration-report.md`](ai_artifacts/docs/mvp-integration-report.md)). |
| **Hỗ trợ phát triển** *(Dev-time)* | **Google Antigravity (Gemini)** | Hỗ trợ nghiên cứu chuyển đổi mô hình cục bộ (GLiClass + SigLIP 2 ONNX), đo đạc độ trễ/độ chính xác, rà soát mã nguồn và biên soạn tài liệu. |
| **Suy luận thực thi** *(Runtime)* | **GLiClass Multilang Mini** + **SigLIP 2 Base** | Chạy **100% cục bộ trên ONNX Runtime**. Không có API key LLM ngoài trong dự án và không gửi tin nhắn hay ảnh của người dùng tới dịch vụ AI bên thứ ba. |

**Nguồn dữ liệu, tài sản kế thừa và quyền riêng tư:**
- **Dữ liệu tổng hợp 100%:** Mọi ví dụ tinh chỉnh đầu GLiClass trong [`export_models.py`](vision-api/inference/export_models.py) và tập kiểm thử trong [`evaluation/`](evaluation/README.md) đều được tạo mới (synthetic) với nhãn tổng hợp; ảnh kiểm thử vẽ cục bộ bằng Pillow/Noto Sans. Không dùng dữ liệu cá nhân thật, dữ liệu khách hàng hay link lừa đảo sống.
- **Tài sản nội bộ kế thừa:** Bản hiện tại kết hợp nguyên mẫu A00 ([`scamlens-a00-v5.html`](ai_artifacts/prototypes/scamlens-a00-v5.html)), schema B00 ([`ai_artifacts/contracts/`](ai_artifacts/contracts/README.md)) và stack Go/DuckDB/ONNX xây trong dự án. Quy trình tài liệu lấy cảm hứng tổ chức từ tài liệu nội bộ cũ ([`reference-audit.md`](ai_artifacts/research/reference-audit.md)), không sao chép mã nguồn có sẵn.
- **Không lưu lịch sử quét:** Ảnh chỉ nằm trên RAM trong lúc suy luận rồi bỏ ngay; mọi phản hồi gắn `Cache-Control: no-store`. Bộ nhớ đệm phiên tạm của Gateway (TTL 120 giây) chỉ giữ vài đoạn chữ ngắn đã che email, URL, số thẻ, SĐT và mã OTP.

## Kiểm thử và đánh giá

### Kết quả đo trên 18 ca synthetic có đối chứng

Đo trực tiếp trên cùng bộ **18 ca synthetic** (9 rủi ro, 6 lành tính, 3 mơ hồ — gồm văn bản, ảnh và hỗn hợp) chạy CPU cục bộ qua Docker Compose + Tesseract `vie+eng` (chi tiết tại [`evaluation/README.md`](evaluation/README.md) và [`evaluation/targeted-results.json`](evaluation/targeted-results.json)):

| Pipeline trên 18 ca (`final-preliminary-holdout`) | TP / FP / FN / TN | Precision | Recall | F1 | FPR | `UNKNOWN` | p50 / p95 (CPU) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **GLiClass + SigLIP 2 (FP32) + Tesseract (Hiện tại)** | **9 / 1 / 0 / 5** | **90,00%** | **100,00%** | **94,74%** | 16,67% | 5,56% | 489,83 / 637,49 ms |
| *Bản cũ:* MiniLM + CLIP + Tesseract | 7 / 0 / 2 / 6 | 100,00% | 77,78% | 87,50% | 0,00% | 5,56% | 266,81 / 438,92 ms |
| *Baseline từ khóa* (đọc thẳng văn bản gốc, không qua OCR) | 7 / 1 / 2 / 5 | 87,50% | 77,78% | 82,35% | 16,67% | 0,00% | — |

Nói rõ giới hạn của số đo này: 18/18 phản hồi đúng JSON Schema, tiền xử lý SigLIP 2 khớp processor chính thức (sai số tối đa `5.96e-8`), và 24/24 ca kiểm tra OTP + 11/11 kịch bản đích điều hướng guard trên Chromium đều đạt. Tuy nhiên, bộ 18 ca này dùng **nhãn tổng hợp do AI tạo** và được dùng lại để so sánh sau khi nâng cấp model — nên **chưa thay thế được tập holdout độc lập do người gán nhãn ngoài thực tế**. Ca báo nhầm duy nhất còn lại (`final-13`) là một đoạn cảnh báo phòng chống lừa đảo dài.

### Chạy toàn bộ bộ kiểm thử

```bash
# 1. Hợp đồng JSON Schema, unit test contracts và liên kết tài liệu
uv sync --locked --group test
uv run --locked --group test python -m scripts.check_contracts
uv run --locked python -m scripts.check_docs
uv run --locked --group test pytest

# 2. Go vet/race (backend + gateway) và Python Ruff/Pytest (inference)
uv sync --project vision-api/inference --locked --group dev
bash deploy.sh test
(cd vision-api/inference && uv run --locked --group dev python -m pytest -v)

# 3. Cú pháp Compose, script deploy, JS extension và diff
docker compose config --quiet
bash -n deploy.sh
for file in chrome-ext/*.js; do node --check "$file"; done
git diff --check
```

<details>
<summary><strong>Kiểm thử trình duyệt Chromium (Playwright với pnpm), bảng API và cấu trúc thư mục</strong></summary>

<br>

**Playwright Chromium:**

```bash
mkdir -p tmp/browser
(cd tmp/browser && pnpm init >/dev/null && pnpm add playwright@1.65.2)
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" tmp/browser/node_modules/.bin/playwright install chromium

# Chạy độc lập (không cần bật Compose): popup adapter & destination guard
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" PLAYWRIGHT_MODULE="$PWD/tmp/browser/node_modules/playwright" node tests/browser/popup.cjs
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" PLAYWRIGHT_MODULE="$PWD/tmp/browser/node_modules/playwright" node tests/browser/destination.cjs

# Chạy end-to-end với stack Compose đang mở tại http://127.0.0.1:8081
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" PLAYWRIGHT_MODULE="$PWD/tmp/browser/node_modules/playwright" node tests/browser/smoke.cjs
```

**Tóm tắt Endpoint & quy đổi nhãn rủi ro** (xem đầy đủ ở [`api-contracts.md`](ai_artifacts/docs/api-contracts.md), [`analyze-metadata.schema.json`](ai_artifacts/contracts/analyze-metadata.schema.json) và [`analyze-response.schema.json`](ai_artifacts/contracts/analyze-response.schema.json)):

| Dịch vụ | Endpoint | Xác thực | Ghi chú |
|---|---|---|---|
| Backend (`:8081`) | `GET /`, `GET /downloads/extension.zip`, `GET /healthz` | Không | Web Demo, tải ZIP extension, health |
| Backend (`:8081`) | `POST /v1/analyze` | Không (proxy tự ký HMAC) | Multipart `metadata` + tùy chọn `image` ≤ 2 MiB (60 req/phút, 4 đồng thời) |
| Backend (`:8081`) | `POST /v1/auth/{register,login,logout}`, `GET /v1/auth/me`, `GET /v1/gateway` | Bearer (`user`/`superuser`) | Auth API và cấp HMAC token 15 phút |
| Backend (`:8081`) | `GET/POST/DELETE /v1/admin/gateways`, `GET /v1/admin/alerts` | Bearer (`superuser`) | Quản trị Gateway & lịch sử cảnh báo |
| Gateway (`:8080`) | `GET /healthz`, `POST /v1/analyze` | Bearer HMAC | Kiểm tra ảnh, che PII, policy engine |
| Sidecar (`:8090`) | `GET /healthz`, `WS /ws/infer` | Mạng nội bộ | Warmup & suy luận ONNX/OCR |

Quy đổi `verdict` trên giao diện ([`chrome-ext/scan.js`](chrome-ext/scan.js)): `malicious` → **Cao** · `suspicious` → **Trung bình** *(cả hai bắt buộc có `ocr_text_anchor`)* · `safe` → **Thấp · vẫn cần xác minh** · `unknown` → **Chưa đủ bằng chứng**.

**Cấu trúc thư mục:**

```text
.
├── assets/          # Ảnh banner và sơ đồ kiến trúc nhúng trong README
├── backend/         # Go Control Plane (:8081): Web UI, Auth/DuckDB, /downloads/extension.zip
├── vision-api/      # Go Vision Gateway (:8080) & inference/ (Python ONNX Sidecar :8090)
├── chrome-ext/      # Tiện ích Chrome Manifest V3 + giao diện Web Demo dùng chung
├── evaluation/      # Bộ ca synthetic, giao thức, SHA-256 đóng băng và kết quả đo
├── scripts/         # Kiểm tra hợp đồng (check_contracts.py) và tài liệu (check_docs.py)
├── tests/           # Test hợp đồng Python (contracts/) và trình duyệt Playwright (browser/)
├── ai_artifacts/    # Tài liệu hợp đồng API/UI, nhật ký quyết định và báo cáo tích hợp
├── Dockerfile       # Build đa tầng: backend (Go+CGO), gateway (distroless), inference (Python+Tesseract)
├── docker-compose.yml / deploy.sh / .env.example / LICENSE
```

</details>

## Giới hạn hiện tại

- **Chưa có tập holdout do người gán nhãn độc lập:** Kết quả 18 ca mới dừng ở dữ liệu tổng hợp nội bộ; cần hai người gán nhãn độc lập trên bộ dữ liệu mới trước khi khẳng định độ chính xác ngoài thực tế.
- **OCR phụ thuộc chất lượng ảnh:** Ảnh mờ, chữ nhỏ hoặc nền tương phản thấp có thể làm Tesseract/RapidOCR mất dấu tiếng Việt; khi không đủ chữ đọc được, hệ thống trả `unknown` thay vì đoán.
- **Cảnh báo nhầm ở bài tuyên truyền chống lừa đảo dài:** Những thông báo dài nhắc nhiều từ khóa như OTP hay chuyển khoản đôi khi vẫn bị nâng điểm (như ca `final-13`).
- **Môi trường export & nghiệm thu public:** Script `export-models` hiện dùng PyTorch CPU wheel cho Linux x86-64; việc triển khai public cần thêm reverse proxy HTTPS, cấu hình `EXTENSION_ORIGIN` thật và test tay trên hồ sơ Chrome mới.

---

**Tài liệu liên quan:** [Hợp đồng API](ai_artifacts/docs/api-contracts.md) · [Luồng UI & đồng thuận](ai_artifacts/docs/ui-workflow.md) · [Báo cáo đánh giá](evaluation/README.md) · [Báo cáo tích hợp MVP](ai_artifacts/docs/mvp-integration-report.md) · [Nhật ký quyết định](ai_artifacts/docs/decision-log.md) · [Trạng thái hiện tại](ai_artifacts/docs/current-state.md)
