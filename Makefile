.PHONY: help all test typecheck lint format fmt-check fix

default: help

UV ?= uv

help:
	@echo "Targets:"
	@echo "  make all       - run test + typecheck (+ lint/format if ruff is installed)"
	@echo "  make test      - run pytest (via uv)"
	@echo "  make typecheck - run mypy (via uv; requires dev dep: mypy)"
	@echo "  make lint      - run ruff check (via uv; requires dev dep: ruff)"
	@echo "  make format    - run ruff format (via uv; requires dev dep: ruff)"
	@echo "  make fmt-check - check formatting (ruff format --check)"
	@echo "  make fix       - apply auto-fixes (ruff check --fix)"

all:
	$(UV) run pytest
	$(UV) run mypy app tests
	@set -e; \
	if $(UV) run ruff --version >/dev/null 2>&1; then \
		$(UV) run ruff check app tests; \
		$(UV) run ruff format --check app tests; \
	else \
		echo "ruff not installed; skipping lint/format (run: uv add --dev ruff)"; \
	fi

test:
	$(UV) run pytest

typecheck:
	$(UV) run mypy app tests

lint:
	$(UV) run ruff check app tests

format:
	$(UV) run ruff format app tests

fmt-check:
	$(UV) run ruff format --check app tests

fix:
	$(UV) run ruff check --fix app tests

generate-assets:
	$(UV) run jq ".[]|map(.generate_command)|.[]" configs/assets.json -r | xargs -I@ bash -c @
