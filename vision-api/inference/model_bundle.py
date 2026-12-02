"""Identity and integrity of the locally exported production ONNX bundle."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

TEXT_MODEL_ID = "knowledgator/gliclass-multilang-mini"
TEXT_REVISION = "0bd888b6c3ef9fca5f0a9d407bddfbbc7623486b"
VISION_MODEL_ID = "google/siglip2-base-patch16-224"
VISION_REVISION = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"
BUNDLE_MANIFEST = "model-bundle.json"
MODEL_FILES = ("text_scam.onnx", "vision_scam.onnx", "tokenizer.json")
MODEL_IDENTITY = {
    "format": 1,
    "text_model": TEXT_MODEL_ID,
    "text_revision": TEXT_REVISION,
    "vision_model": VISION_MODEL_ID,
    "vision_revision": VISION_REVISION,
    "vision_preprocessing": "letterbox-rgb-siglip2-224",
}


def model_hashes(directory: Path) -> dict[str, str]:
    hashes = {}
    for name in MODEL_FILES:
        with (directory / name).open("rb") as source:
            hashes[name] = hashlib.file_digest(source, "sha256").hexdigest()
    return hashes


def write_bundle_manifest(directory: Path, *, precision: str) -> None:
    manifest = {**MODEL_IDENTITY, "precision": precision, "sha256": model_hashes(directory)}
    temporary = directory / (BUNDLE_MANIFEST + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(directory / BUNDLE_MANIFEST)


def validate_bundle(directory: Path) -> None:
    try:
        manifest = json.loads((directory / BUNDLE_MANIFEST).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or any(
            manifest.get(key) != expected for key, expected in MODEL_IDENTITY.items()
        ):
            raise ValueError("unexpected model identity")
        if manifest.get("precision") != "fp32":
            raise ValueError("unsupported bundle precision")
        if manifest.get("sha256") != model_hashes(directory):
            raise ValueError("bundle checksum mismatch")
    except (OSError, ValueError) as exc:
        message = f"export the pinned GLiClass/SigLIP 2 bundle before startup: {exc}"
        raise ValueError(message) from exc
