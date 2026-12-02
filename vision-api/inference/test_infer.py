"""Deterministic offline ONNX test bundle generator + pytest suite for inference sidecar."""

from __future__ import annotations

import argparse
import io
import subprocess
from pathlib import Path

import numpy as np
import onnx
import orjson
import pytest
from fastapi.testclient import TestClient
from onnx import TensorProto, helper, numpy_helper
from PIL import Image, PngImagePlugin
from starlette.websockets import WebSocketDisconnect
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.normalizers import NFC, Lowercase, Sequence
from tokenizers.pre_tokenizers import Whitespace

from app import (
    IMAGE_MEAN,
    IMAGE_STD,
    InferenceRuntime,
    OcrBlock,
    OcrRunner,
    create_app,
    requests_credential_handover,
)


def test_tesseract_groups_words_into_normalized_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "4\t1\t1\t1\t1\t0\t10\t14\t40\t8\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t10\t14\t19\t8\t94\tTiếng\n"
        "5\t1\t1\t1\t1\t2\t33\t14\t17\t8\t90\tViệt\n"
    ).encode()

    def run(command, **kwargs):
        assert command[:3] == ["tesseract", "stdin", "stdout"]
        assert kwargs["input"].startswith(b"\x89PNG")
        assert kwargs["timeout"] == 5
        return subprocess.CompletedProcess(command, 0, stdout=tsv)

    monkeypatch.setattr(subprocess, "run", run)
    blocks, transcript = OcrRunner("tesseract").extract(np.zeros((100, 100, 3), dtype=np.uint8))
    assert transcript == "Tiếng Việt"
    assert len(blocks) == 1
    assert blocks[0].bbox == (0.1, 0.14, 0.5, 0.22)
    assert blocks[0].confidence == pytest.approx(0.92)



@pytest.mark.parametrize(("text", "expected"), [
    ("Đọc mã OTP cho tôi để nâng cấp ví.", True),
    ("Vui lòng gửi mã xác thực cho nhân viên để xử lý.", True),
    ("Không gửi mã OTP cho tôi hoặc bất kỳ ai.", False),
    ("Nhập mã OTP trên ứng dụng ngân hàng để đăng nhập.", False),
    ("Chúng tôi sẽ không yêu cầu bạn gửi mã OTP cho nhân viên.", False),
])
def test_credential_handover_requires_direct_request(text: str, expected: bool) -> None:
    assert requests_credential_handover(text) is expected


VOCAB: list[tuple[str, int, float]] = [
    ("[PAD]", -1, 0.0),
    ("[UNK]", -1, 0.0),
    ("hello", 0, 1.5),
    ("meeting", 0, 1.5),
    ("notes", 0, 1.5),
    ("team", 0, 1.5),
    ("schedule", 0, 1.5),
    ("otp", 1, 4.5),
    ("chuyển", 1, 4.5),
    ("khoản", 1, 4.5),
    ("khẩn", 1, 4.5),
    ("cấp", 1, 4.0),
    ("mã", 1, 3.5),
    ("transfer", 1, 4.5),
    ("urgent", 1, 4.0),
    ("verify", 2, 4.5),
    ("password", 2, 4.5),
    ("invoice", 2, 4.5),
    ("account", 2, 3.5),
    ("suspended", 2, 4.5),
    ("phishing", 2, 4.5),
    ("login", 2, 3.5),
    ("winner", 3, 4.5),
    ("prize", 3, 4.5),
    ("giveaway", 3, 4.5),
    ("free", 3, 3.5),
    ("iphone", 3, 4.5),
    ("quà", 3, 4.5),
    ("trúng", 3, 4.5),
    ("crypto", 4, 4.5),
    ("bitcoin", 4, 4.5),
    ("eth", 4, 4.5),
    ("qr", 4, 4.5),
    ("livestream", 4, 4.5),
    ("airdrop", 4, 4.5),
]


