"""Render the two Vietnamese MoMo Tech Contest PDFs with ReportLab."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

INK = "#10273B"
MUTED = "#466171"
PAPER = "#F4F8F8"
TEAL = "#056C61"
MINT = "#99EBD2"
WHITE = "#FFFFFF"
AMBER = "#8A4B10"
DECK_SIZE = (960, 540)
EVALUATION_URL = (
    "https://github.com/beaver-felix/ACL-Injury/blob/"
    "0808f5836fdd824ca1357a04cd9334edd0ee3459/evaluation/README.md"
)


def text(canvas, value, x, y, size, color=INK, font="Body"):
    canvas.setFillColor(HexColor(color))
    canvas.setFont(font, size)
    canvas.drawString(x, y, value)


def paragraph(canvas, value, x, y, width, size, *, color=INK, font="Body", leading=None):
    line = ""
    for word in value.split():
        candidate = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(candidate, font, size) > width and line:
            text(canvas, line, x, y, size, color, font)
            y -= leading or size * 1.43
            line = word
        else:
            line = candidate
    if line:
        text(canvas, line, x, y, size, color, font)
    return y - (leading or size * 1.43)


def rect(canvas, x, y, width, height, color):
    canvas.setFillColor(HexColor(color))
    canvas.rect(x, y, width, height, fill=1, stroke=0)


def link(canvas, label, url, x, y, size):
    text(canvas, label, x, y, size, TEAL, "Bold")
    width = pdfmetrics.stringWidth(label, "Bold", size)
    canvas.linkURL(url, (x, y - 3, x + width, y + size), relative=0)


def new_canvas(path, size, title):
    canvas = Canvas(str(path), pagesize=size, invariant=1, pageCompression=1)
    canvas.setTitle(title)
    canvas.setAuthor("ACL Injury")
    return canvas


def slide(canvas, number, title, subtitle=None):
    rect(canvas, 0, 0, 960, 540, PAPER)
    rect(canvas, 50, 476, 32, 5, TEAL)
    text(canvas, title, 50, 418, 36, font="Bold")
    if subtitle:
        paragraph(canvas, subtitle, 51, 372, 850, 20, color=MUTED)
    text(canvas, "ScamLens VN", 50, 35, 12, MUTED, "Bold")
    text(canvas, f"{number:02d}", 887, 35, 12, MUTED)


def columns(canvas, items, y=283):
    width = (860 - (len(items) - 1) * 30) / len(items)
    for index, (heading, body) in enumerate(items):
        x = 50 + index * (width + 30)
        rect(canvas, x, y + 22, width, 2, TEAL)
        body_y = paragraph(canvas, heading, x, y - 22, width, 24, font="Bold")
        paragraph(canvas, body, x, body_y - 16, width, 18, color=MUTED)


def render_slides(path, public_url):
    canvas = new_canvas(path, DECK_SIZE, "ScamLens VN | MoMo Tech Contest 2026")

    rect(canvas, 0, 0, 960, 540, INK)
    rect(canvas, 562, 0, 398, 540, "#DFF5EE")
    rect(canvas, 50, 422, 38, 6, MINT)
    text(canvas, "ACL Injury", 50, 385, 17, MINT, "Bold")
    text(canvas, "ScamLens VN", 50, 303, 58, WHITE, "Bold")
    paragraph(canvas, "Kiểm tra tin nhắn và ảnh đáng ngờ trước khi chuyển tiền hoặc chia sẻ mã.", 53, 239, 452, 24, color=WHITE)
    text(canvas, "MoMo Tech Contest 2026", 53, 52, 16, MINT)
    rect(canvas, 605, 171, 310, 204, WHITE)
    rect(canvas, 605, 367, 310, 8, TEAL)
    text(canvas, "Tin nhắn giả lập", 628, 325, 16, TEAL, "Bold")
    paragraph(canvas, "Gửi mã OTP cho tôi để xác minh.", 628, 275, 255, 28, font="Bold")
    text(canvas, "Ví dụ đầu vào", 628, 194, 13, MUTED)
    canvas.showPage()

    slide(canvas, 2, "Khoảnh khắc trước khi chia sẻ mã",
          "Người mua bán online và người mới dùng ví điện tử thường phải tự đánh giá yêu cầu ngay trong cuộc trò chuyện.")
    columns(canvas, [
        ("Áp lực thời gian", "Một tin nhắn tự xưng là bộ phận hỗ trợ có thể thúc giục chuyển tiền hoặc gửi OTP."),
        ("Thông tin nằm trong ảnh", "Ảnh chụp có thể chứa nội dung mà bộ lọc từ khóa trên văn bản bỏ qua."),
        ("Quyết định của người dùng", "Người dùng cần biết dấu hiệu nào đáng chú ý và nên xác minh qua kênh nào."),
    ])
    canvas.showPage()

    slide(canvas, 3, "Cách ScamLens VN hỗ trợ xác minh",
          "Dùng cùng luồng phân tích khi mở trang web hoặc tiện ích Chrome.")
    columns(canvas, [
        ("Chọn nội dung", "Dán tin nhắn, tải ảnh hoặc chụp tab từ tiện ích. Có thể cắt ảnh ngay trong trình duyệt."),
        ("Đồng ý gửi", "Kiểm tra phần xem trước rồi xác nhận từng lượt gửi. Chia sẻ tên miền là lựa chọn riêng của ảnh chụp tab."),
        ("Đọc kết quả", "Xem mức rủi ro, dấu hiệu được hệ thống nhận diện và bước tiếp theo để tự xác minh."),
    ])
    canvas.showPage()

    slide(canvas, 4, "Một luồng thử từ tin nhắn đến kết quả",
          "Dùng ví dụ tổng hợp để thử riêng cảnh báo OTP và lời nhắc bảo mật thông thường.")
    columns(canvas, [
        ("Yêu cầu chia sẻ OTP", "Dán hoặc tải ảnh có câu “Gửi mã OTP cho tôi”. Kiểm tra xem đầu ra có dẫn căn cứ liên quan đến yêu cầu gửi mã."),
        ("Lời nhắc bảo mật", "Dùng câu “Không chia sẻ OTP cho bất kỳ ai.” Đọc nguyên văn kết quả và đối chiếu ngữ cảnh."),
    ])
    text(canvas, "Khi thiếu bằng chứng, hãy mở ứng dụng hoặc kênh hỗ trợ chính thức để xác minh.", 50, 93, 17, TEAL, "Bold")
    canvas.showPage()

    slide(canvas, 5, "Kiến trúc triển khai",
          "Chromium và web dùng chung API phân tích multipart. Chỉ lớp Go phía trước cần nhận yêu cầu qua HTTPS.")
    columns(canvas, [
        ("Go control plane", "Phục vụ web và ZIP Chrome. Ký yêu cầu gửi vào gateway bằng HMAC. DuckDB lưu tài khoản và cấu hình."),
        ("Go Vision Gateway", "Giới hạn đồng thời, kiểm tra ảnh và metadata. Tổng hợp điểm, căn cứ và mức rủi ro."),
        ("ONNX Runtime", "Python dùng Tesseract để đọc chữ và ONNX Runtime để chạy mô hình định dạng ONNX trên CPU. Gateway và dịch vụ suy luận nằm trong mạng Compose riêng."),
    ])
    canvas.showPage()

    slide(canvas, 6, "Phân tích cả nội dung chữ và ảnh",
          "Ảnh có thể chứa lời thúc giục dạng chữ, dấu hiệu hình ảnh hoặc cả hai.")
    columns(canvas, [
        ("Tesseract OCR", "Đọc chữ tiếng Việt và tiếng Anh để tìm dấu hiệu ngay trong ảnh người dùng chọn."),
        ("GLiClass", "Đánh giá ngữ cảnh của tin nhắn và văn bản OCR, bao gồm yêu cầu giao mã hoặc chuyển tiền."),
        ("SigLIP 2", "Trích tín hiệu từ ảnh. Gateway kết hợp tín hiệu ảnh và văn bản với điều kiện về căn cứ."),
    ])
    text(canvas, "Hệ thống có thể trả trạng thái chưa đủ bằng chứng khi tín hiệu yếu.", 50, 93, 17, TEAL, "Bold")
    canvas.showPage()

    slide(canvas, 7, "Kết quả hồi quy trên 18 ca tổng hợp",
          "Bộ ca gồm 9 rủi ro, 6 lành tính và 3 mơ hồ. Các ca từng được dùng và nhãn do AI tạo.")
    rows = [
        ("Chỉ số", "ScamLens VN", "Luật từ vựng"),
        ("Ca rủi ro phát hiện", "9/9", "7/9"),
        ("Ca lành tính báo nhầm", "0/6", "1/6"),
        ("Precision", "100%", "87,50%"),
        ("F1", "100%", "82,35%"),
        ("Ca mơ hồ chưa kết luận", "1/3", "0/3"),
    ]
    for index, row in enumerate(rows):
        y = 310 - index * 31
        if index == 0:
            rect(canvas, 50, y - 8, 860, 31, TEAL)
        elif index % 2:
            rect(canvas, 50, y - 8, 860, 31, WHITE)
        for x, value in zip((65, 503, 702), row):
            text(canvas, value, x, y, 17, WHITE if index == 0 else INK, "Bold" if index == 0 else "Body")
    paragraph(canvas, "18/18 phản hồi hợp lệ. Một ca lành tính và một ca mơ hồ trả UNKNOWN. CPU ở bản đo local: 21aff1c, p50 575 ms, p95 712 ms. Cần bộ mới có nhãn độc lập trước khi suy rộng kết quả.", 50, 121, 847, 15, color=MUTED)
    link(canvas, "Phương pháp và benchmark gốc của PR #3", EVALUATION_URL, 50, 62, 13)
    canvas.showPage()

    slide(canvas, 8, "Quyền riêng tư và giới hạn sử dụng")
    columns(canvas, [
        ("Phạm vi ảnh do bạn chọn", "Tiện ích chỉ chụp tab khi bạn bấm yêu cầu. Bạn xem, cắt và đồng ý trước khi gửi ảnh."),
        ("Không lưu ảnh quét", "Phân tích chạy trên hạ tầng của ứng dụng. Tiện ích có thể tạm dừng thao tác nhạy cảm sau khi bạn bật bảo vệ trên tab."),
        ("Xác minh trước khi hành động", "Rủi ro thấp vẫn cần xác minh độc lập. Tập tổng hợp nhỏ giới hạn những gì có thể kết luận về độ chính xác thực tế."),
    ], y=318)
    if public_url:
        link(canvas, "Mở ScamLens VN", public_url, 50, 83, 18)
    else:
        text(canvas, "Bản chạy local. URL công khai đang chờ xác minh.", 50, 83, 17, AMBER, "Bold")
    canvas.showPage()
    canvas.save()


def render_guide(path, public_url):
    canvas = new_canvas(path, A4, "ScamLens VN | Hướng dẫn sử dụng")
    width, height = A4
    rect(canvas, 0, 0, width, height, PAPER)
    rect(canvas, 0, height - 160, width, 160, INK)
    text(canvas, "Hướng dẫn sử dụng", 40, height - 49, 14, MINT, "Bold")
    text(canvas, "ScamLens VN", 40, height - 97, 40, WHITE, "Bold")
    text(canvas, "Kiểm tra ảnh và tin nhắn đáng ngờ", 42, height - 131, 16, WHITE)

    if public_url:
        link(canvas, public_url, public_url, 40, 646, 12)
        link(canvas, "Tải ZIP Chrome", f"{public_url}/downloads/extension.zip", 40, 624, 12)
        text(canvas, "Trang phân tích mở trực tiếp, không cần tài khoản.", 40, 602, 11, MUTED)
    else:
        text(canvas, "Bản hướng dẫn chạy local", 40, 649, 13, AMBER, "Bold")
        link(canvas, "http://127.0.0.1:8081/", "http://127.0.0.1:8081/", 40, 628, 12)
        text(canvas, "Link dùng sau khi khởi động theo README. URL công khai đang chờ xác minh.", 40, 608, 11, MUTED)

    items = [
        ("1. Thử trên web", "Dán tin nhắn hoặc chọn ảnh PNG, JPEG hay WebP. Ví dụ tổng hợp: “Gửi mã OTP cho tôi”. Chỉ gửi nội dung bạn có quyền chia sẻ."),
        ("2. Cài tiện ích Chrome", "Tải ZIP ở trang demo và giải nén. Mở chrome://extensions, bật Developer mode, chọn Load unpacked và trỏ đến thư mục có manifest.json. Ghim ScamLens VN. Mở một tab HTTP(S) rồi bấm Chụp tab hiện tại."),
        ("3. Cắt ảnh và đồng ý gửi", "Xem trước và cắt phần chứa thông tin riêng tư. Ô chia sẻ tên miền mặc định tắt. Chọn ô đồng ý rồi bấm Phân tích. Sau khi đổi vùng cắt hoặc cách chia sẻ, xác nhận lại."),
        ("4. Đọc kết quả và xử lý lỗi", "Xem mức rủi ro, dấu hiệu và gợi ý xác minh. Với rủi ro thấp hoặc chưa đủ bằng chứng, hãy kiểm tra qua kênh chính thức. Nếu lỗi, bấm Làm lại, chọn ảnh rõ hơn hoặc dán nội dung đã lược dữ liệu riêng tư."),
    ]
    y = 554
    for heading, body in items:
        rect(canvas, 40, y + 18, width - 80, 1, "#C7DEDB")
        text(canvas, heading, 40, y, 16, font="Bold")
        y = paragraph(canvas, body, 40, y - 22, width - 80, 12, color=MUTED) - 35

    text(canvas, "Giữ mã OTP cho riêng bạn. Tự mở kênh chính thức để xác minh.", 40, 47, 12, TEAL, "Bold")
    canvas.showPage()
    canvas.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--font-dir", type=Path, default=Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts")
    parser.add_argument("--public-url", help="HTTPS origin already verified by the release operator")
    args = parser.parse_args()
    public_url = args.public_url
    if public_url:
        public_url = public_url.rstrip("/")
        url = urlsplit(public_url)
        if (
            url.scheme != "https" or not url.hostname or url.username or url.password
            or url.path or url.query or url.fragment
        ):
            parser.error("--public-url must be a verified HTTPS origin")

    pdfmetrics.registerFont(TTFont("Body", str(args.font_dir / "arial.ttf")))
    pdfmetrics.registerFont(TTFont("Bold", str(args.font_dir / "arialbd.ttf")))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    render_slides(args.output_dir / "slides.pdf", public_url)
    render_guide(args.output_dir / "guide.pdf", public_url)


if __name__ == "__main__":
    main()
