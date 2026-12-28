"""Write down in steps.jsonl how long each step of an attempt took."""

import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from rollout_engine.evidence.json_lines import append_record

logger = logging.getLogger(__name__)


class Step(StrEnum):
    BUILD_IMAGES = "build-images"
    PUSH_IMAGES = "push-images"
    CREATE_PODS = "create-pods"
    START_CONTAINERS = "start-containers"
    WAIT_UNTIL_HEALTHY = "wait-until-healthy"
    BUILD_HARNESS = "build-harness"
    COPY_HARNESS = "copy-harness"
    INSTALL_HARNESS = "install-harness"
    STOP_AGENT = "stop-agent"
    SAVE_STATE = "save-state"
    RUN_GRADER = "run-grader"
    DELETE_WORLD = "delete-world"


@contextmanager
def step_timed(folder: Path, step: Step) -> Generator[None]:
    """Record the step when the block ends, also when it fails or is cancelled.

    A step that is done in parts has a line for each part.
    """
    started_at = datetime.now(UTC).isoformat()
    started = time.monotonic()
    has_failed = True
    try:
        yield
        has_failed = False
    finally:
        try:
            append_record(
                folder / "steps.jsonl",
                name=step,
                started_at=started_at,
                seconds=time.monotonic() - started,
                has_failed=has_failed,
            )
        except OSError as error:  # a missing measurement is no failure
            logger.warning("Step %s not recorded: %s", step, type(error).__name__)
