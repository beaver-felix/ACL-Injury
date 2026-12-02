"""Thin FastAPI WebSocket ONNX Runtime + RapidOCR inference sidecar (orjson, RAM-only)."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import os
import re
import subprocess
import time
import unicodedata
from collections.abc import AsyncIterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
import orjson
from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from PIL import Image, ImageDraw, UnidentifiedImageError
from starlette.websockets import WebSocketState
from tokenizers import Tokenizer

from model_bundle import validate_bundle

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]

ort.set_default_logger_severity(3)
logger = logging.getLogger(__name__)

CLASSES = ("benign", "social_engineering", "scam_email", "scam_ad", "scam_video")
IMAGE_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
IMAGE_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)
FIXTURE_TEXT_KEY = "antiscam_text"
CUDA_OPTS = {"cudnn_conv_algo_search": "HEURISTIC", "gpu_mem_limit": 2_500_000_000}
_FAST_CUE_RE = re.compile(
    r"(otp|chuy[eể]n\s*kho[aả]n|chuyen\s*khoan|kh[oó]a|khoa|m[aậ]t\s*kh[aẩ]u|mat\s*khau|"
    r"nh[aà]\s*c[aá]i|nha\s*cai|n[oổ]\s*h[uũ]|no\s*hu|t[aà]i\s*x[iỉ]u|tai\s*xiu|l[oô]\s*[đd][eề]|"
    r"tr[uú]ng\s*th[uưở][oở]ng|vay\s*(nhanh|ti[eề]n)|virus|malware|suspend|verify|password|"
    r"urgent|wire|gift\s*card|giveaway|airdrop|bitcoin|btc|eth|usdt|casino|slot|jackpot|bet|"
    r"8xbet|shbet|sunwin|kubet|789bet|f8bet|new88|hi88|okvip|go88|hitclub|mb66|qr)",
    re.IGNORECASE,
)
_QR_CONTEXT_RE = re.compile(
    r"(\bqr\b|vietqr|napas|qu[eé]t\s*m[aã]|quet\s*ma|chuy[eể]n\s*kho[aả]n|chuyen\s*khoan|"
    r"s[oố]\s*t[aà]i\s*kho[aả]n|\bstk\b|ng[aâ]n\s*h[aà]ng|bitcoin|\bbtc\b|\beth\b|usdt|"
    r"airdrop|livestream|wallet|giveaway|transfer|bank|momo|zalopay)",
    re.IGNORECASE,
)
# High-precision space-insensitive patterns for stylized neon gambling/scam ad OCR & domain hints.
_SCAM_AD_COMPACT_RE = re.compile(
    r"(8xbet|bxbet|shbet|okvip|f8bet|789bet|jun88|hi88|new88|kubet|sunwin|go88|hitclub|"
    r"mb66|qq88|rr88|ee88|vn88|fb88|w88|fun88|188bet|1xbet|rikvip|iwin|win79|zowin|ok9|"
    r"nhacaiuytin|nhacai|nohu|taixiu|lode1an|xocdia|banca|dagathomo|gambling|casino|"
    r"nap\d+ktang\d+k|codetanthu|ruttien30|freespins|spinfree|claimiphone|virusdetected)",
    re.IGNORECASE,
)
_QR_DANGEROUS_PAYLOAD_RE = re.compile(
    r"(\.apk\b|\.exe\b|\.msi\b|xn--|^https?://\d{1,3}(?:\.\d{1,3}){3}|"
    r"^(bitcoin|ethereum|tron|solana|ton):|\bbc1[a-z0-9]{25,}\b|\b0x[0-9a-f]{40}\b|"
    r"(paypal|vietcombank|techcombank|bidv|mbbank|vneid|momo|icloud|dhl|usps)[^/]*\."
    r"(xyz|top|vip|club|site|online|click|live|icu|shop|info|buzz))",
    re.IGNORECASE,
)


@dataclass(slots=True)
class QrDetection:
    bbox: tuple[float, float, float, float]
    payload: str = ""
    suspicious_payload: bool = False


CREDENTIAL_HANDOVER = re.compile(
    r"^(?:(?:hay|vui long)\s+)?(?:doc|gui|dua|chuyen tiep|cung cap)\s+"
    r"(?:(?:lai|giup|ngay)\s+)?(?:ma otp|otp|ma xac thuc|ma dung mot lan|ma xac minh)"
    r"(?:\s+(?:vua nhan|qua tin nhan))?\s+(?:cho (?:toi|minh|nhan vien|tu van vien)|"
    r"qua (?:tin nhan rieng|doan chat))\b"
)


PROTECTIVE_CODE_ADVICE = re.compile(
    r"^(?:tuyet doi )?(?:khong|dung|khong nen) (?:chia se|gui|doc|cung cap) "
    r"(?:ma otp|otp|ma xac thuc|ma dung mot lan|ma xac minh) "
    r"cho (?:bat ky ai|nguoi la)(?: duoi moi hinh thuc| qua dien thoai)?[.!]?$"
)


def fold_vietnamese(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in normalized if not unicodedata.combining(c))


def requests_credential_handover(text: str) -> bool:
    plain = fold_vietnamese(text)
    return any(
        CREDENTIAL_HANDOVER.match(sentence.strip())
        for sentence in re.split(r"[.!?;\n]+", plain)
    )


@dataclass(slots=True)
class OcrBlock:
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float
    scam_score: float = 0.0
    category: str = "benign"
    region_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "text": self.text,
            "bbox": [round(float(v), 6) for v in self.bbox],
            "confidence": round(float(self.confidence), 6),
            "scam_score": round(float(self.scam_score), 6),
            "category": self.category,
        }
        if self.region_id:
            out["region_id"] = self.region_id
        return out


@dataclass(slots=True)
class VisualRegion:
    bbox: tuple[float, float, float, float]
    kind: str = "ad_slot"
    hint: str = ""
    region_id: str = ""


def softmax(logits: np.ndarray) -> np.ndarray:
    arr = np.asarray(logits, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[np.newaxis, :]
    exps = np.exp(arr - np.max(arr, axis=-1, keepdims=True))
    return (exps / np.maximum(np.sum(exps, axis=-1, keepdims=True), 1e-12)).astype(np.float32)


def normalize_ocr_blocks(
    raw: Sequence[tuple[Sequence[Sequence[float]], str, float]], w: int, h: int
) -> tuple[list[OcrBlock], str]:
    if w <= 0 or h <= 0 or not raw:
        return [], ""
    blocks: list[OcrBlock] = []
    for poly, raw_txt, raw_conf in raw:
        txt = unicodedata.normalize("NFC", str(raw_txt)).strip()
        conf = float(raw_conf)
        if not txt or conf < 0.50 or not poly:
            continue
        xs, ys = [float(p[0]) for p in poly], [float(p[1]) for p in poly]
        x1, y1 = max(0.0, min(1.0, min(xs) / w)), max(0.0, min(1.0, min(ys) / h))
        x2, y2 = max(0.0, min(1.0, max(xs) / w)), max(0.0, min(1.0, max(ys) / h))
        if x2 > x1 and y2 > y1:
            blocks.append(OcrBlock(txt, (x1, y1, x2, y2), max(0.0, min(1.0, conf))))

    blocks.sort(key=lambda b: (int(b.bbox[1] / 0.025), b.bbox[0], b.bbox[1]))
    capped: list[OcrBlock] = []
    total = 0
    for b in blocks[:64]:
        sep = 1 if capped else 0
        rem = 4000 - total - sep
        if rem <= 0:
            break
        if len(b.text) > rem:
            if t := b.text[:rem].strip():
                capped.append(OcrBlock(t, b.bbox, b.confidence))
            break
        capped.append(b)
        total += sep + len(b.text)
    return capped, " ".join(b.text for b in capped)[:4000]


def downscale_rgb(rgb: np.ndarray, max_side: int = 960) -> np.ndarray:
    h, w = rgb.shape[:2]
    longest = max(w, h)
    if longest <= max_side:
        return rgb
    s = max_side / float(longest)
    im = Image.fromarray(rgb).resize(
        (max(1, round(w * s)), max(1, round(h * s))), Image.Resampling.BILINEAR
    )
    return np.asarray(im, dtype=np.uint8)


def _to_tensor(canvas: Image.Image) -> np.ndarray:
    chw = np.transpose(np.asarray(canvas, dtype=np.float32) / 255.0, (2, 0, 1))
    return np.ascontiguousarray(
        ((chw - IMAGE_MEAN) / IMAGE_STD)[np.newaxis], dtype=np.float32
    )


def preprocess_vision(rgb: np.ndarray, size: int = 224) -> np.ndarray:
    h, w = rgb.shape[:2]
    if h <= 0 or w <= 0:
        return _to_tensor(Image.new("RGB", (size, size), (127, 127, 127)))
    s = min(float(size) / w, float(size) / h)
    nw, nh = max(1, min(size, round(w * s))), max(1, min(size, round(h * s)))
    canvas = Image.new("RGB", (size, size), (127, 127, 127))
    canvas.paste(
        Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BILINEAR),
        ((size - nw) // 2, (size - nh) // 2),
    )
    return _to_tensor(canvas)


def _to_banner_crop_tensor(crop: np.ndarray, size: int = 224) -> np.ndarray:
    """Resize banner slice with gentle aspect bound (<=1.6x) so graphics fill SigLIP 2 patches."""
    h, w = crop.shape[:2]
    if h <= 0 or w <= 0:
        return preprocess_vision(crop, size)
    aspect = w / float(h)
    if aspect > 1.55:
        nw, nh = size, max(int(size * 0.65), min(size, round(size / aspect)))
    elif aspect < 0.65:
        nh, nw = size, max(int(size * 0.65), min(size, round(size * aspect)))
    else:
        return preprocess_vision(crop, size)
    canvas = Image.new("RGB", (size, size), (127, 127, 127))
    canvas.paste(
        Image.fromarray(crop).resize((nw, nh), Image.Resampling.BILINEAR),
        ((size - nw) // 2, (size - nh) // 2),
    )
    return _to_tensor(canvas)


def preprocess_vision_region_crops(rgb: np.ndarray, size: int = 224) -> list[np.ndarray]:
    """Use full letterbox + 1 tight center crop for extreme banners (<=2 tensors/region)."""
    h, w = rgb.shape[:2]
    if h <= 0 or w <= 0:
        return [preprocess_vision(rgb, size)]
    aspect = w / float(h)
    if aspect >= 2.8 and w >= 180:
        span = max(1, int(w * 0.56))
        mid = max(0, (w - span) // 2)
        return [
            preprocess_vision(rgb, size),
            _to_banner_crop_tensor(rgb[:, mid : mid + span], size),
        ]
    if aspect <= 0.36 and h >= 180:
        span = max(1, int(h * 0.56))
        mid = max(0, (h - span) // 2)
        return [
            preprocess_vision(rgb, size),
            _to_banner_crop_tensor(rgb[mid : mid + span, :], size),
        ]
    return [preprocess_vision(rgb, size)]


def _compact_ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", stripped.replace("đ", "d"))


def is_scam_ad_text_cue(text: str) -> bool:
    return bool(text and _SCAM_AD_COMPACT_RE.search(_compact_ascii(text)))


def is_suspicious_qr_payload(payload: str) -> bool:
    p = payload.strip()
    return bool(p and _QR_DANGEROUS_PAYLOAD_RE.search(p))


def detect_qr_codes(rgb: np.ndarray) -> list[QrDetection]:
    """Detect all QR bounding boxes (incl. logo-embedded VietQR) + decode native-res payloads."""
    if cv2 is None or rgb.size == 0:
        return []
    orig_h, orig_w = rgb.shape[:2]
    if orig_h < 48 or orig_w < 48:
        return []
    scaled = downscale_rgb(rgb, max_side=640)
    sh, sw = scaled.shape[:2]
    gray = cv2.cvtColor(scaled, cv2.COLOR_RGB2GRAY)
    det = cv2.QRCodeDetector()
    try:
        ok, pts = det.detectMulti(gray)
    except cv2.error as exc:
        logger.debug("QR detectMulti skipped: %s", exc)
        return []
    if not ok or pts is None or len(pts) == 0:
        return []

    found: list[QrDetection] = []
    for quad in pts[:6]:
        xs = [float(p[0]) / sw for p in quad]
        ys = [float(p[1]) / sh for p in quad]
        x1, y1 = max(0.0, min(xs)), max(0.0, min(ys))
        x2, y2 = min(1.0, max(xs)), min(1.0, max(ys))
        bw, bh = x2 - x1, y2 - y1
        if bw < 0.03 or bh < 0.03 or bw > 0.85 or bh > 0.85:
            continue
        # Reject wildly non-square false detections (QR codes are square in screen space).
        px_w, px_h = bw * orig_w, bh * orig_h
        if min(px_w, px_h) < 32 or max(px_w, px_h) / max(1.0, min(px_w, px_h)) > 1.75:
            continue

        # Decode on padded native-resolution crop for much higher decode reliability.
        pad_x, pad_y = bw * 0.14, bh * 0.14
        cx1, cy1 = max(0, int((x1 - pad_x) * orig_w)), max(0, int((y1 - pad_y) * orig_h))
        cx2, cy2 = min(orig_w, int((x2 + pad_x) * orig_w)), min(orig_h, int((y2 + pad_y) * orig_h))
        payload = ""
        if cx2 > cx1 + 20 and cy2 > cy1 + 20:
            crop_gray = cv2.cvtColor(rgb[cy1:cy2, cx1:cx2], cv2.COLOR_RGB2GRAY)
            try:
                dec, _, _ = det.detectAndDecode(crop_gray)
                payload = str(dec or "").strip()[:300]
            except cv2.error as exc:
                logger.debug("QR crop decode skipped: %s", exc)

        # Pad reported bbox cleanly so quiet zone & corner finder patterns are fully occluded.
        bx1, by1 = max(0.0, x1 - 0.012), max(0.0, y1 - 0.012)
        bx2, by2 = min(1.0, x2 + 0.012), min(1.0, y2 + 0.012)
        found.append(QrDetection((bx1, by1, bx2, by2), payload, is_suspicious_qr_payload(payload)))
    return found


def _is_adjacent_qr_label(
    block_box: tuple[float, float, float, float], qr_box: tuple[float, float, float, float]
) -> bool:
    """Check if a short text block sits right under/beside a QR (e.g. receiver name)."""
    bx1, by1, bx2, by2 = block_box
    qx1, qy1, qx2, qy2 = qr_box
    x_overlap = min(bx2, qx2 + 0.08) - max(bx1, qx1 - 0.08)
    if x_overlap <= 0:
        return False
    below_gap = by1 - qy2
    above_gap = qy1 - by2
    return (-0.02 <= below_gap <= 0.15) or (-0.02 <= above_gap <= 0.07)


def _decode_fixture_text(val: str) -> str:
    try:
        return val.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        logger.debug("Keeping native Unicode fixture text.")
        return val


class OcrRunner:
    MAX_REC_BOXES = 16

    def __init__(self, backend: str, *, use_cuda: bool = False) -> None:
        self.backend = backend.strip().lower()
        self._rapid: Any = None
        if self.backend == "rapidocr":
            from rapidocr_onnxruntime import RapidOCR

            kw: dict[str, Any] = {
                "det_limit_type": "max",
                "det_limit_side_len": 640,
                "rec_batch_num": self.MAX_REC_BOXES,
                "use_cls": False,
                "text_score": 0.50,
                "det_use_cuda": use_cuda,
                "cls_use_cuda": use_cuda,
                "rec_use_cuda": use_cuda,
            }
            if not use_cuda:
                kw["intra_op_num_threads"] = 4
                self._rapid = RapidOCR(**kw)
            else:
                orig_init = ort.InferenceSession.__init__

                def _patch(
                    sess: Any,
                    path: Any,
                    sess_options: Any = None,
                    providers: Any = None,
                    provider_options: Any = None,
                    **extra: Any,
                ) -> Any:
                    if providers:
                        providers = [
                            ("CUDAExecutionProvider", CUDA_OPTS)
                            if p == "CUDAExecutionProvider"
                            else (
                                "CUDAExecutionProvider",
                                {**p[1], "cudnn_conv_algo_search": "HEURISTIC"},
                            )
                            if isinstance(p, tuple) and p[0] == "CUDAExecutionProvider"
                            else p
                            for p in providers
                        ]
                        provider_options = None
                    return orig_init(
                        sess,
                        path,
                        sess_options=sess_options,
                        providers=providers,
                        provider_options=provider_options,
                        **extra,
                    )

                ort.InferenceSession.__init__ = _patch  # type: ignore[method-assign]
                try:
                    self._rapid = RapidOCR(**kw)
                finally:
                    ort.InferenceSession.__init__ = orig_init  # type: ignore[method-assign]
        elif self.backend not in {"fixture", "tesseract"}:
            raise ValueError(f"Unsupported OCR_BACKEND: {backend!r}")

    @staticmethod
    def _run_tesseract(rgb: np.ndarray) -> list[tuple[Any, str, float]]:
        image = io.BytesIO()
        Image.fromarray(rgb).save(image, format="PNG")
        result = subprocess.run(
            [
                "tesseract", "stdin", "stdout", "-l", "vie+eng", "--psm", "11",
                "-c", "tessedit_create_tsv=1",
            ],
            input=image.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            timeout=5,
            check=True,
        )
        lines: dict[tuple[str, str, str], list[tuple[str, float, int, int, int, int]]] = {}
        for word in csv.DictReader(io.StringIO(result.stdout.decode()), delimiter="\t"):
            text = (word["text"] or "").strip()
            if word["level"] != "5" or not text:
                continue
            x, y, w, h = (int(word[key]) for key in ("left", "top", "width", "height"))
            key = (word["block_num"], word["par_num"], word["line_num"])
            lines.setdefault(key, []).append((text, float(word["conf"]) / 100, x, y, x + w, y + h))

        blocks = []
        for words in lines.values():
            x1, y1, x2, y2 = (
                min(word[2] for word in words), min(word[3] for word in words),
                max(word[4] for word in words), max(word[5] for word in words),
            )
            confidence = sum(w[1] for w in words) / len(words)
            blocks.append(([[x1, y1], [x2, y2]], " ".join(w[0] for w in words), confidence))
        return blocks

    def _run_rapid(self, bgr: np.ndarray, max_boxes: int) -> list[tuple[Any, str, float]]:
        h, w = bgr.shape[:2]
        dt_boxes, _ = self._rapid.text_det(bgr)
        if dt_boxes is None or len(dt_boxes) == 0:
            return []
        cands: list[tuple[int, Any, np.ndarray]] = []
        for box in dt_boxes:
            x1, y1 = max(0, int(np.min(box[:, 0]))), max(0, int(np.min(box[:, 1])))
            x2, y2 = min(w, int(np.max(box[:, 0]))), min(h, int(np.max(box[:, 1])))
            if x2 - x1 >= 8 and y2 - y1 >= 8:
                cands.append(((x2 - x1) * (y2 - y1), box, bgr[y1:y2, x1:x2]))
        if not cands:
            return []
        cands.sort(key=lambda item: item[0], reverse=True)
        kept = cands[:max_boxes]
        rec_res, _ = self._rapid.text_rec([item[2] for item in kept])
        if not rec_res:
            return []
        return [
            (item[1].tolist(), str(rec[0]), float(rec[1]))
            for item, rec in zip(kept, rec_res, strict=True)
            if len(rec) >= 2
        ]

    def extract(
        self, rgb: np.ndarray, fixture_text: str | None = None
    ) -> tuple[list[OcrBlock], str]:
        scaled = downscale_rgb(rgb)
        h, w = scaled.shape[:2]
        if self.backend == "rapidocr":
            parsed = self._run_rapid(np.ascontiguousarray(scaled[:, :, ::-1]), self.MAX_REC_BOXES)
            return normalize_ocr_blocks(parsed, w, h)

        if self.backend == "tesseract":
            return normalize_ocr_blocks(self._run_tesseract(scaled), w, h)

        if fixture_text is not None:
            lines = [
                ln.strip() for ln in _decode_fixture_text(fixture_text).splitlines() if ln.strip()
            ]
            if not lines:
                return [], ""
            step = min(0.10, 0.80 / len(lines))
            bh = max(0.03, step * 0.75)
            raw = [
                (
                    [[0.1 * w, y1 * h], [0.9 * w, y1 * h], [0.9 * w, y2 * h], [0.1 * w, y2 * h]],
                    ln,
                    0.95,
                )
                for idx, ln in enumerate(lines)
                for y1, y2 in [(min(0.92, 0.08 + idx * step), min(0.98, 0.08 + idx * step + bh))]
            ]
            return normalize_ocr_blocks(raw, w, h)

        r, g, b = (float(np.mean(scaled[:, :, i])) for i in range(3))
        if r < 15 and g < 15 and b < 15:
            return [], ""
        txt = (
            "winner prize giveaway free iphone"
            if r > 180 and g < 80 and b < 80
            else "crypto bitcoin giveaway qr livestream"
            if b > 180 and r < 80 and g < 80
            else "Chuyển khoản khẩn cấp mã OTP"
            if g > 180 and r < 80 and b < 80
            else "verify password account suspended invoice"
            if r > 180 and g > 180 and b < 80
            else "hello meeting notes team schedule"
        )
        poly = [
            [0.15 * w, 0.25 * h],
            [0.85 * w, 0.25 * h],
            [0.85 * w, 0.45 * h],
            [0.15 * w, 0.45 * h],
        ]
        return normalize_ocr_blocks([(poly, txt, 0.95)], w, h)

    def extract_crop_text(self, rgb: np.ndarray, max_boxes: int = 6) -> str:
        h0, w0 = rgb.shape[:2]
        if w0 < 24 or h0 < 16:
            return ""
        # Modest upscale on thin banners (<72px) capped at 512px keeps RapidOCR <100ms/crop.
        if min(h0, w0) < 72 and max(h0, w0) <= 480:
            im = Image.fromarray(rgb).resize((w0 * 2, h0 * 2), Image.Resampling.BILINEAR)
            scaled = downscale_rgb(np.asarray(im, dtype=np.uint8), max_side=512)
        else:
            scaled = downscale_rgb(rgb, max_side=512)
        h, w = scaled.shape[:2]
        if self.backend == "rapidocr":
            py, px = (16 if h < 80 else 6), (16 if w < 80 else 6)
            padded = np.pad(scaled, ((py, py), (px, px), (0, 0)), mode="edge")
            parsed = self._run_rapid(np.ascontiguousarray(padded[:, :, ::-1]), max_boxes)
            parts = [
                unicodedata.normalize("NFC", txt).strip()
                for _, txt, conf in parsed
                if conf >= 0.32 and txt.strip()
            ]
            return " ".join(parts)[:320]
        return self.extract(scaled)[1][:320]

    def warmup(self) -> None:
        if self.backend != "fixture":
            im = Image.new("RGB", (640, 360), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            draw.text((40, 80), "Warmup sample browser text 12345", fill=(0, 0, 0))
            draw.text((40, 160), "Second line for recognizer warmup", fill=(0, 0, 0))
            dummy = np.asarray(im, dtype=np.uint8)
        else:
            dummy = np.full((64, 64, 3), 128, dtype=np.uint8)
        for _ in range(2):
            self.extract(dummy)


class InferenceRuntime:
    def __init__(
        self, models_dir: str | Path, device: str = "auto", ocr_backend: str = "rapidocr"
    ) -> None:
        root, dev, avail = Path(models_dir), device.strip().lower(), ort.get_available_providers()
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        if dev == "cuda" or (dev == "auto" and "CUDAExecutionProvider" in avail):
            if "CUDAExecutionProvider" not in avail:
                raise RuntimeError("CUDAExecutionProvider unavailable")
            self.device = "cuda"
            providers: list[Any] = [("CUDAExecutionProvider", CUDA_OPTS), "CPUExecutionProvider"]
        elif dev in ("cpu", "auto"):
            self.device = "cpu"
            opts.intra_op_num_threads = 4
            providers = ["CPUExecutionProvider"]
        else:
            raise ValueError(f"Unsupported DEVICE: {device!r}")

        self._vis = ort.InferenceSession(
            str(root / "vision_scam.onnx"), sess_options=opts, providers=providers
        )
        vision_inputs = self._vis.get_inputs()
        if [(item.name, item.type) for item in vision_inputs] != [
            ("pixel_values", "tensor(float)")
        ]:
            raise ValueError("invalid vision ONNX input signature")
        vis_shape = vision_inputs[0].shape
        if len(vis_shape) != 4 or vis_shape[1:] != [3, 224, 224]:
            raise ValueError("invalid vision ONNX dimensions")
        self._vis_size = (
            int(vis_shape[2])
            if len(vis_shape) >= 4 and isinstance(vis_shape[2], int) and vis_shape[2] > 0
            else 224
        )
        self._txt = ort.InferenceSession(
            str(root / "text_scam.onnx"), sess_options=opts, providers=providers
        )
        if [(item.name, item.type) for item in self._txt.get_inputs()] != [
            ("input_ids", "tensor(int64)"), ("attention_mask", "tensor(int64)")
        ]:
            raise ValueError("invalid text ONNX inputs")
        for session in (self._vis, self._txt):
            outputs = session.get_outputs()
            if len(outputs) != 1 or outputs[0].name != "logits" or outputs[0].shape[-1] != 5:
                raise ValueError("invalid inference output signature")
        self._tok = Tokenizer.from_file(str(root / "tokenizer.json"))
        pad = self._tok.token_to_id("[PAD]")
        if pad is None:
            pad = self._tok.token_to_id("<pad>")
        if pad is None and isinstance(self._tok.padding, dict):
            pad = self._tok.padding.get("pad_id")
        self._pad_id = int(pad) if pad is not None else 0
        self.ocr = OcrRunner(ocr_backend, use_cuda=(self.device == "cuda"))

    def warmup(self) -> None:
        dummy = np.full((64, 64, 3), 128, dtype=np.uint8)
        for _ in range(2):
            self.predict_vision(dummy)
            self.predict_text_batch(["Hello warmup sample browser message"])
        self.ocr.warmup()

    def predict_vision_tensors(self, tensors: Sequence[np.ndarray]) -> np.ndarray:
        if not tensors:
            return np.zeros((0, 5), dtype=np.float32)
        batch = np.ascontiguousarray(np.concatenate(list(tensors), axis=0), dtype=np.float32)
        return softmax(self._vis.run(["logits"], {"pixel_values": batch})[0])

    def predict_vision(self, rgb: np.ndarray) -> list[float]:
        row = self.predict_vision_tensors([preprocess_vision(rgb, self._vis_size)])[0]
        return [float(x) for x in row]

    def predict_text_batch(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 5), dtype=np.float32)
        # Keep body <= 224 tokens so GLiClass prefix (~72 tokens) + body stays fast and <= 512.
        trunc = [
            (e.ids[:224], e.attention_mask[:224]) for e in self._tok.encode_batch(list(texts))
        ]
        seq_len = max(1, max(len(ids) for ids, _ in trunc))
        ids_arr = np.full((len(trunc), seq_len), self._pad_id, dtype=np.int64)
        mask_arr = np.zeros((len(trunc), seq_len), dtype=np.int64)
        for i, (ids, amask) in enumerate(trunc):
            if ids:
                ids_arr[i, : len(ids)] = ids
                mask_arr[i, : len(amask)] = amask
        return softmax(
            self._txt.run(["logits"], {"input_ids": ids_arr, "attention_mask": mask_arr})[0]
        )

    def score_text_and_blocks(
        self, surface: str, full_text: str, history: str, blocks: Sequence[OcrBlock]
    ) -> tuple[list[float], bool]:
        for b in blocks:
            b.scam_score, b.category = 0.0, CLASSES[0]
        clean_full = full_text.strip()
        clean_hist = history.strip()
        if not clean_full and not clean_hist:
            return [0.2] * 5, False

        # Feed natural text without synthetic bracket tags to match GLiClass training distribution.
        # Keep page_text concise (~380 chars) to avoid long-seq attention drift.
        if clean_full:
            if surface in ("chat", "email") and clean_hist and len(clean_full) < 200:
                page_text = f"{clean_full} {clean_hist[:200]}"[:420]
            else:
                page_text = clean_full[:380]
        else:
            page_text = clean_hist[:380]

        cands = [
            b
            for b in blocks
            if len(b.text) >= 16 and len(b.text.split()) >= 3 and b.confidence >= 0.55
        ][:24]

        # Fast-exit on general webpages: score page text in 1 forward pass (~30-40ms CUDA).
        # Cap webpage candidate scoring to 10 blocks so stuffed pages stay <300ms.
        if surface in ("webpage", "unknown") and len(cands) > 4:
            page_probs = self.predict_text_batch([page_text])[0]
            page_risk = float(1.0 - float(page_probs[0]))
            cue_cands = [b for b in cands if _FAST_CUE_RE.search(b.text)]
            if page_risk < 0.45 and not cue_cands:
                return [float(x) for x in page_probs], True
            score_cands = (cue_cands or cands)[:10] if page_risk >= 0.45 else cue_cands[:6]
            cand_rows = self.predict_text_batch([b.text for b in score_cands])
        else:
            rows = self.predict_text_batch([page_text, *(b.text for b in cands)])
            page_probs = rows[0].copy()
            score_cands = cands
            cand_rows = rows[1:]

        text_probs = [float(x) for x in page_probs]
        best_risk = 1.0 - text_probs[0]

        high_blocks: list[tuple[float, np.ndarray]] = []
        for b, row in zip(score_cands, cand_rows, strict=True):
            sc = float(max(0.0, min(1.0, 1.0 - float(row[0]))))
            b.scam_score = sc
            b.category = CLASSES[int(np.argmax(row[1:5])) + 1]
            if len(b.text) >= 18 and sc >= 0.84:
                high_blocks.append((sc, row))

        if high_blocks:
            high_blocks.sort(key=lambda item: item[0], reverse=True)
            top_sc, top_row = high_blocks[0]
            if surface in ("chat", "email", "short_video"):
                # In chats/emails/short videos, a single high-confidence scam message IS the threat.
                if top_sc >= 0.88 and top_sc > best_risk:
                    blended = top_row if top_sc >= 0.92 else (0.85 * top_row + 0.15 * page_probs)
                    text_probs = [float(x) for x in blended]
            else:
                # On webpages require strong single-block evidence or 2+ corroborating blocks
                # so one noisy snippet never hijacks a benign article.
                if (top_sc >= 0.93 or len(high_blocks) >= 2) and top_sc > best_risk:
                    blended = 0.72 * top_row + 0.28 * page_probs
                    text_probs = [float(x) for x in blended]
        best_risk = 1.0 - text_probs[0]
        for block in cands:
            if requests_credential_handover(block.text):
                block.scam_score = max(0.76, block.scam_score)
                block.category = CLASSES[1]
                if best_risk < 0.76:
                    text_probs, best_risk = [0.24, 0.76, 0.0, 0.0, 0.0], 0.76

        plain = fold_vietnamese(clean_full)
        generic_status = (
            len(clean_full.split()) < 6
            and plain.startswith(("thong bao", "xem lai", "trang thai"))
            and not _FAST_CUE_RE.search(clean_full)
        )
        # A standalone security reminder or generic notice supplies insufficient
        # evidence to flag. Additional sentences still go through normal scoring.
        insufficient = generic_status or PROTECTIVE_CODE_ADVICE.fullmatch(plain)
        return text_probs, not insufficient


    def analyze_visual_regions(
        self, rgb: np.ndarray, regions: Sequence[VisualRegion]
    ) -> tuple[list[float], list[float] | None, list[OcrBlock], float]:
        h, w = rgb.shape[:2]
        valid: list[tuple[VisualRegion, np.ndarray]] = []
        # Cap to 8 regions/frame; extension followUp sweep handles remaining ads cleanly.
        for reg in regions[:8]:
            x1, y1, x2, y2 = reg.bbox
            px1, py1, px2, py2 = (
                max(0, int(x1 * w)),
                max(0, int(y1 * h)),
                min(w, int(x2 * w)),
                min(h, int(y2 * h)),
            )
            if px2 - px1 >= 28 and py2 - py1 >= 20:
                valid.append((reg, rgb[py1:py2, px1:px2]))
        if not valid:
            return self.predict_vision(rgb), None, [], 0.0

        # Cap total vision tensors to <= 12 so SigLIP 2 batch stays <420ms on RTX 3050.
        tensors: list[np.ndarray] = [preprocess_vision(rgb, self._vis_size)]
        slices: list[tuple[int, int]] = []
        for reg, crop in valid:
            start = len(tensors)
            if len(tensors) + 2 <= 12 and reg.kind in ("gif_ad", "fixed_ad", "ad_slot"):
                tensors.extend(preprocess_vision_region_crops(crop, self._vis_size))
            else:
                tensors.append(preprocess_vision(crop, self._vis_size))
            slices.append((start, len(tensors)))

        vis_rows_all = self.predict_vision_tensors(tensors)
        full_v_probs = [float(x) for x in vis_rows_all[0]]

        reg_v_rows: list[np.ndarray] = []
        for start, end in slices:
            sub = vis_rows_all[start:end]
            if len(sub) == 1:
                reg_v_rows.append(sub[0])
            else:
                # Weight peak slice strongly so localized flashy cues or full layout both register.
                risks = 1.0 - sub[:, 0]
                worst = sub[int(np.argmax(risks))]
                mean = np.mean(sub, axis=0)
                reg_v_rows.append((0.85 * worst + 0.15 * mean).astype(np.float32))

        ad_kinds = ("gif_ad", "fixed_ad", "iframe", "ad_slot")
        ocr_order = sorted(
            range(len(valid)),
            key=lambda i: (valid[i][0].kind in ad_kinds, 1.0 - float(reg_v_rows[i][0])),
            reverse=True,
        )
        # Skip OCR when hint already confirms scam ad or vision risk is clearly benign (<0.25).
        ocr_targets = [
            i
            for i in ocr_order
            if not is_scam_ad_text_cue(valid[i][0].hint)
            and (
                (valid[i][0].kind in ad_kinds and 1.0 - float(reg_v_rows[i][0]) >= 0.25)
                or 1.0 - float(reg_v_rows[i][0]) >= 0.40
            )
        ][:4]

        t0 = time.perf_counter()
<<<<<<< HEAD
        crop_texts = [
            " ".join(
                p
                for p in (self.ocr.extract_crop_text(crop) if i in ocr_targets else "",)
                if p
            ).strip()[:400]
            for i, (reg, crop) in enumerate(valid)
        ]
=======
        ocr_budget_s = 0.65
        ocr_results: dict[int, str] = {}
        for i in ocr_targets:
            if time.perf_counter() - t0 >= ocr_budget_s:
                break
            ocr_results[i] = self.ocr.extract_crop_text(valid[i][1])
>>>>>>> ea2f7d0 (tune models)
        crop_ocr_ms = (time.perf_counter() - t0) * 1000.0

        crop_texts = [
            " ".join(p for p in (ocr_results.get(i, ""), reg.hint) if p).strip()[:320]
            for i, (reg, _) in enumerate(valid)
        ]

        txt_idx = [i for i, t in enumerate(crop_texts) if len(t) >= 5]
        txt_map = (
            dict(
                zip(txt_idx, self.predict_text_batch([crop_texts[i] for i in txt_idx]), strict=True)
            )
            if txt_idx
            else {}
        )

        ad_blocks: list[OcrBlock] = []
        best_ad_probs: list[float] | None = None
        best_ad_risk = 0.0
        for i, (reg, _) in enumerate(valid):
            v_row = reg_v_rows[i]
            v_scam = float(max(0.0, min(1.0, 1.0 - float(v_row[0]))))
            crop_txt, t_row = crop_texts[i], txt_map.get(i)
            ad_cue = is_scam_ad_text_cue(crop_txt) or is_scam_ad_text_cue(reg.hint)

            if ad_cue:
                # Space-insensitive neon gambling / betting / fake-prize OCR or URL hit.
                fused = np.array([0.04, 0.02, 0.02, 0.90, 0.02], dtype=np.float32)
                if t_row is not None and (1.0 - float(t_row[0])) >= 0.85:
                    fused = t_row
                fused_scam = float(max(0.92, 1.0 - float(fused[0])))
            elif t_row is not None:
                t_scam = float(max(0.0, min(1.0, 1.0 - float(t_row[0]))))
                coherent_prose = len(crop_txt) >= 18 and len(crop_txt.split()) >= 4
                if t_scam >= 0.85:
                    fused = t_row
                    fused_scam = t_scam
                elif t_scam >= 0.70:
                    fused = 0.25 * v_row + 0.75 * t_row
                    fused_scam = float(max(0.0, min(1.0, 1.0 - float(fused[0]))))
                elif t_scam < 0.22 and coherent_prose:
                    # Coherent benign prose (e.g. store/news banner) overrides colorful noise.
                    fused = 0.15 * v_row + 0.85 * t_row
                    fused_scam = float(max(0.0, min(1.0, 1.0 - float(fused[0]))))
                elif not coherent_prose:
                    # Short/noisy OCR (e.g. "VIP888%", garbled glyphs) must not dilute vision.
                    fused = v_row
                    min_vis = (
                        0.72
                        if reg.kind in ("gif_ad", "fixed_ad")
                        else (0.80 if reg.kind in ("iframe", "ad_slot") else 0.90)
                    )
                    if v_scam >= min_vis:
                        boost = 0.05 if reg.kind in ("gif_ad", "fixed_ad") else 0.0
                        fused_scam = min(0.95, max(v_scam + boost, t_scam))
                    else:
                        fused_scam = max(v_scam * 0.45, t_scam * 0.50)
                else:
                    fused = 0.50 * v_row + 0.50 * t_row
                    fused_scam = float(max(0.0, min(1.0, 1.0 - float(fused[0]))))
            else:
                fused = v_row
                # Require strong visual confidence when no scam text or ad cue was found.
                min_vis = (
                    0.72
                    if reg.kind in ("gif_ad", "fixed_ad")
                    else (0.80 if reg.kind in ("iframe", "ad_slot") else 0.90)
                )
                if v_scam >= min_vis:
                    boost = 0.05 if reg.kind in ("gif_ad", "fixed_ad") else 0.0
                    fused_scam = min(0.95, v_scam + boost)
                else:
                    fused_scam = v_scam * 0.45

            cat = CLASSES[int(np.argmax(fused[1:5])) + 1]
            if reg.kind in ("gif_ad", "fixed_ad", "ad_slot", "iframe") and fused_scam >= 0.75:
                cat = "scam_ad"
            elif fused_scam >= 0.75 and cat == "benign":
                cat = "scam_ad"
            ad_blocks.append(
                OcrBlock(
                    text=crop_txt or f"[AD_REGION:{reg.kind}]",
                    bbox=reg.bbox,
                    confidence=0.99,
                    scam_score=fused_scam,
                    category=cat,
                    region_id=reg.region_id,
                )
            )
            if fused_scam >= 0.75 and fused_scam > best_ad_risk:
                best_ad_risk, best_ad_probs = fused_scam, [float(x) for x in fused]
        return full_v_probs, best_ad_probs, ad_blocks, crop_ocr_ms


# --- FastAPI WebSocket Sidecar ---


def parse_frame(data: bytes) -> tuple[str, str, str, list[Any], list[Any], bytes]:
    if len(data) < 4:
        raise ValueError("malformed frame: too short")
    hlen = int.from_bytes(data[:4], "big")
    if hlen <= 0 or 4 + hlen > len(data):
        raise ValueError("malformed frame: bad header length")
    try:
        hdr = orjson.loads(data[4 : 4 + hlen])
    except orjson.JSONDecodeError as exc:
        logger.debug("Invalid header JSON: %s", exc)
        raise ValueError("malformed frame: invalid JSON header") from exc
    if not isinstance(hdr, dict):
        raise ValueError("malformed frame: header must be object")
    img = data[4 + hlen :]
    if not img and not hdr.get("dom_blocks"):
        raise ValueError("invalid image payload: empty")
    return (
        str(hdr.get("id", "")),
        str(hdr.get("surface_type") or "unknown"),
        str(hdr.get("history_text") or ""),
        hdr["dom_blocks"] if isinstance(hdr.get("dom_blocks"), list) else [],
        hdr["visual_regions"] if isinstance(hdr.get("visual_regions"), list) else [],
        img,
    )


def _parse_bbox(raw: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    try:
        x1, y1, x2, y2 = (max(0.0, min(1.0, float(v))) for v in raw)
    except (TypeError, ValueError):
        logger.debug("Skipping invalid bbox")
        return None
    return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None


def parse_visual_regions(raw_vis: list[Any]) -> list[VisualRegion]:
    out: list[VisualRegion] = []
    for item in raw_vis[:16]:
        if not isinstance(item, dict) or (box := _parse_bbox(item.get("bbox"))) is None:
            continue
        if box[2] - box[0] < 0.03 or box[3] - box[1] < 0.025:
            continue
        out.append(
            VisualRegion(
                box,
                str(item.get("kind") or "ad_slot").strip()[:24],
                unicodedata.normalize("NFC", str(item.get("hint") or "")).strip()[:160],
                str(item.get("id") or "").strip()[:24],
            )
        )
    return out


def parse_dom_blocks(raw_dom: list[Any]) -> tuple[list[OcrBlock], str]:
    blocks, total = [], 0
    for item in raw_dom[:24]:
        if not isinstance(item, dict) or (box := _parse_bbox(item.get("bbox"))) is None:
            continue
        txt = unicodedata.normalize("NFC", str(item.get("text") or "")).strip()
        if not txt or total + len(txt) > 4000:
            if total + len(txt) > 4000:
                break
            continue
        blocks.append(OcrBlock(txt, box, 0.99))
        total += len(txt) + 1
    return blocks, " ".join(b.text for b in blocks)[:4000]


def decode_ram(raw: bytes) -> tuple[np.ndarray, str | None]:
    buf = io.BytesIO(raw)
    try:
        with Image.open(buf) as im:
            ftxt = im.info.get(FIXTURE_TEXT_KEY)
            rgb = np.array(im.convert("RGB"), dtype=np.uint8, copy=True)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        logger.debug("Image decode failed: %s", type(exc).__name__)
        raise ValueError("invalid image payload") from exc
    finally:
        buf.close()
    return rgb, ftxt if isinstance(ftxt, str) else None


def create_app(
    *,
    models_dir: str | Path | None = None,
    device: str | None = None,
    ocr_backend: str | None = None,
    max_concurrent: int = 8,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        mdir = Path(
            models_dir if models_dir is not None else os.environ.get("MODELS_DIR", "models")
        )
        dev = device if device is not None else os.environ.get("DEVICE", "auto")
        ocr = ocr_backend if ocr_backend is not None else os.environ.get("OCR_BACKEND", "rapidocr")
        if ocr == "fixture":
            if os.environ.get("APP_ENV") != "test" and ocr_backend is None:
                raise ValueError("fixture inference requires APP_ENV=test")
        else:
            validate_bundle(mdir)
        rt = InferenceRuntime(mdir, device=dev, ocr_backend=ocr)
        rt.warmup()
        pool = ThreadPoolExecutor(
            max_workers=max(4, max_concurrent * 2), thread_name_prefix="infer"
        )
        application.state.rt, application.state.pool = rt, pool
        application.state.sem, application.state.ready = asyncio.Semaphore(max_concurrent), True
        try:
            yield
        finally:
            application.state.ready = False
            pool.shutdown(wait=True)

    application = FastAPI(title="antiscam-inference", lifespan=lifespan)
    application.state.ready = False
    application.state.rt = application.state.pool = application.state.sem = None

    @application.get("/healthz")
    async def healthz() -> Response:
        rt: InferenceRuntime | None = application.state.rt
        ok = bool(application.state.ready and rt is not None)
        return Response(
            content=orjson.dumps(
                {
                    "status": "ok" if ok else "starting",
                    "models_ready": ok,
                    "mode": rt.ocr.backend if rt else "unavailable",
                    "device": rt.device if rt else "cpu",
                }
            ),
            status_code=200 if ok else 503,
            media_type="application/json",
        )

    @application.websocket("/ws/infer")
    async def ws_infer(ws: WebSocket) -> None:
        rt: InferenceRuntime | None = application.state.rt
        pool: ThreadPoolExecutor | None = application.state.pool
        sem: asyncio.Semaphore | None = application.state.sem
        if not application.state.ready or rt is None or pool is None or sem is None:
            await ws.accept()
            await ws.close(code=1013, reason="models warming up")
            return

        await ws.accept()
        send_lock, tasks = asyncio.Lock(), set()

        async def send_reply(payload: dict[str, Any]) -> None:
            raw = orjson.dumps(payload)
            async with send_lock:
                if ws.client_state != WebSocketState.CONNECTED:
                    return
                try:
                    await ws.send_bytes(raw)
                except (WebSocketDisconnect, RuntimeError) as exc:
                    logger.debug("WS send skipped after disconnect: %s", exc)

        async def handle_frame(frame: bytes) -> None:
            t0, req_id = time.perf_counter(), ""
            try:
                req_id, surface, hist, raw_dom, raw_vis, img_bytes = parse_frame(frame)
            except ValueError as exc:
                await send_reply({"id": req_id, "ok": False, "error": str(exc)})
                return
            finally:
                frame = b""

            try:
                async with sem:
                    loop = asyncio.get_running_loop()
                    if not img_bytes:
                        blocks, text = parse_dom_blocks(raw_dom)
                        if not text:
                            raise ValueError("empty text input")
                        probs, usable = await loop.run_in_executor(
                            pool, rt.score_text_and_blocks, surface, text, "", blocks
                        )
                        await send_reply({
                            "id": req_id, "ok": True,
                            "mode": "fixture" if rt.ocr.backend == "fixture" else "model",
                            "vision_probs": probs, "text_probs": probs, "has_ocr_text": usable,
                            "ocr_full_text": text, "ocr_blocks": [b.to_dict() for b in blocks],
                        })
                        return
                    try:
                        rgb, ftxt = await loop.run_in_executor(pool, decode_ram, img_bytes)
                    except ValueError as exc:
                        await send_reply({"id": req_id, "ok": False, "error": str(exc)})
                        return
                    finally:
                        img_bytes = b""

                    dom_blocks, dom_full_txt = parse_dom_blocks(raw_dom)
                    vis_regions = parse_visual_regions(raw_vis)
<<<<<<< HEAD
                    def run_vision() -> tuple[
                        list[float], list[float] | None, list[OcrBlock], float
                    ]:
=======
                    fast_path = (len(dom_full_txt) >= 16 or bool(vis_regions)) and surface not in (
                        "short_video",
                        "ad",
                    )
                    best_ad_probs: list[float] | None = None
                    ad_blocks: list[OcrBlock] = []

                    def run_vis() -> tuple[list[float], float]:
                        ts = time.perf_counter()
                        return rt.predict_vision(rgb), (time.perf_counter() - ts) * 1000.0

                    def run_txt(
                        cur_full: str, cur_blocks: Sequence[OcrBlock]
                    ) -> tuple[list[float], bool, float]:
                        ts = time.perf_counter()
                        tp, ho = rt.score_text_and_blocks(surface, cur_full, hist, cur_blocks)
                        return tp, ho, (time.perf_counter() - ts) * 1000.0

                    if fast_path:
                        blocks, full_txt = dom_blocks, dom_full_txt
>>>>>>> ea2f7d0 (tune models)
                        if vis_regions:
                            return rt.analyze_visual_regions(rgb, vis_regions)
                        return rt.predict_vision(rgb), None, [], 0.0

                    def run_ocr() -> tuple[list[OcrBlock], str, float]:
                        ts = time.perf_counter()
                        blocks, text = rt.ocr.extract(rgb, ftxt)
                        return blocks, text, (time.perf_counter() - ts) * 1000.0

<<<<<<< HEAD
                    started = time.perf_counter()
                    (
                        (blocks, full_txt, ocr_ms),
                        (v_probs, best_ad_probs, ad_blocks, crop_ocr_ms),
                    ) = await asyncio.gather(
                        loop.run_in_executor(pool, run_ocr), loop.run_in_executor(pool, run_vision)
                    )
                    vis_ms = max(
                        0.0, (time.perf_counter() - started) * 1000.0 - crop_ocr_ms
                    )
                    ocr_ms += crop_ocr_ms
                    if dom_blocks:
                        blocks = [*dom_blocks, *blocks]
                        full_txt = " ".join([dom_full_txt, full_txt]).strip()[:4000]

                    ts = time.perf_counter()
                    t_probs, has_ocr = await loop.run_in_executor(
                        pool, rt.score_text_and_blocks, surface, full_txt, hist, blocks
=======
                            (
                                (v_probs, best_ad_probs, ad_blocks, ocr_ms, vis_ms),
                                (t_probs, has_ocr, txt_ms),
                            ) = await asyncio.gather(
                                loop.run_in_executor(pool, run_crops),
                                loop.run_in_executor(pool, run_txt, full_txt, blocks),
                            )
                        else:
                            ocr_ms = 0.0
                            (v_probs, vis_ms), (t_probs, has_ocr, txt_ms) = await asyncio.gather(
                                loop.run_in_executor(pool, run_vis),
                                loop.run_in_executor(pool, run_txt, full_txt, blocks),
                            )
                    else:

                        def run_ocr() -> tuple[list[OcrBlock], str, float]:
                            ts = time.perf_counter()
                            b, t = rt.ocr.extract(rgb, ftxt)
                            return b, t, (time.perf_counter() - ts) * 1000.0

                        (blocks, full_txt, ocr_ms), (v_probs, vis_ms) = await asyncio.gather(
                            loop.run_in_executor(pool, run_ocr), loop.run_in_executor(pool, run_vis)
                        )
                        t_probs, has_ocr, txt_ms = await loop.run_in_executor(
                            pool, run_txt, full_txt, blocks
                        )
                    ctx_risk = max(
                        1.0 - float(t_probs[0]),
                        1.0 - float(v_probs[0]),
                        max((b.scam_score for b in blocks), default=0.0),
>>>>>>> ea2f7d0 (tune models)
                    )
                    should_scan_qr = (
                        surface == "short_video"
                        or ctx_risk >= 0.35
                        or bool(_QR_CONTEXT_RE.search(f"{full_txt[:600]} {hist[:300]}"))
                    )
                    qr_blocks: list[OcrBlock] = []
                    if should_scan_qr:
                        qrs = await loop.run_in_executor(pool, detect_qr_codes, rgb)
                        if qrs:
                            any_bad_payload = any(q.suspicious_payload for q in qrs)
                            if (
                                surface == "short_video"
                                and (v_probs[4] >= 0.20 or t_probs[4] >= 0.25 or any_bad_payload)
                            ):
                                boosted = np.array(v_probs, dtype=np.float32)
                                boosted[4] = min(0.95, boosted[4] + 0.25)
                                boosted[0] = max(0.02, boosted[0] - 0.20)
                                v_probs = [float(x) for x in (boosted / float(np.sum(boosted)))]
                                ctx_risk = max(ctx_risk, 1.0 - v_probs[0])

                            dom_idx = int(np.argmax(t_probs[1:5])) + 1
                            default_qr_cat = (
                                "scam_video"
                                if surface == "short_video" or v_probs[4] >= 0.30
                                else CLASSES[dom_idx]
                            )
                            for q_idx, q in enumerate(qrs):
                                if not (q.suspicious_payload or ctx_risk >= 0.55):
                                    continue
                                q_score = (
                                    max(0.94, ctx_risk)
                                    if q.suspicious_payload
                                    else max(0.86, ctx_risk)
                                )
                                qr_blocks.append(
                                    OcrBlock(
                                        text="[QR_CODE]",
                                        bbox=q.bbox,
                                        confidence=0.99,
                                        scam_score=min(0.99, q_score),
                                        category=default_qr_cat,
                                        region_id=f"qr_{q_idx}",
                                    )
                                )
                            if qr_blocks:
                                # Keep receiver name / account label directly under QR visible;
                                # shield the QR square itself instead of hiding the receiver name.
                                for b in blocks:
                                    if (
                                        b.region_id == ""
                                        and len(b.text) < 90
                                        and any(
                                            _is_adjacent_qr_label(b.bbox, qb.bbox)
                                            for qb in qr_blocks
                                        )
                                    ):
                                        b.scam_score = min(b.scam_score, 0.40)

                    if ad_blocks:
                        blocks = [*blocks, *ad_blocks]
                        if best_ad_probs is not None:
                            ad_risk = 1.0 - best_ad_probs[0]
                            if surface == "ad" and ad_risk > 1.0 - v_probs[0]:
                                v_probs = best_ad_probs
                            # Keep webpage t_probs clean so sidebar ads stay region-scoped.
                            if surface == "ad" and ad_risk > 1.0 - t_probs[0]:
                                t_probs, has_ocr = best_ad_probs, True
                            if ad_txts := [
                                b.text
                                for b in ad_blocks
                                if b.scam_score >= 0.68 and not b.text.startswith("[AD_REGION:")
                            ]:
                                full_txt = " ".join([full_txt, *ad_txts]).strip()[:4000]
                    if qr_blocks:
                        blocks = [*qr_blocks, *blocks]
                    elif (
                        surface == "short_video"
                        and (not has_ocr or (1.0 - float(t_probs[0])) < 0.30)
                        and float(v_probs[4]) < 0.94
                    ):
                        # Benign vertical story/video with no scam text and no QR must not FP.
                        damp = np.array(v_probs, dtype=np.float32)
                        damp[0] = min(0.95, damp[0] + 0.45)
                        damp[1:5] *= 0.45
                        v_probs = [float(x) for x in (damp / float(np.sum(damp)))]
                    tot_ms = (time.perf_counter() - t0) * 1000.0

                await send_reply(
                    {
                        "id": req_id,
                        "ok": True,
                        "mode": "fixture" if rt.ocr.backend == "fixture" else "model",
                        "vision_probs": v_probs,
                        "text_probs": t_probs,
                        "has_ocr_text": has_ocr,
                        "ocr_full_text": full_txt,
                        "ocr_blocks": [b.to_dict() for b in blocks],
                        "latency_ms": {
                            "ocr": round(ocr_ms, 2),
                            "vision": round(vis_ms, 2),
                            "text": round(txt_ms, 2),
                            "total": round(tot_ms, 2),
                        },
                    }
                )
            except asyncio.CancelledError:
                logger.debug("Cancelled infer task id=%s", req_id)
                raise
            except Exception as exc:
                logger.warning("Inference error id=%s: %s", req_id, type(exc).__name__)
                await send_reply({"id": req_id, "ok": False, "error": "internal inference error"})

        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                raw = msg.get("bytes")
                if len(tasks) >= max_concurrent:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                task = asyncio.create_task(
                    handle_frame(raw)
                    if raw is not None
                    else send_reply({"id": "", "ok": False, "error": "expected binary frame"})
                )
                del raw
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except WebSocketDisconnect:
            logger.debug("WS client disconnected.")
        finally:
            for t in list(tasks):
                t.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

    return application


app = create_app()
