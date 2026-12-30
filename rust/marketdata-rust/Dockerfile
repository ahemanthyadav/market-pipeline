# Multi-stage native Rust build for all 5 pure-DB Pi CronJobs (~30 MB runtime image
# vs 970 MB Python data image, sharing one tiny debian:bookworm-slim base).
# Binaries: ta-compute, stock-metrics, ml3-volatility, stock-screener, prediction-tracker.
# Build on TX2 (arm64) or workstation (amd64):
#   docker build -t local/marketdata-rust:v3 rust/marketdata-rust
FROM rust:1-slim AS builder
WORKDIR /build
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo test --release --locked && cargo build --release --locked

FROM debian:bookworm-slim
RUN useradd -m -u 1000 app
USER 1000
WORKDIR /app
COPY --from=builder /build/target/release/ta-compute /usr/local/bin/ta-compute
COPY --from=builder /build/target/release/stock-metrics /usr/local/bin/stock-metrics
COPY --from=builder /build/target/release/ml3-volatility /usr/local/bin/ml3-volatility
COPY --from=builder /build/target/release/stock-screener /usr/local/bin/stock-screener
COPY --from=builder /build/target/release/prediction-tracker /usr/local/bin/prediction-tracker
ENTRYPOINT ["stock-screener"]