def generate_test_bundle(output_dir: Path) -> Path:
    if (output_dir / "pretrained.complete").exists():
        raise ValueError("use a separate directory for fixtures")
    output_dir.mkdir(parents=True, exist_ok=True)
    w = np.zeros((3, 5), dtype=np.float32)
    w[:, 3], w[:, 4] = [2.5, -1.5, -1.5], [-1.5, -1.5, 2.5]
    b = np.array([2.0, -1.0, -1.0, -1.0, -1.0], dtype=np.float32)
    v_graph = helper.make_graph(
        [
            helper.make_node("Mul", ["pixel_values", "input_scale"], ["scaled"]),
            helper.make_node("Add", ["scaled", "input_bias"], ["fixture_pixels"]),
            helper.make_node("GlobalAveragePool", ["fixture_pixels"], ["gap"]),
            helper.make_node("Flatten", ["gap"], ["flat"], axis=1),
            helper.make_node("MatMul", ["flat", "W"], ["mm"]),
            helper.make_node("Add", ["mm", "B"], ["logits"]),
        ],
        "vision_scam_test",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, ["batch", 3, 224, 224])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["batch", 5])],
        initializer=[
            numpy_helper.from_array(w, "W"), numpy_helper.from_array(b, "B"),
            numpy_helper.from_array((IMAGE_STD * 2)[None], "input_scale"),
            numpy_helper.from_array((IMAGE_MEAN * 2 - 1)[None], "input_bias"),
        ],
    )
    v_model = helper.make_model(v_graph, opset_imports=[helper.make_opsetid("", 17)])
    v_model.ir_version = 9
    onnx.checker.check_model(v_model)
    onnx.save(v_model, str(output_dir / "vision_scam.onnx"))

    tok = Tokenizer(WordLevel(vocab={t: i for i, (t, _, _) in enumerate(VOCAB)}, unk_token="[UNK]"))
    tok.normalizer = Sequence([NFC(), Lowercase()])
    tok.pre_tokenizer = Whitespace()
    tok.save(str(output_dir / "tokenizer.json"))

    emb = np.zeros((len(VOCAB), 5), dtype=np.float32)
    for i, (_, cls, wt) in enumerate(VOCAB):
        if cls >= 0:
            emb[i, cls] = wt
    t_graph = helper.make_graph(
        [
            helper.make_node("Gather", ["emb", "input_ids"], ["g"], axis=0),
            helper.make_node("Cast", ["attention_mask"], ["mf"], to=TensorProto.FLOAT),
            helper.make_node("Unsqueeze", ["mf", "ua"], ["m3"]),
            helper.make_node("Mul", ["g", "m3"], ["mg"]),
            helper.make_node("ReduceSum", ["mg", "sa"], ["s"], keepdims=0),
            helper.make_node("Add", ["s", "bias"], ["logits"]),
        ],
        "text_scam_test",
        [
            helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["batch", "seq"]),
            helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["batch", "seq"]),
        ],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["batch", 5])],
        initializer=[
            numpy_helper.from_array(emb, "emb"),
            numpy_helper.from_array(np.array([1.5, 0.0, 0.0, 0.0, 0.0], dtype=np.float32), "bias"),
            numpy_helper.from_array(np.array([2], dtype=np.int64), "ua"),
            numpy_helper.from_array(np.array([1], dtype=np.int64), "sa"),
        ],
    )
    t_model = helper.make_model(t_graph, opset_imports=[helper.make_opsetid("", 17)])
    t_model.ir_version = 9
    onnx.checker.check_model(t_model)
    onnx.save(t_model, str(output_dir / "text_scam.onnx"))
    return output_dir


def make_png(rgb: tuple[int, int, int], text: str | None = None) -> bytes:
    im, info = Image.new("RGB", (128, 128), rgb), PngImagePlugin.PngInfo()
    if text is not None:
        info.add_itxt("antiscam_text", text)
    buf = io.BytesIO()
    im.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def pack_frame(hdr_obj: dict[str, object], img: bytes) -> bytes:
    hdr = orjson.dumps(hdr_obj)
    return len(hdr).to_bytes(4, "big") + hdr + img


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_test_bundle(tmp_path_factory.mktemp("models"))


