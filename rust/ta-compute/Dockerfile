# Multi-stage native Rust build for ta-compute (~25 MB runtime image vs 970 MB data image).
# Build on TX2 (arm64) or workstation (amd64):
#   docker build -t local/ta-compute-rust:v1 rust/ta-compute
FROM rust:1-slim AS builder
WORKDIR /build
COPY Cargo.toml ./
COPY src ./src
RUN cargo test --release && cargo build --release

FROM debian:bookworm-slim
RUN useradd -m -u 1000 app
USER 1000
WORKDIR /app
COPY --from=builder /build/target/release/ta-compute /usr/local/bin/ta-compute
ENTRYPOINT ["ta-compute"]
