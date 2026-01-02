.PHONY: help test lint format fmt-check fix

default: help

UV ?= uv

help:
	@echo "Targets:"
	@echo "  make test      - run pytest (via uv)"
	@echo "  make lint      - run ruff check (via uv; requires dev dep: ruff)"
	@echo "  make format    - run ruff format (via uv; requires dev dep: ruff)"
	@echo "  make fmt-check - check formatting (ruff format --check)"
	@echo "  make fix       - apply auto-fixes (ruff check --fix)"

test:
	$(UV) run pytest

lint:
	$(UV) run ruff check .

format:
	$(UV) run ruff format .

fmt-check:
	$(UV) run ruff format --check .

fix:
	$(UV) run ruff check --fix .
