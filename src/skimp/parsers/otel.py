"""OpenTelemetry JSON and MLflow trace parser and attribute normalizer."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from skimp.models import NormalizedSpan, NormalizedTrace, SpanStatus, TraceParseError

SourceFormat = Literal["otlp", "otel_flat", "mlflow", "unknown"]


@dataclass(frozen=True, slots=True)
class _RawSpanRecord:
    raw: dict[str, Any]
    source_format: SourceFormat
    fallback_trace_id: str | None = None
    resource_service_name: str | None = None
    resource_provider: str | None = None

_SENSITIVE_EXACT_KEYS = frozenset(
    {
        "gen_ai.input.messages",
        "gen_ai.output.messages",
        "gen_ai.system_instructions",
        "gen_ai.prompt",
        "gen_ai.completion",
        "gen_ai.choice",
        "gen_ai.content",
        "llm.prompts",
        "llm.completions",
        "input.value",
        "output.value",
        "traceloop.entity.input",
        "traceloop.entity.output",
        "mlflow.spaninputs",
        "mlflow.spanoutputs",
    }
)

_SENSITIVE_KEY_PREFIXES = (
    "gen_ai.prompt.",
    "gen_ai.completion.",
    "gen_ai.input.messages.",
    "gen_ai.output.messages.",
    "gen_ai.choice.",
    "llm.prompts.",
    "llm.completions.",
    "llm.input_messages.",
    "llm.output_messages.",
)

_OPERATION_ALIASES: dict[str, str] = {
    "llm": "chat",
    "chat": "chat",
    "chat_model": "chat",
    "completion": "chat",
    "text_completion": "chat",
    "generate_content": "chat",
    "tool": "execute_tool",
    "execute_tool": "execute_tool",
    "retriever": "retrieval",
    "retrieval": "retrieval",
    "agent": "invoke_agent",
    "invoke_agent": "invoke_agent",
    "workflow": "invoke_agent",
    "chain": "invoke_agent",
    "plan": "plan",
    "planning": "plan",
    "embedding": "embeddings",
    "embeddings": "embeddings",
}

_PROVIDER_KEYS = (
    "gen_ai.provider.name",
    "gen_ai.system",
    "llm.system",
    "llm.provider",
    "ai.model.provider",
)

_OPERATION_KEYS = (
    "gen_ai.operation.name",
    "traceloop.span.kind",
    "openinference.span.kind",
    "llm.request.type",
    "mlflow.spanType",
)

_MODEL_KEYS = (
    "gen_ai.request.model",
    "gen_ai.response.model",
    "llm.model_name",
    "llm.request.model",
    "ai.model.id",
    "mlflow.chat.model",
    "invocation_params.model_name",
    "invocation_params.model",
    "metadata.ls_model_name",
    "model",
)

_INPUT_TOKEN_KEYS = (
    "gen_ai.usage.input_tokens",
    "gen_ai.usage.prompt_tokens",
    "llm.token_count.prompt",
    "llm.usage.prompt_tokens",
    "mlflow.chat.tokenUsage.input_tokens",
    "mlflow.chat.tokenUsage.prompt_tokens",
    "usage.input_tokens",
    "usage.prompt_tokens",
)

_OUTPUT_TOKEN_KEYS = (
    "gen_ai.usage.output_tokens",
    "gen_ai.usage.completion_tokens",
    "llm.token_count.completion",
    "llm.usage.completion_tokens",
    "mlflow.chat.tokenUsage.output_tokens",
    "mlflow.chat.tokenUsage.completion_tokens",
    "usage.output_tokens",
    "usage.completion_tokens",
)

_CACHED_TOKEN_KEYS = (
    "gen_ai.usage.cache_read.input_tokens",
    "gen_ai.usage.cache_read_input_tokens",
    "gen_ai.usage.cached_tokens",
    "gen_ai.usage.input_tokens.cached",
    "llm.token_count.prompt_details.cache_read",
    "mlflow.chat.tokenUsage.cached_tokens",
    "mlflow.chat.tokenUsage.cache_read_input_tokens",
    "usage.prompt_tokens_details.cached_tokens",
)


def parse_trace_file(
    path: Path | str,
    *,
    include_content: bool = False,
) -> list[NormalizedTrace]:
    """Read and parse an OpenTelemetry JSON, NDJSON, or MLflow trace file."""
    file_path = Path(path)
    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TraceParseError(f"Failed to read trace file '{file_path}': {exc}") from exc
    return parse_trace_payload(raw_text, include_content=include_content)


def parse_trace_payload(
    payload: str | bytes | dict[str, Any] | list[Any],
    *,
    include_content: bool = False,
) -> list[NormalizedTrace]:
    """Parse an in-memory JSON string, bytes, dict, or list into grouped traces."""
    decoded = _load_json_or_ndjson(payload)
    raw_records = _extract_raw_spans(decoded)
    if not raw_records:
        raise TraceParseError("Trace payload does not contain any spans.")

    grouped_spans: dict[str, list[NormalizedSpan]] = {}
    trace_formats: dict[str, SourceFormat] = {}

    for index, record in enumerate(raw_records):
        span = _normalize_span(
            record.raw,
            fallback_trace_id=record.fallback_trace_id,
            fallback_span_index=index,
            include_content=include_content,
            resource_service_name=record.resource_service_name,
            resource_provider=record.resource_provider,
        )
        grouped_spans.setdefault(span.trace_id, []).append(span)
        trace_formats.setdefault(span.trace_id, record.source_format)

    traces: list[NormalizedTrace] = []
    for trace_id, spans in grouped_spans.items():
        ordered_spans = sorted(
            spans,
            key=lambda s: (s.start_time_ns is None, s.start_time_ns or 0),
        )
        traces.append(
            NormalizedTrace(
                trace_id=trace_id,
                source_format=trace_formats[trace_id],
                spans=ordered_spans,
            )
        )
    return traces


def _load_json_or_ndjson(payload: str | bytes | dict[str, Any] | list[Any]) -> Any:
    if isinstance(payload, (dict, list)):
        return payload

    if isinstance(payload, bytes):
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TraceParseError(f"Trace payload is not valid UTF-8: {exc}") from exc
    elif isinstance(payload, str):
        text = payload
    else:
        raise TraceParseError(f"Unsupported trace payload type: {type(payload).__name__}")

    stripped = text.strip()
    if not stripped:
        raise TraceParseError("Trace payload is empty.")

    try:
        return json.loads(stripped)
    except json.JSONDecodeError as full_err:
        lines = [line.strip() for line in stripped.splitlines() if line.strip()]
        if len(lines) <= 1:
            raise TraceParseError(f"Invalid JSON trace payload: {full_err}") from full_err

        items: list[Any] = []
        for line_no, line in enumerate(lines, start=1):
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as line_err:
                raise TraceParseError(
                    f"Invalid JSON on line {line_no} of NDJSON trace payload: {line_err}"
                ) from line_err
        return items


def _extract_raw_spans(
    node: Any,
    fallback_trace_id: str | None = None,
) -> list[_RawSpanRecord]:
    """Extract normalized `_RawSpanRecord` items from supported JSON envelopes."""
    if isinstance(node, list):
        collected: list[_RawSpanRecord] = []
        for item in node:
            if not isinstance(item, dict):
                raise TraceParseError(
                    f"Expected span or envelope object in list, got {type(item).__name__}."
                )
            collected.extend(_extract_raw_spans(item, fallback_trace_id=fallback_trace_id))
        return collected

    if not isinstance(node, dict):
        raise TraceParseError(
            f"Expected JSON object or array at trace root, got {type(node).__name__}."
        )

    # 1. Standard OTLP JSON envelope (camelCase or snake_case)
    resource_spans = node.get("resourceSpans")
    if resource_spans is None:
        resource_spans = node.get("resource_spans")
    if isinstance(resource_spans, list):
        return _extract_otlp_resource_spans(resource_spans)

    # 2. MLflow trace export (`{"info": {...}, "data": {"spans": [...]}}`)
    data = node.get("data")
    if isinstance(data, dict) and isinstance(data.get("spans"), list):
        info = node.get("info") if isinstance(node.get("info"), dict) else {}
        mlflow_trace_id = _first_str(info, ("trace_id", "request_id")) or fallback_trace_id
        return [
            _RawSpanRecord(
                raw=span,
                source_format="mlflow",
                fallback_trace_id=mlflow_trace_id,
            )
            for span in data["spans"]
            if isinstance(span, dict)
        ]

    # 3. Flat spans wrapper (`{"spans": [...]}`)
    if isinstance(node.get("spans"), list):
        return [
            _RawSpanRecord(
                raw=span,
                source_format="otel_flat",
                fallback_trace_id=fallback_trace_id,
            )
            for span in node["spans"]
            if isinstance(span, dict)
        ]

    # 4. Single flat span dict (e.g. `opentelemetry-sdk` `span.to_json()`)
    if _looks_like_span_dict(node):
        return [
            _RawSpanRecord(
                raw=node,
                source_format="otel_flat",
                fallback_trace_id=fallback_trace_id,
            )
        ]

    raise TraceParseError(
        "Unrecognized trace JSON schema; expected OTLP resourceSpans, MLflow data.spans, "
        "or flat span list."
    )


def _extract_otlp_resource_spans(resource_spans: list[Any]) -> list[_RawSpanRecord]:
    results: list[_RawSpanRecord] = []
    for res_entry in resource_spans:
        if not isinstance(res_entry, dict):
            continue
        resource = res_entry.get("resource") if isinstance(res_entry.get("resource"), dict) else {}
        resource_attrs = _decode_attributes(resource.get("attributes"))
        service_name = _lookup_str(resource_attrs, ("service.name",))
        resource_provider = _normalize_provider(_lookup_str(resource_attrs, _PROVIDER_KEYS))

        scope_spans = (
            res_entry.get("scopeSpans")
            or res_entry.get("scope_spans")
            or res_entry.get("instrumentationLibrarySpans")
            or []
        )
        if not isinstance(scope_spans, list):
            continue
        for scope_entry in scope_spans:
            if not isinstance(scope_entry, dict):
                continue
            spans = scope_entry.get("spans") or []
            if not isinstance(spans, list):
                continue
            for span in spans:
                if isinstance(span, dict):
                    results.append(
                        _RawSpanRecord(
                            raw=span,
                            source_format="otlp",
                            resource_service_name=service_name,
                            resource_provider=resource_provider,
                        )
                    )
    return results


def _looks_like_span_dict(node: dict[str, Any]) -> bool:
    return any(
        key in node
        for key in ("spanId", "span_id", "traceId", "trace_id", "context", "startTimeUnixNano")
    )


def _normalize_span(
    raw: dict[str, Any],
    *,
    fallback_trace_id: str | None,
    fallback_span_index: int,
    include_content: bool,
    resource_service_name: str | None = None,
    resource_provider: str | None = None,
) -> NormalizedSpan:
    context = raw.get("context") if isinstance(raw.get("context"), dict) else {}

    trace_id = (
        _normalize_id(_first_str(raw, ("traceId", "trace_id", "request_id")))
        or _normalize_id(_first_str(context, ("trace_id", "traceId")))
        or _normalize_id(fallback_trace_id)
        or "unknown-trace"
    )
    span_id = (
        _normalize_id(_first_str(raw, ("spanId", "span_id")))
        or _normalize_id(_first_str(context, ("span_id", "spanId")))
        or f"span-{fallback_span_index}"
    )
    parent_span_id = (
        _normalize_id(_first_str(raw, ("parentSpanId", "parent_span_id", "parent_id")))
        or _normalize_id(_first_str(context, ("parent_span_id", "parentSpanId")))
    )
    name = _first_str(raw, ("name",)) or "unnamed-span"

    start_time_ns = _parse_timestamp_ns(
        _first_present(
            raw,
            (
                "startTimeUnixNano",
                "start_time_unix_nano",
                "start_time_ns",
                "start_time",
                "startTime",
            ),
        )
    )
    end_time_ns = _parse_timestamp_ns(
        _first_present(
            raw,
            ("endTimeUnixNano", "end_time_unix_nano", "end_time_ns", "end_time", "endTime"),
        )
    )

    status, status_message = _parse_status(raw)

    raw_attributes = _decode_attributes(raw.get("attributes"))
    has_prompt_content, sanitized_attributes = _filter_attributes(
        raw_attributes,
        include_content=include_content,
    )

    if _has_non_empty_content(raw.get("inputs")) or _has_non_empty_content(raw.get("outputs")):
        has_prompt_content = True
        if include_content:
            if raw.get("inputs") is not None:
                sanitized_attributes.setdefault("mlflow.spanInputs", raw["inputs"])
            if raw.get("outputs") is not None:
                sanitized_attributes.setdefault("mlflow.spanOutputs", raw["outputs"])

    if not has_prompt_content and _events_contain_prompt_content(raw.get("events")):
        has_prompt_content = True

    # Lookup metadata across decoded attributes (using raw_attributes for non-sensitive keys)
    provider = _normalize_provider(_lookup_str(raw_attributes, _PROVIDER_KEYS)) or resource_provider
    service_name = _lookup_str(raw_attributes, ("service.name",)) or resource_service_name
    operation_raw = _lookup_str(raw_attributes, _OPERATION_KEYS) or _first_str(
        raw, ("span_type", "spanType")
    )
    operation = _normalize_operation(operation_raw)
    model = _lookup_str(raw_attributes, _MODEL_KEYS)

    tool_name = _lookup_str(raw_attributes, ("gen_ai.tool.name", "tool.name"))
    if tool_name is None and operation == "execute_tool":
        tool_name = _lookup_str(raw_attributes, ("traceloop.entity.name",)) or name

    input_tokens = _lookup_tokens(raw_attributes, _INPUT_TOKEN_KEYS)
    output_tokens = _lookup_tokens(raw_attributes, _OUTPUT_TOKEN_KEYS)
    cached_tokens = _lookup_tokens(raw_attributes, _CACHED_TOKEN_KEYS)

    return NormalizedSpan(
        trace_id=trace_id,
        span_id=span_id,
        parent_span_id=parent_span_id,
        name=name,
        start_time_ns=start_time_ns,
        end_time_ns=end_time_ns,
        status=status,
        status_message=status_message,
        provider=provider,
        operation=operation,
        model=model,
        tool_name=tool_name,
        service_name=service_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        has_prompt_content=has_prompt_content,
        attributes=sanitized_attributes,
    )


def _decode_attributes(raw_attrs: Any) -> dict[str, Any]:
    """Decode OTLP `[{key, value}]` arrays or flat dicts into a plain Python dict."""
    if raw_attrs is None:
        return {}

    if isinstance(raw_attrs, list):
        decoded: dict[str, Any] = {}
        for item in raw_attrs:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if not isinstance(key, str) or not key:
                continue
            decoded[key] = _decode_otlp_any_value(item.get("value"))
        return decoded

    if isinstance(raw_attrs, dict):
        return {
            str(k): _maybe_decode_json_string(v)
            for k, v in raw_attrs.items()
        }

    return {}


def _decode_otlp_any_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value

    if "stringValue" in value or "string_value" in value:
        return value.get("stringValue", value.get("string_value"))
    if "intValue" in value or "int_value" in value:
        raw_int = value.get("intValue", value.get("int_value"))
        parsed = _coerce_int(raw_int)
        return parsed if parsed is not None else raw_int
    if "doubleValue" in value or "double_value" in value:
        raw_double = value.get("doubleValue", value.get("double_value"))
        try:
            return float(raw_double)
        except (TypeError, ValueError):
            return raw_double
    if "boolValue" in value or "bool_value" in value:
        return bool(value.get("boolValue", value.get("bool_value")))
    if "bytesValue" in value or "bytes_value" in value:
        return value.get("bytesValue", value.get("bytes_value"))
    if "arrayValue" in value or "array_value" in value:
        arr = value.get("arrayValue", value.get("array_value"))
        if isinstance(arr, dict) and isinstance(arr.get("values"), list):
            return [_decode_otlp_any_value(v) for v in arr["values"]]
        return []
    if "kvlistValue" in value or "kvlist_value" in value:
        kvlist = value.get("kvlistValue", value.get("kvlist_value"))
        if isinstance(kvlist, dict) and isinstance(kvlist.get("values"), list):
            return _decode_attributes(kvlist["values"])
        return {}
    return value


def _maybe_decode_json_string(value: Any) -> Any:
    """Safely unwrap JSON-encoded attribute strings (common in MLflow exports)."""
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if len(stripped) >= 2 and (
        (stripped[0] == '"' and stripped[-1] == '"')
        or (stripped[0] == "{" and stripped[-1] == "}")
        or (stripped[0] == "[" and stripped[-1] == "]")
    ):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return value
    return value


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    if lowered in _SENSITIVE_EXACT_KEYS:
        return True
    return any(lowered.startswith(prefix) for prefix in _SENSITIVE_KEY_PREFIXES)


def _filter_attributes(
    attributes: dict[str, Any],
    *,
    include_content: bool,
) -> tuple[bool, dict[str, Any]]:
    has_prompt_content = False
    filtered: dict[str, Any] = {}
    for key, value in attributes.items():
        if _is_sensitive_key(key):
            if _has_non_empty_content(value):
                has_prompt_content = True
            if not include_content:
                continue
        filtered[key] = value
    return has_prompt_content, filtered


def _events_contain_prompt_content(events: Any) -> bool:
    if not isinstance(events, list):
        return False
    for event in events:
        if not isinstance(event, dict):
            continue
        event_attrs = _decode_attributes(event.get("attributes"))
        if any(_is_sensitive_key(k) and _has_non_empty_content(v) for k, v in event_attrs.items()):
            return True
    return False


def _has_non_empty_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict, tuple, set)):
        return len(value) > 0
    return True


def _normalize_id(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.lower().startswith("0x"):
        hex_part = cleaned[2:]
        if hex_part and all(ch in "0123456789abcdefABCDEF" for ch in hex_part):
            return hex_part.lower()
    return cleaned


def _parse_timestamp_ns(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return int(value) if value >= 0 else None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        parsed_int = _coerce_int(cleaned)
        if parsed_int is not None:
            return parsed_int if parsed_int >= 0 else None
        try:
            dt = datetime.fromisoformat(cleaned)
            return max(0, int(dt.timestamp() * 1_000_000_000))
        except ValueError:
            return None
    return None


def _parse_status(raw: dict[str, Any]) -> tuple[SpanStatus, str | None]:
    raw_status = raw.get("status")
    status_message = _first_str(raw, ("status_message", "statusMessage"))

    if isinstance(raw_status, dict):
        code = _first_present(raw_status, ("code", "status_code", "statusCode"))
        if status_message is None:
            status_message = _first_str(raw_status, ("message", "description"))
        return _map_status_code(code), status_message

    return _map_status_code(raw_status), status_message


def _map_status_code(code: Any) -> SpanStatus:
    if code is None or isinstance(code, bool):
        return SpanStatus.UNSET
    if isinstance(code, int):
        if code == 1:
            return SpanStatus.OK
        if code == 2:
            return SpanStatus.ERROR
        return SpanStatus.UNSET
    if isinstance(code, str):
        normalized = code.strip().upper()
        if normalized in {"1", "OK", "STATUS_CODE_OK"}:
            return SpanStatus.OK
        if normalized in {"2", "ERROR", "STATUS_CODE_ERROR"}:
            return SpanStatus.ERROR
    return SpanStatus.UNSET


def _normalize_provider(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def _normalize_operation(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    return _OPERATION_ALIASES.get(cleaned, cleaned)


def _lookup_str(attributes: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = _get_attr(attributes, key)
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                return cleaned
    return None


def _lookup_tokens(attributes: dict[str, Any], keys: tuple[str, ...]) -> int:
    for key in keys:
        value = _get_attr(attributes, key)
        parsed = _coerce_int(value)
        if parsed is not None:
            return max(0, parsed)
    return 0


def _get_attr(attributes: dict[str, Any], key: str) -> Any:
    """Lookup an attribute by exact dotted key or traverse nested dicts along dots."""
    if key in attributes:
        return attributes[key]

    parts = key.split(".")
    # Support prefix.subpath where `prefix` itself is a dotted key (e.g. `mlflow.chat.tokenUsage`)
    for split_idx in range(len(parts) - 1, 0, -1):
        prefix = ".".join(parts[:split_idx])
        if prefix in attributes and isinstance(attributes[prefix], dict):
            current: Any = attributes[prefix]
            for part in parts[split_idx:]:
                if isinstance(current, dict) and part in current:
                    current = current[part]
                else:
                    current = None
                    break
            if current is not None:
                return current
    return None


def _coerce_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return int(cleaned)
        except ValueError:
            try:
                return int(float(cleaned))
            except ValueError:
                return None
    return None


def _first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _first_str(mapping: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                return cleaned
    return None
