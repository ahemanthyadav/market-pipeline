# Multi-stage native Rust build for all pure-DB Pi CronJobs (~29 MB runtime image
# vs 970 MB Python data image, sharing one tiny debian:bookworm-slim base).
# Binaries: ml3-volatility, stock-screener, prediction-tracker.
# Build on TX2 (arm64) or workstation (amd64):
#   docker build -t local/marketdata-rust:v1 rust/marketdata-rust
FROM rust:1-slim AS builder
WORKDIR /build
COPY Cargo.toml ./
COPY src ./src
RUN cargo test --release && cargo build --release

FROM debian:bookworm-slim
RUN useradd -m -u 1000 app
USER 1000
WORKDIR /app
COPY --from=builder /build/target/release/ml3-volatility /usr/local/bin/ml3-volatility
COPY --from=builder /build/target/release/stock-screener /usr/local/bin/stock-screener
COPY --from=builder /build/target/release/prediction-tracker /usr/local/bin/prediction-tracker
ENTRYPOINT ["stock-screener"]
