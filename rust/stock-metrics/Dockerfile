# Multi-stage native Rust build for stock-metrics (~28 MB runtime image vs 970 MB data image).
# Build on TX2 (arm64) or workstation (amd64):
#   docker build -t local/stock-metrics-rust:v1 rust/stock-metrics
FROM rust:1-slim AS builder
WORKDIR /build
COPY Cargo.toml ./
COPY src ./src
RUN cargo test --release && cargo build --release

FROM debian:bookworm-slim
RUN useradd -m -u 1000 app
USER 1000
WORKDIR /app
COPY --from=builder /build/target/release/stock-metrics /usr/local/bin/stock-metrics
ENTRYPOINT ["stock-metrics"]
