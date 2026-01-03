from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationBudget:
    max_total_image_bytes: int = 25_000_000
    max_output_tokens: int | None = None
    timeout_s: float | None = None


@dataclass(frozen=True)
class GenerationInstrumentation:
    trace_id: str | None = None


@dataclass(frozen=True)
class GenerationControlsBundle:
    budget: GenerationBudget = GenerationBudget()
    instrumentation: GenerationInstrumentation = GenerationInstrumentation()
