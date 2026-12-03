# Hồ sơ dự thi ScamLens VN

Đề thi yêu cầu sản phẩm sử dụng được trực tuyến, hướng dẫn PDF tối đa một trang A4 có đường dẫn sản phẩm, mã nguồn ZIP kèm README, slide PDF tối đa 10 trang và MP4 tối đa 3 phút. Thể lệ quy định đội trưởng nộp trên cổng cuộc thi trước 23:59:59 ngày 03/12/2026 (ICT). Mốc 18:00 trong Kanban là mốc nội bộ. Duy trì truy cập đến hết TechDay ngày 11/12/2026. [Đề bài](https://techday.momo.vn/topic.html) · [Thể lệ](https://techday.momo.vn/assets/docs/the-le-cuoc-thi.pdf#page=4) · [FAQ](https://techday.momo.vn/)

## Chuẩn bị đường dẫn cho giám khảo

1. Phụ trách hạ tầng xác nhận máy Linux x86-64, origin HTTPS và quyền triển khai. Để chạy thử lần đầu, nên dành 4 vCPU, 8 GiB RAM và 15 GiB trống cho image, model và cache. Ghi số đo thực tế của máy đích sau khi khởi động.
2. Dùng mã nguồn tại SHA trong manifest. Chuyển bundle FP32 đã kiểm thử qua kênh riêng hoặc export theo [README](../README.md), rồi [đối chiếu bundle](#đối-chiếu-bundle-trên-máy-đích). Giữ bản sao DuckDB, image và bundle của phiên bản cũ nếu cập nhật. Dùng secret HMAC ngẫu nhiên từ kho secret, đặt `EXTENSION_ORIGIN` bằng origin HTTPS, giữ gateway và sidecar trong mạng riêng. Demo và tiện ích dùng API công khai có giới hạn và không yêu cầu tài khoản. Nếu cần admin cho vận hành, dùng tài khoản riêng và cấp mật khẩu qua kho secret.
3. Reverse proxy chỉ chuyển yêu cầu HTTPS tới `127.0.0.1:8081`. Giới hạn request ở 2.2 MiB, đặt timeout upstream ít nhất 25 giây và giới hạn lưu lượng ở ingress. Tắt ghi body, header xác thực và query nhạy cảm. Giữ cổng quản lý Docker riêng. Kiểm tra cấu hình và khởi động bằng `docker compose up --build --wait`.
4. Từ mạng ngoài, mở `/healthz`, trang gốc và `/downloads/extension.zip`. Gửi một tin nhắn và một ảnh tổng hợp. Xác nhận cả hai hiển thị **Mô hình AI thực tế**. Ghi URL, SHA nguồn, digest image, dung lượng bộ nhớ và độ trễ. Kiểm tra ZIP chỉ có quyền host của origin HTTPS đã xác nhận.
5. Tạo lại PDF bằng `python submission/render_pdfs.py --output-dir artifacts/local/final-submission --public-url ORIGIN_HTTPS`. Dùng Python có ReportLab và thư mục font Arial TrueType đủ dấu tiếng Việt. Trên Linux dùng `--font-dir`. Mở cả hai PDF, kiểm tra liên kết và cập nhật checksum sau khi chỉnh.

Khi cần khôi phục trước thời điểm nộp, dừng phiên bản lỗi và dựng lại từ image/digest, bundle cùng bản sao DuckDB đã xác nhận. Chạy lại health, phân tích text/ảnh và tải ZIP. Sau hạn nộp, xử lý sự cố theo thể lệ và liên hệ Ban tổ chức nếu cần thay đổi phiên bản đã nộp.

### Đối chiếu bundle trên máy đích

Chạy từ thư mục mã nguồn trên máy đích. Lệnh dùng `MODELS_DIR` hoặc thư mục mặc định của Compose và xác minh cả manifest lẫn nội dung ba tệp.

```bash
python3 - "${MODELS_DIR:-vision-api/models-siglip2}" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
expected = json.loads(Path("evaluation/release-model-bundle.json").read_text(encoding="utf-8"))
actual = json.loads((bundle / "model-bundle.json").read_text(encoding="utf-8"))
if actual != expected:
    raise SystemExit("Bundle manifest differs from the evaluated release")
for name, expected_hash in expected["sha256"].items():
    with (bundle / name).open("rb") as source:
        actual_hash = hashlib.file_digest(source, "sha256").hexdigest()
    if actual_hash != expected_hash:
        raise SystemExit(f"Checksum mismatch: {name}")
print("PASS: model bundle matches the evaluated release")
PY
```

Nếu lần export cho checksum khác, dùng bundle đã kiểm thử hoặc ghi lại manifest mới, chạy lại 18 ca hồi quy và 24 ca OTP trên bundle đó, rồi cập nhật số liệu PDF và manifest phát hành trước khi nộp. Chỉ định Python 3.12+ để chạy bước đối chiếu. [Cách tái lập kiểm thử](../evaluation/README.md)

## Kiểm tra độc lập trên Chrome

| Thao tác của người dùng mới | Kết quả cần quan sát |
|---|---|
| Mở PDF từ máy/mạng mới và bấm link demo | Trang HTTPS tải được, cho phép kiểm tra trực tiếp |
| Tải ZIP, giải nén, chọn **Load unpacked**, ghim tiện ích | Chrome nhận Manifest V3 và hiển thị ScamLens VN trên thanh công cụ |
| Mở tab HTTP(S) tổng hợp, bấm **Chụp tab hiện tại** | Có xem trước, tên miền mặc định tắt, chưa có lượt gửi trước khi đồng ý |
| Đổi vùng cắt, đồng ý và gửi với tên miền tắt. Lặp lại với tên miền bật | Cả hai lần dùng `surface_type=webpage`. Chỉ lượt có đồng ý chia sẻ chứa `page_host` và ảnh gửi là vùng cắt |
| Dán tin nhắn có yêu cầu giao OTP và lời nhắc không chia sẻ OTP | Tin nhắn dùng `chat`. Cảnh báo đọc được, lời nhắc bảo mật tránh cảnh báo OTP sai |
| Bật bảo vệ, thử hủy thao tác nút trên trang tổng hợp | Không tự gửi dữ liệu sau khi hủy. Đổi đích yêu cầu quyết định mới |
| Mô phỏng gateway ngừng phản hồi | Thấy trạng thái chưa có kết luận và có thể thử lại sau khi phục hồi |

Ghi thời điểm, phiên bản Chrome, commit, URL kiểm tra và kết quả từng dòng. Chỉ dùng ví dụ tổng hợp. Người kiểm tra dùng PDF và ghi lại bước phải nhờ người phát triển hỗ trợ.

## Nộp bài

1. Kiểm tra hướng dẫn A4 một trang, slide tối đa 10 trang, nguồn ZIP mở được sau khi giải nén, README có cách chạy và khai báo công cụ, video MP4 tối đa 180 giây xem được. Đối chiếu mọi tệp với manifest SHA-256 và URL HTTPS.
2. Đội trưởng dùng tài khoản đăng ký để chọn **Nộp bài** trên trang cuộc thi. Đi theo cổng do Ban tổ chức mở, tải các tệp và điền các trường thực tế theo màn hình. Xem lại quyền truy cập URL và xác nhận nộp.
3. Lưu biên nhận và timestamp riêng cùng checksum đợt nộp. Giữ nguyên bản đã nộp qua hết 11/12/2026 và theo dõi khả dụng.

[Kịch bản thu hình](demo-script.md) · [Trạng thái 21 thẻ](../ai_artifacts/docs/finalization-matrix.md)