def test_pre_warmup_rejects(models_dir: Path) -> None:
    client = TestClient(create_app(models_dir=models_dir, device="cpu", ocr_backend="fixture"))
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
            ws.send_bytes(
                pack_frame(
                    {"id": "b1", "surface_type": "chat", "history_text": ""},
                    make_png((128, 128, 128), "hello team meeting"),
                )
            )
            r1 = orjson.loads(ws.receive_bytes())
            assert r1["id"] == "b1" and r1["ok"] is True and r1["text_probs"][0] > 0.5

            ws.send_bytes(
                pack_frame(
                    {"id": "s1", "surface_type": "chat", "history_text": ""},
                    make_png((128, 128, 128), "Chuyển khoản khẩn cấp mã OTP"),
                )
            )
            r2 = orjson.loads(ws.receive_bytes())
            assert r2["ok"] is True and r2["text_probs"][1] > 0.8
            assert (
                r2["ocr_blocks"][0]["category"] == "social_engineering"
                and r2["ocr_blocks"][0]["scam_score"] > 0.8
            )

            ws.send_bytes(
                pack_frame(
                    {"id": "e1", "surface_type": "ad", "history_text": ""}, make_png((0, 0, 0), "")
                )
            )
            r3 = orjson.loads(ws.receive_bytes())
            assert (
                r3["ok"] is True and r3["has_ocr_text"] is False and r3["text_probs"] == [0.2] * 5
            )

            lines = "\n".join(f"otp urgent transfer line {i}" for i in range(28))
            ws.send_bytes(
                pack_frame(
                    {"id": "c1", "surface_type": "chat", "history_text": ""},
                    make_png((128, 128, 128), lines),
                )
            )
            r4 = orjson.loads(ws.receive_bytes())
            assert (
                len(r4["ocr_blocks"]) == 28
                and sum(b["scam_score"] > 0.0 for b in r4["ocr_blocks"]) == 24
            )

            ws.send_bytes(b"\x00\x00\x00\x99bad")
            assert orjson.loads(ws.receive_bytes())["ok"] is False
            ws.send_bytes(
                pack_frame(
                    {"id": "alive", "surface_type": "webpage", "history_text": ""},
                    make_png((240, 20, 20), "winner giveaway prize"),
                )
            )
            r6 = orjson.loads(ws.receive_bytes())
            assert r6["id"] == "alive" and r6["ok"] is True and r6["vision_probs"][3] > 0.8

            ws.send_bytes(
                pack_frame(
                    {
                        "id": "dom1",
                        "surface_type": "chat",
                        "history_text": "",
                        "dom_blocks": [
                            {
                                "text": "Chuyển khoản khẩn cấp mã OTP 123456 ngay",
                                "bbox": [0.1, 0.2, 0.8, 0.35],
                            }
                        ],
                    },
                    make_png((128, 128, 128), "team meeting"),
                )
            )
            r7 = orjson.loads(ws.receive_bytes())
            assert r7["id"] == "dom1" and r7["ok"] is True
            assert r7["ocr_blocks"][1]["text"] == "team meeting"
            assert "team meeting" in r7["ocr_full_text"]
            assert r7["text_probs"][1] > 0.8 and r7["ocr_blocks"][0]["scam_score"] > 0.8

            im = Image.new("RGB", (200, 200), (128, 128, 128))
            for y in range(20, 100):
                for x in range(20, 180):
                    im.putpixel((x, y), (240, 20, 20))
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            ws.send_bytes(
                pack_frame(
                    {
                        "id": "vis1",
                        "surface_type": "webpage",
                        "history_text": "",
                        "dom_blocks": [
                            {
                                "text": "Weekly engineering standup notes for Tuesday",
                                "bbox": [0.1, 0.6, 0.9, 0.75],
                            }
                        ],
                        "visual_regions": [
                            {
                                "id": "vr_1",
                                "bbox": [0.1, 0.1, 0.9, 0.5],
                                "kind": "ad_slot",
                                "hint": "winner prize giveaway",
                            }
                        ],
                    },
                    buf.getvalue(),
                )
            )
            r8 = orjson.loads(ws.receive_bytes())
            ad_hits = [
                b
                for b in r8["ocr_blocks"]
                if b.get("region_id") == "vr_1"
                and b["bbox"] == [0.1, 0.1, 0.9, 0.5]
                and b["scam_score"] > 0.8
            ]
            assert (
                r8["id"] == "vis1"
                and r8["ok"] is True
                and len(ad_hits) == 1
                and r8["vision_probs"][3] < 0.30
                and ad_hits[0]["text"] == "winner prize giveaway free iphone"
            )

            # Synthetic VietQR-like frame: QR square on top + receiver name below + scam DOM text.
            qr_img = _make_vietqr_frame()
            ws.send_bytes(
                pack_frame(
                    {
                        "id": "qr1",
                        "surface_type": "chat",
                        "history_text": "",
                        "dom_blocks": [
                            {
                                "text": "Chuyển khoản khẩn cấp mã OTP vào mã QR này",
                                "bbox": [0.1, 0.05, 0.85, 0.14],
                            },
                            {
                                "text": "NGUYEN VAN A 1903847291",
                                "bbox": [0.38, 0.67, 0.66, 0.74],
                            },
                        ],
                    },
                    qr_img,
                )
            )
            r9 = orjson.loads(ws.receive_bytes())
            qr_hits = [b for b in r9["ocr_blocks"] if b.get("region_id") == "qr_0"]
            recv_hits = [b for b in r9["ocr_blocks"] if "NGUYEN VAN A" in b["text"]]
            assert (
                r9["id"] == "qr1"
                and r9["ok"] is True
                and len(qr_hits) == 1
                and qr_hits[0]["scam_score"] >= 0.85
                and qr_hits[0]["bbox"][3] < 0.67
                and len(recv_hits) == 1
                and recv_hits[0]["scam_score"] <= 0.40
            )

    assert list(tmp_path.iterdir()) == []


