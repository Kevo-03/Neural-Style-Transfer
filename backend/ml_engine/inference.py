"""Neural style transfer engine (ONNX Runtime).

Runs Google Magenta's arbitrary-image-stylization-v1-256 model, converted to
ONNX (see convert_to_onnx.py and MODEL_NOTICE.md). Pre/post-processing
reproduces the original TensorFlow pipeline exactly, so outputs match the old
TensorFlow engine to within 1/255 per pixel — but without loading TensorFlow,
peak memory drops from ~1.1-1.6 GB to ~300 MB.

Environment variables:
    NST_MODEL_PATH  path to the .onnx file (default: ml_engine/models/nst_magenta_v1_256.onnx)
    NST_THREADS     CPU threads for inference (default 1; match your vCPU count)
"""
import io
import os
from pathlib import Path

import numpy as np
import simplejpeg
from PIL import Image

DEFAULT_MODEL_PATH = Path(__file__).parent / "models" / "nst_magenta_v1_256.onnx"
CONTENT_MAX_DIM = 512
STYLE_SIZE = (256, 256)

_session = None


def get_session():
    """Load the ONNX model once per process."""
    global _session
    if _session is None:
        import onnxruntime as ort

        model_path = Path(os.environ.get("NST_MODEL_PATH", DEFAULT_MODEL_PATH))
        if not model_path.is_file():
            raise FileNotFoundError(
                f"Style transfer model not found at {model_path}. "
                "Run `python ml_engine/download_model.py` (or set NST_MODEL_PATH)."
            )
        options = ort.SessionOptions()
        threads = int(os.environ.get("NST_THREADS", "1"))
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        # Free intermediate buffers instead of pooling them: lower peak memory,
        # no measurable speed cost for this model.
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        print(f"Loading style transfer model from {model_path} ({threads} thread(s))...")
        _session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
    return _session


# ── image decoding ───────────────────────────────────────────────────────

def decode_image(img_bytes: bytes) -> np.ndarray:
    """Decode to an HxWx3 uint8 RGB array.

    JPEGs go through libjpeg-turbo with the same settings TensorFlow's
    decode_image used (fast integer DCT + fancy upsampling), giving
    bit-identical pixels. Pillow's default decoder is slightly more precise,
    and the style network amplifies that tiny difference into visible texture
    changes. Other formats (PNG, WebP, ...) decode identically with Pillow.
    """
    if simplejpeg.is_jpeg(img_bytes):
        return simplejpeg.decode_jpeg(img_bytes, colorspace="RGB", fastdct=True, fastupsample=False)
    with Image.open(io.BytesIO(img_bytes)) as img:
        img.seek(0)  # first frame of animated images, as before
        return np.asarray(img.convert("RGB"))


# ── resizing (matches tf.image.resize, bilinear, no antialias) ───────────

def _interpolation(in_size: int, out_size: int):
    scale = np.float32(in_size) / np.float32(out_size)
    pos = (np.arange(out_size, dtype=np.float32) + np.float32(0.5)) * scale - np.float32(0.5)
    floor = np.floor(pos)
    lower = np.maximum(floor, 0).astype(np.intp)
    upper = np.minimum(np.ceil(pos), in_size - 1).astype(np.intp)
    return lower, upper, (pos - floor).astype(np.float32)


def resize_bilinear(img: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    """Resize an HxWx3 uint8 image to out_h x out_w x 3 float32 in [0, 1].

    Samples the uint8 source directly, so a full-resolution float copy of a
    12 MP photo (~150 MB) is never allocated.
    """
    h, w = img.shape[:2]
    y0, y1, wy = _interpolation(h, out_h)
    x0, x1, wx = _interpolation(w, out_w)
    scale = np.float32(1.0 / 255.0)
    top_rows, bottom_rows = img[y0], img[y1]
    tl = top_rows[:, x0].astype(np.float32) * scale
    tr = top_rows[:, x1].astype(np.float32) * scale
    bl = bottom_rows[:, x0].astype(np.float32) * scale
    br = bottom_rows[:, x1].astype(np.float32) * scale
    wx = wx[None, :, None]
    wy = wy[:, None, None]
    top = tl + (tr - tl) * wx
    bottom = bl + (br - bl) * wx
    return top + (bottom - top) * wy


def load_content(img_bytes: bytes, max_dim: int = CONTENT_MAX_DIM) -> np.ndarray:
    """Scale so the long side is max_dim. Returns 1xHxWx3 float32."""
    img = decode_image(img_bytes)
    shape = np.array(img.shape[:2], dtype=np.float32)
    new_h, new_w = (shape * (np.float32(max_dim) / shape.max())).astype(np.int32)
    return resize_bilinear(img, int(new_h), int(new_w))[np.newaxis]


def load_style(img_bytes: bytes, size=STYLE_SIZE) -> np.ndarray:
    """Center-crop to a square, then resize. Returns 1xHxWx3 float32."""
    img = decode_image(img_bytes)
    h, w = img.shape[:2]
    side = min(h, w)
    top, left = max(h - w, 0) // 2, max(w - h, 0) // 2
    return resize_bilinear(img[top:top + side, left:left + side], *size)[np.newaxis]


# ── inference ────────────────────────────────────────────────────────────

def stylize(content_bytes: bytes, style_bytes: bytes) -> np.ndarray:
    """Return the stylized image as an HxWx3 uint8 array."""
    session = get_session()
    content = load_content(content_bytes)
    style = load_style(style_bytes)
    output = session.run(None, {"placeholder": content, "placeholder_1": style})[0]
    return np.array(output[0] * 255, dtype=np.uint8)


def run_inference(content_bytes: bytes, style_bytes: bytes) -> io.BytesIO:
    result = Image.fromarray(stylize(content_bytes, style_bytes))
    output_buffer = io.BytesIO()
    result.save(output_buffer, format="JPEG")
    output_buffer.seek(0)
    return output_buffer


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 4:
        sys.exit("usage: python -m ml_engine.inference CONTENT STYLE OUTPUT")
    with open(sys.argv[1], "rb") as c, open(sys.argv[2], "rb") as s:
        out = run_inference(c.read(), s.read())
    with open(sys.argv[3], "wb") as f:
        f.write(out.read())
    print(f"Saved {sys.argv[3]}")
