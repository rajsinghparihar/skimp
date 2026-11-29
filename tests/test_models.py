"""Unit tests for Finding, Cost, Config models, and detector/report module stubs."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from skimp.detectors import (
    detect_context_snowball,
    detect_model_overkill,
    detect_retry_loops,
    estimate_trace_cost,
)
from skimp.models import (
    Finding,
    ModelPricing,
    ModelTier,
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    SpanCost,
    TraceAnalysis,
    WasteCategory,
)
from skimp.report import render_html_report, render_terminal_report


def test_finding_and_trace_analysis_models() -> None:
    cost = SpanCost(
        span_id="s1",
        model="future-model-v9",
        input_tokens=1000,
        output_tokens=200,
        cached_tokens=0,
        cost_usd=0.012,
        pricing_found=True,
    )
    finding = Finding(
        trace_id="t1",
        category=WasteCategory.RETRY_LOOP,
        severity=Severity.HIGH,
        title="3x sql_query_runner retries",
        description="Tool called 3 consecutive times with 2 failures.",
        span_ids=["s2", "s3", "s4"],
        wasted_tokens=900,
        estimated_savings_usd=0.004,
        monthly_savings_usd=120.0,
        recommendation="Add exponential backoff or query validation before retry.",
    )
    analysis = TraceAnalysis(
        trace_id="t1",
        total_spans=4,
        total_input_tokens=1000,
        total_output_tokens=200,
        total_cost_usd=0.012,
        daily_runs=1000,
        projected_monthly_cost_usd=360.0,
        projected_monthly_savings_usd=120.0,
        span_costs=[cost],
        findings=[finding],
    )

    assert analysis.findings[0].category == WasteCategory.RETRY_LOOP
    assert analysis.span_costs[0].model == "future-model-v9"


def test_model_validation_rejects_negative_metrics() -> None:
    with pytest.raises(ValidationError):
        ModelPricing(input_per_1m=-1.0, output_per_1m=2.0)

    with pytest.raises(ValidationError):
        Finding(
            trace_id="t1",
            category=WasteCategory.MODEL_OVERKILL,
            severity=Severity.MEDIUM,
            title="Overkill",
            description="Too expensive",
            wasted_tokens=-10,
            recommendation="Use mini tier",
        )

    with pytest.raises(ValidationError):
        TraceAnalysis(trace_id="t1", daily_runs=0)


def test_skimp_config_from_toml_and_discover_precedence(tmp_path: Path) -> None:
    home_dir = tmp_path / "home"
    proj_dir = tmp_path / "project"
    (home_dir / ".config" / "skimp").mkdir(parents=True)
    proj_dir.mkdir(parents=True)

    (home_dir / ".config" / "skimp" / "config.toml").write_text(
        """
daily_runs = 500

[models."custom-home-model"]
input_per_1m = 1.0
output_per_1m = 3.0
tier = "standard"

[models."shared-model"]
input_per_1m = 10.0
output_per_1m = 20.0
tier = "frontier"
""",
        encoding="utf-8",
    )

    (proj_dir / "pyproject.toml").write_text(
        """
[project]
name = "demo"

[tool.skimp]
daily_runs = 2000

[tool.skimp.models."shared-model"]
input_per_1m = 5.0
output_per_1m = 15.0
tier = "standard"
""",
        encoding="utf-8",
    )

    (proj_dir / "skimp.toml").write_text(
        """
[models."future-local-model"]
input_per_1m = 0.25
output_per_1m = 0.75
cached_input_per_1m = 0.05
tier = "mini"
provider = "acme"
""",
        encoding="utf-8",
    )

    cfg = SkimpConfig.discover(cwd=proj_dir, home=home_dir)
    assert cfg.daily_runs == 2000
    assert "custom-home-model" in cfg.models
    assert cfg.models["shared-model"].input_per_1m == 5.0
    assert cfg.models["future-local-model"].tier == ModelTier.MINI
    assert cfg.models["future-local-model"].cached_input_per_1m == 0.05


def test_skimp_config_invalid_toml_raises_value_error(tmp_path: Path) -> None:
    bad_toml = tmp_path / "skimp.toml"
    bad_toml.write_text("daily_runs = [unclosed", encoding="utf-8")
    with pytest.raises(ValueError):
        SkimpConfig.from_toml(bad_toml)


def test_detector_and_report_stubs_raise_not_implemented(tmp_path: Path) -> None:
    trace = NormalizedTrace(
        trace_id="t1",
        spans=[NormalizedSpan(trace_id="t1", span_id="s1", name="root")],
    )
    with pytest.raises(NotImplementedError):
        estimate_trace_cost(trace)
    with pytest.raises(NotImplementedError):
        detect_context_snowball(trace)
    with pytest.raises(NotImplementedError):
        detect_retry_loops(trace)
    with pytest.raises(NotImplementedError):
        detect_model_overkill(trace)
    with pytest.raises(NotImplementedError):
        render_terminal_report([])
    with pytest.raises(NotImplementedError):
        render_html_report([], tmp_path / "report.html")
