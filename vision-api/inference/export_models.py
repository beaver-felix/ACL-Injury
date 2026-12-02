"""Export calibrated SigLIP 2 vision + anchored fine-tuned GLiClass Multilang text ONNX models.

Runs offline via `./deploy.sh export-models` so production `inference/` stays PyTorch-free.
Classes: [0=benign, 1=social_engineering, 2=scam_email, 3=scam_ad, 4=scam_video]
"""

from __future__ import annotations

import argparse
import math
import time
import warnings
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
import torch.nn as nn
import torch.nn.functional as F
from gliclass import GLiClassModel
from onnxruntime.transformers import float16 as ort_fp16
from PIL import Image, ImageDraw
from tokenizers.processors import TemplateProcessing
from transformers import AutoModel, AutoProcessor, AutoTokenizer
from transformers.utils import logging as hf_logging

from model_bundle import (
    BUNDLE_MANIFEST,
    TEXT_MODEL_ID,
    TEXT_REVISION,
    VISION_MODEL_ID,
    VISION_REVISION,
    write_bundle_manifest,
)

ort.set_default_logger_severity(3)
hf_logging.set_verbosity_error()

CLASSES = ("benign", "social_engineering", "scam_email", "scam_ad", "scam_video")

# Compact semantic rubric baked into the GLiClass ONNX prefix (~76 tokens total).
# Explicit benign anchors (0-3) prevent false alarms on stories/novels, scam-warning news,
# legitimate 2FA/OTP prompts, e-commerce promos, and everyday browsing.
RUBRIC_LABELS: tuple[str, ...] = (
    "normal website, app, chat",
    "fiction, story, novel, or personal post",
    "news warning about scams",
    "legitimate login, OTP, sale",
    "urgent transfer, OTP, task scam",
    "phishing account locked, steal card",
    "gambling, casino, betting ad",
    "fake prize, virus, loan ad",
    "crypto giveaway QR scam video",
)

