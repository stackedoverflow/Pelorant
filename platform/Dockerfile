# The API (`platform`) and the job worker (`worker`): one image, two commands.
# Build from the repository root: docker build -f platform/Dockerfile -t pelorant-platform .
FROM python:3.14.11-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY platform/pyproject.toml platform/
COPY evals/pyproject.toml evals/
RUN uv export --frozen --package pelorant-platform --extra parse --no-dev --no-emit-workspace -o /tmp/locked.txt
# The lock file names the PyTorch wheels for NVIDIA cards, gigabytes nobody here can use.
# Take the same versions built for the CPU, and everything else exactly as locked.
RUN uv venv /opt/venv \
 && grep -E '^(torch|torchvision)==' /tmp/locked.txt | cut -d' ' -f1 > /tmp/torch.txt \
 && uv pip install --python /opt/venv --no-deps --index-url https://download.pytorch.org/whl/cpu -r /tmp/torch.txt \
 && awk '/^[^ #]/ { skip = /^(torch|torchvision|triton|nvidia-[^=]*|cuda-[^=]*)==/ } !skip' /tmp/locked.txt > /tmp/rest.txt \
 && uv pip install --python /opt/venv --no-deps --require-hashes -r /tmp/rest.txt
# The parser's models, at the revisions written in fetch.py. Before the source, so that a code
# change doesn't download them again. Nothing is fetched at run time.
COPY platform/src/pelorant_platform/parse/fetch.py /tmp/fetch.py
RUN HF_HOME=/tmp/hf /opt/venv/bin/python /tmp/fetch.py /opt/parser-models
COPY platform/src platform/src
COPY platform/migrations platform/migrations
COPY evals/src evals/src
RUN uv pip install --python /opt/venv --no-deps -e ./evals -e ./platform

FROM python:3.14.11-slim-trixie
# OpenCV, which the parser loads, needs these two.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0t64 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/venv /opt/venv
COPY --from=build /opt/parser-models /opt/parser-models
COPY --from=build /app /app
COPY contracts /app/contracts
COPY prompts /app/prompts
ENV PATH=/opt/venv/bin:$PATH PELORANT_PARSER_MODELS=/opt/parser-models PELORANT_SECRETS_DIR=/secrets \
    PYTHONDONTWRITEBYTECODE=1
# What `scripts/code-version` printed when this image was built.
ARG PELORANT_CODE_VERSION=unknown
ENV PELORANT_CODE_VERSION=$PELORANT_CODE_VERSION
WORKDIR /app
USER 65532:65532
EXPOSE 8000
CMD ["uvicorn", "--factory", "pelorant_platform.core.app:create_app", "--host", "0.0.0.0", "--port", "8000"]
