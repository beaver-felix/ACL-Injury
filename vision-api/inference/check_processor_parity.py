"""Numerically compare at the SigLIP backbone boundary, after letterbox geometry."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
from transformers import AutoImageProcessor

from app import IMAGE_MEAN, IMAGE_STD, preprocess_vision, preprocess_vision_region_crops
from model_bundle import VISION_MODEL_ID, VISION_REVISION

processor = AutoImageProcessor.from_pretrained(
    VISION_MODEL_ID, revision=VISION_REVISION, use_fast=False, local_files_only=True,
)
images = [np.full((224, 224, 3), color, np.uint8)
          for color in [(0, 0, 0), (255, 255, 255), (25, 120, 240)]]
rng = np.random.default_rng(42)
images.append(rng.integers(0, 256, (300, 1000, 3), dtype=np.uint8))
errors = []
for image in images:
    for tensor in [preprocess_vision(image), *preprocess_vision_region_crops(image)]:
        # Recover the actual letterboxed 8-bit canvas at the graph-input boundary.
        canvas = np.rint((tensor[0] * IMAGE_STD + IMAGE_MEAN).transpose(1, 2, 0) * 255)
        reference = processor(images=Image.fromarray(canvas.astype(np.uint8)),
                              do_resize=False, return_tensors="np")["pixel_values"]
        backbone = tensor * (IMAGE_STD / .5) + (IMAGE_MEAN - .5) / .5
        error = float(np.abs(backbone - reference).max())
        np.testing.assert_allclose(backbone, reference, atol=5e-7, rtol=0)
        errors.append(error)
report = dict(model=VISION_MODEL_ID, revision=VISION_REVISION, samples=len(errors),
              max_absolute_error=max(errors), absolute_tolerance=5e-7,
              boundary="SigLIP backbone input after fixed letterbox geometry",
              graph_input="ImageNet mean/std FP32 NCHW; graph converts once to [-1,1]",
              artifact_regenerated=False)
Path("evaluation/preprocessing-parity.json").write_text(json.dumps(report, indent=2) + "\n")
print(report)
