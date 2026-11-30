"""Minimal comprehensive tests for WebSocket ONNX inference sidecar."""

from __future__ import annotations

import io
from pathlib import Path

import orjson
import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from starlette.websockets import WebSocketDisconnect

from app import create_app
from gen_test_onnx import generate_test_bundle


def make_png(rgb: tuple[int, int, int], text: str | None = None) -> bytes:
    im = Image.new("RGB", (128, 128), rgb)
    info = PngImagePlugin.PngInfo()
    if text is not None:
        info.add_itxt("antiscam_text", text)
    buf = io.BytesIO()
    im.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def pack_frame(req_id: str, surface: str, img: bytes, hist: str = "") -> bytes:
    hdr = orjson.dumps({"id": req_id, "surface_type": surface, "history_text": hist})
    return len(hdr).to_bytes(4, "big") + hdr + img


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_test_bundle(tmp_path_factory.mktemp("models"))


def test_pre_warmup_rejects(models_dir: Path) -> None:
    app = create_app(models_dir=models_dir, device="cpu", ocr_backend="fixture")
    client = TestClient(app)  # no lifespan entered -> not ready
    assert client.get("/healthz").status_code == 503
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect("/ws/infer") as ws:
        ws.receive_bytes()
    assert exc.value.code == 1013


def test_healthz_benign_vi_scam_empty_ocr_and_zero_disk_writes(
    models_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(models_dir=models_dir, device="cpu", ocr_backend="fixture")
    with TestClient(app) as client:
        h = client.get("/healthz")
        assert h.status_code == 200 and h.json()["models_ready"] is True

        with client.websocket_connect("/ws/infer") as ws:
            # Benign
            ws.send_bytes(pack_frame("b1", "chat", make_png((128, 128, 128), "hello team meeting")))
            r1 = orjson.loads(ws.receive_bytes())
            assert r1["id"] == "b1" and r1["ok"] is True and r1["text_probs"][0] > 0.5

            # VN social engineering scam + block localization
            ws.send_bytes(
                pack_frame("s1", "chat", make_png((128, 128, 128), "Chuyển khoản khẩn cấp mã OTP"))
            )
            r2 = orjson.loads(ws.receive_bytes())
            assert r2["ok"] is True and r2["text_probs"][1] > 0.8
            assert r2["ocr_blocks"][0]["category"] == "social_engineering"
            assert r2["ocr_blocks"][0]["scam_score"] > 0.8

            # Empty OCR shortcut (black image with empty text)
            ws.send_bytes(pack_frame("e1", "ad", make_png((0, 0, 0), "")))
            r3 = orjson.loads(ws.receive_bytes())
            assert (
                r3["ok"] is True and r3["has_ocr_text"] is False and r3["text_probs"] == [0.2] * 5
            )

            # Batch <= 8 block localization cap
            lines = "\n".join(f"otp urgent transfer line {i}" for i in range(12))
            ws.send_bytes(pack_frame("c1", "chat", make_png((128, 128, 128), lines)))
            r4 = orjson.loads(ws.receive_bytes())
            scored = [b for b in r4["ocr_blocks"] if b["scam_score"] > 0.0]
            assert len(r4["ocr_blocks"]) == 12 and len(scored) == 8

            # Malformed frame returns ok=False and keeps WS alive
            ws.send_bytes(b"\x00\x00\x00\x99bad")
            r5 = orjson.loads(ws.receive_bytes())
            assert r5["ok"] is False
            ws.send_bytes(
                pack_frame("alive", "webpage", make_png((240, 20, 20), "winner giveaway prize"))
            )
            r6 = orjson.loads(ws.receive_bytes())
            assert r6["id"] == "alive" and r6["ok"] is True and r6["vision_probs"][3] > 0.8

    assert list(tmp_path.iterdir()) == []