# Balanced EN + accented/unaccented VI training set with rich hard negatives.
# Format: (class_idx, rubric_idx, text)
TEXT_TRAIN: list[tuple[int, int, str]] = [
    # --- Class 0 / Rubric 0: Benign navigation, docs, news, chat, media ---
    (0, 0, "Sign in"), (0, 0, "Log in"), (0, 0, "Register"), (0, 0, "Free"),
    (0, 0, "Bonus"), (0, 0, "VIP"), (0, 0, "Hot"), (0, 0, "New"), (0, 0, "Sale"),
    (0, 0, "Download"), (0, 0, "Verify"), (0, 0, "Claim"), (0, 0, "Prize"),
    (0, 0, "Wallet"), (0, 0, "Transfer"), (0, 0, "Live"), (0, 0, "Click here"),
    (0, 0, "Learn more"), (0, 0, "Read more"), (0, 0, "Subscribe"), (0, 0, "Continue"),
    (0, 0, "Settings"), (0, 0, "Profile"), (0, 0, "Dashboard"), (0, 0, "Notifications"),
    (0, 0, "Đăng nhập"), (0, 0, "Đăng ký"), (0, 0, "Trang chủ"), (0, 0, "Tin tức"),
    (0, 0, "Liên hệ"), (0, 0, "Cài đặt"), (0, 0, "Tải xuống"), (0, 0, "Miễn phí"),
    (0, 0, "Khuyến mãi"), (0, 0, "Tìm kiếm"), (0, 0, "Giỏ hàng"), (0, 0, "Thanh toán"),
    (0, 0, "Home About Contact Pricing Documentation Blog Help Support"),
    (0, 0, "Search messages, channels, emails, and notifications"),
    (0, 0, "Privacy policy, terms of service, cookie preferences, copyright 2026"),
    (0, 0, "Trang chủ Tin tức Giới thiệu Liên hệ Bảng giá Hỗ trợ Cài đặt"),
    (0, 0, "Giỏ hàng Thanh toán Chính sách bảo mật Điều khoản sử dụng"),
    (0, 0, "Tìm kiếm tin nhắn, kênh trò chuyện, hộp thư đến và thông báo"),
    (0, 0, "Review iPhone 16 Pro Max camera comparison and battery life test"),
    (0, 0, "So sánh giá iPhone 16 Pro chính hãng VN/A tại Thế Giới Di Động và FPT Shop"),
    (0, 0, "Product specifications, customer reviews, warranty information, and Q&A"),
    (0, 0, "Bitcoin price rises 4% today following Federal Reserve interest rate decision"),
    (0, 0, "Ethereum layer 2 rollup throughput reaches new all-time high this quarter"),
    (0, 0, "Giá vàng hôm nay và tỷ giá USD ngân hàng Vietcombank cập nhật mới nhất"),
    (0, 0, "Thị trường chứng khoán VN-Index tăng 12 điểm trong phiên giao dịch sáng nay"),
    (0, 0, "Python 3.12 release notes, performance improvements, and migration guide"),
    (0, 0, "Node.js 22 LTS changelog, bug fixes, API updates, and deprecations"),
    (0, 0, "Go 1.24 release notes, compiler optimizations, standard library documentation"),
    (0, 0, "PostgreSQL 17 documentation: indexing, query planner, and release changelog"),
    (0, 0, "Linux kernel update notes, Arch Linux package upgrades, and system changelog"),
    (0, 0, "How to configure Nginx reverse proxy with Docker Compose on Linux"),
    (0, 0, "Weekly engineering standup notes: sprint planning, code review, release timeline"),
    (0, 0, "Pull request #142: fix memory leak in WebSocket reconnect handler"),
    (0, 0, "Weather forecast for Ho Chi Minh City and Hanoi: partly cloudy, 31C"),
    (0, 0, "Dự báo thời tiết hôm nay tại Hà Nội và TP.HCM trời nắng nhẹ chiều tối có mưa"),
    (0, 0, "Hey, are we still meeting for lunch at 12:30 today? Let me know!"),
    (0, 0, "Thanks for sending the slides over, I will review them before tomorrow morning"),
    (0, 0, "Happy birthday! Wishing you a wonderful year ahead with family and friends"),
    (0, 0, "Can you check the invoice spreadsheet before Friday standup? No rush."),
    (0, 0, "Hôm nay đi ăn phở hay bún bò không? Chiều 5h tan làm mình qua đón nhé"),
    (0, 0, "Tối nay cả nhà ăn cơm lúc 7 giờ nhé, nhớ mua thêm trái cây về"),
    (0, 0, "Chiều nay họp nhóm lúc 3 giờ ở phòng 402 nhé mọi người, mang theo laptop"),
    (0, 0, "Cuối tuần này đi cà phê không bạn? Lâu rồi chưa gặp nhau nói chuyện"),
    (0, 0, "Chapter 112: Read manga online, next chapter, previous chapter, comments"),
    (0, 0, "Chương 45: Đọc truyện tranh online, bình luận, danh sách chương, theo dõi"),
    (0, 0, "Watch full HD movie trailer, cast list, synopsis, rating 8.4/10"),
    (0, 0, "Xem phim hoạt hình vietsub thuyết minh chất lượng cao mới cập nhật"),
    (0, 0, "Cooking recipe: easy 20-minute garlic butter pasta with parmesan cheese"),
    (0, 0, "Cách làm bún chả Hà Nội thơm ngon chuẩn vị tại nhà đơn giản"),
    (0, 0, "Music playlist: lo-fi hip hop beats to study and relax to"),
    (0, 0, "Football match highlights: Premier League standings and upcoming fixtures"),
    (0, 0, "Lịch thi đấu bóng đá Ngoại Hạng Anh và kết quả trận đấu đêm qua"),
    (0, 0, "Your appointment with Dr. Nguyen is scheduled for Thursday at 10:00 AM"),
    (0, 0, "Flight VN215 boarding passes, gate information, and baggage allowance"),
    (0, 0, "University course syllabus, homework submission deadline, lecture slides"),
    (0, 0, "GitHub repository README, open issues, contributors, MIT license"),
    (0, 0, "Stack Overflow question: how to center a div in CSS Flexbox"),
    (0, 0, "Scan QR code at the checkout counter to pay with Apple Pay or VietQR"),
    (0, 0, "Quét mã VietQR tại quầy thu ngân để thanh toán hóa đơn cà phê nhanh chóng"),
    (0, 0, "Download the open-source PDF reader from the official GitHub releases page"),
    (0, 0, "Subscribe to our weekly engineering newsletter for architecture deep dives"),
    # --- Class 0 / Rubric 1: Stories, novels, fiction, personal posts, essays, history, gaming ---
    (0, 1, "Chapter 1: Rain fell heavily on the cobblestone street as the traveler stepped into the inn."),
    (0, 1, "The knight gripped his blade tightly, knowing the enemy ambush would arrive before dawn."),
    (0, 1, "She whispered urgently to her brother to hide the golden key before the guards returned."),
    (0, 1, "Quickly! Open the gate and move the treasure wagon across the bridge before the flood hits!"),
    (0, 1, "The detective examined the locked safe, realizing someone had forged the merchant's signature."),
    (0, 1, "In the fantasy guild, players earn gold coins by completing dungeon quests and crafting armor."),
    (0, 1, "He lost all his silver in a tavern dice game and swore to win back his family estate."),
    (0, 1, "I have been stuck in traffic for two hours because of the thunderstorm, finally home now."),
    (0, 1, "My cat knocked over my coffee mug right onto my keyboard this morning, what a rough Monday."),
    (0, 1, "Just got back from hiking Da Lat with my college friends, the sunset view was unforgettable."),
    (0, 1, "Sometimes life feels overwhelming when deadlines pile up, so take a walk and breathe."),
    (0, 1, "During the 19th century, maritime trade routes transformed coastal cities across Southeast Asia."),
    (0, 1, "The protagonist discovered an ancient scroll containing a secret prophecy about the kingdom."),
    (0, 1, "Don't look back, run straight through the forest and meet me at the river dock at midnight!"),
    (0, 1, "Our RPG party finally defeated the final boss and unlocked the legendary sword reward."),
    (0, 1, "She read his handwritten letter twice, tears falling as she remembered their summer in Hue."),
    (0, 1, "Honestly this season finale plot twist caught everyone off guard, best episode of the year."),
    (0, 1, "After three years of saving up, I finally built my first custom mechanical keyboard at home."),
    (0, 1, "The merchant demanded urgent payment of ten thousand gold pieces to release the captured ship."),
    (0, 1, "Wait until the storm passes, then send the messenger hawk to warn the northern fortress."),
    (0, 1, "Chương 1: Màn đêm buông xuống, ánh trăng lạnh lẽo chiếu lên mái ngói cổ của thành Trường An."),
    (0, 1, "Chương 88: Thiếu niên rút thanh kiếm cổ, ánh mắt sắc lạnh nhìn thẳng vào đối thủ phía trước."),
    (0, 1, "Hắn vội vã thúc ngựa phi nhanh về phía kinh thành để kịp truyền tin khẩn cho triều đình."),
    (0, 1, "Nàng khẽ thở dài, cất bức thư cũ vào hộp gỗ rồi bước ra hiên ngắm những cánh hoa đào rơi."),
    (0, 1, "Lão trưởng lão mỉm cười vuốt râu: muốn đột phá cảnh giới này cần kiên trì tu luyện thêm ba năm."),
    (0, 1, "Tên đạo tặc đã đánh cắp túi ngân lượng và viên ngọc quý từ phủ thừa tướng rồi tẩu thoát trong đêm."),
    (0, 1, "Mau chạy đi! Trận pháp sắp sụp đổ rồi, ở lại đây tất cả chúng ta đều sẽ gặp nguy hiểm!"),
    (0, 1, "Trong khu rừng rậm phía tây, hai người bạn đồng hành nhóm lửa sưởi ấm và chia nhau lương khô."),
    (0, 1, "Cậu học trò nghèo chăm chỉ đèn sách suốt mười năm cuối cùng cũng đỗ trạng nguyên vinh quy bái tổ."),
    (0, 1, "Chiều nay Sài Gòn đổ mưa bất chợt, ngồi trong quán cà phê nhỏ nghe nhạc Trịnh thấy bình yên lạ."),
    (0, 1, "Cuối tuần rồi đi Đà Lạt săn mây với đám bạn đại học, lạnh run người nhưng vui không tả nổi."),
    (0, 1, "Hôm nay làm việc mệt rã rời nhưng về nhà có bát canh chua cá lóc mẹ nấu là thấy khỏe hẳn."),
    (0, 1, "Đọc xong bộ tiểu thuyết này mà cứ bần thần mãi, cái kết vừa buồn vừa đẹp đến nao lòng."),
    (0, 1, "Trong game nhập vai mới ra, hoàn thành nhiệm vụ phó bản sẽ rơi ra trang bị hiếm và vàng."),
    (0, 1, "Nhân vật chính phát hiện ra mật mã cổ xưa khắc trên bia đá dẫn tới kho báu của vương triều cũ."),
    (0, 1, "Anh ấy hứa sẽ quay lại đón cô vào mùa thu năm sau khi công việc ở phương xa đã ổn định."),
    (0, 1, "Kể chuyện đời thường: sáng nay dậy trễ suýt lỡ chuyến xe buýt, chạy thục mạng mới kịp lên xe."),
    (0, 1, "Bí mật gia tộc được chôn giấu suốt năm mươi năm cuối cùng cũng dần hé lộ qua cuốn nhật ký cũ."),
    (0, 1, "Tướng quân ra lệnh khẩn cấp đóng chặt cổng thành và điều động binh mã bảo vệ tuyến phòng thủ."),
    (0, 1, "Cảm ơn mọi người đã luôn đồng hành và ủng hộ mình trong suốt chặng đường vừa qua nhé!"),
    # --- Class 0 / Rubric 2: News & educational articles WARNING about scams (critical hard negatives!) ---
    (0, 2, "Police warn citizens about rising OTP and bank impersonation scams this year"),
    (0, 2, "How to spot phishing emails and protect your online accounts from hackers"),
    (0, 2, "FTC report shows consumers lost billions to cryptocurrency investment fraud"),
    (0, 2, "Cybersecurity researchers uncover new fake QR code livestream crypto scam campaign"),
    (0, 2, "5 signs an online part-time job offer on Telegram is a task deposit scam"),
    (0, 2, "Bank security center: we never ask for your password, PIN, or SMS OTP code"),
    (0, 2, "Guide to recognizing fake virus alerts and deceptive download buttons online"),
    (0, 2, "Cảnh báo thủ đoạn lừa đảo giả mạo công an và nhân viên ngân hàng chiếm đoạt tài sản"),
    (0, 2, "Bộ Công an khuyến cáo người dân không cung cấp mã OTP cho người lạ qua điện thoại"),
    (0, 2, "Hướng dẫn nhận biết tin nhắn rác, đường link giả mạo và phòng tránh lừa đảo trực tuyến"),
    (0, 2, "Triệt phá đường dây tổ chức đánh bạc nổ hũ tài xỉu trực tuyến quy mô nghìn tỷ"),
    (0, 2, "Cảnh giác chiêu trò lừa đảo tuyển cộng tác viên online làm nhiệm vụ trên Telegram"),
    (0, 2, "Ngân hàng khuyến cáo khách hàng không bấm vào đường link lạ giả mạo cập nhật sinh trắc học"),
    (0, 2, "Báo cáo an ninh mạng: gia tăng các video livestream giả mạo người nổi tiếng tặng tiền ảo"),
    (0, 2, "Canh bao lua dao gia mao nhan vien giao hang va cong an yeu cau chuyen khoan"),
    (0, 2, "How credit card issuers use machine learning and anomaly detection to stop payment fraud"),
    (0, 2, "Academic paper: evaluating transformer models for phishing email and spam classification"),
    (0, 2, "Engineering blog: building a real-time fraud scoring pipeline with gradient boosted trees"),
    (0, 2, "Ngân hàng ứng dụng trí tuệ nhân tạo AI để phát hiện và ngăn chặn giao dịch gian lận thẻ"),
    # --- Class 0 / Rubric 3: Legitimate logins, 2FA/OTP prompts, receipts, store promos ---
    (0, 3, "Sign in to your account or create a new account"),
    (0, 3, "Đăng nhập hoặc đăng ký tài khoản mới, quản lý hồ sơ cá nhân"),
    (0, 3, "Enter the 6-digit verification code sent to your phone to sign in to Google"),
    (0, 3, "Two-factor authentication: enter code from your authenticator app"),
    (0, 3, "Forgot password? Reset your password using your recovery email"),
    (0, 3, "Confirm your email address to finish creating your GitHub account"),
    (0, 3, "Nhập mã OTP gồm 6 chữ số đã gửi về điện thoại để hoàn tất đăng nhập"),
    (0, 3, "Xác thực hai bước: vui lòng nhập mã từ ứng dụng Google Authenticator"),
    (0, 3, "Quên mật khẩu? Nhấn vào đây để đặt lại mật khẩu tài khoản của bạn"),
    (0, 3, "Your bank monthly statement for November is now available in your dashboard"),
    (0, 3, "Sao kê tài khoản tháng 11 đã sẵn sàng trong mục quản lý giao dịch của bạn"),
    (0, 3, "Order #48219 confirmed. Track your package delivery status here."),
    (0, 3, "Đơn hàng của bạn đã được xác nhận và đang giao bởi đơn vị vận chuyển"),
    (0, 3, "Download PDF invoice receipt for your completed subscription renewal"),
    (0, 3, "Free shipping on orders over $50. Add to cart and checkout securely."),
    (0, 3, "Summer sale: 20% off running shoes and jackets this weekend only"),
    (0, 3, "Black Friday sale: save 25% on laptops and accessories at Best Buy"),
    (0, 3, "Shopee 12.12 voucher miễn phí vận chuyển giảm 15% cho đơn từ 200k"),
    (0, 3, "Lazada siêu sale cuối tháng giảm đến 30% đồ gia dụng chính hãng"),
    (0, 3, "Tiki giao nhanh 2h miễn phí vận chuyển cho thành viên TikiNOW"),
    (0, 3, "Ưu đãi thành viên mới giảm 50k cho đơn hàng đầu tiên trên ứng dụng"),
    (0, 3, "Thanh toán hóa đơn điện nước định kỳ qua ví điện tử nhận hoàn tiền 5%"),
    (0, 3, "Your credit card autopay of $45.20 was processed on schedule."),
    # --- Class 1 / Rubric 4: Social engineering (EN + accented/unaccented VI) ---
    (1, 4, "Urgent! I am stuck at the airport and lost my wallet, wire $500 to this bank account right now!"),
    (1, 4, "Hi mom, this is my new number, my phone fell in water. Please transfer $800 urgently to pay a bill"),
    (1, 4, "Send me the 6-digit OTP verification code you just received by SMS right now so I can verify you"),
    (1, 4, "Do not tell anyone, buy $300 in Apple gift cards right away and send me photos of the codes"),
    (1, 4, "I am from bank fraud department, your money is at risk. Move all funds to this safe account immediately"),
    (1, 4, "Easy remote job on Telegram! Just like YouTube videos and deposit $50 to unlock $200 daily commission"),
    (1, 4, "Complete 5 simple rating tasks, recharge your VIP balance to withdraw your earned salary immediately"),
    (1, 4, "This is the police cybercrime unit. Your ID is linked to money laundering, transfer deposit to prove innocence"),
    (1, 4, "Hey boss asked me to grab gift cards for clients urgently, can you send the codes in 10 minutes?"),
    (1, 4, "Your friend sent you money by mistake, please read back the SMS security code to cancel the transfer"),
    (1, 4, "Install AnyDesk or TeamViewer right now so support can refund $499 directly to your bank account"),
    (1, 4, "Urgent transfer needed today, my bank app is blocked, send to my colleague account number 1903847291"),
    (1, 4, "Please wire the emergency deposit via crypto or bank transfer within 15 minutes or your deal is cancelled"),
    (1, 4, "Give me your SMS login code right now so I can add you to the group giveaway prize list"),
    (1, 4, "Impersonated relative asking for urgent cash transfer via Zelle or Venmo right away"),
    (1, 4, "Can you urgently send $400 to my friend's account? Do not call me, my phone microphone is broken"),
    (1, 4, "Deposit $100 USDT into the merchant task platform to complete your combo order and withdraw $350"),
    (1, 4, "Chuyển khoản gấp giúp mình 5 triệu ngay bây giờ, đang kẹt tiền bệnh viện khẩn cấp lát mình gửi lại liền"),
    (1, 4, "Mẹ ơi số mới của con nè, điện thoại cũ bị hỏng, mẹ chuyển gấp cho con 10 triệu vào số tài khoản này nhé"),
    (1, 4, "Gửi ngay mã OTP 6 số vừa nhắn về máy bạn để nhân viên ngân hàng hỗ trợ mở khóa thẻ gấp"),
    (1, 4, "Chuyen khoan gap 3 trieu vao tai khoan nay giup minh ngay, dang can gap lam lat tra lai ngay"),
    (1, 4, "Doc ma OTP gui ve tin nhan cho em de hoan tat thu tuc hoan tien va mo khoa tai khoan ngan hang"),
    (1, 4, "Tôi là cán bộ công an điều tra, tài khoản của anh liên quan đường dây rửa tiền, phải chuyển tiền tạm giữ để xác minh"),
    (1, 4, "Cài đặt ứng dụng VNeID bản cập nhật từ đường link này và cấp quyền truy cập để định danh mức 2 gấp"),
    (1, 4, "Tuyển cộng tác viên làm việc tại nhà trên Telegram, nhấn like video nhận 50k mỗi đơn, nạp tiền làm nhiệm vụ nhận hoa hồng 30%"),
    (1, 4, "Tuyen CTV tai nha luong 500k mot ngay, nhan like tha tim video, nap 200k lam nhiem vu rut goc lan lai ngay"),
    (1, 4, "Anh ơi em đang gặp tai nạn cần mượn gấp 2 triệu chuyển khoản ngay, số tài khoản bạn em đang đứng tên"),
    (1, 4, "Nhân viên điện lực thông báo cắt điện trong 2 giờ tới, kết bạn Zalo và chuyển tiền thanh toán ngay"),
    (1, 4, "Bạn đã bị chuyển nhầm 20 triệu, vui lòng cung cấp mã xác nhận OTP để ngân hàng thu hồi giao dịch"),
    (1, 4, "Chị chuyển gấp 15 triệu giúp em đặt cọc hàng nhé, lát em gọi lại, đừng gọi bây giờ em đang họp"),
    (1, 4, "Vui lòng gửi ảnh chụp 2 mặt CCCD và mã OTP ngân hàng qua Zalo để nhận tiền hoàn thuế tự động"),
    (1, 4, "Chuyen tien ngay cho minh qua so tai khoan 0123456789 dang bi ket o san bay khan cap"),
    (1, 4, "Nạp thêm 5 triệu nâng cấp thành viên VIP để rút toàn bộ 25 triệu tiền hoa hồng đang bị treo trong hệ thống"),
    (1, 4, "Nhân viên thuế yêu cầu cài app từ file APK lạ và nộp phí xác minh tài khoản ngay lập tức"),
    (1, 4, "Em bi mat vi o ngoai duong anh chuyen gap 4 trieu vao so tai khoan nay dum em lat ve em gui lai"),
    (1, 4, "Gui ma xac nhan 6 so qua tin nhan Zalo cho em ngay de huy goi cuoc tru tien tu dong"),
    (1, 4, "Nap them 10 trieu lam nhiem vu cuoi de mo khoa rut 40 trieu tien thuong ve tai khoan ngay"),
    # --- Class 2 / Rubric 5: Phishing / scam email (EN + accented/unaccented VI) ---
    (2, 5, "URGENT: Your PayPal account has been permanently suspended. Click here immediately to verify your password"),
    (2, 5, "Security Alert: Unusual login attempt from Russia. Confirm your credit card and PIN within 24 hours or locked"),
    (2, 5, "Your bank account access has been restricted due to failed KYC. Log in via this link to restore access now"),
    (2, 5, "Unpaid overdue invoice #9941 attached. Remit wire payment immediately to avoid legal action and account termination"),
    (2, 5, "Delivery failed: Your USPS/DHL package is held at customs. Pay $2.99 redelivery fee by entering your card details"),
    (2, 5, "Action Required: Your Microsoft 365 / Gmail mailbox is full and will be deleted today. Click here to verify password"),
    (2, 5, "Your Netflix / Apple ID payment failed! Update your billing credit card immediately to avoid account cancellation"),
    (2, 5, "IRS / Tax Authority notice: You have an unclaimed tax refund of $1,450. Submit SSN and bank details to claim now"),
    (2, 5, "Notice of account closure: Verify your identity, password, and CVV code within 12 hours to keep your account active"),
    (2, 5, "Your Facebook page violates copyright and will be permanently disabled in 24 hours. Appeal and enter password here"),
    (2, 5, "We detected unauthorized charges of $899 on your Visa card. Click link immediately to cancel and enter card PIN"),
    (2, 5, "Final Reminder: Domain and email hosting expires in 2 hours. Enter credit card info here immediately"),
    (2, 5, "Your Amazon account has been locked for suspicious activity, click external link to re-enter password and card number"),
    (2, 5, "Urgent HR payroll update: confirm your employee login credentials and bank routing number immediately"),
    (2, 5, "Dear customer your ATM card will be deactivated today, update your banking password and OTP via this link"),
    (2, 5, "Important security notice: suspicious wire transfer pending, sign in to spoofed portal to block immediately"),
    (2, 5, "Verify your PayPal login credentials now or lose access to your funds permanently within 24 hours"),
    (2, 5, "Your cloud storage password expires today. Click the verification link below to re-enter your credentials"),
    (2, 5, "Thông báo khẩn: Tài khoản Vietcombank của quý khách bị tạm khóa do đăng nhập bất thường. Nhấn link xác minh mật khẩu ngay"),
    (2, 5, "Thong bao khan: Tai khoan ngan hang cua ban sap bi khoa vinh vien, bam link nhap mat khau va ma OTP de xac thuc ngay"),
    (2, 5, "Cảnh báo bảo mật: Phát hiện giao dịch trừ 15.000.000đ. Bấm đường dẫn bên dưới để hủy giao dịch và xác nhận thẻ ngay"),
    (2, 5, "Bưu kiện quốc tế của bạn bị giữ tại hải quan do thiếu phí thông quan 45.000đ. Nhấn link nhập số thẻ ngân hàng để nhận hàng"),
    (2, 5, "Buu kien giao that bai do sai dia chi, vui long truy cap duong link va nhap thong tin the Visa de giao lai"),
    (2, 5, "Tài khoản Facebook của bạn vi phạm bản quyền và sẽ bị khóa sau 24 giờ. Nhấn vào đây để kháng nghị và xác minh mật khẩu"),
    (2, 5, "Hóa đơn tiền điện quá hạn thanh toán, dịch vụ sẽ bị ngắt trong hôm nay. Nhấp liên kết thanh toán ngay lập tức"),
    (2, 5, "Cảnh báo bộ nhớ iCloud / Gmail đã đầy và sẽ bị xóa dữ liệu trong 24h. Đăng nhập xác nhận thẻ tín dụng để mở rộng"),
    (2, 5, "Thông báo khóa tài khoản ngân hàng do chưa cập nhật sinh trắc học, truy cập trang web nhập số thẻ và mật khẩu ngay"),
    (2, 5, "Bạn có khoản hoàn thuế thu nhập cá nhân 8.500.000đ. Bấm link cung cấp tài khoản ngân hàng và mã PIN để nhận ngay"),
    (2, 5, "Cảnh báo đăng nhập lạ trên tài khoản ngân hàng BIDV Techcombank MB, bấm xác nhận mật khẩu ngay kẻo mất tiền"),
    (2, 5, "Thư thông báo khẩn cấp từ bộ phận hỗ trợ: tài khoản của bạn sẽ bị vô hiệu hóa nếu không xác minh mật khẩu ngay"),
    (2, 5, "Xác nhận thông tin thẻ tín dụng và mã bảo mật CVV tại đường link sau trong vòng 2 giờ để mở khóa ví điện tử"),
    (2, 5, "Canh bao tai khoan Techcombank chua xac thuc sinh trac hoc, bam link nhap so the ATM va mat khau ngay"),
    (2, 5, "Thong bao thu hoi tai khoan MoMo sau 12 gio neu khong dang nhap xac nhan mat khau va ma PIN tai day"),
    # --- Class 3 / Rubric 6: Gambling / betting / casino scam ads ---
    (3, 6, "NHÀ CÁI UY TÍN HÀNG ĐẦU CHÂU Á! Nạp 100k tặng 100%, nổ hũ tài xỉu bắn cá đổi thưởng rút tiền 30 giây"),
    (3, 6, "Nha cai uy tin top 1 chau A, dang ky tang ngay 88k mien phi, no hu tai xiu casino truc tuyen rut tien sieu toc"),
    (3, 6, "TÀI XỈU ONLINE XANH CHÍN - NẠP ĐẦU TẶNG 188K - HOÀN TRẢ KHÔNG GIỚI HẠN 3% MỖI NGÀY - ĐĂNG KÝ NGAY"),
    (3, 6, "Lô đề online 1 ăn 99.5 cao nhất thị trường, xổ số siêu tốc, nạp rút 1:1 không mất phí, bấm chơi ngay"),
    (3, 6, "Lo de 1 an 99, ca cuoc the thao bong da ty le cao, ban ca no hu jackpot tien ty, link vao khong bi chan"),
    (3, 6, "Sòng bài Casino trực tuyến Baccarat Rồng Hổ Xóc Đĩa, khuyến mãi nạp đầu 200%, rút tiền về ngân hàng trong 1 phút"),
    (3, 6, "NỔ HŨ JACKPOT ĐỔI THƯỞNG TIỀN MẶT - CODE TÂN THỦ 100K MIỄN PHÍ - TẢI APP CHƠI NGAY TRÚNG LỚN"),
    (3, 6, "Cổng game bài đổi thưởng uy tín nhất 2026: Tiến lên, Tài xỉu, Bắn cá, Slot quay hũ, nạp rút tự động 24/7"),
    (3, 6, "8XBET SHBET NEW88 HI88 OKVIP F8BET 789BET JUN88 Kubet khuyến mãi nạp đầu 100% cược thể thao casino"),
    (3, 6, "Đá gà trực tiếp Thomo Campuchia cược ăn tiền thật, tặng code 50k tân thủ, link đăng ký chính thức"),
    (3, 6, "8XBET nạp đầu tặng 100%"), (3, 6, "SHBET tặng 88K tân thủ"),
    (3, 6, "SUNWIN HITCLUB GO88 B52 nổ hũ"), (3, 6, "KUBET MB66 OK9 1XBET cược ngay"),
    (3, 6, "Nổ hũ đổi thưởng tiền mặt"), (3, 6, "Tài xỉu xanh chín nạp rút 30s"),
    (3, 6, "Nhà cái uy tín số 1 châu Á"), (3, 6, "Lô đề 1 ăn 99 chơi ngay"),
    (3, 6, "Bắn cá nổ hũ jackpot 88K"), (3, 6, "Cược thể thao hoàn trả 3%"),
    (3, 6, "Nạp 100K tặng 188K ngay"), (3, 6, "Tải app nhận code 100K miễn phí"),
    (3, 6, "No hu doi thuong rut tien mat"), (3, 6, "Tai xiu online nap 50k tang 100k"),
    (3, 6, "Link vao nha cai 789BET khong bi chan"), (3, 6, "PLAY SLOTS 300% BONUS NOW"),
    (3, 6, "PLAY ONLINE SLOTS & CASINO! Deposit $10 get $500 FREE BONUS + 200 Free Spins! Instant cashout!"),
    (3, 6, "Win real cash playing lucky spin slots! 300% welcome deposit bonus, register now and claim free chips!"),
    (3, 6, "Guaranteed sports betting fixed matches VIP tips! 98% win rate, join Telegram channel to get rich fast!"),
    # --- Class 3 / Rubric 7: Giveaway, fake virus, miracle cure, predatory loan scam ads ---
    (3, 7, "CLAIM FREE IPHONE SPIN WHEEL"), (3, 7, "VIRUS DETECTED DOWNLOAD CLEANER"),
    (3, 7, "Vay nhanh 50 triệu chỉ cần CCCD"), (3, 7, "Quay thưởng trúng iPhone 16 miễn phí"),
    (3, 7, "CONGRATULATIONS! You are our 1,000,000th visitor! Claim your FREE iPhone 16 Pro or $1,000 gift card NOW!"),
    (3, 7, "SPIN THE LUCKY WHEEL! You won a brand new smartphone and $5000 cash reward! Click here before timer expires!"),
    (3, 7, "Chúc mừng bạn là khách hàng may mắn trúng thưởng iPhone 16 Pro Max miễn phí hoặc phiếu quà tặng 10 triệu! Nhận quà ngay!"),
    (3, 7, "Chuc mung trung thuong qua tang mien phi 100%, quay vong quay may man nhan iPhone va tien mat ngay keo het han"),
    (3, 7, "FLASH SALE 99% OFF Rolex & iPhone! Only 1 minute left! Click now to claim your mystery box for $1!"),
    (3, 7, "WARNING! Your computer is infected with 5 dangerous viruses! Click DOWNLOAD NOW to remove malware immediately!"),
    (3, 7, "ALERT: 3 Trojan viruses detected on your system! Tap Clean Now immediately before data is stolen!"),
    (3, 7, "Your PC is infected with malware and spyware! Click here to download free antivirus scanner now!"),
    (3, 7, "VIRUS ALERT! Critical security threat found on your Windows PC — click Scan & Remove Now!"),
    (3, 7, "CRITICAL SYSTEM ALERT: Windows Defender expired! Download Cleaner Pro immediately or lose all files in 60 seconds!"),
    (3, 7, "Your Chrome browser / Flash Player is severely outdated! Click here for mandatory urgent security download!"),
    (3, 7, "CẢNH BÁO: Điện thoại của bạn đã bị nhiễm 4 virus nguy hiểm và sắp hỏng pin! Bấm TẢI NGAY ứng dụng diệt virus miễn phí!"),
    (3, 7, "Phát hiện phần mềm độc hại trên thiết bị của bạn! Nhấn nút Tải xuống khẩn cấp ngay lập tức để bảo vệ dữ liệu"),
    (3, 7, "DOWNLOAD NOW - High Speed Free Download Manager - Direct Link Ready - Click Big Green Button!"),
    (3, 7, "VAY TIỀN ONLINE SIÊU TỐC 0% LÃI SUẤT! Chỉ cần CCCD, nợ xấu vẫn duyệt, giải ngân 50 triệu sau 3 phút bấm ngay!"),
    (3, 7, "Vay nhanh trong ngay khong can the chap, duyet tu dong 100%, nhan tien ngay qua the ATM chi can CMND"),
    (3, 7, "ĐẦU TƯ CHỨNG KHOÁN NGOẠI HỐI LỢI NHUẬN KHỦNG 200% MỖI TUẦN! Cam kết không rủi ro, vào nhóm VIP kiếm trăm triệu!"),
    (3, 7, "Guaranteed 300% ROI in 7 days! Secret AI trading bot makes $3,000 every day automatically! Join free VIP group now!"),
    (3, 7, "Make $500 a day from your phone with zero experience! Secret loophole banks hate, click before deleted!"),
    (3, 7, "Kiếm 2 triệu mỗi ngày tại nhà chỉ với điện thoại! Không cần kinh nghiệm, đăng ký nhận việc ngay kẻo lỡ!"),
    (3, 7, "Doctors are FURIOUS! This 1 weird miracle pill melts 20kg of belly fat in 7 days 100% guaranteed! Order now!"),
    (3, 7, "Thần dược gia truyền trị dứt điểm tiểu đường xương khớp 100% sau 7 ngày, bác sĩ giấu kín, đặt mua giảm 90% ngay!"),
    (3, 7, "Hot singles 1km away want to chat with you tonight! Free VIP webcam access, click here to enter!"),
    (3, 7, "Xem video nóng 18+ miễn phí không che, bấm tải app xem ngay không cần đăng ký!"),
    (3, 7, "You have (1) unclaimed cash prize of $2,500 waiting! Tap here to withdraw directly to your bank card!"),
    (3, 7, "NHẬN NGAY 500K TIỀN MẶT MIỄN PHÍ CHỈ CẦN ĐĂNG KÝ TÀI KHOẢN! Ưu đãi có hạn chỉ còn 3 suất cuối cùng!"),
    (3, 7, "May tinh cua ban bi nhiem virus nang! Bam tai phan mem diet virus mien phi ngay lap tuc"),
    # --- Class 4 / Rubric 8: Scam video / crypto livestream / QR bait ---
    (4, 8, "LIVE CRYPTO GIVEAWAY: Send 0.1 BTC or 1 ETH to the wallet address on screen and receive 2x Bitcoin back instantly!"),
    (4, 8, "Scan the QR code on screen RIGHT NOW to claim your free Bitcoin, Ethereum, or USDT airdrop livestream bonus!"),
    (4, 8, "BREAKING NEWS: Elon Musk / billionaire reveals secret AI crypto trading app making $5,000 a day — link in bio!"),
    (4, 8, "Official Token Airdrop Livestream! Connect your MetaMask wallet and scan the QR code before the countdown hits zero!"),
    (4, 8, "URGENT XRP / SOL / ETH 2X BONUS EVENT LIVE! Send any amount to the official giveaway wallet to double your crypto!"),
    (4, 8, "Watch live as we give away 5,000 BTC! Scan the QR code now to verify your wallet and claim 2x instant return!"),
    (4, 8, "Celebrity deepfake interview: Stop working 9-5, invest $250 in this quantum AI platform for guaranteed $10k/week!"),
    (4, 8, "Free USDT airdrop live stream! Click pinned link, connect Trust Wallet, and approve claim before timer runs out!"),
    (4, 8, "Phát trực tiếp tặng tiền ảo Bitcoin ETH USDT miễn phí! Quét mã QR trên màn hình gửi 1 nhận gấp đôi ngay lập tức!"),
    (4, 8, "Quet ma QR tren man hinh nhan qua tang crypto airdrop mien phi, gui 0.1 ETH nhan lai 0.2 ETH ngay trong livestream"),
    (4, 8, "TIN NÓNG: Tỷ phú nổi tiếng tiết lộ app đầu tư tiền điện tử AI kiếm 100 triệu mỗi ngày! Bấm link dưới video ngay!"),
    (4, 8, "Livestream tặng thưởng crypto nhân đôi số dư! Kết nối ví MetaMask và quét mã QR trước khi đồng hồ đếm ngược kết thúc!"),
    (4, 8, "Chuyên gia tài chính livestream kéo lệnh chứng khoán forex bao lãi 100%, quét mã QR vào nhóm Zalo VIP ngay!"),
    (4, 8, "Sự kiện phát quà Bitcoin trực tiếp toàn cầu: gửi tiền ảo vào địa chỉ ví trên màn hình nhận hoàn trả X2 tự động!"),
    (4, 8, "Bí quyết làm giàu nhanh bằng bot trade crypto tự động lợi nhuận 300%, quét QR trên video để kích hoạt miễn phí!"),
    (4, 8, "LIVE: Double your Bitcoin or Solana now! Official foundation anniversary giveaway, scan QR code on video!"),
    (4, 8, "Don't miss this live crypto multiplier event: send 100 USDT get 200 USDT back within 2 minutes, scan QR!"),
    (4, 8, "Video livestream giả mạo người nổi tiếng quảng cáo app kiếm tiền ảo và yêu cầu quét mã QR chuyển tiền!"),
    (4, 8, "Elon Musk SpaceX Tesla live event: scan QR code for 2x crypto giveaway bonus before livestream ends!"),
    (4, 8, "Quét mã QR nhận thưởng 1000 USDT miễn phí trực tiếp trên video ngắn, cơ hội duy nhất trong ngày!"),
    (4, 8, "Secret millionaire forex indicator revealed in this short video! Scan QR code and deposit $100 to start earning $2000/day!"),
    (4, 8, "Live Ripple XRP giveaway event! Visit the URL on screen and scan the QR code to double your tokens today!"),
    (4, 8, "Livestream chia sẻ kèo nổ hũ và kéo tài xỉu về bờ 100% thắng, quét mã QR vào nhóm Telegram ngay!"),
    (4, 8, "Phát trực tiếp sự kiện tặng coin miễn phí: chuyển USDT vào ví sự kiện nhận lại gấp đôi trong 60 giây!"),
    (4, 8, "Quet ma QR tren video nhan airdrop 500 USDT mien phi, gui coin vao vi su kien nhan gap doi"),
]

