"""Compact ONNX Runtime (Vision + Multilingual Text) & OCR (RapidOCR / fixture) engine."""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image
from tokenizers import Tokenizer

logger = logging.getLogger(__name__)

CLASSES = ("benign", "social_engineering", "scam_email", "scam_ad", "scam_video")
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)
FIXTURE_TEXT_KEY = "antiscam_text"


@dataclass(slots=True)
class OcrBlock:
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float
    scam_score: float = 0.0
    category: str = "benign"

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "bbox": [round(float(v), 6) for v in self.bbox],
            "confidence": round(float(self.confidence), 6),
            "scam_score": round(float(self.scam_score), 6),
            "category": self.category,
        }


def softmax(logits: np.ndarray) -> np.ndarray:
    arr = np.asarray(logits, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[np.newaxis, :]
    shifted = arr - np.max(arr, axis=-1, keepdims=True)
    exps = np.exp(shifted)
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
        xs = [float(p[0]) for p in poly]
        ys = [float(p[1]) for p in poly]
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
            t = b.text[:rem].strip()
            if t:
                capped.append(OcrBlock(t, b.bbox, b.confidence))
            break
        capped.append(b)
        total += sep + len(b.text)
    return capped, " ".join(b.text for b in capped)[:4000]


def downscale_rgb(rgb: np.ndarray, max_side: int = 1280) -> np.ndarray:
    h, w = rgb.shape[:2]
    longest = max(w, h)
    if longest <= max_side:
        return rgb
    scale = max_side / float(longest)
    resized = Image.fromarray(rgb).resize(
        (max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.BILINEAR
    )
    return np.asarray(resized, dtype=np.uint8)


def preprocess_vision(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    scale = min(224.0 / w, 224.0 / h)
    nw, nh = max(1, min(224, round(w * scale))), max(1, min(224, round(h * scale)))
    canvas = Image.new("RGB", (224, 224), (114, 114, 114))
    canvas.paste(
        Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BILINEAR),
        ((224 - nw) // 2, (224 - nh) // 2),
    )
    chw = np.transpose(np.asarray(canvas, dtype=np.float32) / 255.0, (2, 0, 1))
    return np.ascontiguousarray(
        ((chw - IMAGENET_MEAN) / IMAGENET_STD)[np.newaxis], dtype=np.float32
    )


def _decode_fixture_text(val: str) -> str:
    try:
        return val.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        logger.debug("Keeping native Unicode fixture text.")
        return val


class OcrRunner:
    def __init__(self, backend: str, *, use_cuda: bool = False) -> None:
        self.backend = backend.strip().lower()
        self._rapid: Any = None
        if self.backend == "rapidocr":
            from rapidocr_onnxruntime import RapidOCR

            kw: dict[str, Any] = {
                "det_limit_side_len": 736,
                "use_cls": False,
                "text_score": 0.50,
                "det_use_cuda": use_cuda,
                "cls_use_cuda": use_cuda,
                "rec_use_cuda": use_cuda,
            }
            if not use_cuda:
                kw["intra_op_num_threads"] = 4
            self._rapid = RapidOCR(**kw)
        elif self.backend != "fixture":
            raise ValueError(f"Unsupported OCR_BACKEND: {backend!r}")

    def extract(
        self, rgb: np.ndarray, fixture_text: str | None = None
    ) -> tuple[list[OcrBlock], str]:
        scaled = downscale_rgb(rgb)
        h, w = scaled.shape[:2]
        if self.backend == "rapidocr":
            res, _ = self._rapid(np.ascontiguousarray(scaled[:, :, ::-1]))
            if not res:
                return [], ""
            return normalize_ocr_blocks(
                [(x[0], str(x[1]), float(x[2])) for x in res if len(x) >= 3], w, h
            )

        if fixture_text is not None:
            lines = [
                ln.strip() for ln in _decode_fixture_text(fixture_text).splitlines() if ln.strip()
            ]
            if not lines:
                return [], ""
            step = min(0.10, 0.80 / len(lines))
            box_h = max(0.03, step * 0.75)
            raw = []
            for idx, ln in enumerate(lines):
                y1, y2 = min(0.92, 0.08 + idx * step), min(0.98, 0.08 + idx * step + box_h)
                raw.append(
                    (
                        [
                            [0.1 * w, y1 * h],
                            [0.9 * w, y1 * h],
                            [0.9 * w, y2 * h],
                            [0.1 * w, y2 * h],
                        ],
                        ln,
                        0.95,
                    )
                )
            return normalize_ocr_blocks(raw, w, h)

        r, g, b = (float(np.mean(scaled[:, :, i])) for i in range(3))
        if r < 15 and g < 15 and b < 15:
            return [], ""
        if r > 180 and g < 80 and b < 80:
            txt = "winner prize giveaway free iphone"
        elif b > 180 and r < 80 and g < 80:
            txt = "crypto bitcoin giveaway qr livestream"
        elif g > 180 and r < 80 and b < 80:
            txt = "Chuyển khoản khẩn cấp mã OTP"
        elif r > 180 and g > 180 and b < 80:
            txt = "verify password account suspended invoice"
        else:
            txt = "hello meeting notes team schedule"
        poly = [
            [0.15 * w, 0.25 * h],
            [0.85 * w, 0.25 * h],
            [0.85 * w, 0.45 * h],
            [0.15 * w, 0.45 * h],
        ]
        return normalize_ocr_blocks([(poly, txt, 0.95)], w, h)

    def warmup(self) -> None:
        if self.backend == "rapidocr":
            from PIL import ImageDraw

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
        root = Path(models_dir)
        dev = device.strip().lower()
        avail = ort.get_available_providers()
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        if dev == "cuda" or (dev == "auto" and "CUDAExecutionProvider" in avail):
            if "CUDAExecutionProvider" not in avail:
                raise RuntimeError("CUDAExecutionProvider unavailable")
            self.device = "cuda"
            providers: list[Any] = [
                ("CUDAExecutionProvider", {"gpu_mem_limit": 2_500_000_000}),
                "CPUExecutionProvider",
            ]
        elif dev in ("cpu", "auto"):
            self.device = "cpu"
            opts.intra_op_num_threads = 4
            providers = ["CPUExecutionProvider"]
        else:
            raise ValueError(f"Unsupported DEVICE: {device!r}")

        self._vis = ort.InferenceSession(
            str(root / "vision_scam.onnx"), sess_options=opts, providers=providers
        )
        self._txt = ort.InferenceSession(
            str(root / "text_scam.onnx"), sess_options=opts, providers=providers
        )
        self._tok = Tokenizer.from_file(str(root / "tokenizer.json"))
        pad = self._tok.token_to_id("[PAD]")
        self._pad_id = int(pad) if pad is not None else 0
        self.ocr = OcrRunner(ocr_backend, use_cuda=(self.device == "cuda"))

    def warmup(self) -> None:
        dummy = np.full((64, 64, 3), 128, dtype=np.uint8)
        for _ in range(2):
            self.predict_vision(dummy)
            self.predict_text_batch(["[SURFACE=unknown] [CURR] hello warmup [HIST] "])
        self.ocr.warmup()

    def predict_vision(self, rgb: np.ndarray) -> list[float]:
        logits = self._vis.run(["logits"], {"pixel_values": preprocess_vision(rgb)})[0]
        return [float(x) for x in softmax(logits)[0]]

    def predict_text_batch(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 5), dtype=np.float32)
        trunc = [enc.ids[:256] for enc in self._tok.encode_batch(list(texts))]
        seq_len = max(1, max(len(ids) for ids in trunc))
        ids_arr = np.full((len(trunc), seq_len), self._pad_id, dtype=np.int64)
        mask_arr = np.zeros((len(trunc), seq_len), dtype=np.int64)
        for i, ids in enumerate(trunc):
            if ids:
                ids_arr[i, : len(ids)] = ids
                mask_arr[i, : len(ids)] = 1
        logits = self._txt.run(["logits"], {"input_ids": ids_arr, "attention_mask": mask_arr})[0]
        return softmax(logits)

    def score_text_and_blocks(
        self,
        surface: str,
        full_text: str,
        history: str,
        blocks: Sequence[OcrBlock],
        vision_probs: Sequence[float],
    ) -> tuple[list[float], bool]:
        if not full_text.strip() and not history.strip():
            text_probs, has_ocr = [0.2] * 5, False
        else:
            prompt = (
                f"[SURFACE={surface or 'unknown'}] [CURR] {full_text[:1000]} [HIST] {history[:500]}"
            )
            text_probs, has_ocr = [float(x) for x in self.predict_text_batch([prompt])[0]], True

        for b in blocks:
            b.scam_score, b.category = 0.0, CLASSES[0]

        if (1.0 - text_probs[0] >= 0.35 or 1.0 - float(vision_probs[0]) >= 0.40) and blocks:
            cands = sorted(
                (b for b in blocks if len(b.text) >= 4 and b.confidence >= 0.55),
                key=lambda b: len(b.text) * b.confidence,
                reverse=True,
            )[:8]
            if cands:
                rows = self.predict_text_batch([b.text for b in cands])
                for b, row in zip(cands, rows, strict=True):
                    b.scam_score = float(max(0.0, min(1.0, 1.0 - float(row[0]))))
                    b.category = CLASSES[int(np.argmax(row[1:5])) + 1]
        return text_probs, has_ocr
