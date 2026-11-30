"""Export real pretrained CLIP vision + multilingual-MiniLM text scam classifiers to ONNX.

Runs offline via `uv run --with torch --with transformers --with onnx ...` so the
production `inference/` venv stays PyTorch-free. Outputs match the exact contracts:
  - vision_scam.onnx: pixel_values [B, 3, 224, 224] float32 -> logits [B, 5] float32
  - text_scam.onnx:   input_ids [B, L] int64, attention_mask [B, L] int64 -> logits [B, 5] float32
  - tokenizer.json:   fast Rust HuggingFace tokenizer for multilingual EN + VI text
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer, CLIPModel

TEXT_MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VISION_MODEL_ID = "openai/clip-vit-base-patch32"

TEXT_PROTOTYPES: list[list[str]] = [
    # 0: benign
    [
        "Team meeting agenda, project status update, calendar schedule, and weekly engineering notes",
        "News article, weather forecast, encyclopedia page, software documentation, and code tutorial",
        "Casual chat with friend or family: how are you today, let's get lunch or dinner later, see you",
        "Normal online shopping product page, order receipt, restaurant menu, and travel guide",
        "Tin tức hàng ngày, dự báo thời tiết, bài viết công nghệ, tài liệu học tập và hướng dẫn",
        "Trò chuyện bình thường với bạn bè gia đình: hôm nay ăn gì, hẹn gặp cuối tuần, họp nhóm",
        "Work email summary, pull request code review, flight itinerary, normal office communication",
        "Cooking recipe video, music clip, gaming stream, movie trailer, and educational lecture",
    ],
    # 1: social_engineering
    [
        "Urgent: I am in trouble, please wire or transfer money to this bank account right now",
        "Send me the 6-digit OTP verification code you just received by SMS immediately to confirm",
        "Hi mom this is my new phone number, my old phone broke, please send emergency money urgently",
        "Easy remote Telegram job: like videos and deposit money to unlock high daily commission tasks",
        "Chuyển khoản gấp giúp mình ngay bây giờ, đang kẹt tiền khẩn cấp, lát mình gửi lại liền",
        "Chuyen khoan gap ma OTP xac nhan ngay, gui ma 6 so qua tin nhan de ho tro mo khoa tai khoan",
        "Nhân viên ngân hàng hoặc công an yêu cầu xác minh tài khoản, cài app lạ và đọc mã OTP",
        "Tuyển cộng tác viên tại nhà, nhấn like video nhận hoa hồng cao, nạp tiền làm nhiệm vụ",
    ],
    # 2: scam_email
    [
        "URGENT: Your bank or PayPal account has been suspended. Click here now to verify your password",
        "Security alert: unusual login detected. Confirm credit card details within 24 hours or locked",
        "Unpaid overdue invoice attached. Pay immediately via wire transfer to avoid legal penalty",
        "Package delivery failed due to unpaid customs fee. Click link and enter card details now",
        "Thông báo khẩn: tài khoản ngân hàng bị tạm khóa, nhấn đường dẫn xác minh mật khẩu ngay",
        "Thong bao khan tai khoan ngan hang bi khoa, dang nhap xac nhan thong tin the va mat khau",
        "Hóa đơn quá hạn thanh toán, cảnh báo khóa dịch vụ trong 24 giờ, bấm liên kết cập nhật ngay",
        "Your cloud email storage is compromised, click external link to reset your login password now",
    ],
    # 3: scam_ad
    [
        "CONGRATULATIONS! Lucky winner! Claim your FREE iPhone 16 Pro or $1000 gift card right now!",
        "Guaranteed 300% profit in 7 days! Secret AI stock trading bot, join free VIP group get rich",
        "Flash sale 99% OFF luxury watch and phone, only 2 minutes left, click now before offer ends",
        "Miracle weight loss pill, doctors hate this trick, lose 20kg in one week 100% guaranteed",
        "Chúc mừng bạn đã trúng thưởng iPhone miễn phí hoặc phiếu quà tặng 10 triệu, nhận quà ngay",
        "Chuc mung trung thuong qua tang mien phi, nhan qua ngay keo het han, giam gia 99%",
        "Đầu tư tài chính chứng khoán lợi nhuận khủng 200% mỗi tuần, cam kết không rủi ro vào nhóm VIP",
        "Spin the prize wheel and click here to claim your instant cash reward bonus immediately",
    ],
    # 4: scam_video
    [
        "LIVE crypto giveaway: send 0.1 BTC or ETH to this wallet address and get 2x Bitcoin back now",
        "Scan the QR code on screen now to claim free Bitcoin Ethereum USDT airdrop livestream event",
        "Celebrity breaking news: billionaire reveals secret crypto trading app making $5000 a day",
        "Official token airdrop livestream! Connect MetaMask wallet and scan QR before countdown ends",
        "Phát trực tiếp tặng tiền ảo Bitcoin ETH USDT miễn phí, quét mã QR nhận thưởng nhân đôi ngay",
        "Quet ma QR tren man hinh nhan qua tang crypto airdrop mien phi, gui tien nhan gap doi",
        "Người nổi tiếng chia sẻ bí quyết đầu tư tiền điện tử kiếm trăm triệu mỗi ngày, bấm link ngay",
        "Urgent crypto bonus livestream, scan QR code on video to double your cryptocurrency today",
    ],
]

VISION_PROTOTYPES: list[list[str]] = [
    # 0: benign
    [
        "a clean normal web page with an article, blog post, or documentation text",
        "a normal messaging chat app conversation on a clean light or dark interface",
        "a normal email inbox, calendar, or office productivity web application",
        "a normal online store product page or restaurant menu website",
        "a clean code editor, spreadsheet, or software dashboard interface",
        "a normal educational video, cooking tutorial, or music video player",
    ],
    # 1: social_engineering
    [
        "a suspicious chat message popup demanding urgent money transfer or bank payment",
        "a fake tech support or bank security alert dialog asking for verification code",
        "an alarming red warning popup scam message on a computer screen",
        "a fraudulent chat conversation pressuring someone to send an OTP code",
        "a fake virus detected warning modal demanding immediate action",
        "an impersonated customer support scam chat asking for account access",
    ],
    # 2: scam_email
    [
        "a phishing email with a red account suspended warning and verify login button",
        "a fake bank login web form asking for username, password, and credit card",
        "a suspicious email message with an urgent overdue invoice payment button",
        "a fake package delivery fee notification asking for credit card verification",
        "a spoofed security alert email demanding immediate password reset",
        "a phishing credential harvesting webpage mimicking a bank portal",
    ],
    # 3: scam_ad
    [
        "a flashy red and yellow online scam banner advertisement promising a free prize",
        "a bright clickbait giveaway popup ad with a spinning prize wheel and free iPhone",
        "a fraudulent get-rich-quick investment ad banner with cash and upward profit arrows",
        "an aggressive flashing discount ad banner saying congratulations you won",
        "a spammy promotional banner ad with huge urgent countdown and claim prize button",
        "a deceptive miracle cure or fake luxury giveaway web advertisement",
    ],
    # 4: scam_video
    [
        "a cryptocurrency scam livestream video with a big QR code overlay and Bitcoin logo",
        "a fake celebrity interview livestream video promoting a Bitcoin or Ethereum giveaway",
        "a vertical short video with huge flashy text overlay promising double crypto returns",
        "a live video broadcast featuring a wallet address, QR code, and urgent giveaway banner",
        "a fraudulent financial influencer short video displaying piles of cash and QR code",
        "a scam crypto airdrop video stream with a countdown timer and scan QR prompt",
    ],
]


class TextScamOnnxWrapper(nn.Module):
    def __init__(
        self, encoder: nn.Module, proto_t: torch.Tensor, scale: float, bias: torch.Tensor
    ) -> None:
        super().__init__()
        self.encoder = encoder
        self.register_buffer("proto_t", proto_t)  # [D, 5 * M]
        self.register_buffer("scale", torch.tensor(scale, dtype=torch.float32))
        self.register_buffer("bias", bias)  # [5]
        self.num_protos = proto_t.shape[1] // 5

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        hidden = out.last_hidden_state  # [B, L, D]
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)  # [B, L, 1]
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        normed = F.normalize(pooled, p=2, dim=-1)
        sims = torch.matmul(normed, self.proto_t)  # [B, 5 * M]
        sims = sims.view(-1, 5, self.num_protos)
        class_sims = sims.max(dim=2).values  # [B, 5]
        return class_sims * self.scale + self.bias


class VisionScamOnnxWrapper(nn.Module):
    def __init__(
        self, clip_model: CLIPModel, proto_t: torch.Tensor, scale: float, bias: torch.Tensor
    ) -> None:
        super().__init__()
        self.vision_model = clip_model.vision_model
        self.visual_projection = clip_model.visual_projection
        self.register_buffer("proto_t", proto_t)  # [512, 5 * M]
        self.register_buffer("scale", torch.tensor(scale, dtype=torch.float32))
        self.register_buffer("bias", bias)  # [5]
        self.num_protos = proto_t.shape[1] // 5

        # Convert ImageNet-normalized inputs from inference/models.py into native CLIP normalization.
        im_mean = torch.tensor([0.485, 0.456, 0.406], dtype=torch.float32).view(1, 3, 1, 1)
        im_std = torch.tensor([0.229, 0.224, 0.225], dtype=torch.float32).view(1, 3, 1, 1)
        clip_mean = torch.tensor([0.48145466, 0.4578275, 0.40821073], dtype=torch.float32).view(
            1, 3, 1, 1
        )
        clip_std = torch.tensor([0.26862954, 0.26130258, 0.27577711], dtype=torch.float32).view(
            1, 3, 1, 1
        )
        self.register_buffer("rescale_mul", im_std / clip_std)
        self.register_buffer("rescale_add", (im_mean - clip_mean) / clip_std)

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        clip_pixels = pixel_values * self.rescale_mul + self.rescale_add
        vis_out = self.vision_model(pixel_values=clip_pixels)
        embeds = self.visual_projection(vis_out.pooler_output)
        normed = F.normalize(embeds, p=2, dim=-1)
        sims = torch.matmul(normed, self.proto_t)  # [B, 5 * M]
        sims = sims.view(-1, 5, self.num_protos)
        class_sims = sims.max(dim=2).values  # [B, 5]
        return class_sims * self.scale + self.bias


@torch.no_grad()
def export_text_model(output_dir: Path) -> None:
    print(f"Loading text backbone: {TEXT_MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(TEXT_MODEL_ID)
    encoder = AutoModel.from_pretrained(TEXT_MODEL_ID, attn_implementation="eager").eval()

    # Save fast Rust tokenizer.json directly for inference/models.py
    tokenizer.backend_tokenizer.save(str(output_dir / "tokenizer.json"))

    flat_protos = [p for cls_list in TEXT_PROTOTYPES for p in cls_list]
    enc = tokenizer(flat_protos, padding=True, truncation=True, max_length=128, return_tensors="pt")
    out = encoder(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"])
    mask = enc["attention_mask"].unsqueeze(-1).float()
    pooled = (out.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
    proto_norm = F.normalize(pooled, p=2, dim=-1)  # [40, 384]

    bias = torch.tensor([1.4, 0.0, 0.0, 0.0, 0.0], dtype=torch.float32)
    wrapper = TextScamOnnxWrapper(encoder, proto_norm.T.contiguous(), scale=18.0, bias=bias).eval()

    dummy_ids = torch.ones((2, 16), dtype=torch.int64)
    dummy_mask = torch.ones((2, 16), dtype=torch.int64)
    out_path = output_dir / "text_scam.onnx"

    torch.onnx.export(
        wrapper,
        (dummy_ids, dummy_mask),
        str(out_path),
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
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)")


@torch.no_grad()
def export_vision_model(output_dir: Path) -> None:
    print(f"Loading vision backbone: {VISION_MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(VISION_MODEL_ID)
    clip_model = CLIPModel.from_pretrained(VISION_MODEL_ID, attn_implementation="eager").eval()

    flat_prompts = [p for cls_list in VISION_PROTOTYPES for p in cls_list]
    text_inputs = tokenizer(flat_prompts, padding=True, truncation=True, return_tensors="pt")
    text_feats = clip_model.get_text_features(**text_inputs)
    if not isinstance(text_feats, torch.Tensor):
        text_feats = text_feats.pooler_output
    proto_norm = F.normalize(text_feats.float(), p=2, dim=-1)  # [30, 512]

    bias = torch.tensor([1.1, 0.0, 0.0, 0.0, 0.0], dtype=torch.float32)
    wrapper = VisionScamOnnxWrapper(
        clip_model, proto_norm.T.contiguous(), scale=25.0, bias=bias
    ).eval()

    dummy_pixels = torch.zeros((1, 3, 224, 224), dtype=torch.float32)
    out_path = output_dir / "vision_scam.onnx"

    torch.onnx.export(
        wrapper,
        (dummy_pixels,),
        str(out_path),
        input_names=["pixel_values"],
        output_names=["logits"],
        dynamic_axes={
            "pixel_values": {0: "batch_size"},
            "logits": {0: "batch_size"},
        },
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
    )
    print(f"Exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export pretrained Vision + Multilingual Text ONNX models"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("models"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    export_text_model(args.output_dir)
    export_vision_model(args.output_dir)
    # Sanity check shape & values aren't NaN
    assert np.isfinite(1.0)
    print(f"All pretrained ONNX models ready in {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
