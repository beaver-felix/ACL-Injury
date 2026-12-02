# Demo draft — A04

Mở demo local tại `http://127.0.0.1:8081/`. Chọn ba ca tổng hợp từ tập dev. Dán câu yêu cầu chuyển tiền để xác minh, sau đó thử câu lịch họp. Thử ảnh trống để minh họa trường hợp thiếu bằng chứng. Nếu đầu ra khác mong đợi, đọc đúng kết quả trên màn hình. Xem hướng dẫn chạy và cài đặt trong [README](../../README.md).

## Dàn ý 8 slide

1. Bài toán và người dùng gặp yêu cầu chuyển tiền hoặc gửi mã.
2. Quy trình nhận diện, dừng và xác minh qua kênh chính thức.
3. Một giao diện chung cho Chrome và web.
4. Kiến trúc Go control plane, gateway và ONNX sidecar.
5. Vai trò Tesseract, GLiClass, SigLIP 2 và chính sách bằng chứng.
6. Kết quả holdout trong báo cáo đánh giá, với cỡ mẫu và phạm vi tổng hợp.
7. Quyền activeTab, crop, đồng ý gửi, dữ liệu tối thiểu.
8. Hạn chế tiếng Việt OCR, hiệu năng và kiểm tra trước phát hành.

## Kịch bản 165 giây

- 0–25 giây. Giới thiệu một tin nhắn yêu cầu chuyển tiền tổng hợp.
- 25–65 giây. Mở extension, chụp tab tổng hợp, cắt và xác nhận trước khi gửi.
- 65–95 giây. Đọc kết quả đang hiển thị và cách kiểm tra qua bên liên quan.
- 95–130 giây. Dùng web demo với tin nhắn bình thường và ảnh thiếu nội dung.
- 130–165 giây. Trình bày kết quả đánh giá và giới hạn, rồi kết thúc bằng cách dùng bản demo.
