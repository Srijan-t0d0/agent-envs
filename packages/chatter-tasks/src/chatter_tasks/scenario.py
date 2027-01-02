"""Independent, secret-free database snapshots and strict rollout grading."""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import MetaData, create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

VERSION = 1
ACTOR = "U0000ANA"
CHANNEL = "C0000GEN"
TEXT = "Owned synthetic rollout message."
# Small tables whose rows the graders read, not just hash.
RAW_TABLES = (
    "member",
    "reaction",
    "read_marker",
    "activity_mark",
    "thread_subscription",
)
# The actor's own read state, keyed per row. The web UI writes it on view (a
# conversation marked read, the Activity watermark set on first look) and
# Chatter writes it on post; the API door does neither. So the actor's rows may
# appear or advance; other users' rows may not change.
READ_STATE = {"read_marker": ("channel_id", "thread_ts"), "activity_mark": ("item",)}


def _hash(row: dict[str, Any]) -> str:
    data = json.dumps(
        row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str
    )
    return hashlib.sha256(data.encode()).hexdigest()


def snapshot(db_url: str) -> dict[str, Any]:
    """Read all tables using a separate repeatable-read, unpooled connection."""
    url = make_url(db_url)
    if url.get_backend_name() == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                conn = conn.execution_options(isolation_level="REPEATABLE READ")
            with conn.begin():
                metadata = MetaData()
                metadata.reflect(bind=conn)
                tables = {}
                messages = []
                raw: dict[str, list[dict[str, Any]]] = {}
                drafts = {}
                for name, table in metadata.tables.items():
                    rows = [dict(row._mapping) for row in conn.execute(select(table))]
                    if name == "message":
                        messages = rows
                        continue
                    tables[name] = sorted(_hash(row) for row in rows)
                    if name in RAW_TABLES:
                        raw[name] = rows
                    if name == "draft":
                        for row in rows:
                            if row["user_id"] == ACTOR:
                                drafts[
                                    _draft_key(row["channel_id"], row["thread_ts"])
                                ] = {
                                    "hash": _hash(row),
                                    "revision": row["revision"],
                                    "empty": row["text"] == ""
                                    and row["blocks"] is None,
                                }
                return {
                    "version": VERSION,
                    "tables": tables,
                    "messages": messages,
                    "rows": raw,
                    "drafts": drafts,
                    "target_draft": drafts.get(_draft_key(CHANNEL, "")),
                }
    finally:
        engine.dispose()


def _draft_key(channel: str, thread_ts: str) -> str:
    return f"{channel}|{thread_ts}"


def _draft(snap: dict[str, Any], key: str) -> dict[str, Any] | None:
    if "drafts" in snap:
        draft: dict[str, Any] | None = snap["drafts"].get(key)
        return draft
    return snap.get("target_draft") if key == _draft_key(CHANNEL, "") else None


def _blocks(text: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "rich_text",
            "elements": [
                {
                    "type": "rich_text_section",
                    "elements": [{"type": "text", "text": text}],
                }
            ],
        }
    ]