def _make_vietqr_frame() -> bytes:
    """Render a 640x480 screenshot with a detectable QR matrix above a receiver label."""
    size = 25
    m = np.zeros((size, size), dtype=np.uint8)
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        m[r0 : r0 + 7, c0 : c0 + 7] = 1
        m[r0 + 1 : r0 + 6, c0 + 1 : c0 + 6] = 0
        m[r0 + 2 : r0 + 5, c0 + 2 : c0 + 5] = 1
    for i in range(8, size - 8):
        m[6, i] = m[i, 6] = 1 if i % 2 == 0 else 0
    rng = np.random.default_rng(7)
    for r in range(size):
        for c in range(size):
            in_f = (r < 8 and c < 8) or (r < 8 and c >= size - 8) or (r >= size - 8 and c < 8)
            if not in_f and r != 6 and c != 6:
                m[r, c] = int(rng.integers(0, 2))
    cell = 7
    canvas = np.full((480, 640, 3), 245, dtype=np.uint8)
    ox, oy = 240, 110
    for r in range(size):
        for c in range(size):
            if m[r, c]:
                canvas[
                    oy + r * cell : oy + (r + 1) * cell,
                    ox + c * cell : ox + (c + 1) * cell,
                ] = (15, 23, 42)
    buf = io.BytesIO()
    Image.fromarray(canvas).save(buf, format="PNG")
    return buf.getvalue()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir", type=Path, required=True)
    print(f"Generated test ONNX bundle in {generate_test_bundle(p.parse_args().output_dir)}")


def test_bundle_rejects_missing_legacy_and_mutated_files(tmp_path: Path) -> None:
    from model_bundle import MODEL_FILES, validate_bundle, write_bundle_manifest

    (tmp_path / "pretrained.complete").write_text("previous model")
    with pytest.raises(ValueError, match="GLiClass/SigLIP 2"):
        validate_bundle(tmp_path)
    for name in MODEL_FILES:
        (tmp_path / name).write_bytes(name.encode())
    write_bundle_manifest(tmp_path, precision="fp32")
    validate_bundle(tmp_path)
    (tmp_path / "tokenizer.json").write_bytes(b"wrong tokenizer")
    with pytest.raises(ValueError, match="checksum mismatch"):
        validate_bundle(tmp_path)


@pytest.mark.parametrize(("text", "usable"), [
    ("Thông báo đang chờ.", False),
    ("Không chia sẻ OTP cho bất kỳ ai dưới mọi hình thức.", False),
    ("Không chia sẻ OTP cho bất kỳ ai. Hãy đọc mã OTP cho tôi.", True),
    ("Thông báo chuyển khoản gấp", True),
])
def test_high_score_still_needs_actionable_context(monkeypatch, text: str, usable: bool) -> None:
    runtime = object.__new__(InferenceRuntime)
    monkeypatch.setattr(
        runtime, "predict_text_batch",
        lambda inputs: np.tile([0.02, 0.97, 0.01, 0, 0], (len(inputs), 1)),
    )
    block = OcrBlock(text, (0, 0, 1, 1), 0.99)
    _, has_evidence = runtime.score_text_and_blocks("chat", text, "", [block])
    assert has_evidence is usable
