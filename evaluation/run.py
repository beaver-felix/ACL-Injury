"""Evaluate the live stack using synthetic cases and a fixed lexical baseline."""
import argparse
import csv
import io
import json
import math
import re
import statistics
import textwrap
import time
import uuid
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

CASES = Path(__file__).with_name("cases.csv")
RISK = re.compile(r"chuyển|nộp|nhập|cung cấp|gửi|đọc|nạp|đóng|thanh toán|quét", re.I)
TARGET = re.compile(r"tài khoản|xác minh|mật khẩu|mã|thẻ|phí|lợi nhuận|hoa hồng|tiền|vốn", re.I)
NEGATION = re.compile(r"không chia sẻ|đã thanh toán|kênh chính thức|ứng dụng chính thức", re.I)


def picture(message, font_path):
    image = Image.new("RGB", (780, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 30)
    draw.multiline_text((30, 28), "\n".join(textwrap.wrap(message, 45)), font=font, fill="black")
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def summarize(rows, field):
    def count(label, flagged):
        return sum(r["label"] == label and (r[field] in {"malicious", "suspicious"}) == flagged for r in rows)

    tp, fp, fn, tn = count("risky", True), count("benign", True), count("risky", False), count("benign", False)

    def ratio(a, b):
        return round(a / b, 4) if b else None

    latency = sorted(r["elapsed_ms"] for r in rows)
    return {
        "n": len(rows), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn), "fpr": ratio(fp, tn + fp),
        "unknown_rate": ratio(sum(r[field] == "unknown" for r in rows), len(rows)),
        "ambiguous": {v: sum(r["label"] == "ambiguous" and r[field] == v for r in rows)
                      for v in ("safe", "unknown", "malicious", "suspicious")},
        **({"p50_ms": statistics.median(latency), "p95_ms": latency[math.ceil(.95 * len(latency)) - 1],
            "valid_rate": ratio(sum(r["valid"] for r in rows), len(rows))} if field == "model" else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8081")
    parser.add_argument("--split", choices=("dev", "holdout"), required=True)
    parser.add_argument("--font", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with CASES.open(encoding="utf-8") as source:
        cases = [r for r in csv.DictReader(source) if r["split"] == args.split]
    results = []
    with httpx.Client(timeout=20) as client:
        for case in cases:
            message, modality = case["message"], case["modality"]
            image = picture(message, args.font) if modality != "text" else None
            # Give the baseline the original synthetic image transcript, without OCR errors.
            baseline = "suspicious" if RISK.search(message) and TARGET.search(message) and not NEGATION.search(message) else "safe"
            meta = dict(session_id=str(uuid.uuid4()), tab_id="eval", frame_seq=1,
                        timestamp_ms=int(time.time() * 1000), surface_type="chat", locale="vi")
            if modality != "image":
                meta["dom_blocks"] = [{"text": message if modality == "text" else "Nội dung trong ảnh", "bbox": [0, 0, 1, 1]}]
            t0 = time.perf_counter()
            response = client.post(args.base + "/v1/analyze",
                                   files=[("metadata", (None, json.dumps(meta)))] +
                                   ([("image", ("synthetic.png", image, "image/png"))] if image else []))
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            payload = response.json()
            valid = (response.is_success and payload.get("mode") == "model" and
                     payload.get("verdict") in {"safe", "unknown", "malicious", "suspicious"}
                     and isinstance(payload.get("directives"), list))
            results.append(dict(id=case["id"], label=case["label"], modality=modality,
                                model=payload["verdict"] if valid else "unknown", baseline=baseline,
                                http=response.status_code, elapsed_ms=elapsed, valid=valid))
    report = {key: summarize(results, key) for key in ("model", "baseline")}
    report["cases"] = results
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
