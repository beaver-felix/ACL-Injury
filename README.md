# ScamLens VN

Kiểm tra ảnh và tin nhắn đáng ngờ trước khi chuyển tiền hoặc chia sẻ mã. Giao diện tiếng Việt chạy trên web và Chrome Manifest V3. Rủi ro thấp vẫn cần xác minh qua kênh chính thức.

## Chạy local

Cần Docker Compose, uv, Python 3.12, OpenSSL và dung lượng cho model. Lệnh export hiện dùng PyTorch CPU wheel cho Linux x86-64. Lần đầu cần tải model từ Hugging Face và dependency từ PyPI/PyTorch.

```bash
bash deploy.sh export-models
export GATEWAY_SECRET="$(openssl rand -hex 32)"
docker compose config --quiet
docker compose up --build --wait
```

Mở `http://127.0.0.1:8081/`. Dán tin hoặc chọn ảnh PNG/JPEG/WebP, cắt vùng cần kiểm tra nếu cần rồi xác nhận gửi. Kết quả cho biết mức rủi ro, bằng chứng khi đủ và bước xác minh. Với ảnh không đọc được, trạng thái có thể là chưa đủ bằng chứng. Chế độ fixture dành cho kiểm thử và được gắn nhãn trong kết quả.

Cài extension tại `chrome://extensions` bằng **Developer mode → Load unpacked → chrome-ext/**. Ghim ScamLens VN và mở từ thanh công cụ trên tab HTTP(S). Bấm **Chụp tab hiện tại**, xem ảnh và cắt bỏ nội dung riêng tư trước khi gửi. Có thể dùng tệp hoặc văn bản mà không chụp tab. Chế độ chặn để xác minh phải bật theo tab. Khi thao tác bị dừng, bạn quyết định gửi nhãn thao tác và tự thực hiện lại nếu muốn tiếp tục. Điều hướng toàn trang xóa chế độ đã bật.

## Vận hành

- Go control plane phục vụ web và API tại 8081. Go Vision Gateway tại 8080 và Python sidecar tại 8090 chỉ truy cập được trong mạng Compose. HMAC dùng chung ở hai dịch vụ Go. DuckDB lưu tài khoản và cấu hình cổng trong volume.
- Bản local dùng CPU. Model nằm trong `vision-api/models/` và được mount chỉ đọc. Model ID và revision ở `vision-api/inference/export_models.py`. ONNX Runtime chạy CLIP cho ảnh và MiniLM cho văn bản, Tesseract với bộ dữ liệu tiếng Việt và tiếng Anh đã ghim lấy chữ từ ảnh trong Compose. Chạy trực tiếp ngoài Docker vẫn hỗ trợ RapidOCR. Đầu MiniLM được fit trên dữ liệu tổng hợp. CLIP đối chiếu nguyên mẫu lớp. Chỉ số rủi ro là điểm heuristic.
- Để triển khai, đặt reverse proxy HTTPS trước cổng loopback 8081, bật giới hạn lưu lượng và kích thước request, cấp secret ngẫu nhiên từ kho secrets, kiểm tra health và chạy lại các ca synthetic. Giữ gateway và sidecar trong mạng riêng. Sửa `LOCAL_BACKEND` trong `chrome-ext/scan.js` cùng `host_permissions` trong `chrome-ext/manifest.json` theo origin HTTPS trước khi đóng gói extension.
- Có thể dùng biến `MODELS_DIR` để trỏ Compose đến một bundle đã export riêng. Dừng bằng `docker compose down`. Để rollback, giữ image tag/digest của lần triển khai trước, thư mục model cũ và backup DuckDB. Khôi phục theo cùng revision và kiểm tra health, phân tích text và ảnh.
- [Hợp đồng API](ai_artifacts/docs/api-contracts.md), [đánh giá](evaluation/README.md), [báo cáo tích hợp](ai_artifacts/docs/mvp-integration-report.md).

## Kiểm tra

Dùng Go 1.26, Python 3.12 và Node.js.

```bash
uv sync --locked --group test
uv run --locked python -m scripts.check_contracts
uv run --locked python -m scripts.check_docs
uv run --locked pytest
uv sync --project vision-api/inference --locked --group dev
bash deploy.sh test
docker compose config --quiet
for file in chrome-ext/*.js; do node --check "$file"; done
git diff --check
```

Với stack Compose đang chạy, có thể kiểm tra Chromium bằng Playwright trong thư mục tạm của dự án.

```bash
npm install --prefix tmp/browser playwright
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" tmp/browser/node_modules/.bin/playwright install chromium
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browser/chromium" PLAYWRIGHT_MODULE="$PWD/tmp/browser/node_modules/playwright" node tests/browser/smoke.cjs
```
