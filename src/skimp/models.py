"""Pydantic data models for normalized OpenTelemetry/MLflow spans, findings, and config."""

from __future__ import annotations

import tomllib
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class TraceParseError(ValueError):
    """Raised when a trace file or payload cannot be parsed into normalized spans."""


class SpanStatus(StrEnum):
    """Normalized OpenTelemetry span status."""

    OK = "OK"
    ERROR = "ERROR"
    UNSET = "UNSET"


class NormalizedSpan(BaseModel):
    """Privacy-first normalized representation of an AI agent telemetry span."""

    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    name: str
    start_time_ns: int | None = None
    end_time_ns: int | None = None
    duration_ms: float | None = None
    status: SpanStatus = SpanStatus.UNSET
    status_message: str | None = None

    provider: str | None = None
    operation: str | None = None
    model: str | None = None
    tool_name: str | None = None
    service_name: str | None = None

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)

    has_prompt_content: bool = False
    attributes: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _compute_duration_ms(self) -> NormalizedSpan:
        if (
            self.duration_ms is None
            and self.start_time_ns is not None
            and self.end_time_ns is not None
            and self.end_time_ns >= self.start_time_ns
        ):
            self.duration_ms = (self.end_time_ns - self.start_time_ns) / 1_000_000.0
        return self


class SpanNode(BaseModel):
    """Recursive tree node wrapping a normalized span and its child spans."""

    span: NormalizedSpan
    children: list[SpanNode] = Field(default_factory=list)


class NormalizedTrace(BaseModel):
    """A collection of normalized spans belonging to a single trace_id."""

    trace_id: str
    source_format: Literal["otlp", "otel_flat", "mlflow", "unknown"] = "unknown"
    spans: list[NormalizedSpan] = Field(default_factory=list)

    def span_by_id(self, span_id: str) -> NormalizedSpan | None:
        """Return the first span matching `span_id`, or None."""
        for span in self.spans:
            if span.span_id == span_id:
                return span
        return None

    def children_of(self, span_id: str | None) -> list[NormalizedSpan]:
        """Return spans whose parent_span_id matches `span_id`."""
        return [span for span in self.spans if span.parent_span_id == span_id]

    def root_spans(self) -> list[NormalizedSpan]:
        """Return spans with no parent or whose parent is not present in this trace."""
        known_ids = {span.span_id for span in self.spans}
        return [
            span
            for span in self.spans
            if not span.parent_span_id or span.parent_span_id not in known_ids
        ]

    def to_tree(self) -> list[SpanNode]:
        """Build a parent-child span tree, guarding against orphans and cyclic parent IDs."""
        known_ids = {span.span_id for span in self.spans}
        children_indices: dict[str, list[int]] = {}
        root_indices: list[int] = []

        for idx, span in enumerate(self.spans):
            parent_id = span.parent_span_id
            if not parent_id or parent_id not in known_ids or parent_id == span.span_id:
                root_indices.append(idx)
            else:
                children_indices.setdefault(parent_id, []).append(idx)

        visited: set[int] = set()

        def build_node(idx: int) -> SpanNode:
            visited.add(idx)
            span = self.spans[idx]
            child_nodes = [
                build_node(child_idx)
                for child_idx in children_indices.get(span.span_id, ())
                if child_idx not in visited
            ]
            return SpanNode(span=span, children=child_nodes)

        roots = [build_node(idx) for idx in root_indices if idx not in visited]
        # Promote earliest unvisited span when spans form a disconnected cycle (e.g. A -> B -> A)
        for idx in range(len(self.spans)):
            if idx not in visited:
                roots.append(build_node(idx))
        return roots


