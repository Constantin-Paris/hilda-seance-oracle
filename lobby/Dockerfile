# Hilda's lobby: free CPU Space that wakes the GPU copies of the game and sends players to the first one ready.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PORT=7860
RUN useradd -m -u 1000 user
RUN pip install "fastapi>=0.110" "uvicorn[standard]>=0.29" "requests>=2.31" "huggingface_hub>=0.24,<1.0"

USER user
WORKDIR /home/user/app
COPY --chown=user app.py ./
COPY --chown=user static ./static

EXPOSE 7860
CMD ["python", "app.py"]
