# Hilda the Séance Oracle — Hugging Face Spaces (Docker SDK) image.
# Serves frontend/ + assets/ + voices/ through FastAPI on $PORT (7860 by default).
#
#   docker build -t hilda .
#   docker run --rm -p 7860:7860 hilda                    # CPU: Pocket TTS voice, text/click input
#   docker run --rm --gpus all -p 7860:7860 hilda         # NVIDIA: + kyutai/stt-1b-en_fr voice input
#   docker run --rm -p 7860:7860 -e ORACLE_MOCK_AUDIO=1 hilda   # fully deterministic, non-AI
#
# On a CPU-only Space, set the Space variable TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
# (Spaces pass variables as build args) for a much smaller image.

FROM python:3.12-slim

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cu128

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=7860

# Spaces run containers as UID 1000.
RUN useradd -m -u 1000 user

# Dependencies first (layer cache). torch is pinned to moshi's supported range.
RUN pip install "torch>=2.5,<2.10" --index-url ${TORCH_INDEX_URL} \
 && pip install \
      "fastapi>=0.110" "uvicorn[standard]>=0.29" "pydantic>=2.6" "numpy>=2.0,<2.3" \
      "moshi==0.2.13" "pocket-tts>=4.0.1,<5" "sentencepiece>=0.2.1,<0.3" \
      "safetensors>=0.4,<0.8" "huggingface_hub>=0.24,<1.0"

USER user
# NO_TORCH_COMPILE: torch.compile needs a C compiler that python:slim lacks, so moshi runs eagerly
# (CUDA graphs still on): the same configuration as the tested local Windows setup.
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    NO_TORCH_COMPILE=1

WORKDIR /home/user/app

COPY --chown=user pyproject.toml README.md SPEC.md ./
COPY --chown=user backend ./backend
COPY --chown=user frontend ./frontend
COPY --chown=user assets ./assets
COPY --chown=user voices ./voices

EXPOSE 7860

# main.py reads $PORT (default 7860) and binds 0.0.0.0.
CMD ["python", "-m", "backend.main", "--host", "0.0.0.0"]