class Severity(StrEnum):
    """Severity level for detected token waste findings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class WasteCategory(StrEnum):
    """Supported structural token-waste categories."""

    CONTEXT_SNOWBALL = "context_snowball"
    RETRY_LOOP = "retry_loop"
    MODEL_OVERKILL = "model_overkill"
    PROMPT_CACHE_MISS = "prompt_cache_miss"


class ModelTier(StrEnum):
    """Coarse capability/cost tier for model classification."""

    FRONTIER = "frontier"
    STANDARD = "standard"
    MINI = "mini"
    OPEN = "open"


class ModelPricing(BaseModel):
    """Per-1M token USD pricing configuration for a model ID or pattern."""

    input_per_1m: float = Field(ge=0.0)
    output_per_1m: float = Field(ge=0.0)
    cached_input_per_1m: float | None = Field(default=None, ge=0.0)
    tier: ModelTier = ModelTier.STANDARD
    provider: str | None = None


class SkimpConfig(BaseModel):
    """User-configurable runtime and model-pricing settings loaded from TOML."""

    daily_runs: int = Field(default=1000, ge=1)
    models: dict[str, ModelPricing] = Field(default_factory=dict)

    @classmethod
    def from_toml(cls, path: Path | str) -> SkimpConfig:
        """Load configuration from a `skimp.toml` or `pyproject.toml` (`[tool.skimp]`)."""
        file_path = Path(path)
        raw_bytes = file_path.read_bytes()
        try:
            data = tomllib.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f"Invalid TOML in '{file_path}': {exc}") from exc

        if file_path.name == "pyproject.toml":
            tool_section = data.get("tool", {})
            if not isinstance(tool_section, dict):
                return cls()
            skimp_section = tool_section.get("skimp", {})
            if not isinstance(skimp_section, dict):
                raise ValueError(f"Expected [tool.skimp] table in '{file_path}'.")
            return cls.model_validate(skimp_section)

        return cls.model_validate(data)

    @classmethod
    def discover(cls, cwd: Path | None = None, home: Path | None = None) -> SkimpConfig:
        """Discover and merge config from user home and project directory TOML files."""
        work_dir = cwd or Path.cwd()
        home_dir = home or Path.home()
        candidates = [
            home_dir / ".config" / "skimp" / "config.toml",
            work_dir / "pyproject.toml",
            work_dir / "skimp.toml",
        ]

        merged_daily_runs: int | None = None
        merged_models: dict[str, ModelPricing] = {}

        for candidate in candidates:
            if not candidate.is_file():
                continue
            loaded = cls.from_toml(candidate)
            if "daily_runs" in loaded.model_fields_set:
                merged_daily_runs = loaded.daily_runs
            merged_models.update(loaded.models)

        kwargs: dict[str, Any] = {"models": merged_models}
        if merged_daily_runs is not None:
            kwargs["daily_runs"] = merged_daily_runs
        return cls(**kwargs)


class SpanCost(BaseModel):
    """Per-span token and cost breakdown."""

    span_id: str
    model: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    pricing_found: bool = False


class Finding(BaseModel):
    """Prescriptive structural token-waste finding produced by a detector."""

    trace_id: str
    category: WasteCategory
    severity: Severity
    title: str
    description: str
    span_ids: list[str] = Field(default_factory=list)
    wasted_tokens: int = Field(default=0, ge=0)
    estimated_savings_usd: float = Field(default=0.0, ge=0.0)
    monthly_savings_usd: float = Field(default=0.0, ge=0.0)
    recommendation: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class TraceAnalysis(BaseModel):
    """Aggregated cost and waste analysis results for a single trace."""

    trace_id: str
    total_spans: int = Field(default=0, ge=0)
    total_input_tokens: int = Field(default=0, ge=0)
    total_output_tokens: int = Field(default=0, ge=0)
    total_cached_tokens: int = Field(default=0, ge=0)
    total_cost_usd: float = Field(default=0.0, ge=0.0)
    daily_runs: int = Field(default=1000, ge=1)
    projected_monthly_cost_usd: float = Field(default=0.0, ge=0.0)
    projected_monthly_savings_usd: float = Field(default=0.0, ge=0.0)
    span_costs: list[SpanCost] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
