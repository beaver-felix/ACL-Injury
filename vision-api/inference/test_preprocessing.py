"""Test the ONNX ImageNet input boundary and its SigLIP backbone equivalent."""
import numpy as np
import pytest
from PIL import Image

from app import IMAGE_MEAN, IMAGE_STD, preprocess_vision, preprocess_vision_region_crops


@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (30, 110, 220)])
def test_graph_input_converts_once_to_siglip(rgb):
    image = np.full((224, 224, 3), rgb, dtype=np.uint8)
    tensor = preprocess_vision(image)
    assert tensor.shape == (1, 3, 224, 224)
    assert tensor.dtype == np.float32
    backbone = tensor * (IMAGE_STD / .5) + (IMAGE_MEAN - .5) / .5
    expected = np.asarray(rgb, dtype=np.float32) / 127.5 - 1
    np.testing.assert_allclose(backbone[0, :, 100, 100], expected, atol=3e-7, rtol=0)


def test_full_and_crop_resize():
    image = np.zeros((300, 1000, 3), dtype=np.uint8)
    image[:, 500:] = (255, 120, 30)
    tensors = [preprocess_vision(image), *preprocess_vision_region_crops(image)]
    for tensor in tensors:
        assert tensor.shape == (1, 3, 224, 224)
        assert tensor.dtype == np.float32
        pixels = tensor * IMAGE_STD + IMAGE_MEAN
        assert pixels.min() >= -1e-7 and pixels.max() <= 1.000001
    assert len(tensors) == 3
    assert Image.fromarray(image).size == (1000, 300)