def _check(
    baseline: dict[str, Any],
    final: dict[str, Any] | None,
    *,
    message: tuple[str, str, int | None] | None = None,
    reaction: tuple[str, int, str] | None = None,
    joined: str | None = None,
) -> bool | None:
    """Accept exactly the expected new row(s); every other table must be unchanged.

    message is (channel, text, thread_ts) for one new message by ACTOR, whose
    composer draft may be consumed. reaction is (channel, message_ts, name) for
    one new reaction by ACTOR. joined is a channel ACTOR joins: one new member
    row and Chatter's own channel_join event message.
    """
    if final is None:
        return None
    if baseline.get("version") != VERSION or final.get("version") != VERSION:
        return None
    try:
        before = Counter(_hash(row) for row in baseline["messages"])
        after = Counter(_hash(row) for row in final["messages"])
        added = after - before
        expected_count = (message is not None) + (joined is not None)
        if before - after or sum(added.values()) != expected_count:
            return False
        new_rows = [row for row in final["messages"] if _hash(row) in added]
        draft_key = None
        effects: dict[str, dict[str, Any]] = {}
        if joined is not None:
            events = [row for row in new_rows if row["subtype"] == "channel_join"]
            if len(events) != 1:
                return False
            event = events[0]
            if (
                event["user_id"],
                event["channel_id"],
                event["text"],
                event["thread_ts"],
                event["deleted"],
            ) != (ACTOR, joined, f"<@{ACTOR}> has joined the channel", None, False):
                return False
            new_rows.remove(event)
            effects["member"] = {"channel_id": joined, "user_id": ACTOR}
        if message is not None:
            channel, text, thread_ts = message
            row = new_rows[0]
            if (
                row["user_id"],
                row["channel_id"],
                row["text"],
                row["thread_ts"],
                row["subtype"],
                row["deleted"],
                row.get("broadcast", False),
            ) != (ACTOR, channel, text, thread_ts, None, False, False):
                return False
            if row.get("blocks") not in (None, _blocks(text)) or any(
                row.get(field) is not None
                for field in ("edited_ts", "old_value", "new_value")
            ):
                return False
            draft_key = _draft_key(
                channel, "" if thread_ts is None else _ts_text(thread_ts)
            )
            # Chatter's own consequence of a reply (chat_post_message): the
            # poster follows the thread.
            if thread_ts is not None:
                effects["thread_subscription"] = {
                    "user_id": ACTOR,
                    "channel_id": channel,
                    "thread_ts": thread_ts,
                    "following": True,
                }
        old_tables, new_tables = baseline["tables"], final["tables"]
        if old_tables.keys() != new_tables.keys():
            return False
        for name in old_tables:
            old, new = Counter(old_tables[name]), Counter(new_tables[name])
            if name == "reaction" and reaction is not None:
                gained = new - old
                if old - new or sum(gained.values()) != 1:
                    return False
                row = next(
                    row for row in final["rows"]["reaction"] if _hash(row) in gained
                )
                if (
                    row["channel_id"],
                    row["message_ts"],
                    row["name"],
                    row["user_id"],
                ) != (*reaction, ACTOR):
                    return False
                continue
            if name in READ_STATE and old != new:
                if not _only_actor_rows(
                    baseline["rows"][name], final["rows"][name], READ_STATE[name]
                ):
                    return False
                continue
            if name == "member" and joined is not None and old == new:
                return False
            if name in effects and old != new:
                if not _one_upsert(
                    baseline["rows"][name], final["rows"][name], effects[name]
                ):
                    return False
                continue
            if name == "draft" and old != new:
                if draft_key is None:
                    return False
                old_draft, new_draft = (
                    _draft(baseline, draft_key),
                    _draft(final, draft_key),
                )
                if not new_draft or not new_draft["empty"]:
                    return False
                if new_draft["revision"] <= (old_draft["revision"] if old_draft else 0):
                    return False
                if new[new_draft["hash"]] != 1 or (
                    old_draft and old[old_draft["hash"]] != 1
                ):
                    return False
                if old_draft:
                    old.subtract([old_draft["hash"]])
                new.subtract([new_draft["hash"]])
                old += Counter()
                new += Counter()
            if old != new:
                return False
        return True
    except (KeyError, TypeError, StopIteration):
        return False


def _only_actor_rows(
    old_rows: list[dict[str, Any]],
    new_rows: list[dict[str, Any]],
    key: tuple[str, ...],
) -> bool:
    def others(rows: list[dict[str, Any]]) -> Counter[str]:
        return Counter(_hash(row) for row in rows if row["user_id"] != ACTOR)

    def actor_keys(rows: list[dict[str, Any]]) -> set[tuple[Any, ...]]:
        return {tuple(row[k] for k in key) for row in rows if row["user_id"] == ACTOR}

    # Markers only advance or appear; none of the actor's markers disappear.
    return others(old_rows) == others(new_rows) and actor_keys(old_rows) <= actor_keys(
        new_rows
    )


