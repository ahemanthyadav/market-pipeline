# STT service — faster-whisper HTTP server for Orin Nano (GPU CUDA float16)
# Build ON orin1 (arm64, JetPack 7 / CUDA 13), no registry (ADR 0004):
#   sudo docker build -t local/stt-service:v5 .
#   sudo docker save local/stt-service:v5 | sudo k3s ctr -n k8s.io images import -
FROM python:3.12-slim

WORKDIR /app

# CUDA libraries are mounted from the host by the NVIDIA container runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    ca-certificates \
    build-essential \
    cmake \
    git \
    libssl-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python packages (ctranslate2 NOT included — built from source with CUDA below).
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Build ctranslate2 from source with CUDA support — PyPI wheel for aarch64 is CPU-only.
RUN git clone --depth 1 -b v4.9.0 https://github.com/OpenTranslateAI/ctranslate2.git /tmp/ctranslate2 && \
    cd /tmp/ctranslate2 && \
    mkdir build && cd build && \
    cmake .. -DCT2_CUDA=ON -DCUDA_ARCH_NAMES=87 -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local && \
    make -j$(nproc) && make install && \
    cd / && rm -rf /tmp/ctranslate2

COPY stt_server.py .

EXPOSE 8000

# Health is checked by the kubelet probes in the Deployment (no curl in this image).
CMD ["python3", "stt_server.py"]
