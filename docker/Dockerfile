FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace

# System deps:
# - ffmpeg: video rendering
# - poppler-utils: pdf2image backend (pdftoppm/pdftocairo)
# - TeX Live + latexmk: Beamer/LuaLaTeX + TikZ + Japanese
# - fonts-noto-cjk: Japanese font fallback
RUN apt-get update && apt-get install -y --no-install-recommends \
  ca-certificates \
  curl \
  ffmpeg \
  poppler-utils \
  ghostscript \
  latexmk \
  texlive-luatex \
  texlive-latex-recommended \
  texlive-latex-extra \
  texlive-pictures \
  texlive-lang-japanese \
  fonts-noto-cjk \
  && rm -rf /var/lib/apt/lists/*

# NOTE: The installer no longer supports `--install-dir`; keep this comment for future cleanup.
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
  && for p in /root/.local/bin/uv /root/.cargo/bin/uv /usr/local/bin/uv; do \
    if [ -x "$p" ]; then install -m 0755 "$p" /usr/local/bin/uv; break; fi; \
  done \
  && for p in /root/.local/bin/uvx /root/.cargo/bin/uvx /usr/local/bin/uvx; do \
    if [ -x "$p" ]; then install -m 0755 "$p" /usr/local/bin/uvx; break; fi; \
  done

COPY pyproject.toml /workspace/pyproject.toml
# Dependencies are installed at container startup via `uv sync` (see docker-compose.yml).
# The venv lives at `/workspace/_cache/venv` (set via `UV_PROJECT_ENVIRONMENT`).

EXPOSE 8000

# NOTE: Source is bind-mounted from the workspace via docker compose, so we do not copy it into the image.
# (Kept as a comment for future cleanup; only enable if we intentionally want a standalone image.)
# COPY app /workspace/app
