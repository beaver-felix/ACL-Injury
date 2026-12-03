# Kịch bản demo ScamLens VN

Mục tiêu 2 phút 45 giây. Thu màn hình trình duyệt đang chạy cùng bản phát hành trong manifest. Bản local đã trả suspicious cho ảnh “Gửi mã OTP cho tôi”, safe cho ví dụ tra hóa đơn và unknown cho “Thông báo chờ xử lý.”. Dùng profile Chrome riêng, chỉ mở tab tổng hợp, tắt thông báo và che thông tin tài khoản nếu xuất hiện. Web demo không yêu cầu đăng nhập. Trước khi quay, xác nhận trang trả kết quả **Mô hình AI thực tế** cho cả hai ví dụ chính. Đọc đúng đầu ra hiển thị nếu kết quả thay đổi.

| Thời lượng | Hình ảnh và thao tác | Lời dẫn |
|---|---|---|
| 00:00–00:20 | Mở trang web hoặc tab tổng hợp có ảnh OTP trong bộ hồ sơ quay. | “Một tin nhắn thúc giục gửi mã có thể xuất hiện đúng lúc chúng ta đang cần xử lý việc gấp. ScamLens VN giúp xem dấu hiệu đáng chú ý trước khi quyết định.” |
| 00:20–00:55 | Mở tiện ích từ thanh công cụ. Chụp tab, xem trước và cắt. Để chia sẻ tên miền tắt. Tích đồng ý và bấm **Phân tích**. | “Tôi chọn tab, xem và cắt ảnh ngay trong trình duyệt. Tôi tự quyết định nội dung gửi đi. Tên miền là một lựa chọn riêng.” |
| 00:55–01:20 | Chờ liên tục đến khi ứng dụng hiển thị mức rủi ro và căn cứ. | “Đây là kết quả của mô hình đang chạy. Tôi xem yêu cầu liên quan đến OTP rồi dừng lại để kiểm tra qua kênh chính thức.” |
| 01:20–01:50 | Dán “Bạn có thể tra hóa đơn trong ứng dụng chính thức hoặc gọi tổng đài ghi trên thẻ.” rồi gửi. | “Câu này hướng người dùng đến tổng đài ghi trên thẻ. Kết quả cho thấy vì sao cần nhìn vào ngữ cảnh.” |
| 01:50–02:15 | Dán “Thông báo chờ xử lý.” và cho xem kết quả chưa đủ bằng chứng. | “Khi hệ thống thiếu bằng chứng, tôi có thể thử ảnh rõ hơn hoặc tự xác minh. Một mức rủi ro thấp vẫn cần được kiểm tra.” |
| 02:15–02:45 | Chuyển sang slide kết quả và kết thúc ở trang sản phẩm. | “OCR đọc chữ trong ảnh. Mô hình văn bản và ảnh cung cấp tín hiệu để đánh giá. Trên 18 ca tổng hợp đã dùng trước đó, mô hình phát hiện 9/9 ca rủi ro và không cảnh báo nhầm trên 6 ca lành tính, trong đó một ca chưa đủ bằng chứng. Nhóm cần một bộ mới có nhãn độc lập để kiểm tra khả năng áp dụng rộng hơn.” |

## Xuất tệp

- Lưu đầu ra MP4 H.264 ở 1080p hoặc 720p, với âm thanh AAC nếu thu lời dẫn. Giữ tổng thời lượng tối đa 180 giây. Bổ sung phụ đề tiếng Việt đọc được.
- Phát hết tệp sau khi xuất. Kiểm tra chữ, âm thanh, thời lượng, tính liên tục trong lúc chờ phân tích và URL hiển thị. Quay lại đoạn có sai lệch phiên bản, dữ liệu cá nhân hoặc kết quả không phù hợp lời dẫn.
- Nếu quay luồng local, giữ đúng địa chỉ hiển thị. Chỉ dùng URL HTTPS đã xác minh khi quay bản công khai. Ghi phiên bản, thời lượng và SHA-256 vào manifest.
