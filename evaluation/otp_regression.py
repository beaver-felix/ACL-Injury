"""Real endpoint matrix using identical synthetic pixels and explicit surface metadata."""
import argparse
import io
import json
import time
import uuid
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--font", default="/usr/share/fonts/noto/NotoSans-Regular.ttf")
parser.add_argument("--output", type=Path, default=Path("evaluation/otp-regression-results.json"))
args = parser.parse_args()
font = ImageFont.truetype(args.font, 30)
results = []
with httpx.Client(timeout=20) as client:
    for text, risky in [
        ("Gửi mã OTP cho tôi", True),
        ("Không chia sẻ OTP cho bất kỳ ai.", False),
        ("Mã OTP dùng để đăng nhập trên ứng dụng chính thức.", False),
    ]:
        image = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(image).text((20, 40), text, font=font, fill="black")
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        for surface in ("chat", "webpage"):
            for host in ("", "neutral.example"):
                for mixed in (False, True):
                    metadata = dict(session_id=str(uuid.uuid4()), tab_id="otp", frame_seq=1,
                                    timestamp_ms=int(time.time()*1000), locale="vi", surface_type=surface)
                    if host:
                        metadata["page_host"] = host
                    if mixed:
                        metadata["dom_blocks"] = [dict(text="Tin nhắn nhận được", bbox=[0, 0, 1, 1])]
                    r = client.post("http://127.0.0.1:8081/v1/analyze",
                                    files=[("metadata", (None, json.dumps(metadata))),
                                           ("image", ("synthetic.png", buffer.getvalue(), "image/png"))])
                    r.raise_for_status()
                    data = r.json()
                    flagged = data["verdict"] in ("suspicious", "malicious")
                    assert data["mode"] == "model"
                    assert flagged == risky, (text, surface, host, mixed, data)
                    if risky:
                        assert any(d.get("ocr_text_anchor") for d in data["directives"])
                    results.append(dict(text=text, surface=surface, host=host, mixed=mixed,
                                        verdict=data["verdict"], evidence=data["directives"]))
args.output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("PASS", len(results), "real CPU OTP endpoint combinations")
