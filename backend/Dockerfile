FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Cap glibc malloc arenas so memory freed after each job is reused instead of
# accumulating per thread (otherwise RSS creeps up job after job).
ENV MALLOC_ARENA_MAX=2

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Fetch + checksum the ONNX model in its own layer so code changes don't
# re-download it. Override NST_MODEL_URL / NST_MODEL_SHA256 for a custom copy.
ARG NST_MODEL_URL=
ARG NST_MODEL_SHA256=
COPY ml_engine/download_model.py ml_engine/download_model.py
RUN NST_MODEL_URL="$NST_MODEL_URL" NST_MODEL_SHA256="$NST_MODEL_SHA256" python ml_engine/download_model.py

COPY . .
