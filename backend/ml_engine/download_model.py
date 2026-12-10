"""Download the ONNX style-transfer model and verify its checksum.

    python ml_engine/download_model.py

Skips the download if a valid file is already present. Override the source
with NST_MODEL_URL / NST_MODEL_SHA256 (e.g. for a fork hosting its own copy),
or point NST_MODEL_PATH at a file you converted yourself.
"""
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

# `or` (not a .get default) so an empty variable, e.g. an unset Docker
# build arg, falls back to the official release.
MODEL_URL = os.environ.get("NST_MODEL_URL") or (
    "https://github.com/Kevo-03/Neural-Style-Transfer/releases/download/model-v1/nst_magenta_v1_256.onnx"
)
MODEL_SHA256 = os.environ.get("NST_MODEL_SHA256") or (
    "7fa2e152f86a2221822c62b5324f48a4b56b3013faa561fac72c49197b0e4ecd"
)
MODEL_PATH = Path(os.environ.get("NST_MODEL_PATH", Path(__file__).parent / "models" / "nst_magenta_v1_256.onnx"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    if MODEL_PATH.is_file() and sha256(MODEL_PATH) == MODEL_SHA256:
        print(f"Model already present: {MODEL_PATH}")
        return 0

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".part")
    print(f"Downloading {MODEL_URL}\n  -> {MODEL_PATH}")
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp)
        actual = sha256(tmp)
        if actual != MODEL_SHA256:
            print(f"Checksum mismatch!\n  expected {MODEL_SHA256}\n  got      {actual}", file=sys.stderr)
            return 1
        tmp.replace(MODEL_PATH)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"Done ({MODEL_PATH.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
