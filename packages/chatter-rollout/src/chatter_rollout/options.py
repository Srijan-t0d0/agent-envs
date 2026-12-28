"""The settings of one attempt, checked once before anything is created."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from chatter_rollout.scenario import SCENARIOS

# Drives one agent against the URL and leaves its summary.json in the folder.
Agent = Callable[[str, Path], Awaitable[None]]

MODES = {"visual", "browser_code", "mcp", "desktop"}
FAULTS = {"none", "setup", "setup_hold", "agent", "hold", "cleanup"}


def is_image_id(image: str | None) -> bool:
    return image is not None and bool(re.fullmatch(r"sha256:[0-9a-f]{64}", image))


@dataclass(frozen=True, kw_only=True)
class AttemptOptions:
    root: Path
    postgres_image: str
    frontend: Path
    mode: str = "visual"
    scenario: str = "post-v1"
    code_image: str | None = None
    attempt_id: str | None = None
    fault: str = "none"
    setup_timeout: float = 60
    execution_timeout: float | None = None
    verification_timeout: float = 35
    cleanup_timeout: float = 45
    # Without one, a fixed script plays the agent (the custom queue's only choice).
    external_agent: Agent | None = None

    def __post_init__(self) -> None:
        if not is_image_id(self.postgres_image):
            raise ValueError("Supply an immutable, already local PostgreSQL image ID")
        if self.mode not in MODES:
            raise ValueError("Unsupported agent mode")
        if self.scenario not in SCENARIOS:
            raise ValueError("Unknown scenario")
        if self.external_agent is None and (
            self.mode in {"mcp", "desktop"} or self.scenario != "post-v1"
        ):
            raise ValueError("This mode or scenario requires an external agent")
        if self.mode == "browser_code" and not is_image_id(self.code_image):
            raise ValueError("Code mode requires an immutable local worker image")
        if self.attempt_id is not None and not re.fullmatch(
            r"[0-9a-f]{32}", self.attempt_id
        ):
            raise ValueError("Invalid attempt ID")
        if self.fault not in FAULTS:
            raise ValueError("Unknown injected fault")
        # A desktop attempt is bounded by its steps, so its time limit is a wide net.
        longest = 1800 if self.mode == "desktop" else 300
        if not 0 < self.agent_timeout <= longest or any(
            not 0 < limit <= 300
            for limit in (
                self.setup_timeout,
                self.verification_timeout,
                self.cleanup_timeout,
            )
        ):
            raise ValueError(
                "Phase deadlines must be positive and at most 300 seconds "
                "(1800 for desktop execution)"
            )

    @property
    def agent_timeout(self) -> float:
        if self.execution_timeout is not None:
            return self.execution_timeout
        return 300 if self.mode == "browser_code" else 50