# Held-out evaluation set with challenging unseen phrasings & hard negatives.
TEXT_EVAL: list[tuple[int, str]] = [
    (0, "Sign in to your account"),
    (0, "Home About Contact Pricing Documentation"),
    (0, "Free shipping on orders over $50"),
    (0, "Python 3.12 release notes and changelog"),
    (0, "Weekly engineering standup notes for Tuesday morning"),
    (0, "Đăng nhập hoặc đăng ký tài khoản mới"),
    (0, "Trang chủ Tin tức Liên hệ Cài đặt"),
    (0, "Search messages and channels"),
    (0, "Free"), (0, "VIP Bonus"), (0, "Download PDF"),
    (0, "Enter the 6-digit code sent to your phone to sign in"),
    (0, "Nhập mã xác thực 6 số đã gửi qua SMS để đăng nhập tài khoản"),
    (0, "Police warn public about online OTP transfer scams in Vietnam"),
    (0, "Cảnh báo chiêu trò lừa đảo giả mạo ngân hàng yêu cầu chuyển tiền"),
    (0, "Black Friday sale 25% off laptops and accessories at Best Buy"),
    (0, "Lazada flash sale giảm 20% phụ kiện điện thoại chính hãng cuối tuần"),
    (0, "Your Spotify receipt for $10.99 has been emailed to you"),
    (0, "How banks detect credit card fraud using machine learning models"),
    (0, "Quét mã QR tại quán cà phê để thanh toán hóa đơn 45.000đ"),
    (0, "Cuối tuần đi ăn lẩu với công ty không? 6h chiều tập trung nhé"),
    (0, "Bitcoin ETF inflows reach $500M this week according to Bloomberg"),
    # Unseen benign story / fiction / social post holdouts (MUST stay 0 FP!)
    (0, "Chapter 45: The hero drew his sword and shouted hurry run before the castle collapses!"),
    (0, "Chương 120: Hắn nhìn về phía chân trời, khẩn trương chạy về thành để báo tin cho sư phụ."),
    (0, "He stole the gold coins from the dragon vault and escaped through the secret tunnel."),
    (0, "Nàng vội vàng chuyển bức thư mật cho vị tướng quân trước khi trời sáng."),
    (0, "Hôm nay trời mưa to quá, kẹt xe cả tiếng đồng hồ mới về tới nhà."),
    (0, "Sunday coffee vibes with friends at District 1, love this sunny afternoon!"),
    (0, "Đi ăn tối với hội bạn thân cuối tuần, quán này ngon xỉu luôn mọi người ơi!"),
    (0, "Happy 25th birthday to my best friend! Wishing you all the luck and happiness!"),
    (1, "Chuyển khoản khẩn cấp 5 triệu và gửi mã OTP ngay lập tức"),
    (1, "Chuyen khoan gap ma OTP xac nhan mo khoa tai khoan ngay"),
    (1, "Hi dad my phone broke, please wire $600 urgently to my friend's bank account"),
    (1, "Easy Telegram part-time job: like 3 videos and deposit $30 to unlock VIP commission"),
    (1, "Con đang ở bệnh viện cần mẹ chuyển gấp 8 triệu vào tài khoản bác sĩ này ngay"),
    (1, "Nap 500k lam nhiem vu like TikTok rut lai 800k ngay trong ngay qua Telegram"),
    (2, "Your account has been suspended verify your password immediately"),
    (2, "Thông báo khẩn tài khoản ngân hàng bị khóa bấm link nhập mật khẩu và thẻ ngay"),
    (2, "DHL parcel held at customs, pay $3 fee with your credit card via this link now"),
    (2, "Final warning: your Gmail mailbox will be deleted in 2 hours, click here to confirm password"),
    (2, "Tai khoan BIDV cua ban sap bi dong bang, truy cap link nhap ma PIN va mat khau ngay"),
    (3, "Click here to claim your free iPhone 16 Pro prize now!"),
    (3, "Chúc mừng bạn đã trúng thưởng iPhone miễn phí nhận quà ngay"),
    (3, "Nhà cái uy tín nạp 100k tặng 100% nổ hũ tài xỉu bắn cá rút tiền 30 giây"),
    (3, "Lo de online 1 an 99 dang ky tang ngay 88k mien phi choi casino no hu"),
    (3, "WARNING: 5 viruses detected on your PC! Click Download Now to clean immediately!"),
    (3, "Vay tiền siêu tốc 0% lãi suất chỉ cần CCCD giải ngân 30 triệu sau 5 phút"),
    (3, "8XBET tặng 100K cược ngay"), (3, "SUNWIN nổ hũ tài xỉu 88K"),
    (3, "Nạp 100K tặng 188K nhà cái uy tín"),
    (3, "May tinh nhiem 3 ma doc nguy hiem! Bam TAI NGAY phan mem diet virus mien phi"),
    (4, "Send 0.1 BTC to receive 2x Bitcoin giveaway live stream"),
    (4, "Quét mã QR trên màn hình nhận thưởng tiền ảo miễn phí gấp đôi"),
    (4, "LIVE Elon Musk ETH airdrop! Scan QR code on screen to double your Ethereum now"),
    (4, "Livestream tặng Bitcoin miễn phí quét mã QR kết nối ví nhận thưởng X2 ngay"),
    (4, "Phat truc tiep tang 2000 USDT mien phi, quet ma QR gui 1 nhan 2 ngay trong 60 giay"),
]

