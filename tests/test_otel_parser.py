"""Unit tests for OTel JSON and MLflow trace parser and normalizer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skimp.models import SpanStatus, TraceParseError
from skimp.parsers.otel import parse_trace_file, parse_trace_payload


def test_parse_standard_otlp_json_with_hierarchy_and_typed_attributes() -> None:
    payload = {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "trace-abc",
                                "spanId": "span-root",
                                "parentSpanId": "",
                                "name": "agent.run",
                                "startTimeUnixNano": "1700000000000000000",
                                "endTimeUnixNano": "1700000001500000000",
                                "status": {"code": 1},
                                "attributes": [
                                    {
                                        "key": "gen_ai.operation.name",
                                        "value": {"stringValue": "invoke_agent"},
                                    },
                                    {
                                        "key": "gen_ai.provider.name",
                                        "value": {"stringValue": "Anthropic"},
                                    },
                                ],
                            },
                            {
                                "traceId": "trace-abc",
                                "spanId": "span-child",
                                "parentSpanId": "span-root",
                                "name": "llm.call",
                                "startTimeUnixNano": 1700000000100000000,
                                "endTimeUnixNano": 1700000000600000000,
                                "status": {"code": 2, "message": "Rate limit exceeded"},
                                "attributes": [
                                    {
                                        "key": "gen_ai.operation.name",
                                        "value": {"stringValue": "chat"},
                                    },
                                    {
                                        "key": "gen_ai.request.model",
                                        "value": {"stringValue": "claude-future-99-ultra"},
                                    },
                                    {
                                        "key": "gen_ai.usage.input_tokens",
                                        "value": {"intValue": "1250"},
                                    },
                                    {
                                        "key": "gen_ai.usage.output_tokens",
                                        "value": {"intValue": 310},
                                    },
                                    {
                                        "key": "gen_ai.usage.cache_read.input_tokens",
                                        "value": {"intValue": "400"},
                                    },
                                    {
                                        "key": "custom.temperature",
                                        "value": {"doubleValue": 0.2},
                                    },
                                    {
                                        "key": "custom.stream",
                                        "value": {"boolValue": True},
                                    },
                                ],
                            },
                        ]
                    }
                ]
            }
        ]
    }

    traces = parse_trace_payload(payload)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.trace_id == "trace-abc"
    assert trace.source_format == "otlp"
    assert len(trace.spans) == 2

    root = trace.root_spans()[0]
    assert root.span_id == "span-root"
    assert root.parent_span_id is None
    assert root.duration_ms == pytest.approx(1500.0)
    assert root.status == SpanStatus.OK
    assert root.provider == "anthropic"
    assert root.operation == "invoke_agent"

    children = trace.children_of("span-root")
    assert len(children) == 1
    child = children[0]
    assert child.model == "claude-future-99-ultra"
    assert child.input_tokens == 1250
    assert child.output_tokens == 310
    assert child.cached_tokens == 400
    assert child.duration_ms == pytest.approx(500.0)
    assert child.status == SpanStatus.ERROR
    assert child.status_message == "Rate limit exceeded"
    assert child.attributes["custom.temperature"] == pytest.approx(0.2)
    assert child.attributes["custom.stream"] is True


def test_parse_legacy_and_openllmetry_dialects_and_sdk_iso_timestamps() -> None:
    payload = [
        {
            "name": "openai.chat",
            "context": {
                "trace_id": "0x000000000000000000000000000000AA",
                "span_id": "0x0000000000000001",
            },
            "parent_id": None,
            "start_time": "2026-01-15T10:00:00.000000Z",
            "end_time": "2026-01-15T10:00:00.250000Z",
            "status": {"status_code": "OK"},
            "attributes": {
                "gen_ai.system": "OpenAI",
                "traceloop.span.kind": "llm",
                "gen_ai.response.model": "gpt-6-experimental",
                "gen_ai.usage.prompt_tokens": 900,
                "gen_ai.usage.completion_tokens": 150,
                "llm.token_count.prompt_details.cache_read": 200,
            },
        },
        {
            "name": "search_docs",
            "context": {
                "trace_id": "0x000000000000000000000000000000AA",
                "span_id": "0x0000000000000002",
            },
            "parent_id": "0x0000000000000001",
            "start_time": "2026-01-15T10:00:00.300000Z",
            "end_time": "2026-01-15T10:00:00.400000Z",
            "status": {"status_code": "STATUS_CODE_ERROR", "description": "boom"},
            "attributes": {
                "traceloop.span.kind": "tool",
                "traceloop.entity.name": "web_search",
            },
        },
    ]

    traces = parse_trace_payload(payload)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.trace_id == "000000000000000000000000000000aa"
    assert trace.source_format == "otel_flat"

    llm_span = trace.span_by_id("0000000000000001")
    assert llm_span is not None
    assert llm_span.provider == "openai"
    assert llm_span.operation == "chat"
    assert llm_span.model == "gpt-6-experimental"
    assert llm_span.input_tokens == 900
    assert llm_span.output_tokens == 150
    assert llm_span.cached_tokens == 200
    assert llm_span.duration_ms == pytest.approx(250.0, abs=1.0)

    tool_span = trace.span_by_id("0000000000000002")
    assert tool_span is not None
    assert tool_span.parent_span_id == "0000000000000001"
    assert tool_span.operation == "execute_tool"
    assert tool_span.tool_name == "web_search"
    assert tool_span.status == SpanStatus.ERROR
    assert tool_span.status_message == "boom"


def test_parse_mlflow_trace_export_and_privacy_stripping() -> None:
    mlflow_payload = {
        "info": {
            "request_id": "mlflow-req-123",
            "status": "OK",
        },
        "data": {
            "spans": [
                {
                    "name": "ChatAnthropic",
                    "span_id": "ml-span-1",
                    "parent_id": None,
                    "start_time_ns": 1000_000_000,
                    "end_time_ns": 1450_000_000,
                    "status": {"status_code": "OK"},
                    "span_type": "CHAT_MODEL",
                    "inputs": {"messages": [{"role": "user", "content": "secret PII"}]},
                    "outputs": {"content": "secret answer"},
                    "attributes": {
                        "mlflow.spanType": '"CHAT_MODEL"',
                        "mlflow.chat.model": '"claude-sonnet-4-6"',
                        "mlflow.chat.tokenUsage": '{"input_tokens": 640, "output_tokens": 95}',
                    },
                }
            ]
        },
    }

    traces = parse_trace_payload(mlflow_payload)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.trace_id == "mlflow-req-123"
    assert trace.source_format == "mlflow"

    span = trace.spans[0]
    assert span.operation == "chat"
    assert span.model == "claude-sonnet-4-6"
    assert span.input_tokens == 640
    assert span.output_tokens == 95
    assert span.duration_ms == pytest.approx(450.0)
    assert span.has_prompt_content is True
    assert "mlflow.spanInputs" not in span.attributes
    assert "mlflow.spanOutputs" not in span.attributes


def test_privacy_filtering_strips_prompts_but_keeps_prompt_tokens() -> None:
    payload = {
        "spans": [
            {
                "trace_id": "t-priv",
                "span_id": "s-priv",
                "name": "chat",
                "attributes": {
                    "gen_ai.request.model": "gpt-4o",
                    "gen_ai.usage.prompt_tokens": 500,
                    "gen_ai.prompt_tokens": 500,
                    "gen_ai.input.messages": [{"role": "user", "content": "SSN 123-45-6789"}],
                    "gen_ai.output.messages": [{"role": "assistant", "content": "ok"}],
                    "gen_ai.prompt.0.content": "secret prompt",
                    "gen_ai.completion.0.content": "secret completion",
                    "llm.input_messages.0.message.content": "secret openinference prompt",
                    "llm.output_messages.0.message.content": "secret openinference output",
                    "gen_ai.usage.cache_read_input_tokens": 120,
                    "safe.tag": "prod",
                },
            }
        ]
    }

    redacted_trace = parse_trace_payload(payload)[0]
    redacted_span = redacted_trace.spans[0]
    assert redacted_span.has_prompt_content is True
    assert redacted_span.input_tokens == 500
    assert redacted_span.cached_tokens == 120
    assert "gen_ai.input.messages" not in redacted_span.attributes
    assert "gen_ai.output.messages" not in redacted_span.attributes
    assert "gen_ai.prompt.0.content" not in redacted_span.attributes
    assert "gen_ai.completion.0.content" not in redacted_span.attributes
    assert "llm.input_messages.0.message.content" not in redacted_span.attributes
    assert "llm.output_messages.0.message.content" not in redacted_span.attributes
    assert redacted_span.attributes["gen_ai.usage.prompt_tokens"] == 500
    assert redacted_span.attributes["safe.tag"] == "prod"

    full_trace = parse_trace_payload(payload, include_content=True)[0]
    full_span = full_trace.spans[0]
    assert "gen_ai.input.messages" in full_span.attributes
    assert "gen_ai.prompt.0.content" in full_span.attributes


def test_groups_multiple_traces_and_supports_ndjson(tmp_path: Path) -> None:
    line_1 = json.dumps(
        {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": [
                                {"traceId": "trace-1", "spanId": "s1", "name": "a"},
                                {"traceId": "trace-2", "spanId": "s2", "name": "b"},
                            ]
                        }
                    ]
                }
            ]
        }
    )
    line_2 = json.dumps(
        {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": "trace-1",
                                    "spanId": "s3",
                                    "parentSpanId": "s1",
                                    "name": "c",
                                }
                            ]
                        }
                    ]
                }
            ]
        }
    )

    ndjson_file = tmp_path / "traces.ndjson"
    ndjson_file.write_text(f"{line_1}\n{line_2}\n", encoding="utf-8")

    traces = parse_trace_file(ndjson_file)
    assert [t.trace_id for t in traces] == ["trace-1", "trace-2"]
    assert [s.span_id for s in traces[0].spans] == ["s1", "s3"]
    assert [s.span_id for s in traces[1].spans] == ["s2"]


def test_malformed_and_partial_spans_handled_gracefully() -> None:
    payload = {
        "spans": [
            {
                # Missing traceId, spanId, parentSpanId, timestamps, attributes
                "name": "",
                "status": {"code": "UNKNOWN_CODE"},
            },
            {
                "traceId": "t-bad-vals",
                "spanId": "s-bad-vals",
                "startTimeUnixNano": "not-a-timestamp",
                "endTimeUnixNano": -10,
                "attributes": {
                    "gen_ai.usage.input_tokens": -50,
                    "gen_ai.usage.output_tokens": True,
                    "gen_ai.usage.cached_tokens": "not-an-int",
                },
            },
        ]
    }

    traces = parse_trace_payload(payload)
    assert len(traces) == 2

    partial = traces[0].spans[0]
    assert partial.trace_id == "unknown-trace"
    assert partial.span_id == "span-0"
    assert partial.name == "unnamed-span"
    assert partial.status == SpanStatus.UNSET
    assert partial.input_tokens == 0

    bad_vals = traces[1].spans[0]
    assert bad_vals.start_time_ns is None
    assert bad_vals.end_time_ns is None
    assert bad_vals.duration_ms is None
    assert bad_vals.input_tokens == 0
    assert bad_vals.output_tokens == 0
    assert bad_vals.cached_tokens == 0


@pytest.mark.parametrize(
    "bad_payload",
    [
        "",
        "   \n  ",
        "{not valid json",
        "{}",
        {"resourceSpans": []},
        {"spans": []},
        12345,
    ],
)
def test_invalid_payloads_raise_trace_parse_error(bad_payload: object) -> None:
    with pytest.raises(TraceParseError):
        parse_trace_payload(bad_payload)  # type: ignore[arg-type]


def test_missing_file_raises_trace_parse_error(tmp_path: Path) -> None:
    with pytest.raises(TraceParseError):
        parse_trace_file(tmp_path / "does_not_exist.json")


def test_out_of_order_spans_sorted_and_resource_attributes_propagated() -> None:
    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "billing-agent"}},
                        {"key": "gen_ai.system", "value": {"stringValue": "OpenAI"}},
                    ]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "t-order",
                                "spanId": "child-2",
                                "parentSpanId": "root",
                                "name": "second-child",
                                "startTimeUnixNano": "2000000000",
                                "endTimeUnixNano": "2500000000",
                                "attributes": {"llm.request.type": "chat"},
                            },
                            {
                                "traceId": "t-order",
                                "spanId": "root",
                                "name": "agent-root",
                                "startTimeUnixNano": "1000000000",
                                "endTimeUnixNano": "3000000000",
                                "attributes": {
                                    "gen_ai.operation.name": "invoke_agent",
                                    "gen_ai.provider.name": "Anthropic",
                                },
                            },
                            {
                                "traceId": "t-order",
                                "spanId": "child-1",
                                "parentSpanId": "root",
                                "name": "first-child",
                                "startTimeUnixNano": "1200000000",
                                "endTimeUnixNano": "1800000000",
                            },
                        ]
                    }
                ],
            }
        ]
    }

    trace = parse_trace_payload(payload)[0]
    assert [s.span_id for s in trace.spans] == ["root", "child-1", "child-2"]
    assert trace.spans[0].service_name == "billing-agent"
    assert trace.spans[0].provider == "anthropic"
    assert trace.spans[1].provider == "openai"
    assert trace.spans[2].operation == "chat"
    assert "service.name" not in trace.spans[0].attributes

    tree = trace.to_tree()
    assert len(tree) == 1
    assert tree[0].span.span_id == "root"
    assert [c.span.span_id for c in tree[0].children] == ["child-1", "child-2"]


def test_to_tree_handles_cycles_orphans_duplicates_and_clock_skew() -> None:
    payload = {
        "spans": [
            "not-a-dict-should-be-skipped",
            {
                "traceId": "t-malformed-tree",
                "spanId": "a",
                "parentSpanId": "b",
                "name": "cycle-a",
                "startTimeUnixNano": 2000,
                "endTimeUnixNano": 1000,  # clock skew: end < start
            },
            {
                "traceId": "t-malformed-tree",
                "spanId": "b",
                "parentSpanId": "a",
                "name": "cycle-b",
            },
            {
                "traceId": "t-malformed-tree",
                "spanId": "c",
                "parentSpanId": "c",  # self-parent
                "name": "self-parent",
            },
            {
                "traceId": "t-malformed-tree",
                "spanId": "d",
                "parentSpanId": "missing-parent",
                "name": "orphan",
                "attributes": {
                    "mlflow.chat.tokenUsage": {"cached_tokens": 75},
                },
            },
        ]
    }

    trace = parse_trace_payload(payload)[0]
    assert len(trace.spans) == 4
    assert trace.span_by_id("a") is not None
    assert trace.span_by_id("a").duration_ms is None  # type: ignore[union-attr]
    assert trace.span_by_id("d").cached_tokens == 75  # type: ignore[union-attr]

    tree = trace.to_tree()
    # self-parent 'c', orphan 'd', and broken cycle root 'a' -> 'b'
    root_ids = [node.span.span_id for node in tree]
    assert set(root_ids) == {"a", "c", "d"}
    cycle_root = next(node for node in tree if node.span.span_id == "a")
    assert [child.span.span_id for child in cycle_root.children] == ["b"]
