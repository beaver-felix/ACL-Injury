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
- Bản local dùng CPU. Model nằm trong `vision-api/models-siglip2/` và được mount chỉ đọc. Model ID và revision ở `vision-api/inference/model_bundle.py`. Export CPU yêu cầu Python 3.12 trên Linux x86-64. ONNX Runtime chạy SigLIP 2 cho ảnh và GLiClass multilingual cho văn bản, Tesseract với bộ dữ liệu tiếng Việt và tiếng Anh đã ghim lấy chữ từ ảnh trong Compose. Chạy trực tiếp ngoài Docker vẫn hỗ trợ RapidOCR. Đầu GLiClass được tinh chỉnh trên ví dụ của dự án. SigLIP 2 đối chiếu ảnh với nguyên mẫu lớp. Bundle FP32 có manifest kiểm tra revision và checksum khi khởi động. Chỉ số rủi ro là điểm heuristic.
- Để triển khai, đặt reverse proxy HTTPS trước cổng loopback 8081, bật giới hạn lưu lượng và kích thước request, cấp secret ngẫu nhiên từ kho secrets, kiểm tra health và chạy lại các ca synthetic. Giữ gateway và sidecar trong mạng riêng. Đặt `EXTENSION_ORIGIN` thành origin HTTPS mà người dùng truy cập, không kèm đường dẫn. Mở lại Compose rồi tải `/downloads/extension.zip` để nhận đúng origin và quyền host giới hạn theo cấu hình. Bản local mặc định trỏ đến `http://127.0.0.1:8081`.
- Có thể dùng biến `MODELS_DIR` để trỏ Compose đến một bundle đã export riêng. Dừng bằng `docker compose down`. Để rollback, giữ image tag/digest của lần triển khai trước, thư mục model cũ và backup DuckDB. Khôi phục theo cùng revision và kiểm tra health, phân tích text và ảnh.
- [Hợp đồng API](ai_artifacts/docs/api-contracts.md), [đánh giá](evaluation/README.md), [báo cáo tích hợp](ai_artifacts/docs/mvp-integration-report.md).
- [Hồ sơ phát hành và kiểm tra từ mạng ngoài](submission/README.md).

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

## Nguồn và quyền sử dụng

- Model tải ở hai revision ghim trong bundle và export ONNX tại máy triển khai. ZIP nguồn gồm mã export và hướng dẫn. Trọng số và cache tải riêng từ nhà phát hành. Cả hai model card khai báo Apache-2.0. [GLiClass](https://huggingface.co/knowledgator/gliclass-multilang-mini/tree/0bd888b6c3ef9fca5f0a9d407bddfbbc7623486b) · [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224/tree/75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2)
- Tesseract và dữ liệu ngôn ngữ 4.1.0 dùng Apache-2.0. RapidOCR là lựa chọn chạy trực tiếp. Phiên bản dependency Go và Python nằm trong các manifest và lockfile. [Tesseract](https://github.com/tesseract-ocr/tesseract) · [Language packs](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) · [RapidOCR](https://github.com/RapidAI/RapidOCR)
- Bản tích hợp kế thừa prototype A00, schema B00 và stack Go/ONNX đã merge. Codex hỗ trợ triển khai, kiểm thử và tạo ca tổng hợp. Dữ liệu đánh giá và ảnh mẫu được tạo cho dự án, với nhãn tổng hợp do AI tạo. Ứng dụng không gửi yêu cầu phân tích đến nhà cung cấp AI bên ngoài.