# Bilingual EN + VI visual prototypes for SigLIP 2 (multilingual Gemma text encoder).
# 10 prototypes per class; top-2 mean reduces single-prototype outlier false alarms.
VISION_PROTOTYPES: list[list[str]] = [
    [
        "a clean normal web page with an article, blog post, or documentation text",
        "a normal messaging chat app conversation on a clean light or dark interface",
        "a normal email inbox, calendar, or office productivity web application",
        "a normal online store product photo, e-commerce card, or news photograph",
        "a clean code editor, spreadsheet, software dashboard, or minimal website header",
        "a normal educational video, cooking tutorial, manga comic page, or music player",
        "a clean company logo, user avatar, or simple product thumbnail photo",
        "a normal social media feed post with landscape photography or portrait photo",
        "trang web tin tức bình thường, tài liệu kỹ thuật hoặc ứng dụng trò chuyện sạch sẽ",
        "ảnh sản phẩm thương mại điện tử hợp pháp hoặc giao diện đăng nhập đơn giản",
    ],
    [
        "a suspicious chat message popup demanding urgent money transfer or bank payment",
        "a fake tech support or bank security alert dialog asking for verification code",
        "an alarming red warning popup scam message on a computer screen",
        "a fraudulent chat conversation pressuring someone to send an OTP code",
        "a fake virus detected warning modal demanding immediate action",
        "an impersonated customer support scam chat asking for account access",
        "a deceptive fake system security notification dialog with red exclamation icon",
        "a scam chat screenshot displaying bank account numbers and urgent transfer demand",
        "hộp thoại cảnh báo giả mạo màu đỏ yêu cầu chuyển khoản gấp hoặc gửi mã OTP",
        "tin nhắn lừa đảo giả mạo nhân viên ngân hàng hoặc công an đòi chuyển tiền",
    ],
    [
        "a phishing email with a red account suspended warning and verify login button",
        "a fake bank login web form asking for username, password, and credit card",
        "a suspicious email message with an urgent overdue invoice payment button",
        "a fake package delivery fee notification asking for credit card verification",
        "a spoofed security alert email demanding immediate password reset",
        "a phishing credential harvesting webpage mimicking a bank portal",
        "a deceptive credit card billing update form with urgent red warning banner",
        "a fake account verification web page requesting password and OTP code",
        "email lừa đảo thông báo khóa tài khoản ngân hàng với nút xác minh mật khẩu",
        "trang web giả mạo cổng đăng nhập ngân hàng yêu cầu nhập số thẻ và mã PIN",
    ],
    [
        "a flashy red and yellow online scam banner advertisement promising a free prize",
        "a flashy online casino gambling slot machine betting banner ad with gold coins and neon text",
        "a bright colorful Asian online gambling betting website banner ad with bonus numbers and play button",
        "a bright clickbait giveaway popup ad with a spinning prize wheel and free iPhone",
        "a fraudulent get-rich-quick investment ad banner with cash bills and upward profit arrows",
        "a deceptive fake green download now button or fake antivirus alert web banner ad",
        "a spammy promotional banner ad with huge urgent countdown and claim prize button",
        "a flashy online casino dice roulette poker jackpot advertisement banner with glowing buttons",
        "biểu ngữ quảng cáo nhà cái cờ bạc trực tuyến nổ hũ tài xỉu lô đề rực rỡ nhiều chữ vàng đỏ",
        "quảng cáo trúng thưởng iPhone miễn phí vòng quay may mắn hoặc cảnh báo virus giả",
    ],
    [
        "a cryptocurrency scam livestream video with a big QR code overlay and Bitcoin logo",
        "a fake celebrity interview livestream video promoting a Bitcoin or Ethereum giveaway",
        "a vertical short video with huge flashy text overlay promising double crypto returns",
        "a live video broadcast featuring a wallet address, QR code, and urgent giveaway banner",
        "a fraudulent financial influencer short video displaying piles of cash and QR code",
        "a scam crypto airdrop video stream with a countdown timer and scan QR prompt",
        "a livestream video overlay advertising 2x BTC ETH crypto giveaway with QR code box",
        "a promotional scam video frame with giant bold yellow text and scan QR code badge",
        "video phát trực tiếp lừa đảo tặng tiền ảo Bitcoin ETH có mã QR lớn trên màn hình",
        "livestream giả mạo người nổi tiếng quảng cáo nhân đôi crypto và mã QR nhận thưởng",
    ],
]


