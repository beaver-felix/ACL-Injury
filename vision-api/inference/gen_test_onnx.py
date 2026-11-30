"""Generate deterministic lightweight ONNX test models & tokenizer offline."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.normalizers import NFC, Lowercase, Sequence
from tokenizers.pre_tokenizers import Whitespace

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
    output_dir.mkdir(parents=True, exist_ok=True)

    # Vision ONNX: [B,3,224,224] -> GlobalAveragePool -> Flatten -> MatMul+Add -> [B,5]
    w = np.zeros((3, 5), dtype=np.float32)
    w[:, 3] = np.array([2.5, -1.5, -1.5], dtype=np.float32)
    w[:, 4] = np.array([-1.5, -1.5, 2.5], dtype=np.float32)
    b = np.array([2.0, -1.0, -1.0, -1.0, -1.0], dtype=np.float32)
    v_graph = helper.make_graph(
        [
            helper.make_node("GlobalAveragePool", ["pixel_values"], ["gap"]),
            helper.make_node("Flatten", ["gap"], ["flat"], axis=1),
            helper.make_node("MatMul", ["flat", "W"], ["mm"]),
            helper.make_node("Add", ["mm", "B"], ["logits"]),
        ],
        "vision_scam_test",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, ["batch", 3, 224, 224])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["batch", 5])],
        initializer=[numpy_helper.from_array(w, "W"), numpy_helper.from_array(b, "B")],
    )
    v_model = helper.make_model(v_graph, opset_imports=[helper.make_opsetid("", 17)])
    v_model.ir_version = 9
    onnx.checker.check_model(v_model)
    onnx.save(v_model, str(output_dir / "vision_scam.onnx"))

    # Tokenizer + Text ONNX: (input_ids, attention_mask) -> Gather -> masked sum + bias -> [B,5]
    tok = Tokenizer(WordLevel(vocab={t: i for i, (t, _, _) in enumerate(VOCAB)}, unk_token="[UNK]"))
    tok.normalizer = Sequence([NFC(), Lowercase()])
    tok.pre_tokenizer = Whitespace()
    tok.save(str(output_dir / "tokenizer.json"))

    emb = np.zeros((len(VOCAB), 5), dtype=np.float32)
    for i, (_, cls, wt) in enumerate(VOCAB):
        if cls >= 0:
            emb[i, cls] = wt
    tbias = np.array([1.5, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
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
            numpy_helper.from_array(tbias, "bias"),
            numpy_helper.from_array(np.array([2], dtype=np.int64), "ua"),
            numpy_helper.from_array(np.array([1], dtype=np.int64), "sa"),
        ],
    )
    t_model = helper.make_model(t_graph, opset_imports=[helper.make_opsetid("", 17)])
    t_model.ir_version = 9
    onnx.checker.check_model(t_model)
    onnx.save(t_model, str(output_dir / "text_scam.onnx"))
    return output_dir


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir", type=Path, required=True)
    out = generate_test_bundle(p.parse_args().output_dir)
    print(f"Generated test ONNX bundle in {out}")
