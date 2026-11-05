"""Wire-level invariants independent of the future Slack world and server."""

import base64

import pytest

from chatter.wire import (
    ApiError,
    decode_cursor,
    encode_cursor,
    history_page,
    make_ts,
    ts_key,
)


def test_api_error() -> None:
    error = ApiError("channel_not_found")
    assert error.code == str(error) == "channel_not_found"
    assert error.fields == {}
    detailed = ApiError("unknown_method", req_method="bad.method")
    assert detailed.fields == {"req_method": "bad.method"}
    detailed.fields["extra"] = True
    assert error.fields == {}


def test_numeric_order_across_seconds_width() -> None:
    messages = [{"ts": "9.999999"}, {"ts": "10.000000"}, {"ts": "9.000001"}]
    original = messages.copy()
    page, cursor = history_page(messages, None)
    assert [message["ts"] for message in page] == ["10.000000", "9.999999", "9.000001"]
    assert messages == original
    assert cursor == ""
    assert ts_key("0009.000001") == (9, 1)


@pytest.mark.parametrize(
    "ts",
    [
        "",
        "9",
        "9.1",
        "9.0000000",
        ".000000",
        "-9.000000",
        "+9.000000",
        "9.00000x",
        "9.000000\n",
        " 9.000000",
        "９.000000",
        "9.００００００",
    ],
)
def test_invalid_timestamps(ts: str) -> None:
    with pytest.raises(ValueError):
        ts_key(ts)


def test_frozen_and_backward_clock() -> None:
    first = make_ts(9_999_999, None)
    second = make_ts(9_999_999, first)
    third = make_ts(8_000_000, second)
    assert (first, second, third) == ("9.999999", "10.000000", "10.000001")
    assert make_ts(11_000_000, third) == "11.000000"
    assert make_ts(0, None) == "0.000000"
    with pytest.raises(ValueError):
        make_ts(-1, None)
    with pytest.raises(ValueError):
        make_ts(0, "not a ts")


def test_large_timestamp_keeps_microseconds() -> None:
    micros = 10**20 + 123456
    assert make_ts(micros, None) == "100000000000000.123456"
    assert make_ts(micros, make_ts(micros, None)) == "100000000000000.123457"


def test_cursor_round_trip() -> None:
    assert encode_cursor("9.000001") == "dHM6OS4wMDAwMDE="
    assert decode_cursor(encode_cursor("9.000001")) == "9.000001"
    with pytest.raises(ValueError):
        encode_cursor("9.0")


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "!",
        "a",
        "====",
        "dHM6OS4wMDAwMDE",
        "dHM6OS4wMDAwMDE=\n",
        "é",
        "/w==",
        "_w==",
        "dHM6OS4wMDAwMDE=garbage",
    ]
    + [
        base64.urlsafe_b64encode(raw).decode("ascii")
        for raw in (
            b"\xff",
            b"channel:9.000001",
            b"ts:9.1",
            b"ts:9.000001:extra",
            b"9.000001",
        )
    ],
)
def test_invalid_cursors(cursor: str) -> None:
    with pytest.raises(ApiError, match="^invalid_cursor$") as caught:
        decode_cursor(cursor)
    assert caught.value.code == "invalid_cursor"


def test_post_between_pages_does_not_shift_cursor() -> None:
    messages = [
        {"ts": f"{second}.000000", "text": str(second)} for second in range(7, 11)
    ]
    first, cursor = history_page(messages, None, limit=2)
    assert [message["ts"] for message in first] == ["10.000000", "9.000000"]
    assert decode_cursor(cursor) == "8.000000"
    messages.append({"ts": "11.000000", "text": "new"})
    second, cursor = history_page(messages, cursor, limit=2)
    assert [message["ts"] for message in second] == ["8.000000", "7.000000"]
    assert cursor == ""


def test_page_boundaries_and_default_limit() -> None:
    assert history_page([], None) == ([], "")
    messages = [{"ts": f"{second}.000000"} for second in range(1001)]
    assert history_page(messages, "") == history_page(messages, None)
    default, cursor = history_page(messages, None)
    assert len(default) == 100
    assert decode_cursor(cursor) == "900.000000"
    for limit in (-10, 0, 1, 999, 1000, 10**9):
        page, cursor = history_page(messages, None, limit)
        expected = max(1, min(limit, 999))
        assert len(page) == expected
        assert decode_cursor(cursor) == f"{1000 - expected}.000000"
    assert history_page(messages, encode_cursor("0.000000"), 100) == ([messages[0]], "")


def test_page_rejects_bad_or_unresolvable_cursor() -> None:
    for messages in ([], [{"ts": "9.000000"}]):
        for cursor in ("bad!", encode_cursor("8.000000")):
            with pytest.raises(ApiError, match="^invalid_cursor$"):
                history_page(messages, cursor)