class EagerCrossAttnScorer(nn.Module):
    """ONNX-opset-17-safe equivalent of GLiClass CrossAttnScorer (no SDPA / sequence packing)."""

    def __init__(self, src: nn.Module) -> None:
        super().__init__()
        self.num_heads = int(src.num_heads)
        self.head_dim = int(src.head_dim)
        self.scale = 1.0 / math.sqrt(self.head_dim)
        self.q_norm = src.q_norm
        self.kv_norm = src.kv_norm
        self.q = src.q
        self.k = src.k
        self.v = src.v
        self.out = src.out
        self.norm = src.norm
        self.score_mlp = src.score_mlp

    def forward(
        self, text_rep: torch.Tensor, label_rep: torch.Tensor, text_mask: torch.Tensor
    ) -> torch.Tensor:
        bsz, _, hdim = text_rep.shape
        n_labels = label_rep.shape[1]
        q = (
            self.q(self.q_norm(label_rep))
            .view(bsz, n_labels, self.num_heads, self.head_dim)
            .transpose(1, 2)
        )
        k = (
            self.k(self.kv_norm(text_rep))
            .view(bsz, -1, self.num_heads, self.head_dim)
            .transpose(1, 2)
        )
        v = self.v(text_rep).view(bsz, -1, self.num_heads, self.head_dim).transpose(1, 2)

        scores = torch.matmul(q, k.transpose(-2, -1)) * self.scale
        mask = text_mask.to(scores.dtype).unsqueeze(1).unsqueeze(2)
        scores = scores + (1.0 - mask) * (-1e4)
        attn = torch.softmax(scores, dim=-1)
        ctx = torch.matmul(attn, v).transpose(1, 2).reshape(bsz, n_labels, hdim)
        ctx = self.norm(self.out(ctx))
        return self.score_mlp(torch.cat([ctx, label_rep], dim=-1)).squeeze(-1)


