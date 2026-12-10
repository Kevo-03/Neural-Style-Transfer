# Engine test fixtures

- `content.jpg`, `style.jpg`: the demo images from `frontend/public/`.
- `style.png`, `content.webp`: the same images re-encoded, to cover the non-JPEG decode paths.
- `expected_*.png`: outputs of the **previous TensorFlow engine** (TF 2.20 + TF Hub
  `magenta/arbitrary-image-stylization-v1-256/2`) for those inputs, saved losslessly
  before the switch to ONNX Runtime. `tests/test_inference.py` requires the ONNX
  engine to reproduce them to within 1/255 per pixel.
