# Build from the repository root: docker build -f models/Dockerfile -t assay-models .
# No rust:1.101.0 image was published when this was written, so rustup installs the pinned toolchain.
FROM rust:1.100.1-slim-trixie AS build
WORKDIR /src
COPY rust-toolchain.toml ./
RUN rustup toolchain install 1.101.0 --profile minimal
COPY . .
RUN cargo build --release --locked -p assay-models

FROM gcr.io/distroless/cc-debian13:nonroot
COPY --from=build /src/target/release/assay-models /usr/local/bin/assay-models
COPY config/models.toml /etc/assay/models.toml
ENV ASSAY_MODELS_CONFIG=/etc/assay/models.toml
USER nonroot
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=5s CMD ["/usr/local/bin/assay-models", "healthcheck"]
ENTRYPOINT ["/usr/local/bin/assay-models"]
