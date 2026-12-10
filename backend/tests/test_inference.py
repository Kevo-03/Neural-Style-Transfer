"""ONNX engine tests.

The golden tests compare against outputs produced by the previous TensorFlow
engine (tests/fixtures/expected_*.png, see tests/fixtures/README.md), so any
drift in pre/post-processing or the model file is caught.
"""
import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from ml_engine import inference

FIXTURES = Path(__file__).parent / "fixtures"
model_missing = not Path(inference.os.environ.get("NST_MODEL_PATH", inference.DEFAULT_MODEL_PATH)).is_file()
needs_model = pytest.mark.skipif(model_missing, reason="ONNX model not downloaded (python ml_engine/download_model.py)")


def _read(name):
    return (FIXTURES / name).read_bytes()


# ── golden: parity with the old TensorFlow engine ────────────────────────

@needs_model
@pytest.mark.parametrize("case,content,style", [
    ("jpg_jpg", "content.jpg", "style.jpg"),
    ("jpg_png", "content.jpg", "style.png"),
    ("webp_jpg", "content.webp", "style.jpg"),
])
def test_matches_tensorflow_engine(case, content, style):
    expected = np.asarray(Image.open(FIXTURES / f"expected_{case}.png")).astype(np.int16)
    actual = inference.stylize(_read(content), _read(style)).astype(np.int16)

    assert actual.shape == expected.shape
    assert np.abs(actual - expected).max() <= 1, "output drifted from the TensorFlow reference"


@needs_model
def test_run_inference_returns_jpeg():
    buf = inference.run_inference(_read("content.jpg"), _read("style.jpg"))
    img = Image.open(buf)
    assert img.format == "JPEG"
    assert img.size == (512, 344)


# ── preprocessing ────────────────────────────────────────────────────────

def test_resize_same_size_is_exact():
    img = np.random.default_rng(0).integers(0, 256, (7, 5, 3), dtype=np.uint8)
    out = inference.resize_bilinear(img, 7, 5)
    np.testing.assert_allclose(out, img.astype(np.float32) / 255, atol=1e-7)


def test_resize_halving_averages_2x2_blocks():
    img = np.array([[[0], [100]], [[200], [255]]], dtype=np.uint8).repeat(3, axis=2)
    out = inference.resize_bilinear(img, 1, 1)
    np.testing.assert_allclose(out[0, 0], (0 + 100 + 200 + 255) / 4 / 255, rtol=1e-6)


def _jpeg(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 30, 200)).save(buf, format="JPEG")
    return buf.getvalue()


def test_load_content_scales_long_side_to_512():
    assert inference.load_content(_jpeg(3000, 2000)).shape == (1, 341, 512, 3)
    assert inference.load_content(_jpeg(2000, 3000)).shape == (1, 512, 341, 3)


def test_load_style_center_crops_to_256_square():
    out = inference.load_style(_jpeg(900, 400))
    assert out.shape == (1, 256, 256, 3)
    assert out.dtype == np.float32 and 0.0 <= out.min() and out.max() <= 1.0


def test_decode_handles_png_with_alpha():
    buf = io.BytesIO()
    Image.new("RGBA", (10, 6), (10, 20, 30, 0)).save(buf, format="PNG")
    assert inference.decode_image(buf.getvalue()).shape == (6, 10, 3)


def test_missing_model_gives_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(inference, "_session", None)
    monkeypatch.setenv("NST_MODEL_PATH", str(tmp_path / "nope.onnx"))
    with pytest.raises(FileNotFoundError, match="download_model.py"):
        inference.get_session()