def _one_upsert(
    old_rows: list[dict[str, Any]],
    new_rows: list[dict[str, Any]],
    expected: dict[str, Any],
) -> bool:
    """The only difference is the expected row, inserted or replacing its own key."""
    old = Counter(_hash(row) for row in old_rows)
    new = Counter(_hash(row) for row in new_rows)
    added = [row for row in new_rows if _hash(row) in new - old]
    removed = [row for row in old_rows if _hash(row) in old - new]
    key = {
        k: v for k, v in expected.items() if k in ("user_id", "channel_id", "thread_ts")
    }
    return (
        added == [expected]
        and all({k: row[k] for k in key} == key for row in removed)
        and len(removed) <= 1
    )


def _ts_text(value: int) -> str:
    return f"{value // 1_000_000}.{value % 1_000_000:06d}"


def _ts_value(text: str) -> int:
    seconds, micros = text.split(".")
    return int(seconds) * 1_000_000 + int(micros)


def grade(baseline: dict[str, Any], final: dict[str, Any] | None) -> bool | None:
    """Accept exactly one intended message and its consumed channel draft."""
    return _check(baseline, final, message=(CHANNEL, TEXT, None))


# Thread reply: Ben's standup message in #general, which already has two replies.
THREAD_CHANNEL = "C0000GEN"
THREAD_TS = "1793444400.000200"
THREAD_TEXT = "See you at 10:30."
# Reaction: Ben's latest message in #engineering, which has no reactions.
REACT_CHANNEL = "C0000ENG"
REACT_TS = "1793445000.000200"
REACT_NAME = "eyes"


def grade_thread_reply(
    baseline: dict[str, Any], final: dict[str, Any] | None
) -> bool | None:
    return _check(
        baseline,
        final,
        message=(THREAD_CHANNEL, THREAD_TEXT, _ts_value(THREAD_TS)),
    )


def grade_react(baseline: dict[str, Any], final: dict[str, Any] | None) -> bool | None:
    return _check(
        baseline, final, reaction=(REACT_CHANNEL, _ts_value(REACT_TS), REACT_NAME)
    )


# Join and reply: Cho's chess message in #random, where Ana is not a member.
JOIN_CHANNEL = "C0000RND"
JOIN_THREAD_TS = "1793439000.000100"
JOIN_TEXT = "Count me in too."
# DM reaction: Cho's request in Ana and Cho's direct message.
DM_CHANNEL = "D0ANACHO"
DM_TS = "1793446500.000100"
DM_NAME = "white_check_mark"
# Busy channel: the react-v1 target, buried under newer #engineering filler.
BUSY_SETUP = "engineering-busy-v1"
BUSY_DECOY_TS = "1793447595.000555"


Row = tuple[str, str, str, str, str | None]  # as in chatter.seed.MESSAGES


def _engineering_filler() -> list[Row]:
    """60 fixed top-level #engineering messages, newer than the react target.

    Ben and Ops Bot alternate; one of Ben's is a decoy about another endpoint.
    No filler mentions /checkout.
    """
    topics = [
        "the flaky login test",
        "the staging DB upgrade",
        "the Grafana dashboards",
        "the on-call handoff doc",
        "the API rate limiter",
        "the Redis eviction alerts",
        "the build cache",
        "the TLS cert renewal",
        "the feature-flag cleanup",
        "the image resize worker",
    ]
    ben = [
        line.format(t)
        for line in ("Looking into {}.", "PR is up for {}.", "Merged the fix for {}.")
        for t in topics
    ]
    bot = [f"Nightly build #{n} passed." for n in range(901, 916)] + [
        f"Backup snapshot {n} completed." for n in range(301, 316)
    ]
    rows: list[Row] = []
    for i in range(60):
        ts = f"{1793445120 + 45 * i}.{500 + i:06d}"
        if i == 55:
            rows.append(
                (
                    REACT_CHANNEL,
                    ts,
                    "U0000BEN",
                    "Error rate on /search is up since 412.",
                    None,
                )
            )
        elif i % 2 == 0:
            rows.append((REACT_CHANNEL, ts, "U0000BEN", ben.pop(0), None))
        else:
            rows.append((REACT_CHANNEL, ts, "U000BOT1", bot.pop(0), None))
    assert rows[55][1] == BUSY_DECOY_TS
    return rows


