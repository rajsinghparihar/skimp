"""Structural token-waste detectors and cost estimator for normalized traces."""

from skimp.detectors.context_snowball import detect_context_snowball
from skimp.detectors.cost_estimator import (
    DEFAULT_MODEL_PRICING,
    estimate_span_cost,
    estimate_trace_cost,
    project_monthly_cost,
    resolve_model_pricing,
)
from skimp.detectors.model_overkill import detect_model_overkill
from skimp.detectors.retry_loops import detect_retry_loops

__all__ = [
    "DEFAULT_MODEL_PRICING",
    "detect_context_snowball",
    "detect_model_overkill",
    "detect_retry_loops",
    "estimate_span_cost",
    "estimate_trace_cost",
    "project_monthly_cost",
    "resolve_model_pricing",
]
