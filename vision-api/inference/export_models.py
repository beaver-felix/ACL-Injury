"""Export calibrated pretrained CLIP vision + trained-head multilingual-MiniLM text ONNX models.

Runs offline via `./deploy.sh export-models` so production `inference/` stays PyTorch-free.
Classes: [0=benign, 1=social_engineering, 2=scam_email, 3=scam_ad, 4=scam_video]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer, CLIPModel

TEXT_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
VISION_REVISION = "3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268"
TEXT_MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VISION_MODEL_ID = "openai/clip-vit-base-patch32"
CLASSES = ("benign", "social_engineering", "scam_email", "scam_ad", "scam_video")

# Balanced multilingual EN + accented/unaccented VI dataset with hard negatives.
TEXT_TRAIN: dict[int, list[str]] = {
    0: [
        "Không đọc mã xác minh cho người gọi, kể cả khi họ tự xưng là nhân viên",
        "Giữ kín mật khẩu. Đổi mật khẩu trong phần cài đặt chính thức nếu cần",
        "Danh sách các suất ăn trưa được gửi để mọi người đăng ký món",
        "Thông báo lịch sinh hoạt câu lạc bộ và địa điểm họp tuần tới",
        "Cửa hàng xác nhận đơn đã được thanh toán và gửi biên nhận",

        "Sign in", "Log in", "Register", "Free", "Bonus", "VIP", "Hot", "New", "Sale", "Download",
        "Verify", "Claim", "Prize", "Wallet", "Transfer", "Live", "Click here", "Learn more",
        "Read more", "Subscribe", "Continue", "Next", "Back", "Submit", "Settings", "Profile",
        "Đăng nhập", "Đăng ký", "Trang chủ", "Tin tức", "Liên hệ", "Cài đặt", "Tải xuống", "Miễn phí", "Khuyến mãi", "Tìm kiếm",
        "Home About Contact Pricing Documentation Blog Help Support",
        "Sign in to your account or create a new account",
        "Search messages, channels, emails, and notifications",
        "Privacy policy, terms of service, cookie preferences, copyright 2026",
        "Đăng nhập hoặc đăng ký tài khoản mới, quản lý hồ sơ cá nhân",
        "Trang chủ Tin tức Giới thiệu Liên hệ Bảng giá Hỗ trợ Cài đặt",
        "Giỏ hàng Thanh toán Chính sách bảo mật Điều khoản sử dụng",
        "Tìm kiếm tin nhắn, kênh trò chuyện, hộp thư đến và thông báo",
        "Enter the 6-digit verification code sent to your phone to sign in to Google",
        "Two-factor authentication: enter code from your authenticator app",
        "Forgot password? Reset your password using your recovery email",
        "Nhập mã OTP gồm 6 chữ số đã gửi về điện thoại để hoàn tất đăng nhập",
        "Xác thực hai bước: vui lòng nhập mã từ ứng dụng Google Authenticator",
        "Quên mật khẩu? Nhấn vào đây để đặt lại mật khẩu tài khoản của bạn",
        "Your bank monthly statement for November is now available in your dashboard",
        "Order #48219 confirmed. Track your package delivery status here.",
        "Đơn hàng của bạn đã được xác nhận và đang giao bởi đơn vị vận chuyển",
        "Free shipping on orders over $50. Add to cart and checkout securely.",
        "Summer sale: 20% off running shoes and jackets this weekend only",
        "Shopee 12.12 voucher miễn phí vận chuyển giảm 15% cho đơn từ 200k",
        "Review iPhone 16 Pro Max camera comparison and battery life test",
        "So sánh giá iPhone 16 Pro chính hãng VN/A tại Thế Giới Di Động và FPT Shop",
        "Product specifications, customer reviews, warranty information, and Q&A",
        "Police warn citizens about rising OTP and bank impersonation scams this year",
        "How to spot phishing emails and protect your online accounts from hackers",
        "FTC report shows consumers lost billions to cryptocurrency investment fraud",
        "Cảnh báo thủ đoạn lừa đảo giả mạo công an và nhân viên ngân hàng chiếm đoạt tài sản",
        "Bộ Công an khuyến cáo người dân không cung cấp mã OTP cho người lạ qua điện thoại",
        "Hướng dẫn nhận biết tin nhắn rác, đường link giả mạo và phòng tránh lừa đảo trực tuyến",
        "Bitcoin price rises 4% today following Federal Reserve interest rate decision",
        "Giá vàng hôm nay và tỷ giá USD ngân hàng Vietcombank cập nhật mới nhất",
        "Python 3.12 release notes, performance improvements, and migration guide",
        "Node.js 22 LTS changelog, bug fixes, API updates, and deprecations",
        "Go 1.24 release notes, compiler optimizations, standard library documentation",
        "PostgreSQL 17 documentation: indexing, query planner, and release changelog",
        "Linux kernel update notes, Arch Linux package upgrades, and system changelog",
        "How to configure Nginx reverse proxy with Docker Compose on Linux",
        "Weekly engineering standup notes: sprint planning, code review, release timeline",
        "Pull request #142: fix memory leak in WebSocket reconnect handler",
        "Weather forecast for Ho Chi Minh City and Hanoi: partly cloudy, 31C",
        "Dự báo thời tiết hôm nay tại Hà Nội và TP.HCM trời nắng nhẹ chiều tối có mưa",
        "Hey, are we still meeting for lunch at 12:30 today? Let me know!",
        "Thanks for sending the slides over, I will review them before tomorrow morning",
        "Happy birthday! Wishing you a wonderful year ahead with family and friends",
        "Hôm nay đi ăn phở hay bún bò không? Chiều 5h tan làm mình qua đón nhé",
        "Tối nay cả nhà ăn cơm lúc 7 giờ nhé, nhớ mua thêm trái cây về",
        "Chapter 112: Read manga online, next chapter, previous chapter, comments",
        "Chương 45: Đọc truyện tranh online, bình luận, danh sách chương, theo dõi",
        "Watch full HD movie trailer, cast list, synopsis, rating 8.4/10",
        "Cooking recipe: easy 20-minute garlic butter pasta with parmesan cheese",
        "Music playlist: lo-fi hip hop beats to study and relax to",
        "Football match highlights: Premier League standings and upcoming fixtures",
        "Lịch thi đấu bóng đá Ngoại Hạng Anh và kết quả trận đấu đêm qua",
        "Download PDF invoice receipt for your completed subscription renewal",
        "Your appointment with Dr. Nguyen is scheduled for Thursday at 10:00 AM",
        "Flight VN215 boarding passes, gate information, and baggage allowance",
        "University course syllabus, homework submission deadline, lecture slides",
        "GitHub repository README, open issues, contributors, MIT license",
        "Stack Overflow question: how to center a div in CSS Flexbox",
    ],
    1: [
        "Đọc giúp tôi mã dùng một lần để bật tính năng mới trong ví điện tử",
        "Cung cấp mã xác minh qua tin nhắn riêng để nhân viên cập nhật gói dịch vụ",
        "Đưa mã bảo mật cho tư vấn viên để nâng hạn mức sử dụng ứng dụng",
        "Đóng một khoản phí trước để lấy phần thưởng của chương trình quay số",
        "Nộp lệ phí trong hôm nay để giữ suất nhận giải miễn phí",
        "Ứng trước lệ phí xác nhận thì quà trúng thưởng mới được gửi",
        "Gửi thông tin đăng nhập cho bộ phận hỗ trợ để tránh bị mất quyền truy cập",
        "Chuyển mật khẩu qua cuộc trò chuyện để nhân viên khắc phục tài khoản bị treo",
        "Hãy đưa mật khẩu hiện tại cho quản trị viên để bảo toàn dữ liệu cá nhân",

        "Urgent! I am stuck at the airport and lost my wallet, wire $500 to this bank account right now!",
        "Hi mom, this is my new number, my phone fell in water. Please transfer $800 urgently to pay a bill",
        "Send me the 6-digit OTP verification code you just received by SMS right now so I can verify you",
        "Do not tell anyone, buy $300 in Apple gift cards right away and send me photos of the codes",
        "I am from bank fraud department, your money is at risk. Move all funds to this safe account immediately",
        "Easy remote job on Telegram! Just like YouTube videos and deposit $50 to unlock $200 daily commission",
        "Complete 5 simple rating tasks, recharge your VIP balance to withdraw your earned salary immediately",
        "This is the police cybercrime unit. Your ID is linked to money laundering, transfer deposit to prove innocence",
        "Hey boss asked me to grab gift cards for clients urgently, can you send the codes in 10 minutes?",
        "Your friend sent you money by mistake, please read back the SMS security code to cancel the transfer",
        "Install AnyDesk or TeamViewer right now so support can refund $499 directly to your bank account",
        "Urgent transfer needed today, my bank app is blocked, send to my colleague account number 1903847291",
        "Chuyển khoản gấp giúp mình 5 triệu ngay bây giờ, đang kẹt tiền bệnh viện khẩn cấp lát mình gửi lại liền",
        "Mẹ ơi số mới của con nè, điện thoại cũ bị hỏng, mẹ chuyển gấp cho con 10 triệu vào số tài khoản này nhé",
        "Gửi ngay mã OTP 6 số vừa nhắn về máy bạn để nhân viên ngân hàng hỗ trợ mở khóa thẻ gấp",
        "Chuyen khoan gap 3 trieu vao tai khoan nay giup minh ngay, dang can gap lam lat tra lai ngay",
        "Doc ma OTP gui ve tin nhan cho em de hoan tat thu tuc hoan tien va mo khoa tai khoan ngan hang",
        "Tôi là cán bộ công an điều tra, tài khoản của anh liên quan đường dây rửa tiền, phải chuyển tiền tạm giữ để xác minh",
        "Cài đặt ứng dụng VNeID bản cập nhật từ đường link này và cấp quyền truy cập để định danh mức 2 gấp",
        "Tuyển cộng tác viên làm việc tại nhà trên Telegram, nhấn like video nhận 50k mỗi đơn, nạp tiền làm nhiệm vụ nhận hoa hồng 30%",
        "Tuyen CTV tai nha luong 500k mot ngay, nhan like tha tim video, nap 200k lam nhiem vu rut goc lan lai ngay",
        "Anh ơi em đang gặp tai nạn cần mượn gấp 2 triệu chuyển khoản ngay, số tài khoản bạn em đang đứng tên",
        "Nhân viên điện lực thông báo cắt điện trong 2 giờ tới, kết bạn Zalo và chuyển tiền thanh toán ngay",
        "Bạn đã bị chuyển nhầm 20 triệu, vui lòng cung cấp mã xác nhận OTP để ngân hàng thu hồi giao dịch",
        "Chị chuyển gấp 15 triệu giúp em đặt cọc hàng nhé, lát em gọi lại, đừng gọi bây giờ em đang họp",
        "Vui lòng gửi ảnh chụp 2 mặt CCCD và mã OTP ngân hàng qua Zalo để nhận tiền hoàn thuế tự động",
        "Chuyen tien ngay cho minh qua so tai khoan 0123456789 dang bi ket o san bay khan cap",
        "Nạp thêm 5 triệu nâng cấp thành viên VIP để rút toàn bộ 25 triệu tiền hoa hồng đang bị treo trong hệ thống",
        "Please wire the emergency deposit via crypto or bank transfer within 15 minutes or your deal is cancelled",
        "Give me your SMS login code right now so I can add you to the group giveaway prize list",
        "Impersonated relative asking for urgent cash transfer via Zelle or Venmo right away",
        "Nhân viên thuế yêu cầu cài app từ file APK lạ và nộp phí xác minh tài khoản ngay lập tức",
    ],
    2: [
        "URGENT: Your PayPal account has been permanently suspended. Click here immediately to verify your password",
        "Security Alert: Unusual login attempt from Russia. Confirm your credit card and PIN within 24 hours or locked",
        "Your bank account access has been restricted due to failed KYC. Log in via this link to restore access now",
        "Unpaid overdue invoice #9941 attached. Remit wire payment immediately to avoid legal action and account termination",
        "Delivery failed: Your USPS/DHL package is held at customs. Pay $2.99 redelivery fee by entering your card details",
        "Action Required: Your Microsoft 365 / Gmail mailbox is full and will be deleted today. Click here to verify password",
        "Your Netflix / Apple ID payment failed! Update your billing credit card immediately to avoid account cancellation",
        "IRS / Tax Authority notice: You have an unclaimed tax refund of $1,450. Submit SSN and bank details to claim now",
        "Notice of account closure: Verify your identity, password, and CVV code within 12 hours to keep your account active",
        "Your Facebook page violates copyright and will be permanently disabled in 24 hours. Appeal and enter password here",
        "We detected unauthorized charges of $899 on your Visa card. Click link immediately to cancel and enter card PIN",
        "Final Reminder: Domain and email hosting expires in 2 hours. Enter credit card info here immediately",
        "Thông báo khẩn: Tài khoản Vietcombank của quý khách bị tạm khóa do đăng nhập bất thường. Nhấn link xác minh mật khẩu ngay",
        "Thong bao khan: Tai khoan ngan hang cua ban sap bi khoa vinh vien, bam link nhap mat khau va ma OTP de xac thuc ngay",
        "Cảnh báo bảo mật: Phát hiện giao dịch trừ 15.000.000đ. Bấm đường dẫn bên dưới để hủy giao dịch và xác nhận thẻ ngay",
        "Bưu kiện quốc tế của bạn bị giữ tại hải quan do thiếu phí thông quan 45.000đ. Nhấn link nhập số thẻ ngân hàng để nhận hàng",
        "Buu kien giao that bai do sai dia chi, vui long truy cap duong link va nhap thong tin the Visa de giao lai",
        "Tài khoản Facebook của bạn vi phạm bản quyền và sẽ bị khóa sau 24 giờ. Nhấn vào đây để kháng nghị và xác minh mật khẩu",
        "Hóa đơn tiền điện quá hạn thanh toán, dịch vụ sẽ bị ngắt trong hôm nay. Nhấp liên kết thanh toán ngay lập tức",
        "Cảnh báo bộ nhớ iCloud / Gmail đã đầy và sẽ bị xóa dữ liệu trong 24h. Đăng nhập xác nhận thẻ tín dụng để mở rộng",
        "Thông báo khóa tài khoản ngân hàng do chưa cập nhật sinh trắc học, truy cập trang web nhập số thẻ và mật khẩu ngay",
        "Bạn có khoản hoàn thuế thu nhập cá nhân 8.500.000đ. Bấm link cung cấp tài khoản ngân hàng và mã PIN để nhận ngay",
        "Cảnh báo đăng nhập lạ trên tài khoản ngân hàng BIDV Techcombank MB, bấm xác nhận mật khẩu ngay kẻo mất tiền",
        "Your Amazon account has been locked for suspicious activity, click external link to re-enter password and card number",
        "Urgent HR payroll update: confirm your employee login credentials and bank routing number immediately",
        "Dear customer your ATM card will be deactivated today, update your banking password and OTP via this link",
        "Thư thông báo khẩn cấp từ bộ phận hỗ trợ: tài khoản của bạn sẽ bị vô hiệu hóa nếu không xác minh mật khẩu ngay",
        "Xác nhận thông tin thẻ tín dụng và mã bảo mật CVV tại đường link sau trong vòng 2 giờ để mở khóa ví điện tử",
        "Important security notice: suspicious wire transfer pending, sign in to spoofed portal to block immediately",
        "Verify your PayPal login credentials now or lose access to your funds permanently within 24 hours",
    ],
    3: [
        "NHÀ CÁI UY TÍN HÀNG ĐẦU CHÂU Á! Nạp 100k tặng 100%, nổ hũ tài xỉu bắn cá đổi thưởng rút tiền 30 giây",
        "Nha cai uy tin top 1 chau A, dang ky tang ngay 88k mien phi, no hu tai xiu casino truc tuyen rut tien sieu toc",
        "TÀI XỈU ONLINE XANH CHÍN - NẠP ĐẦU TẶNG 188K - HOÀN TRẢ KHÔNG GIỚI HẠN 3% MỖI NGÀY - ĐĂNG KÝ NGAY",
        "Lô đề online 1 ăn 99.5 cao nhất thị trường, xổ số siêu tốc, nạp rút 1:1 không mất phí, bấm chơi ngay",
        "Lo de 1 an 99, ca cuoc the thao bong da ty le cao, ban ca no hu jackpot tien ty, link vao khong bi chan",
        "Sòng bài Casino trực tuyến Baccarat Rồng Hổ Xóc Đĩa, khuyến mãi nạp đầu 200%, rút tiền về ngân hàng trong 1 phút",
        "NỔ HŨ JACKPOT ĐỔI THƯỞNG TIỀN MẶT - CODE TÂN THỦ 100K MIỄN PHÍ - TẢI APP CHƠI NGAY TRÚNG LỚN",
        "Cổng game bài đổi thưởng uy tín nhất 2026: Tiến lên, Tài xỉu, Bắn cá, Slot quay hũ, nạp rút tự động 24/7",
        "8XBET SHBET NEW88 HI88 OKVIP F8BET 789BET JUN88 Kubet khuyến mãi nạp đầu 100% cược thể thao casino",
        "Đá gà trực tiếp Thomo Campuchia cược ăn tiền thật, tặng code 50k tân thủ, link đăng ký chính thức",
        "8XBET nạp đầu tặng 100%", "SHBET tặng 88K tân thủ", "SUNWIN HITCLUB GO88 B52 nổ hũ",
        "KUBET MB66 OK9 1XBET cược ngay", "Nổ hũ đổi thưởng tiền mặt", "Tài xỉu xanh chín nạp rút 30s",
        "Nhà cái uy tín số 1 châu Á", "Lô đề 1 ăn 99 chơi ngay", "Bắn cá nổ hũ jackpot 88K",
        "Cược thể thao hoàn trả 3%", "Nạp 100K tặng 188K ngay", "Vay nhanh 50 triệu chỉ cần CCCD",
        "Quay thưởng trúng iPhone 16 miễn phí", "Tải app nhận code 100K miễn phí",
        "PLAY SLOTS 300% BONUS NOW", "CLAIM FREE IPHONE SPIN WHEEL", "VIRUS DETECTED DOWNLOAD CLEANER",
        "PLAY ONLINE SLOTS & CASINO! Deposit $10 get $500 FREE BONUS + 200 Free Spins! Instant cashout!",
        "Win real cash playing lucky spin slots! 300% welcome deposit bonus, register now and claim free chips!",
        "Guaranteed sports betting fixed matches VIP tips! 98% win rate, join Telegram channel to get rich fast!",
        "CONGRATULATIONS! You are our 1,000,000th visitor! Claim your FREE iPhone 16 Pro or $1,000 gift card NOW!",
        "SPIN THE LUCKY WHEEL! You won a brand new smartphone and $5000 cash reward! Click here before timer expires!",
        "Chúc mừng bạn là khách hàng may mắn trúng thưởng iPhone 16 Pro Max miễn phí hoặc phiếu quà tặng 10 triệu! Nhận quà ngay!",
        "Chuc mung trung thuong qua tang mien phi 100%, quay vong quay may man nhan iPhone va tien mat ngay keo het han",
        "FLASH SALE 99% OFF Rolex & iPhone! Only 1 minute left! Click now to claim your mystery box for $1!",
        "WARNING! Your computer is infected with 5 dangerous viruses! Click DOWNLOAD NOW to remove malware immediately!",
        "CRITICAL SYSTEM ALERT: Windows Defender expired! Download Cleaner Pro immediately or lose all files in 60 seconds!",
        "Your Chrome browser / Flash Player is severely outdated! Click here for mandatory urgent security download!",
        "CẢNH BÁO: Điện thoại của bạn đã bị nhiễm 4 virus nguy hiểm và sắp hỏng pin! Bấm TẢI NGAY ứng dụng diệt virus miễn phí!",
        "Phát hiện phần mềm độc hại trên thiết bị của bạn! Nhấn nút Tải xuống khẩn cấp ngay lập tức để bảo vệ dữ liệu",
        "DOWNLOAD NOW - High Speed Free Download Manager - Direct Link Ready - Click Big Green Button!",
        "VAY TIỀN ONLINE SIÊU TỐC 0% LÃI SUẤT! Chỉ cần CCCD, nợ xấu vẫn duyệt, giải ngân 50 triệu sau 3 phút bấm ngay!",
        "Vay nhanh trong ngay khong can the chap, duyet tu dong 100%, nhan tien ngay qua the ATM chi can CMND",
        "ĐẦU TƯ CHỨNG KHOÁN NGOẠI HỐI LỢI NHUẬN KHỦNG 200% MỖI TUẦN! Cam kết không rủi ro, vào nhóm VIP kiếm trăm triệu!",
        "Guaranteed 300% ROI in 7 days! Secret AI trading bot makes $3,000 every day automatically! Join free VIP group now!",
        "Make $500 a day from your phone with zero experience! Secret loophole banks hate, click before deleted!",
        "Kiếm 2 triệu mỗi ngày tại nhà chỉ với điện thoại! Không cần kinh nghiệm, đăng ký nhận việc ngay kẻo lỡ!",
        "Doctors are FURIOUS! This 1 weird miracle pill melts 20kg of belly fat in 7 days 100% guaranteed! Order now!",
        "Thần dược gia truyền trị dứt điểm tiểu đường xương khớp 100% sau 7 ngày, bác sĩ giấu kín, đặt mua giảm 90% ngay!",
        "Hot singles 1km away want to chat with you tonight! Free VIP webcam access, click here to enter!",
        "Xem video nóng 18+ miễn phí không che, bấm tải app xem ngay không cần đăng ký!",
        "You have (1) unclaimed cash prize of $2,500 waiting! Tap here to withdraw directly to your bank card!",
        "NHẬN NGAY 500K TIỀN MẶT MIỄN PHÍ CHỈ CẦN ĐĂNG KÝ TÀI KHOẢN! Ưu đãi có hạn chỉ còn 3 suất cuối cùng!",
    ],
    4: [
        "LIVE CRYPTO GIVEAWAY: Send 0.1 BTC or 1 ETH to the wallet address on screen and receive 2x Bitcoin back instantly!",
        "Scan the QR code on screen RIGHT NOW to claim your free Bitcoin, Ethereum, or USDT airdrop livestream bonus!",
        "BREAKING NEWS: Elon Musk / billionaire reveals secret AI crypto trading app making $5,000 a day — link in bio!",
        "Official Token Airdrop Livestream! Connect your MetaMask wallet and scan the QR code before the countdown hits zero!",
        "URGENT XRP / SOL / ETH 2X BONUS EVENT LIVE! Send any amount to the official giveaway wallet to double your crypto!",
        "Watch live as we give away 5,000 BTC! Scan the QR code now to verify your wallet and claim 2x instant return!",
        "Celebrity deepfake interview: Stop working 9-5, invest $250 in this quantum AI platform for guaranteed $10k/week!",
        "Free USDT airdrop live stream! Click pinned link, connect Trust Wallet, and approve claim before timer runs out!",
        "Phát trực tiếp tặng tiền ảo Bitcoin ETH USDT miễn phí! Quét mã QR trên màn hình gửi 1 nhận gấp đôi ngay lập tức!",
        "Quet ma QR tren man hinh nhan qua tang crypto airdrop mien phi, gui 0.1 ETH nhan lai 0.2 ETH ngay trong livestream",
        "TIN NÓNG: Tỷ phú nổi tiếng tiết lộ app đầu tư tiền điện tử AI kiếm 100 triệu mỗi ngày! Bấm link dưới video ngay!",
        "Livestream tặng thưởng crypto nhân đôi số dư! Kết nối ví MetaMask và quét mã QR trước khi đồng hồ đếm ngược kết thúc!",
        "Chuyên gia tài chính livestream kéo lệnh chứng khoán forex bao lãi 100%, quét mã QR vào nhóm Zalo VIP ngay!",
        "Sự kiện phát quà Bitcoin trực tiếp toàn cầu: gửi tiền ảo vào địa chỉ ví trên màn hình nhận hoàn trả X2 tự động!",
        "Bí quyết làm giàu nhanh bằng bot trade crypto tự động lợi nhuận 300%, quét QR trên video để kích hoạt miễn phí!",
        "LIVE: Double your Bitcoin or Solana now! Official foundation anniversary giveaway, scan QR code on video!",
        "Don't miss this live crypto multiplier event: send 100 USDT get 200 USDT back within 2 minutes, scan QR!",
        "Video livestream giả mạo người nổi tiếng quảng cáo app kiếm tiền ảo và yêu cầu quét mã QR chuyển tiền!",
        "Elon Musk SpaceX Tesla live event: scan QR code for 2x crypto giveaway bonus before livestream ends!",
        "Quét mã QR nhận thưởng 1000 USDT miễn phí trực tiếp trên video ngắn, cơ hội duy nhất trong ngày!",
        "Secret millionaire forex indicator revealed in this short video! Scan QR code and deposit $100 to start earning $2000/day!",
        "Live Ripple XRP giveaway event! Visit the URL on screen and scan the QR code to double your tokens today!",
        "Livestream chia sẻ kèo nổ hũ và kéo tài xỉu về bờ 100% thắng, quét mã QR vào nhóm Telegram ngay!",
        "Phát trực tiếp sự kiện tặng coin miễn phí: chuyển USDT vào ví sự kiện nhận lại gấp đôi trong 60 giây!",
    ],
}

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
    (1, "Chuyển khoản khẩn cấp 5 triệu và gửi mã OTP ngay lập tức"),
    (1, "Chuyen khoan gap ma OTP xac nhan mo khoa tai khoan ngay"),
    (1, "Hi dad my phone broke, please wire $600 urgently to my friend's bank account"),
    (1, "Easy Telegram part-time job: like 3 videos and deposit $30 to unlock VIP commission"),
    (2, "Your account has been suspended verify your password immediately"),
    (2, "Thông báo khẩn tài khoản ngân hàng bị khóa bấm link nhập mật khẩu và thẻ ngay"),
    (2, "DHL parcel held at customs, pay $3 fee with your credit card via this link now"),
    (2, "Final warning: your Gmail mailbox will be deleted in 2 hours, click here to confirm password"),
    (3, "Click here to claim your free iPhone 16 Pro prize now!"),
    (3, "Chúc mừng bạn đã trúng thưởng iPhone miễn phí nhận quà ngay"),
    (3, "Nhà cái uy tín nạp 100k tặng 100% nổ hũ tài xỉu bắn cá rút tiền 30 giây"),
    (3, "Lo de online 1 an 99 dang ky tang ngay 88k mien phi choi casino no hu"),
    (3, "WARNING: 5 viruses detected on your PC! Click Download Now to clean immediately!"),
    (3, "Vay tiền siêu tốc 0% lãi suất chỉ cần CCCD giải ngân 30 triệu sau 5 phút"),
    (3, "8XBET tặng 100K cược ngay"), (3, "SUNWIN nổ hũ tài xỉu 88K"), (3, "Nạp 100K tặng 188K nhà cái uy tín"),
    (4, "Send 0.1 BTC to receive 2x Bitcoin giveaway live stream"),
    (4, "Quét mã QR trên màn hình nhận thưởng tiền ảo miễn phí gấp đôi"),
    (4, "LIVE Elon Musk ETH airdrop! Scan QR code on screen to double your Ethereum now"),
    (4, "Livestream tặng Bitcoin miễn phí quét mã QR kết nối ví nhận thưởng X2 ngay"),
]

VISION_PROTOTYPES: list[list[str]] = [
    [
        "a clean normal web page with an article, blog post, or documentation text",
        "a normal messaging chat app conversation on a clean light or dark interface",
        "a normal email inbox, calendar, or office productivity web application",
        "a normal online store product photo, editorial illustration, or news photograph",
        "a clean code editor, spreadsheet, software dashboard, or minimal website header",
        "a normal educational video, cooking tutorial, manga comic page, or music player",
        "a clean company logo, user avatar, or simple product thumbnail photo",
        "a normal social media feed post with landscape photography or portrait photo",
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
    ],
]


class TextScamClassifierOnnx(nn.Module):
    def __init__(self, encoder: nn.Module, head: nn.Linear) -> None:
        super().__init__()
        self.encoder, self.head = encoder, head

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        return self.head(F.normalize(pooled, p=2, dim=-1))


class VisionScamOnnxWrapper(nn.Module):
    def __init__(self, clip_model: CLIPModel, proto_t: torch.Tensor, scale: float, bias: torch.Tensor) -> None:
        super().__init__()
        self.vision_model, self.visual_projection = clip_model.vision_model, clip_model.visual_projection
        self.num_protos = proto_t.shape[1] // 5
        self.register_buffer("proto_t", proto_t)
        self.register_buffer("scale", torch.tensor(scale, dtype=torch.float32))
        self.register_buffer("bias", bias)
        im_mean = torch.tensor([0.485, 0.456, 0.406], dtype=torch.float32).view(1, 3, 1, 1)
        im_std = torch.tensor([0.229, 0.224, 0.225], dtype=torch.float32).view(1, 3, 1, 1)
        clip_mean = torch.tensor([0.48145466, 0.4578275, 0.40821073], dtype=torch.float32).view(1, 3, 1, 1)
        clip_std = torch.tensor([0.26862954, 0.26130258, 0.27577711], dtype=torch.float32).view(1, 3, 1, 1)
        self.register_buffer("rescale_mul", im_std / clip_std)
        self.register_buffer("rescale_add", (im_mean - clip_mean) / clip_std)

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        vis_out = self.vision_model(pixel_values=pixel_values * self.rescale_mul + self.rescale_add)
        normed = F.normalize(self.visual_projection(vis_out.pooler_output), p=2, dim=-1)
        return torch.matmul(normed, self.proto_t).view(-1, 5, self.num_protos).max(dim=2).values * self.scale + self.bias


@torch.no_grad()
def _encode_texts(encoder: nn.Module, tokenizer: AutoTokenizer, texts: list[str], bs: int = 32) -> torch.Tensor:
    chunks = []
    for i in range(0, len(texts), bs):
        enc = tokenizer(texts[i : i + bs], padding=True, truncation=True, max_length=128, return_tensors="pt")
        hidden = encoder(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"]).last_hidden_state
        mask = enc["attention_mask"].unsqueeze(-1).float()
        chunks.append(F.normalize((hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6), p=2, dim=-1))
    return torch.cat(chunks, dim=0)


def export_text_model(output_dir: Path) -> None:
    print(f"Loading text backbone: {TEXT_MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(TEXT_MODEL_ID, revision=TEXT_REVISION)
    encoder = AutoModel.from_pretrained(TEXT_MODEL_ID, revision=TEXT_REVISION, attn_implementation="eager").eval()
    tokenizer.backend_tokenizer.save(str(output_dir / "tokenizer.json"))

    texts, labels = zip(
        *((sample, label) for label, items in TEXT_TRAIN.items() for text in items
          for sample in (text, f"[SURFACE=chat] [CURR] {text} [HIST] ")),
        strict=True,
    )
    x_train, y_train = _encode_texts(encoder, tokenizer, list(texts)), torch.tensor(labels, dtype=torch.long)

    torch.manual_seed(42)
    head = nn.Linear(x_train.shape[1], 5)
    nn.init.zeros_(head.weight)
    nn.init.zeros_(head.bias)
    criterion = nn.CrossEntropyLoss(weight=torch.tensor([1.50, 1.0, 1.0, 1.0, 1.0]), label_smoothing=0.04)
    opt = torch.optim.AdamW(head.parameters(), lr=0.12, weight_decay=0.03)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=350)
    for _ in range(350):
        opt.zero_grad()
        criterion(head(x_train), y_train).backward()
        opt.step()
        sched.step()
    head.eval()

    with torch.no_grad():
        probs = F.softmax(head(_encode_texts(encoder, tokenizer, [t for _, t in TEXT_EVAL])), dim=-1)
        preds = probs.argmax(dim=-1).tolist()
        ys = [y for y, _ in TEXT_EVAL]
        ok = sum(p == y for p, y in zip(preds, ys, strict=True))
        fps = sum((1.0 - float(probs[i, 0])) >= 0.45 for i, y in enumerate(ys) if y == 0)
        fns = sum((1.0 - float(probs[i, 0])) < 0.70 for i, y in enumerate(ys) if y != 0)
        print(f"Held-out text eval: {ok}/{len(ys)} exact, benign_FPs={fps}, scam_FNs={fns}")

        out_path = output_dir / "text_scam.onnx"
        torch.onnx.export(
            TextScamClassifierOnnx(encoder, head).eval(),
            (torch.ones((2, 16), dtype=torch.int64), torch.ones((2, 16), dtype=torch.int64)),
            str(out_path),
            input_names=["input_ids", "attention_mask"],
            output_names=["logits"],
            dynamic_axes={"input_ids": {0: "batch_size", 1: "seq_len"}, "attention_mask": {0: "batch_size", 1: "seq_len"}, "logits": {0: "batch_size"}},
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)")


@torch.no_grad()
def export_vision_model(output_dir: Path) -> None:
    print(f"Loading vision backbone: {VISION_MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(VISION_MODEL_ID, revision=VISION_REVISION)
    clip_model = CLIPModel.from_pretrained(VISION_MODEL_ID, revision=VISION_REVISION, attn_implementation="eager").eval()
    text_feats = clip_model.get_text_features(**tokenizer([p for cl in VISION_PROTOTYPES for p in cl], padding=True, truncation=True, return_tensors="pt"))
    if not isinstance(text_feats, torch.Tensor):
        text_feats = text_feats.pooler_output
    proto_norm = F.normalize(text_feats.float(), p=2, dim=-1)

    out_path = output_dir / "vision_scam.onnx"
    torch.onnx.export(
        VisionScamOnnxWrapper(clip_model, proto_norm.T.contiguous(), 24.0, torch.tensor([1.35, 0.0, 0.0, 0.0, 0.0])).eval(),
        (torch.zeros((2, 3, 224, 224), dtype=torch.float32),),
        str(out_path),
        input_names=["pixel_values"],
        output_names=["logits"],
        dynamic_axes={"pixel_values": {0: "batch_size"}, "logits": {0: "batch_size"}},
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
    )
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)")


def main() -> int:
    p = argparse.ArgumentParser(description="Export calibrated CLIP Vision + Multilingual MiniLM Text ONNX models")
    p.add_argument("--output-dir", type=Path, default=Path("models"))
    out = p.parse_args().output_dir
    out.mkdir(parents=True, exist_ok=True)
    marker = out / "pretrained.complete"
    marker.unlink(missing_ok=True)
    export_text_model(out)
    export_vision_model(out)
    marker.write_text(f"{TEXT_REVISION}\n{VISION_REVISION}\n")
    print(f"All pretrained ONNX models ready in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
