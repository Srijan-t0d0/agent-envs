"""Write down in progress.jsonl when an attempt starts each stage."""

from enum import StrEnum
from pathlib import Path

from rollout_engine.evidence.json_lines import append_record


class Event(StrEnum):
    """Harbor's names, so that a viewer reads both kinds of run alike."""

    START = "start"
    ENVIRONMENT_START = "environment-start"
    AGENT_START = "agent-start"
    AGENT_END = "agent-end"
    VERIFICATION_START = "verification-start"
    END = "end"


def record_progress(folder: Path, event: Event) -> None:
    append_record(folder / "progress.jsonl", event=event)
