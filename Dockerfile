# syntax=docker/dockerfile:1
# kinsight em contêiner (GPU NVIDIA). Montar: docker/construir.sh   Subir: docker compose up -d
# Base Ubuntu 24.04, a mesma da máquina de trabalho: ffmpeg/tesseract/poppler nas mesmas versões, para a
# proveniência gravada nos casos não mudar só por trocar de nativo para contêiner.

# ─── 1. interface web ─────────────────────────────────────────────────────────
FROM node:24-bookworm-slim AS web
# CAs da rede da instituição (inspeção HTTPS), copiadas do host pelo construir.sh; sem elas, a pasta só tem o LEIAME
COPY docker/ca/ /ca/
ENV NODE_EXTRA_CA_CERTS=/ca/organizacao.crt
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build   # sai em /src/src/kinsight/api/static e /src/src/kinsight/export/portatil/web

# ─── 2. programa ──────────────────────────────────────────────────────────────
FROM ubuntu:24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg tesseract-ocr tesseract-ocr-por poppler-utils ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*
# CAs da rede da instituição no repositório do sistema, e todo cliente HTTPS usando esse repositório: o uv (que
# baixa o Python), o httpx (Azure, Ollama remoto) e o requests (modelos do Hugging Face) não usam o do sistema
# por padrão. Sem a CA, a Azure falhava com "invalid peer certificate: UnknownIssuer" atrás do FortiGate.
COPY docker/ca/ /usr/local/share/ca-certificates/organizacao/
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    UV_NATIVE_TLS=1

# Python 3.11 (o Ubuntu 24.04 traz o 3.12; o ambiente de trabalho é 3.11) instalado pelo uv.
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_NO_CACHE=1
RUN uv venv --python 3.11 /opt/venv
ENV PATH=/opt/venv/bin:$PATH VIRTUAL_ENV=/opt/venv

# Dependências antes do código: mudar o código não refaz esta camada (a de vários GB).
COPY docker/requirements.txt /tmp/requirements.txt
RUN uv pip install --no-deps -r /tmp/requirements.txt \
    # o ctranslate2 (Whisper) é do CUDA 12; o torch e o onnxruntime-gpu trazem o 13
    && uv pip install --no-deps nvidia-cublas-cu12==12.9.1.4 nvidia-cuda-runtime-cu12==12.9.79

ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.11/site-packages/nvidia/cublas/lib:/opt/venv/lib/python3.11/site-packages/nvidia/cuda_runtime/lib:/opt/venv/lib/python3.11/site-packages/nvidia/cudnn/lib:/opt/venv/lib/python3.11/site-packages/nvidia/cu13/lib

COPY pyproject.toml README.md LICENSE /src/
COPY src/ /src/src/
COPY --from=web /src/src/kinsight/api/static /src/src/kinsight/api/static
COPY --from=web /src/src/kinsight/export/portatil/web /src/src/kinsight/export/portatil/web
RUN uv pip install --no-deps /src && rm -rf /src

# Sem git no contêiner: o commit vem do construir.sh e vai para relatórios, manifestos e o ?v= dos estáticos.
ARG KINSIGHT_COMMIT=""
ENV KINSIGHT_COMMIT=$KINSIGHT_COMMIT \
    HOME=/tmp/kinsight \
    MPLCONFIGDIR=/tmp/kinsight/matplotlib \
    PYTHONUNBUFFERED=1 \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,video

ENTRYPOINT ["kinsight"]
CMD ["servir"]
