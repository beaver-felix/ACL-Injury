# Tiêu chí nghiệm thu bản dự thi

Đối chiếu 21 thẻ trong [Kanban](../plans/kanban.md). B05 là mã điều phối của phiên finalization, Member B, mode IMPLEMENTATION. PR #3 squash-merge vào `0808f58`. Nhánh `release/final-submission` bắt đầu ở `70aff16` trên main và phục hồi mã runtime đã kiểm chứng của PR #3. Xem lệnh, kết quả và giới hạn trong [báo cáo tích hợp](mvp-integration-report.md). Bảng này lưu bằng chứng thực hiện. GitHub Issues/Projects giữ trạng thái điều phối khi board được cấu hình.

| Thẻ | Trạng thái | Đã làm và bằng chứng | Tiêu chí còn mở và bước tiếp theo |
|---|---|---|---|
| A00 | AWAITING_HUMAN_ACCEPTANCE | Brief, thiết kế và luồng UI trong PR #2 và PR #3 | A/B/C xác nhận luồng, FAQ và phạm vi |
| A01 | AWAITING_HUMAN_ACCEPTANCE | MV3, activeTab, crop/text, kiểm tra popup multipart và tên miền bật/tắt | Người thử mới cài ZIP và chụp tab từ thanh công cụ Chrome |
| A02 | VERIFIED | Web và popup dùng chung adapter, xử lý kết quả và lỗi. Demo thử nghiệm phân biệt fixture và model | Chạy lại bằng ZIP trỏ origin chính thức khi có URL |
| A03 | BLOCKED | Chromium kiểm tra đích click/form, trang hẹp, crop bàn phím và mạng gửi | Xác nhận Chrome sạch và chạy E2E từ mạng ngoài |
| A04 | PARTIAL | Tám slide tiếng Việt, hướng dẫn và kịch bản ca tổng hợp đã chuẩn bị | Xác nhận đường dẫn demo công khai trong hướng dẫn |
| A05 | BLOCKED | Slide PDF 8 trang, hướng dẫn PDF 1 trang A4 | Kết xuất lại tài liệu với URL HTTPS đã thử và duyệt UI |
| A06 | AWAITING_HUMAN_ACCEPTANCE | Checklist kiểm thử bằng PDF trên máy và profile sạch | Người thử độc lập làm theo PDF sau khi có đường dẫn và ghi kết quả |
| B00 | PARTIAL | PR #1 có schema nền. PR #3 đưa hợp đồng multipart vào runtime, có schema, kiểm tra tương thích và CI | B xác nhận quyết định freeze và quyền, ngân sách hạ tầng |
| B01 | PARTIAL | Go thay FastAPI, Docker có ba image và health nội bộ | Đo health qua HTTPS công khai |
| B02 | PARTIAL | Go ký HMAC lên gateway, kiểm tra ảnh và payload, có timeout và no-store | Thử model thật từ mạng ngoài và lưu revision triển khai |
| B03 | PARTIAL | Giới hạn request, lưu lượng và đồng thời, từ chối fixture ngoài test, Go vet/race PASS | Xác nhận cấu hình ingress, tải và quyền trên máy đích |
| B04 | BLOCKED | README, ZIP có origin cấu hình được, quy trình khóa phiên bản và rollback | Xác minh ZIP công khai, tài nguyên và smoke ngoài mạng |
| B05 | PARTIAL | Gói nguồn từ commit, ZIP extension và manifest SHA-256 local | Chốt tag và digest triển khai sau xác nhận của B, giữ hosting tới 11/12 |
| B06 | BLOCKED | Checklist định dạng, thao tác nộp và lưu biên nhận | Cần URL, bộ tệp cuối và đội trưởng nộp trên cổng |
| C00 | SUPERSEDED | CPU ONNX thay Gemini. GLiClass/SigLIP 2 ghim revision, OCR tiếng Việt và response có schema | Xác nhận năng lực máy công khai thay cho quota API AI |
| C01 | VERIFIED | Text/ảnh/mixed, OCR, ONNX sidecar và kiểm tra inference, schema và preprocessing | Giữ đúng bundle trên máy đích |
| C02 | VERIFIED | Fallback chưa đủ bằng chứng, không dùng fixture trong production, 12 ca dev và lexical baseline | Thử lại tình huống dịch vụ ngừng trả lời từ mạng ngoài |
| C03 | PARTIAL | Tập 30 ca tách dev/holdout, 24 lượt kiểm tra OTP trên model CPU và freeze phiên bản | Tạo bộ mới và lấy hai lượt gán nhãn độc lập |
| C04 | VERIFIED | Theo protocol hồi quy tổng hợp, 18 ca so ONNX với lexical baseline. Có số đếm và giới hạn rõ | Gán nhãn độc lập cần thiết nếu đánh giá khả năng tổng quát hóa |
| C05 | PARTIAL | Kịch bản tiếng Việt và bản ghi web local với đầu ra ONNX thật | Đội trưởng duyệt bản ghi và bổ sung cảnh Chrome nếu dùng cho bài nộp |
| C06 | BLOCKED | Có kiểm tra integrity bundle và bằng chứng model/OTP local | Xem MP4 cuối, chạy AI từ mạng ngoài và xác nhận hạ tầng tới 11/12 |
