"""Rich URLs must remain usable by the browser's link renderer."""

import pytest

from chatter.rich_text import validate_blocks
from chatter.wire import ApiError


def link_blocks(url: str) -> list[dict[str, object]]:
    return [
        {
            "type": "rich_text",
            "elements": [
                {
                    "type": "rich_text_section",
                    "elements": [{"type": "link", "url": url}],
                }
            ],
        }
    ]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.test/replica",
        "mailto:person@example.test",
        "http://[::1]:80/path",
        "https:example.test",
    ],
)
def test_supported_rich_urls(url: str) -> None:
    blocks = link_blocks(url)
    assert validate_blocks(blocks) == blocks


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://example.test:99999",
        "https://example%20.test",
        "http://9999999999",
        "mailto://example.test",
        "https://example.test/a b",
    ],
)
def test_unreadable_or_unsafe_rich_urls_are_rejected(url: str) -> None:
    with pytest.raises(ApiError) as error:
        validate_blocks(link_blocks(url))
    assert error.value.code == "invalid_blocks"
