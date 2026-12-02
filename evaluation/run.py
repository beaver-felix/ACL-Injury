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
from collections import Counter
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw, ImageFont

CASES = Path(__file__).with_name("cases.csv")
SCHEMAS = CASES.parent.parent / "ai_artifacts" / "contracts"


def validator(filename):
    schema = json.loads((SCHEMAS / filename).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)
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



def load_cases(path, split):
    with path.open(encoding="utf-8") as source:
        cases = [row for row in csv.DictReader(source) if row["split"] == split]
    ids = [case["id"].strip() for case in cases]
    if (not ids or any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", case_id) for case_id in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("The selected split requires unique, nonempty case IDs.")
    modalities = {case["modality"] for case in cases}
    if modalities != {"text", "image", "mixed"}:
        raise ValueError("The split must cover text, image and mixed input.")
    if split == "holdout" and path.resolve() != CASES.resolve():
        with CASES.open(encoding="utf-8") as source:
            known = list(csv.DictReader(source))

        def normalize(value):
            return " ".join(value.casefold().split())

        old_ids = {row["id"] for row in known}
        old_messages = {normalize(row["message"]) for row in known if row["message"]}
        seen = set(old_messages)
        for row in cases:
            if (row["id"] in old_ids or
                    (row["message"] and normalize(row["message"]) in seen)):
                raise ValueError(f"Reused ID or statement: {row['id']}")
            if row["modality"] == "mixed" and not (row.get("companion") or "").strip():
                raise ValueError(f"Mixed case {row['id']} requires companion text.")
            if row["message"]:
                seen.add(normalize(row["message"]))
    labels = Counter(case["label"] for case in cases)
    expected = {"risky": 9, "benign": 6, "ambiguous": 3} if split == "holdout" else {
        "risky": 6, "benign": 4, "ambiguous": 2,
    }
    if labels != expected:
        raise ValueError(f"Expected {split} label counts {expected}, got {dict(labels)}.")
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8081")
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--split", choices=("dev", "holdout"), required=True)
    parser.add_argument("--font")
    parser.add_argument("--images-dir", type=Path)
    parser.add_argument("--write-fixtures", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = load_cases(args.cases, args.split)
    if args.write_fixtures:
        if not args.font:
            parser.error("--write-fixtures requires --font")
        args.write_fixtures.mkdir(parents=True, exist_ok=True)
        for case in cases:
            if case["modality"] != "text":
                file = args.write_fixtures / f"{case['id']}.png"
                file.write_bytes(picture(case["message"], args.font))
        return
    if not args.output or not (args.font or args.images_dir):
        parser.error("evaluation requires --output and either --font or --images-dir")
    metadata_validator = validator("analyze-metadata.schema.json")
    response_validator = validator("analyze-response.schema.json")
    results = []
    with httpx.Client(timeout=20) as client:
        for case in cases:
            message, modality = case["message"], case["modality"]
            image = None
            if modality != "text":
                image = ((args.images_dir / f"{case['id']}.png").read_bytes()
                         if args.images_dir else picture(message, args.font))
            companion = (case.get("companion") or "").strip()
            # Give the baseline the original synthetic image transcript, without OCR errors.
            baseline_text = f"{message} {companion}"
            flagged = (RISK.search(baseline_text) and TARGET.search(baseline_text)
                       and not NEGATION.search(baseline_text))
            baseline = "suspicious" if flagged else "safe"
            meta = dict(session_id=str(uuid.uuid4()), tab_id="eval", frame_seq=1,
                        timestamp_ms=int(time.time() * 1000), surface_type="chat", locale="vi")
            if modality != "image":
                text = message if modality == "text" else companion or "Nội dung trong ảnh"
                meta["dom_blocks"] = [
                    {"text": text[i:i + 300], "bbox": [0, 0, 1, 1]}
                    for i in range(0, len(text), 300)
                ]
            metadata_validator.validate(meta)
            t0 = time.perf_counter()
            http_status, verdict, valid = None, "unknown", False
            try:
                response = client.post(
                    args.base + "/v1/analyze",
                    files=[("metadata", (None, json.dumps(meta)))] +
                    ([("image", ("synthetic.png", image, "image/png"))] if image else []),
                )
                http_status = response.status_code
                payload = response.json()
                valid = (response.is_success and response_validator.is_valid(payload)
                         and payload["mode"] == "model")
                if valid:
                    verdict = payload["verdict"]
            except (httpx.RequestError, ValueError):
                pass
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            results.append(dict(id=case["id"], label=case["label"], modality=modality,
                                model=verdict, baseline=baseline, http=http_status,
                                elapsed_ms=elapsed, valid=valid))
    report = {key: summarize(results, key) for key in ("model", "baseline")}
    report["cases"] = results
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