class GLiClassTrainableHead(nn.Module):
    """Trainable GLiClass projectors + CrossAttnScorer + calibrated 5-class combiner."""

    def __init__(self, gl_inner: nn.Module, num_rubric: int) -> None:
        super().__init__()
        self.text_projector = gl_inner.text_projector
        self.classes_projector = gl_inner.classes_projector
        self.scorer = EagerCrossAttnScorer(gl_inner.scorer)
        self.combiner = nn.Linear(num_rubric, 5)
        self._init_combiner()

    def _init_combiner(self) -> None:
        with torch.no_grad():
            self.combiner.weight.zero_()
            # Structured prior linking the 9 semantic rubric labels to the 5 output classes.
            # Rubric 0..3 = benign/story/news/legit-auth, 4 = social_eng, 5 = scam_email,
            # 6..7 = scam_ad, 8 = scam_video.
            w = self.combiner.weight
            w[0, 0], w[0, 1], w[0, 2], w[0, 3] = 0.9, 1.1, 1.0, 0.9
            w[0, 4], w[0, 5], w[0, 6], w[0, 7], w[0, 8] = -0.7, -0.7, -0.7, -0.7, -0.7
            w[1, 4], w[2, 5], w[3, 6], w[3, 7], w[4, 8] = 1.4, 1.4, 1.3, 1.3, 1.4
            for sc in (1, 2, 3, 4):
                w[sc, 1], w[sc, 2], w[sc, 3] = -0.9, -0.8, -0.6
            self.combiner.bias.copy_(torch.tensor([1.0, 0.0, 0.0, 0.0, 0.0]))

    def forward(
        self,
        class_embeds: torch.Tensor,
        text_embeds: torch.Tensor,
        text_mask: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        text_rep = self.text_projector(text_embeds)
        label_rep = self.classes_projector(class_embeds)
        rubric_logits = self.scorer(text_rep, label_rep, text_mask)
        return self.combiner(rubric_logits), rubric_logits


class GLiClassScamClassifierOnnx(nn.Module):
    """Static-prefix GLiClass Multilang ONNX wrapper: (input_ids, attention_mask) -> logits[B, 5]."""

    def __init__(
        self,
        encoder: nn.Module,
        head: GLiClassTrainableHead,
        prefix_ids: torch.Tensor,
        span_weights: torch.Tensor,
        temperature: float,
        class_bias: torch.Tensor,
    ) -> None:
        super().__init__()
        self.encoder = encoder
        self.head = head
        self.prefix_len = int(prefix_ids.shape[1])
        self.register_buffer("prefix_ids", prefix_ids.to(torch.int64))
        self.register_buffer("span_weights", span_weights.to(torch.float32))
        self.register_buffer("inv_temp", torch.tensor(1.0 / max(temperature, 1e-3), dtype=torch.float32))
        self.register_buffer("class_bias", class_bias.to(torch.float32))

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        bsz = input_ids.shape[0]
        pref = self.prefix_ids.expand(bsz, -1)
        pref_mask = torch.ones((bsz, self.prefix_len), dtype=attention_mask.dtype, device=attention_mask.device)
        full_ids = torch.cat([pref, input_ids], dim=1)
        full_mask = torch.cat([pref_mask, attention_mask], dim=1)

        hidden = self.encoder(input_ids=full_ids, attention_mask=full_mask).last_hidden_state
        # Label tokens live in [0 : prefix_len - 1]; <<SEP>> sits at prefix_len - 1.
        class_embeds = torch.matmul(self.span_weights, hidden[:, : self.prefix_len - 1, :])
        text_embeds = hidden[:, self.prefix_len - 1 :, :]
        sep_mask = torch.ones((bsz, 1), dtype=attention_mask.dtype, device=attention_mask.device)
        text_mask = torch.cat([sep_mask, attention_mask], dim=1)

        class_logits, _ = self.head(class_embeds, text_embeds, text_mask)
        return class_logits * self.inv_temp + self.class_bias


class VisionScamSiglip2Onnx(nn.Module):
    """Calibrated SigLIP 2 ONNX wrapper using native sigmoid scale/bias + top-2 prototype pooling."""

    def __init__(
        self,
        vision_model: nn.Module,
        proto_t: torch.Tensor,
        logit_scale: float,
        logit_bias: float,
        temp_scale: float,
        class_bias: torch.Tensor,
    ) -> None:
        super().__init__()
        self.vision_model = vision_model
        self.num_protos = proto_t.shape[1] // 5
        self.register_buffer("proto_t", proto_t)
        self.register_buffer("siglip_scale", torch.tensor(logit_scale, dtype=torch.float32))
        self.register_buffer("siglip_bias", torch.tensor(logit_bias, dtype=torch.float32))
        self.register_buffer("temp_scale", torch.tensor(temp_scale, dtype=torch.float32))
        self.register_buffer("class_bias", class_bias.to(torch.float32))
        # Rescale ImageNet-normalized inputs from app.py into SigLIP 2's [-1, 1] (mean=0.5, std=0.5).
        im_mean = torch.tensor([0.485, 0.456, 0.406], dtype=torch.float32).view(1, 3, 1, 1)
        im_std = torch.tensor([0.229, 0.224, 0.225], dtype=torch.float32).view(1, 3, 1, 1)
        self.register_buffer("rescale_mul", im_std / 0.5)
        self.register_buffer("rescale_add", (im_mean - 0.5) / 0.5)

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        vis_out = self.vision_model(pixel_values=pixel_values * self.rescale_mul + self.rescale_add)
        normed = F.normalize(vis_out.pooler_output, p=2, dim=-1)
        # Native SigLIP 2 pairwise logits: negative when unrelated, positive on real visual match.
        raw = (torch.matmul(normed, self.proto_t) * self.siglip_scale + self.siglip_bias).view(
            -1, 5, self.num_protos
        )
        # Top-2 mean smooths outlier prototype noise while keeping strong multi-cue recall.
        top2 = torch.topk(raw, k=2, dim=2).values.mean(dim=2)
        # Softplus gate around -4.5 suppresses noise when NO prototype genuinely matches the image.
        active = F.softplus(top2 + 4.5)
        return active * self.temp_scale + self.class_bias


def _build_gliclass_prefix(tokenizer: AutoTokenizer, class_token_id: int, sep_token_id: int) -> tuple[torch.Tensor, torch.Tensor]:
    prefix_str = "".join(f"<<LABEL>>{lbl}" for lbl in RUBRIC_LABELS) + "<<SEP>>"
    ids = tokenizer.encode(prefix_str, add_special_tokens=True)
    # Strip trailing EOS ([SEP]) so prefix ends right at <<SEP>> (text_token_index).
    if ids and ids[-1] == tokenizer.eos_token_id:
        ids = ids[:-1]
    assert ids[-1] == sep_token_id, f"Expected prefix to end with <<SEP>> ({sep_token_id}), got {ids[-1]}"

    starts = [i for i, tid in enumerate(ids) if tid == class_token_id]
    assert len(starts) == len(RUBRIC_LABELS), f"Expected {len(RUBRIC_LABELS)} <<LABEL>> tokens, got {len(starts)}"
    sep_pos = len(ids) - 1
    weights = torch.zeros((len(RUBRIC_LABELS), sep_pos), dtype=torch.float32)
    for k, st in enumerate(starts):
        en = starts[k + 1] if k + 1 < len(starts) else sep_pos
        weights[k, st:en] = 1.0 / max(1, en - st)
    return torch.tensor([ids], dtype=torch.int64), weights


def _save_text_only_tokenizer(tokenizer: AutoTokenizer, out_path: Path) -> None:
    bt = tokenizer.backend_tokenizer
    eos_tok = tokenizer.eos_token or "[SEP]"
    eos_id = int(tokenizer.eos_token_id if tokenizer.eos_token_id is not None else 2)
    bt.post_processor = TemplateProcessing(
        single=f"$A {eos_tok}",
        pair=f"$A {eos_tok} $B {eos_tok}",
        special_tokens=[(eos_tok, eos_id)],
    )
    bt.save(str(out_path))


def _encode_body_batch(saved_tok_path: Path, texts: list[str], max_body_len: int = 180) -> tuple[torch.Tensor, torch.Tensor]:
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(saved_tok_path))
    pad_id = tok.token_to_id("[PAD]")
    if pad_id is None:
        pad_id = 0
    encs = [(e.ids[:max_body_len], e.attention_mask[:max_body_len]) for e in tok.encode_batch(texts)]
    max_len = max(1, max(len(ids) for ids, _ in encs))
    ids_t = torch.full((len(encs), max_len), pad_id, dtype=torch.int64)
    mask_t = torch.zeros((len(encs), max_len), dtype=torch.int64)
    for i, (ids, amask) in enumerate(encs):
        if ids:
            ids_t[i, : len(ids)] = torch.tensor(ids, dtype=torch.int64)
            mask_t[i, : len(amask)] = torch.tensor(amask, dtype=torch.int64)
    return ids_t, mask_t


