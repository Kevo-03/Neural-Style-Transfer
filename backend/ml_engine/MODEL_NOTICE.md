# Style transfer model: attribution and license

The file `nst_magenta_v1_256.onnx` (downloaded into `ml_engine/models/` and
published as a GitHub Release asset) is a **modified version** of:

- **Model:** `arbitrary-image-stylization-v1-256`, version 2
- **Authors:** Google / [Magenta](https://magenta.tensorflow.org/)
- **Source:** https://tfhub.dev/google/magenta/arbitrary-image-stylization-v1-256/2
  (now hosted at https://www.kaggle.com/models/google/arbitrary-image-stylization-v1)
- **License:** Apache License 2.0. The full text is in [`MODEL_LICENSE`](MODEL_LICENSE).

## Changes made

The original TensorFlow SavedModel was converted to ONNX format (opset 17)
with [tf2onnx](https://github.com/onnx/tensorflow-onnx), using
[`convert_to_onnx.py`](convert_to_onnx.py). The network architecture and the
trained weights were not changed. Outputs match the original model to within
1/255 per pixel.

This project is not affiliated with or endorsed by Google or the Magenta team.
The application code in this repository is MIT-licensed. The model file stays
under Apache 2.0.

## Citation

Golnaz Ghiasi, Honglak Lee, Manjunath Kudlur, Vincent Dumoulin, Jonathon Shlens.
*Exploring the structure of a real-time, arbitrary neural artistic stylization network.*
Proceedings of the British Machine Vision Conference (BMVC), 2017.