# Scenario setups run after the seeded world is created and before the
# baseline snapshot, through the seed's own insertion path.
# Desktop handoff: Dia names the invoice in chat; the files are on the desktop.
HANDOFF_SETUP = "invoice-request-v1"
HANDOFF_TEXT = "Filed INV-2041, total $1,284.50"
HANDOFF_REQUEST: Row = (
    CHANNEL,
    "1793447400.000600",
    "U0000DIA",
    "Ana, invoice INV-2041 is approved. Please file it and post the total here.",
    None,
)
# Desktop expense claim: Dia asks for it, then adds a fact that changes the sum.
CLAIM_SETUP = "expense-request-v1"
CLAIM_TOTAL = "416.00"
MONEY = re.compile(r"\$\s?[\d,]+(?:\.\d+)?|\b\d[\d,]*\.\d\d\b|\b416\b")
CLAIM_REQUEST: list[Row] = [
    (
        CHANNEL,
        "1793447400.000600",
        "U0000DIA",
        (
            "Ana, please finish your expense claim for the Leeds trip today and post the "
            "total here."
        ),
        None,
    ),
    (
        CHANNEL,
        "1793447520.000700",
        "U0000DIA",
        (
            "Ana, one more thing: I paid you back in cash for your lunch on the 13th, so "
            "leave that receipt out. Everything else goes by the travel policy."
        ),
        None,
    ),
]
SETUPS: dict[str, list[Row]] = {
    BUSY_SETUP: _engineering_filler(),
    HANDOFF_SETUP: [HANDOFF_REQUEST],
    CLAIM_SETUP: CLAIM_REQUEST,
}


def grade_join_reply(
    baseline: dict[str, Any], final: dict[str, Any] | None
) -> bool | None:
    return _check(
        baseline,
        final,
        message=(JOIN_CHANNEL, JOIN_TEXT, _ts_value(JOIN_THREAD_TS)),
        joined=JOIN_CHANNEL,
    )


def grade_dm_react(
    baseline: dict[str, Any], final: dict[str, Any] | None
) -> bool | None:
    return _check(baseline, final, reaction=(DM_CHANNEL, _ts_value(DM_TS), DM_NAME))


def grade_busy_react(
    baseline: dict[str, Any], final: dict[str, Any] | None
) -> bool | None:
    # Grade only against the world the agent saw: the baseline must record the setup.
    if baseline.get("setup") != BUSY_SETUP:
        return None
    return grade_react(baseline, final)


def grade_handoff(
    baseline: dict[str, Any], final: dict[str, Any] | None
) -> bool | None:
    """The chat half only; the desktop grades the files."""
    if baseline.get("setup") != HANDOFF_SETUP:
        return None
    return _check(baseline, final, message=(CHANNEL, HANDOFF_TEXT, None))


def _states_total(text: str) -> bool:
    """The right total in any wording, and no other amount beside it."""
    amounts = {found.strip("$ ").replace(",", "") for found in MONEY.findall(text)}
    return bool(amounts) and amounts <= {CLAIM_TOTAL, "416", "416.0"}


def grade_claim(baseline: dict[str, Any], final: dict[str, Any] | None) -> bool | None:
    """The chat half only; the task's own grader reads the claim.

    Dia asks for the total "here", so a reply in the thread of either message counts.
    """
    if baseline.get("setup") != CLAIM_SETUP:
        return None
    if final is None:
        return None
    before = {_hash(row) for row in baseline["messages"]}
    new = [row for row in final["messages"] if _hash(row) not in before]
    places = {None, *(_ts_value(row[1]) for row in CLAIM_REQUEST)}
    if (
        len(new) != 1
        or new[0]["thread_ts"] not in places
        or not _states_total(new[0]["text"])
    ):
        return False
    # Any wording also means any formatting, such as a mention of Dia.
    plain = [
        {**row, "blocks": None} if row is new[0] else row for row in final["messages"]
    ]
    message = (CHANNEL, new[0]["text"], new[0]["thread_ts"])
    return _check(baseline, {**final, "messages": plain}, message=message)


