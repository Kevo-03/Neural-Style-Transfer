"""One-time conversion of the Magenta style-transfer model to ONNX.

The app itself never needs TensorFlow — it runs the .onnx file with ONNX
Runtime. This script exists so anyone can reproduce that file from the
original Google/Magenta release instead of trusting a prebuilt binary.

Usage (in a separate, throwaway virtualenv):
    pip install -r ml_engine/requirements-convert.txt
    python ml_engine/convert_to_onnx.py
"""
import argparse
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

# Apache 2.0 — see ml_engine/MODEL_NOTICE.md
SOURCE_URL = (
    "https://tfhub.dev/google/magenta/arbitrary-image-stylization-v1-256/2"
    "?tf-hub-format=compressed"
)
DEFAULT_OUT = Path(__file__).parent / "models" / "nst_magenta_v1_256.onnx"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--opset", type=int, default=17)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        print(f"Downloading SavedModel from {SOURCE_URL} ...")
        with urllib.request.urlopen(SOURCE_URL) as resp:
            archive = resp.read()
        saved_model_dir = Path(tmp) / "saved_model"
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(saved_model_dir, filter="data")

        args.output.parent.mkdir(parents=True, exist_ok=True)
        print("Converting to ONNX ...")
        subprocess.run(
            [
                sys.executable, "-m", "tf2onnx.convert",
                "--saved-model", str(saved_model_dir),
                "--signature_def", "serving_default",
                "--opset", str(args.opset),
                "--output", str(args.output),
            ],
            check=True,
        )

    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"\nWrote {args.output} ({args.output.stat().st_size / 1e6:.1f} MB)")
    print(f"sha256: {digest}")


if __name__ == "__main__":
    main()
