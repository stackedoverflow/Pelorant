# Build from the repository root: docker build -f gateway/Dockerfile -t pelorant-gateway .
# No rust:1.101.0 image was published when this was written, so rustup installs the pinned toolchain.
FROM rust:1.100.1-slim-trixie AS build
WORKDIR /src
COPY rust-toolchain.toml ./
RUN rustup toolchain install 1.101.0 --profile minimal
COPY . .
RUN cargo build --release --locked -p pelorant-gateway

FROM gcr.io/distroless/cc-debian13:nonroot
COPY --from=build /src/target/release/pelorant-gateway /usr/local/bin/pelorant-gateway
USER nonroot
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s CMD ["/usr/local/bin/pelorant-gateway", "healthcheck"]
ENTRYPOINT ["/usr/local/bin/pelorant-gateway"]