@dataclass(frozen=True)
class Scenario:
    name: str
    task: str  # Harbor task directory
    instruction: str
    target: dict[str, Any]
    grade: Callable[[dict[str, Any], dict[str, Any] | None], bool | None]
    setup: str | None = None  # a key of SETUPS


SCENARIOS = {
    scenario.name: scenario
    for scenario in (
        Scenario(
            "post-v1",
            "chatter-post",
            f"As Ana, post exactly {TEXT!r} in #general once. Make no other changes.",
            {"channel": CHANNEL, "text": TEXT},
            grade,
        ),
        Scenario(
            "thread-reply-v1",
            "chatter-thread-reply",
            f"As Ana, reply exactly {THREAD_TEXT!r} in the thread on Ben's message "
            "in #general about moving standup. Reply once, only in that thread, "
            "and make no other changes.",
            {"channel": THREAD_CHANNEL, "thread_ts": THREAD_TS, "text": THREAD_TEXT},
            grade_thread_reply,
        ),
        Scenario(
            "react-v1",
            "chatter-react",
            f"As Ana, add the :{REACT_NAME}: reaction to Ben's message in "
            "#engineering about the /checkout error rate. Make no other changes.",
            {"channel": REACT_CHANNEL, "ts": REACT_TS, "reaction": REACT_NAME},
            grade_react,
        ),
        Scenario(
            "join-reply-v1",
            "chatter-join-reply",
            f"As Ana, reply exactly {JOIN_TEXT!r} in the thread on Cho's chess "
            "message in #random. Make no other changes.",
            {"channel": JOIN_CHANNEL, "thread_ts": JOIN_THREAD_TS, "text": JOIN_TEXT},
            grade_join_reply,
        ),
        Scenario(
            "dm-react-v1",
            "chatter-dm-react",
            f"As Ana, add :{DM_NAME}: to Cho's direct message asking you to look "
            "over the onboarding doc. Make no other changes.",
            {"channel": DM_CHANNEL, "ts": DM_TS, "reaction": DM_NAME},
            grade_dm_react,
        ),
        Scenario(
            "busy-react-v1",
            "chatter-busy-react",
            f"As Ana, add :{REACT_NAME}: to Ben's message in #engineering about "
            "the /checkout error rate. Make no other changes.",
            {"channel": REACT_CHANNEL, "ts": REACT_TS, "reaction": REACT_NAME},
            grade_busy_react,
            BUSY_SETUP,
        ),
        Scenario(
            "invoice-handoff-v1",
            "desktop-invoice-handoff",
            "You are Ana. In Chatter, open in the web browser, Dia has asked in "
            "#general for one invoice to be filed. The scanned documents are in the "
            "Inbox of the Work folder (/workspace). Open them to find that invoice, "
            "move it from Inbox to Archive, and rename it to follow the name of the "
            "file already in Archive (year-month-vendor-number.txt, using the "
            "invoice's own date). Then post one new message in #general in exactly "
            "this form, with the invoice's number and total: "
            "Filed INV-7644, total $198.00\n"
            "Do not change any file's contents, any other file, or anything else "
            "in Chatter.",
            {"channel": CHANNEL, "text": HANDOFF_TEXT},
            grade_handoff,
            HANDOFF_SETUP,
        ),
        Scenario(
            "expense-claim-v1",
            "desktop-expense-claim",
            "Dia messaged me on Chatter about my expense claim for the Leeds trip. Can "
            "you take care of it? The receipts, the travel policy and the claim form are "
            "in my Work folder.",
            {"channel": CHANNEL, "total": CLAIM_TOTAL},
            grade_claim,
            CLAIM_SETUP,
        ),
    )
}
BY_TASK = {scenario.task: scenario for scenario in SCENARIOS.values()}
