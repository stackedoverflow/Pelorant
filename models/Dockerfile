# Build from the repository root: docker build -f models/Dockerfile -t pelorant-models .
# No rust:1.101.0 image was published when this was written, so rustup installs the pinned toolchain.
FROM rust:1.100.1-slim-trixie AS build
WORKDIR /src
COPY rust-toolchain.toml ./
RUN rustup toolchain install 1.101.0 --profile minimal
COPY . .
RUN cargo build --release --locked -p pelorant-models

FROM gcr.io/distroless/cc-debian13:nonroot
COPY --from=build /src/target/release/pelorant-models /usr/local/bin/pelorant-models
COPY config/models.toml /etc/pelorant/models.toml
ENV PELORANT_MODELS_CONFIG=/etc/pelorant/models.toml
USER nonroot
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=5s CMD ["/usr/local/bin/pelorant-models", "healthcheck"]
ENTRYPOINT ["/usr/local/bin/pelorant-models"]