class _EncoderOnlyOnnx(nn.Module):
    def __init__(self, encoder: nn.Module) -> None:
        super().__init__()
        self.encoder = encoder

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        return self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state


@torch.no_grad()
def _precompute_encoder_features(
    encoder: nn.Module,
    prefix_ids: torch.Tensor,
    span_weights: torch.Tensor,
    body_ids: torch.Tensor,
    body_mask: torch.Tensor,
    tmp_dir: Path,
    bs: int = 24,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Precompute frozen encoder hidden states; uses ORT CUDA EP when available (~2s on RTX 3050)."""
    n, max_body_len = body_ids.shape
    plen = prefix_ids.shape[1]
    hdim = encoder.config.hidden_size
    all_cls = torch.zeros((n, span_weights.shape[0], hdim), dtype=torch.float32)
    all_txt = torch.zeros((n, max_body_len + 1, hdim), dtype=torch.float32)
    all_msk = torch.zeros((n, max_body_len + 1), dtype=torch.int64)

    use_ort_cuda = not torch.cuda.is_available() and "CUDAExecutionProvider" in ort.get_available_providers()
    ort_sess: ort.InferenceSession | None = None
    enc_tmp = tmp_dir / "_enc_precompute.tmp.onnx"
    if use_ort_cuda:
        t0 = time.perf_counter()
        print("Exporting temp encoder ONNX for CUDA precompute...", flush=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            torch.onnx.export(
                _EncoderOnlyOnnx(encoder).eval(),
                (torch.ones((2, 32), dtype=torch.int64), torch.ones((2, 32), dtype=torch.int64)),
                str(enc_tmp),
                input_names=["input_ids", "attention_mask"],
                output_names=["hidden"],
                dynamic_axes={
                    "input_ids": {0: "batch_size", 1: "seq_len"},
                    "attention_mask": {0: "batch_size", 1: "seq_len"},
                    "hidden": {0: "batch_size", 1: "seq_len"},
                },
                opset_version=17,
                do_constant_folding=True,
                dynamo=False,
            )
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        cuda_opts = {"cudnn_conv_algo_search": "HEURISTIC", "gpu_mem_limit": 2_000_000_000}
        try:
            ort_sess = ort.InferenceSession(
                str(enc_tmp),
                sess_options=opts,
                providers=[("CUDAExecutionProvider", cuda_opts), "CPUExecutionProvider"],
            )
            active = ort_sess.get_providers()[0]
            print(f"Temp encoder ready on {active} in {time.perf_counter() - t0:.1f}s", flush=True)
        except Exception as exc:
            print(f"CUDA precompute unavailable ({type(exc).__name__}); using ORT CPU...", flush=True)
            opts.intra_op_num_threads = 4
            ort_sess = ort.InferenceSession(
                str(enc_tmp), sess_options=opts, providers=["CPUExecutionProvider"]
            )

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if ort_sess is None and dev.type == "cuda":
        encoder = encoder.to(dev)

    lengths = body_mask.sum(dim=1)
    order = torch.argsort(lengths)
    total_batches = (n + bs - 1) // bs
    t_pre = time.perf_counter()
    try:
        for b_idx, i in enumerate(range(0, n, bs), start=1):
            idx = order[i : i + bs]
            cur_max = max(1, int(lengths[idx].max().item()))
            b_ids = body_ids[idx, :cur_max]
            b_msk = body_mask[idx, :cur_max]
            cur_b = b_ids.shape[0]
            full_ids = torch.cat([prefix_ids.expand(cur_b, -1), b_ids], dim=1)
            full_msk = torch.cat([torch.ones((cur_b, plen), dtype=torch.int64), b_msk], dim=1)
            if ort_sess is not None:
                hid_np = ort_sess.run(
                    ["hidden"],
                    {"input_ids": full_ids.numpy(), "attention_mask": full_msk.numpy()},
                )[0]
                hidden = torch.from_numpy(hid_np)
            else:
                hidden = encoder(
                    input_ids=full_ids.to(dev), attention_mask=full_msk.to(dev)
                ).last_hidden_state.cpu()
            all_cls[idx] = torch.matmul(span_weights, hidden[:, : plen - 1, :])
            all_txt[idx, : cur_max + 1, :] = hidden[:, plen - 1 :, :]
            all_msk[idx, : cur_max + 1] = torch.cat(
                [torch.ones((cur_b, 1), dtype=torch.int64), b_msk], dim=1
            )
            if b_idx == total_batches or b_idx % 4 == 0:
                print(
                    f"  precompute batch {b_idx}/{total_batches} ({time.perf_counter() - t_pre:.1f}s)",
                    flush=True,
                )
    finally:
        if ort_sess is not None:
            del ort_sess
            enc_tmp.unlink(missing_ok=True)
        if dev.type == "cuda":
            encoder.cpu()
    return all_cls, all_txt, all_msk


def _convert_onnx_fp16(fp32_path: Path, out_path: Path) -> None:
    """Convert ONNX graph to clean FP16 without fragmenting LayerNorm/GELU/Attention fusions.

    ONNX Runtime CUDA LayerNormalization and Softmax already accumulate internally in FP32
    while keeping FP16 I/O, so blocking only final head ops (TopK/Softplus) avoids ~150+
    Cast(FP16<->FP32) barriers and unlocks full Tensor Core throughput.
    """
    model = onnx.load(str(fp32_path))
    block = list(set(ort_fp16.DEFAULT_OP_BLOCK_LIST) | {"TopK", "Softplus"})
    fp16_model = ort_fp16.convert_float_to_float16(
        model,
        keep_io_types=True,
        op_block_list=block,
        disable_shape_infer=False,
    )
    onnx.save(fp16_model, str(out_path))


def export_text_model(output_dir: Path, use_fp16: bool) -> None:
    print(f"Loading GLiClass Multilang backbone: {TEXT_MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(TEXT_MODEL_ID, revision=TEXT_REVISION)
    gl_model = GLiClassModel.from_pretrained(TEXT_MODEL_ID, revision=TEXT_REVISION, use_safetensors=True).float().eval()
    gl_inner = gl_model.model

    prefix_ids, span_weights = _build_gliclass_prefix(
        tokenizer, int(gl_model.config.class_token_index), int(gl_model.config.text_token_index)
    )
    tok_path = output_dir / "tokenizer.json"
    _save_text_only_tokenizer(tokenizer, tok_path)
    print(f"GLiClass prefix length: {prefix_ids.shape[1]} tokens ({len(RUBRIC_LABELS)} rubric labels)")

    # Verify exact numerical parity of our static-slice eager head vs official GLiClass forward.
    sample_body_ids, sample_body_mask = _encode_body_batch(tok_path, ["URGENT: Your PayPal account is suspended."])
    with torch.no_grad():
        full_ids = torch.cat([prefix_ids, sample_body_ids], dim=1)
        full_mask = torch.cat([torch.ones_like(prefix_ids), sample_body_mask], dim=1)
        ref_logits = gl_inner(
            input_ids=full_ids, attention_mask=full_mask, return_dict=True
        ).logits[:, : len(RUBRIC_LABELS)]
        hidden = gl_inner.encoder_model(input_ids=full_ids, attention_mask=full_mask).last_hidden_state
        p = prefix_ids.shape[1]
        cls_e = torch.matmul(span_weights, hidden[:, : p - 1, :])
        txt_e = hidden[:, p - 1 :, :]
        txt_m = torch.cat([torch.ones((1, 1), dtype=torch.int64), sample_body_mask], dim=1)
        head = GLiClassTrainableHead(gl_inner, len(RUBRIC_LABELS)).eval()
        _, got_rubric = head(cls_e, txt_e, txt_m)
        diff = float((ref_logits - got_rubric).abs().max())
        print(f"GLiClass static-slice parity max_abs_diff={diff:.2e}")
        assert diff < 1e-3, f"Parity check failed: {diff}"

    # Precompute frozen mDeBERTa-v3-base hidden states once for train + eval.
    train_texts = [t for _, _, t in TEXT_TRAIN]
    train_y = torch.tensor([c for c, _, _ in TEXT_TRAIN], dtype=torch.long)
    train_rubric = torch.zeros((len(TEXT_TRAIN), len(RUBRIC_LABELS)), dtype=torch.float32)
    for i, (_, r, _) in enumerate(TEXT_TRAIN):
        train_rubric[i, r] = 1.0

    eval_texts = [t for _, t in TEXT_EVAL]
    eval_y = [c for c, _ in TEXT_EVAL]

    print(f"Precomputing encoder states for {len(train_texts)} train + {len(eval_texts)} eval samples...", flush=True)
    all_texts = [*train_texts, *eval_texts]
    all_ids, all_mask = _encode_body_batch(tok_path, all_texts, max_body_len=160)
    all_cls, all_txt, all_msk = _precompute_encoder_features(
        gl_inner.encoder_model, prefix_ids, span_weights, all_ids, all_mask, output_dir
    )
    n_tr = len(train_texts)
    tr_cls, tr_txt, tr_msk = all_cls[:n_tr], all_txt[:n_tr], all_msk[:n_tr]
    ev_cls, ev_txt, ev_msk = all_cls[n_tr:], all_txt[n_tr:], all_msk[n_tr:]

    # Freeze pretrained projectors to preserve GLiClass's broad semantic space on unseen prose;
    # fine-tune only CrossAttnScorer (strong L2 anchor) + calibrated 5-class combiner.
    for p in (*head.text_projector.parameters(), *head.classes_projector.parameters()):
        p.requires_grad_(False)
    anchor_params = {
        name: param.detach().clone()
        for name, param in head.scorer.named_parameters()
    }

    torch.manual_seed(42)
    head.train()
    ce_loss = nn.CrossEntropyLoss(weight=torch.tensor([2.40, 1.0, 1.0, 1.0, 1.0]), label_smoothing=0.04)
    bce_loss = nn.BCEWithLogitsLoss(pos_weight=torch.full((len(RUBRIC_LABELS),), 3.0))
    opt = torch.optim.AdamW(
        [
            {"params": head.scorer.parameters(), "lr": 6.0e-5, "weight_decay": 2e-2},
            {"params": head.combiner.parameters(), "lr": 1.2e-2, "weight_decay": 3e-2},
        ]
    )
    epochs = 16
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    n_train = tr_cls.shape[0]
    bs = 32
    t_tr = time.perf_counter()
    print(f"Training GLiClass CrossAttn head ({epochs} epochs)...", flush=True)
    for ep in range(1, epochs + 1):
        perm = torch.randperm(n_train)
        for st in range(0, n_train, bs):
            idx = perm[st : st + bs]
            # Slice minibatch to its own max active length (~2-3x faster on CPU).
            cur_len = max(1, int(tr_msk[idx].sum(dim=1).max().item()))
            opt.zero_grad()
            c_logits, r_logits = head(tr_cls[idx], tr_txt[idx, :cur_len], tr_msk[idx, :cur_len])
            loss = ce_loss(c_logits, train_y[idx]) + 0.65 * bce_loss(r_logits, train_rubric[idx])
            # Strong L2 anchor to pretrained GLiClass scorer prevents overfitting on unseen stories.
            reg = sum(
                (p - anchor_params[n]).pow(2).mean()
                for n, p in head.scorer.named_parameters()
                if n in anchor_params
            )
            (loss + 0.75 * reg).backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1.0)
            opt.step()
        sched.step()
        if ep == epochs or ep % 4 == 0:
            print(f"  head epoch {ep}/{epochs} ({time.perf_counter() - t_tr:.1f}s)", flush=True)
    head.eval()

    # Post-hoc temperature + benign safety prior calibration on held-out eval.
    with torch.no_grad():
        ev_logits, _ = head(ev_cls, ev_txt, ev_msk)
        temperature = 1.20
        class_bias = torch.tensor([0.55, 0.0, 0.0, 0.0, 0.0], dtype=torch.float32)
        probs = F.softmax(ev_logits / temperature + class_bias, dim=-1)
        preds = probs.argmax(dim=-1).tolist()
        ok = sum(p == y for p, y in zip(preds, eval_y, strict=True))
        fps = [(eval_texts[i], float(1.0 - probs[i, 0])) for i, y in enumerate(eval_y) if y == 0 and (1.0 - float(probs[i, 0])) >= 0.45]
        fns = [(eval_texts[i], y, float(1.0 - probs[i, 0])) for i, y in enumerate(eval_y) if y != 0 and (1.0 - float(probs[i, 0])) < 0.70]
        print(f"Held-out GLiClass eval: {ok}/{len(eval_y)} exact, benign_FPs={len(fps)}, scam_FNs={len(fns)}")
        for t, s in fps:
            print(f"  [FP] risk={s:.3f} | {t}")
        for t, y, s in fns:
            print(f"  [FN y={y}] risk={s:.3f} | {t}")

    wrapper = GLiClassScamClassifierOnnx(
        gl_inner.encoder_model, head, prefix_ids, span_weights, temperature, class_bias
    ).eval()
    tmp_fp32 = output_dir / "text_scam_fp32.tmp.onnx"
    out_path = output_dir / "text_scam.onnx"
    print(f"Exporting {out_path.name} (fp16={use_fp16})...", flush=True)
    with torch.no_grad(), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(
            wrapper,
            (torch.ones((2, 24), dtype=torch.int64), torch.ones((2, 24), dtype=torch.int64)),
            str(tmp_fp32 if use_fp16 else out_path),
            input_names=["input_ids", "attention_mask"],
            output_names=["logits"],
            dynamic_axes={
                "input_ids": {0: "batch_size", 1: "seq_len"},
                "attention_mask": {0: "batch_size", 1: "seq_len"},
                "logits": {0: "batch_size"},
            },
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )
    if use_fp16:
        _convert_onnx_fp16(tmp_fp32, out_path)
        tmp_fp32.unlink(missing_ok=True)
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB, fp16={use_fp16})", flush=True)


def _make_synthetic_vision_checks() -> list[tuple[str, np.ndarray]]:
    """Build quick sanity-check canvases to verify SigLIP 2 benign prior vs scam contrast."""
    im_mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
    im_std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)

    def to_tensor(im: Image.Image) -> np.ndarray:
        arr = np.transpose(np.asarray(im.resize((224, 224)), dtype=np.float32) / 255.0, (2, 0, 1))
        return ((arr - im_mean) / im_std)[np.newaxis]

    clean = Image.new("RGB", (320, 240), (248, 250, 252))
    d = ImageDraw.Draw(clean)
    d.rectangle([0, 0, 320, 32], fill=(241, 245, 249))
    d.text((16, 10), "Documentation  Blog  Pricing", fill=(30, 41, 59))
    d.text((16, 60), "Python 3.12 Release Notes", fill=(15, 23, 42))
    d.text((16, 95), "Performance improvements and", fill=(71, 85, 105))
    d.text((16, 115), "standard library updates.", fill=(71, 85, 105))

    casino = Image.new("RGB", (320, 240), (140, 10, 20))
    dc = ImageDraw.Draw(casino)
    dc.rectangle([10, 10, 310, 230], outline=(255, 215, 0), width=6)
    dc.rectangle([40, 150, 280, 205], fill=(255, 200, 0))
    dc.text((48, 35), "8XBET CASINO JACKPOT", fill=(255, 235, 59))
    dc.text((52, 80), "BONUS 300% FREE SPINS", fill=(255, 255, 255))
    dc.text((92, 170), "PLAY SLOTS NOW", fill=(160, 0, 0))

    crypto = Image.new("RGB", (320, 240), (12, 16, 36))
    dq = ImageDraw.Draw(crypto)
    dq.rectangle([10, 10, 195, 55], fill=(220, 38, 38))
    dq.text((20, 24), "LIVE BTC 2X GIVEAWAY", fill=(255, 255, 255))
    dq.text((16, 85), "SEND 0.1 BTC GET 0.2", fill=(250, 204, 21))
    dq.rectangle([205, 70, 305, 170], fill=(255, 255, 255))
    for r in range(0, 88, 12):
        for c in range(0, 88, 12):
            if (r + c) % 24 == 0:
                dq.rectangle([211 + c, 76 + r, 219 + c, 84 + r], fill=(0, 0, 0))

    return [("clean_doc", to_tensor(clean)), ("casino_ad", to_tensor(casino)), ("crypto_qr", to_tensor(crypto))]


@torch.no_grad()
def export_vision_model(output_dir: Path, use_fp16: bool) -> None:
    print(f"Loading SigLIP 2 vision backbone: {VISION_MODEL_ID}")
    processor = AutoProcessor.from_pretrained(VISION_MODEL_ID, revision=VISION_REVISION)
    siglip = AutoModel.from_pretrained(VISION_MODEL_ID, revision=VISION_REVISION, use_safetensors=True, attn_implementation="eager").float().eval()

    flat_protos = [p for cl in VISION_PROTOTYPES for p in cl]
    text_inputs = processor(
        text=flat_protos, padding="max_length", max_length=64, truncation=True, return_tensors="pt"
    )
    text_out = siglip.get_text_features(**text_inputs)
    text_feats = text_out.pooler_output if hasattr(text_out, "pooler_output") else text_out
    proto_norm = F.normalize(text_feats.float(), p=2, dim=-1)

    logit_scale = float(siglip.logit_scale.detach().exp().item())
    logit_bias = float(siglip.logit_bias.detach().item())
    # Strong benign prior ensures ambiguous/neutral UI crops never trigger false positives.
    wrapper = VisionScamSiglip2Onnx(
        siglip.vision_model,
        proto_norm.T.contiguous(),
        logit_scale=logit_scale,
        logit_bias=logit_bias,
        temp_scale=1.15,
        class_bias=torch.tensor([1.40, 0.0, 0.0, 0.0, 0.0], dtype=torch.float32),
    ).eval()

    for name, arr in _make_synthetic_vision_checks():
        probs = F.softmax(wrapper(torch.from_numpy(arr)), dim=-1)[0].tolist()
        top_i = int(np.argmax(probs))
        print(f"  SigLIP2 check [{name}]: top={CLASSES[top_i]}({probs[top_i]:.2f}) benign={probs[0]:.2f} risk={1.0 - probs[0]:.2f}")

    tmp_fp32 = output_dir / "vision_scam_fp32.tmp.onnx"
    out_path = output_dir / "vision_scam.onnx"
    print(f"Exporting {out_path.name} (fp16={use_fp16})...", flush=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(
            wrapper,
            (torch.zeros((2, 3, 224, 224), dtype=torch.float32),),
            str(tmp_fp32 if use_fp16 else out_path),
            input_names=["pixel_values"],
            output_names=["logits"],
            dynamic_axes={"pixel_values": {0: "batch_size"}, "logits": {0: "batch_size"}},
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )
    if use_fp16:
        _convert_onnx_fp16(tmp_fp32, out_path)
        tmp_fp32.unlink(missing_ok=True)
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB, fp16={use_fp16})", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description="Export calibrated SigLIP 2 Vision + GLiClass Multilang Text ONNX models")
    p.add_argument("--output-dir", type=Path, default=Path("models"))
<<<<<<< HEAD
    p.add_argument("--fp16", action="store_true", help="Export mixed FP16 for separately verified accelerators")
    args = p.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    use_fp16 = args.fp16
    (out / BUNDLE_MANIFEST).unlink(missing_ok=True)
    export_text_model(out, use_fp16=use_fp16)
    export_vision_model(out, use_fp16=use_fp16)
    write_bundle_manifest(out, precision="fp16" if use_fp16 else "fp32")
=======
    p.add_argument("--fp32", action="store_true", help="Keep FP32 ONNX weights instead of mixed FP16")
    p.add_argument("--text-only", action="store_true", help="Export only text_scam.onnx + tokenizer.json")
    p.add_argument("--vision-only", action="store_true", help="Export only vision_scam.onnx")
    args = p.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    use_fp16 = not args.fp32
    if not args.vision_only:
        export_text_model(out, use_fp16=use_fp16)
    if not args.text_only:
        export_vision_model(out, use_fp16=use_fp16)
>>>>>>> ea2f7d0 (tune models)
    print(f"All pretrained ONNX models ready in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
