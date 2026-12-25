# Dedicated amd64 OpenBB SDK image for minipc-pinned CronJobs.
# Isolated from local/marketdata-data (arm64, 905 MB Pis) because OpenBB SDK
# peaks at ~850 MB–1 GB RSS. Pre-runs `openbb-build` at build time so
# containers do not rebuild the static package on every CronJob start.
#
# Build natively on amd64 (Admin WS or minipc; no registry, imagePullPolicy: Never):
#   docker build -t local/marketdata-openbb:v1 <staging-ctx>
#   docker save local/marketdata-openbb:v1 | gzip > marketdata-openbb-v1.tar.gz
#   ssh minipc 'sudo k3s ctr -n k8s.io images import -' < marketdata-openbb-v1.tar.gz
FROM python:3.12-slim
WORKDIR /app

COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock \
    && openbb-build \
    && useradd -m -u 1000 app \
    && mkdir -p /home/app/.openbb_platform \
    && chown -R app:app /home/app /app

COPY mdjob.py \
     cftc-fetcher.py \
     bls-fetcher.py \
     ustreasury-fetcher.py \
     jodi-fetcher.py \
     usda-fetcher.py \
     deribit-fetcher.py \
     tmx-fetcher.py \
     finra-fetcher.py \
     uscongress-fetcher.py ./

ENV HOME=/home/app \
    OPENBB_AUTO_BUILD=false \
    PYTHONUNBUFFERED=1

USER 1000
CMD ["python", "cftc-fetcher.py"]
