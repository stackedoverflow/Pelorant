# Works with the make 3.81 that ships with macOS.
SHELL := /bin/bash
export PATH := $(shell brew --prefix rustup 2>/dev/null)/bin:$(PATH)
ARCH := $(shell uname -m)
ifeq ($(ARCH),x86_64)
export RERANK_IMAGE_TAG := cpu-1.10.1
endif
PKG ?= all
export PELORANT_UID := $(shell id -u)
# Built into the platform's image. `changed` when there are uncommitted changes, which matches nothing.
export PELORANT_CODE_VERSION := $(shell scripts/code-version)

.PHONY: python-packages fixtures fixtures-check help dev down test test-python test-rust test-web lint lint-python lint-rust lint-web lint-boundaries reset stack-check evidence golden

help: ## Show this list
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

.data/rerank-model: scripts/fetch_reranker.py
	uv run python scripts/fetch_reranker.py $@ && touch $@

dev: .data/rerank-model ## Start everything and wait until it is ready
	@mkdir -p .data/secrets .spend && chmod 700 .data .spend
	docker compose up -d --wait
	uv run pelorant-platform migrate

down: ## Stop everything and keep all data
	docker compose down

test: test-python test-rust test-web ## Run every test

# The document parser is an extra, because only the platform's image needs it.
python-packages:
	@uv sync -q --all-packages --all-extras

.data/parser-models: platform/src/pelorant_platform/parse/fetch.py
	uv run python -m pelorant_platform.parse.fetch $@ && touch $@

test-python: python-packages .data/parser-models
	uv run pytest

test-rust:
	@if [ -f Cargo.toml ]; then cargo test --workspace -j 6; else echo "No Rust code yet"; fi

test-web:
	@if [ -f web/package.json ]; then cd web && npm test; else echo "No web code yet"; fi

lint: lint-boundaries lint-python lint-rust lint-web ## Run every lint and type check

lint-boundaries:
	uv run python scripts/check_boundaries.py

lint-python: python-packages
	uv run ruff check . && uv run ruff format --check . && uv run mypy evals platform

lint-rust:
	@if [ -f Cargo.toml ]; then cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings; else echo "No Rust code yet"; fi

lint-web:
	@if [ -f web/package.json ]; then cd web && npm run lint; else echo "No web code yet"; fi

fixtures: ## Build the fictional PDFs and their gold files
	uv run --project fixtures/tools render

fixtures-check: ## Check every fictional document and question
	uv run --project fixtures/tools check

golden: ## Rebuild the contract test vectors
	uv run python contracts/golden/generate.py
	uv run --with mpmath==1.3.0 python contracts/golden/generate_gate.py contracts/golden/gate.json

stack-check: ## Fail if a pinned component is archived, withdrawn or deprecated
	uv run python scripts/stack_check.py

evidence: ## Run a package's checks and save their real output (PKG=name)
	scripts/evidence $(PKG)

reset: ## Delete local databases and files. Asks first. Keeps the spending record
	@read -p "Delete all local Pelorant databases and uploaded files? Type yes: " a && [ "$$a" = yes ]
	docker compose down --volumes
	rm -rf .data
	@echo "Done. The spending record in .spend/ was kept."
