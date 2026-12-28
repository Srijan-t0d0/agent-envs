"""Validation and mrkdwn fallback for the supported rich composition subset."""

import json
import re
import unicodedata
from typing import Any, Never, cast

from pydantic import AnyUrl, ValidationError

from chatter.wire import ApiError


def validate_blocks(blocks: Any) -> list[dict[str, Any]] | None:
    if blocks is None:
        return None

    def fail() -> Never:
        raise ApiError("invalid_blocks")

    if isinstance(blocks, str):
        if len(blocks) > 1_000_000:
            fail()
        try:
            blocks = json.loads(blocks)
        except (ValueError, RecursionError):
            fail()
    count = 0
    size = 0

    def string(value: Any, *, identifier: bool = False) -> None:
        nonlocal size
        if not isinstance(value, str):
            fail()
        size += len(value)
        if size > 40000 or any(
            unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\t" for c in value
        ):
            fail()
        if identifier and (not value or not re.fullmatch(r"[A-Za-z0-9_+\-]+", value)):
            fail()

    def node(value: Any, kinds: set[str]) -> None:
        nonlocal count
        count += 1
        if (
            count > 2000
            or not isinstance(value, dict)
            or not isinstance(value.get("type"), str)
            or value.get("type") not in kinds
        ):
            fail()
        kind = value["type"]
        fields: dict[str, set[str]] = {
            "rich_text": {"type", "elements", "block_id"},
            "rich_text_section": {"type", "elements"},
            "rich_text_list": {"type", "elements", "style", "indent", "border"},
            "rich_text_quote": {"type", "elements", "border"},
            "rich_text_preformatted": {"type", "elements", "border"},
            "header": {"type", "text", "level", "block_id"},
            "plain_text": {"type", "text", "emoji"},
            "divider": {"type", "block_id"},
            "text": {"type", "text", "style"},
            "link": {"type", "url", "text", "style"},
            "user": {"type", "user_id", "style"},
            "channel": {"type", "channel_id", "style"},
            "emoji": {"type", "name", "unicode", "style"},
            "broadcast": {"type", "range", "style"},
        }
        if value.keys() - fields[kind]:
            fail()
        if "block_id" in value:
            block_id = value["block_id"]
            string(block_id)
            if (
                not block_id
                or len(block_id) > 255
                or any(unicodedata.category(c) in {"Cc", "Cs"} for c in block_id)
            ):
                fail()
        if kind in {
            "rich_text",
            "rich_text_section",
            "rich_text_list",
            "rich_text_quote",
            "rich_text_preformatted",
        }:
            elements = value.get("elements")
            if not isinstance(elements, list) or len(elements) > 1000:
                fail()
            children = (
                {
                    "rich_text_section",
                    "rich_text_list",
                    "rich_text_quote",
                    "rich_text_preformatted",
                }
                if kind == "rich_text"
                else {"rich_text_section"}
                if kind == "rich_text_list"
                else {"text", "link", "user", "channel", "emoji", "broadcast"}
            )
            for child in elements:
                node(child, children)
        if kind == "rich_text_list" and value.get("style") not in ("ordered", "bullet"):
            fail()
        for key in ("indent", "border"):
            if key in value and (
                type(value[key]) is not int or not 0 <= value[key] <= 20
            ):
                fail()
        if kind == "header":
            if "level" in value and (
                type(value["level"]) is not int or value["level"] not in (1, 2, 3)
            ):
                fail()
            node(value.get("text"), {"plain_text"})
        if kind in {"text", "plain_text"}:
            string(value.get("text"))
        if kind == "link":
            string(value.get("url"))
            url = value["url"]
            try:
                parts = AnyUrl(url)
                if (
                    parts.scheme not in {"http", "https", "mailto"}
                    or (parts.scheme == "mailto" and not bool(parts.path))
                    or (parts.scheme in {"http", "https"} and not bool(parts.host))
                    or any(c.isspace() or c in "<>|" for c in url)
                ):
                    fail()
            except ValidationError:
                fail()
            if "text" in value:
                string(value["text"])
        for key in ("user_id", "channel_id", "name"):
            if key in value:
                string(value[key], identifier=True)
        if "unicode" in value:
            codepoints = value["unicode"]
            string(codepoints)
            if not re.fullmatch(
                r"[0-9A-Fa-f]{1,6}(?:-[0-9A-Fa-f]{1,6}){0,15}", codepoints
            ):
                fail()
            if any(
                int(part, 16) > 0x10FFFF or 0xD800 <= int(part, 16) <= 0xDFFF
                for part in codepoints.split("-")
            ):
                fail()
        if kind == "broadcast" and value.get("range") not in (
            "here",
            "channel",
            "everyone",
        ):
            fail()
        required = {"user": "user_id", "channel": "channel_id", "emoji": "name"}
        if kind in required and required[kind] not in value:
            fail()
        if "emoji" in value and type(value["emoji"]) is not bool:
            fail()
        if "style" in value and kind != "rich_text_list":
            style = value["style"]
            if (
                not isinstance(style, dict)
                or style.keys() - {"bold", "italic", "underline", "strike", "code"}
                or any(type(v) is not bool for v in style.values())
            ):
                fail()

    if not isinstance(blocks, list) or len(blocks) > 100:
        fail()
    for block in blocks:
        node(block, {"rich_text", "header", "divider"})
    return cast(list[dict[str, Any]], blocks)


def fallback(blocks: list[dict[str, Any]]) -> str:
    def escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def render(item: dict[str, Any], plain: bool = False) -> str:
        kind = item["type"]
        if kind == "text":
            text = escape(item["text"])
            if plain:  # mrkdwn markers are literal inside ``` blocks
                return text
            for key, marker in (
                ("code", "`"),
                ("bold", "*"),
                ("italic", "_"),
                ("strike", "~"),
            ):
                if item.get("style", {}).get(key):
                    text = marker + text + marker
            return text
        if kind == "link":
            url = escape(item["url"])
            label = escape(item.get("text", item["url"])).replace("|", "&#124;")
            return f"<{url}|{label}>"
        if kind == "user":
            return f"<@{item['user_id']}>"
        if kind == "channel":
            return f"<#{item['channel_id']}>"
        if kind == "emoji":
            return f":{item['name']}:"
        if kind == "broadcast":
            return f"<!{item['range']}>"
        if kind == "header":
            return escape(item["text"]["text"])
        elements = item["elements"]
        if kind == "rich_text_list":
            return "\n".join(
                (f"{i + 1}. " if item["style"] == "ordered" else "• ") + render(child)
                for i, child in enumerate(elements)
            )
        text = ("\n" if kind == "rich_text" else "").join(
            render(child, kind == "rich_text_preformatted") for child in elements
        )
        if kind == "rich_text_quote":
            return "\n".join("> " + line for line in text.split("\n"))
        if kind == "rich_text_preformatted":
            return "```" + text + "```"
        return text

    return " ".join(render(block) for block in blocks if block["type"] != "divider")
