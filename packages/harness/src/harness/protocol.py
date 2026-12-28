"""Shared Chat Completions call validation, not an execution or permission layer."""

import json
from typing import Any

from harness.provider import Message


# Signal a malformed provider message before any tool is dispatched.
class ProtocolError(Exception):
    pass


# Retain a safe structural snapshot even when a provider reply is malformed.
def decision_snapshot(reply: Any) -> Message:
    """Retain malformed decision evidence without provider extras or object reprs."""
    if not isinstance(reply, dict):
        return {"malformed_type": type(reply).__name__}
    result: Message = {}
    for key in ("role", "content"):
        value = reply.get(key)
        result[key] = (
            value
            if isinstance(value, str) or value is None
            else {"malformed_type": type(value).__name__}
        )
    # Keep only recognized string fields, representing malformed shapes by type.
    calls = reply.get("tool_calls", [])
    if isinstance(calls, list):
        result["tool_calls"] = []
        for call in calls:
            if not isinstance(call, dict):
                result["tool_calls"].append({"malformed_type": type(call).__name__})
                continue
            item = {
                key: call[key]
                for key in ("id", "type")
                if isinstance(call.get(key), str)
            }
            function = call.get("function")
            if isinstance(function, dict):
                item["function"] = {
                    key: function[key]
                    for key in ("name", "arguments")
                    if isinstance(function.get(key), str)
                }
            result["tool_calls"].append(item)
    else:
        result["tool_calls"] = {"malformed_type": type(calls).__name__}
    return result


# Normalize the assistant message and validate every call before dispatch.
def decision(reply: Message) -> tuple[Message, list[Message]]:
    """Validate all IDs/shapes before dispatch; permission checks stay with each mode."""
    if not isinstance(reply, dict) or reply.get("role") != "assistant":
        raise ProtocolError()
    content = reply.get("content")
    if content is not None and not isinstance(content, str):
        raise ProtocolError()
    calls = reply.get("tool_calls", [])
    if not isinstance(calls, list):
        raise ProtocolError()
    # Unique nonempty call IDs let later tool results match their originating calls.
    ids: set[str] = set()
    normalized = []
    for call in calls:
        if not isinstance(call, dict):
            raise ProtocolError()
        ident, function = call.get("id"), call.get("function")
        if (
            not isinstance(ident, str)
            or not ident.strip()
            or ident in ids
            or call.get("type") != "function"
            or not isinstance(function, dict)
            or not isinstance(function.get("name"), str)
            or not isinstance(function.get("arguments"), str)
        ):
            raise ProtocolError()
        ids.add(ident)
        normalized.append(
            {
                "id": ident,
                "type": "function",
                "function": {
                    "name": function["name"],
                    "arguments": function["arguments"],
                },
            }
        )
    message: Message = {"role": "assistant", "content": content}
    if normalized:
        message["tool_calls"] = normalized
    return message, normalized


# Decode tool arguments without ambiguous duplicate keys or non-finite numbers.
def strict_object(arguments: str) -> Message:
    """JSON objects only, including rejection of duplicate keys and NaN/Infinity."""

    # The decoder hook sees duplicate keys before a dictionary can overwrite them.
    def pairs(items: list[tuple[str, Any]]) -> Message:
        result: Message = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    # Reject JSON extensions for NaN and infinities.
    def constant(_: str) -> None:
        raise ValueError("non-finite JSON")

    result = json.loads(arguments, object_pairs_hook=pairs, parse_constant=constant)
    if not isinstance(result, dict):
        raise TypeError("arguments must be an object")
    return result
