"""Adds up what one run took: time, tokens, money, CPU and memory."""

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

from dashboard.files import read_json_object
from dashboard.json_values import (
    nested_value,
    number_or_none,
    text_or_none,
    time_or_none,
)
from dashboard.models import (
    Latency,
    Performance,
    RunSetup,
    StageTime,
    Step,
    TokenUsage,
    ToolLatency,
    TrialSummary,
)
from dashboard.resources import read_resource_usage

STAGE_NAMES = {
    "environment_setup": "Start environment",
    "agent_setup": "Set up agent",
    "agent_execution": "Agent works",
    "verifier": "Grade",
}
SECRET_WORDS = ("key", "token", "secret", "password")


def read_performance(
    trial_folder: Path, summary: TrialSummary, steps: list[Step], reasoning: int | None
) -> Performance:
    result = read_json_object(trial_folder / "result.json")
    return measure_performance(
        setup=_read_setup(trial_folder, result, summary, steps),
        stages=_read_stages(result),
        steps=steps,
        tokens=summary.tokens,
        reasoning_tokens=reasoning,
        cost_usd=summary.cost_usd,
        resources_file=trial_folder / "resources.jsonl",
    )


def measure_performance(
    *,
    setup: RunSetup,
    stages: list[StageTime],
    steps: list[Step],
    tokens: TokenUsage | None,
    reasoning_tokens: int | None,
    cost_usd: float | None,
    resources_file: Path,
) -> Performance:
    return Performance(
        setup=setup,
        stages=stages,
        model_latency=_summarize_latency(
            [step.provider_seconds for step in steps if step.provider_seconds]
        ),
        tool_latency=_summarize_latency(
            [
                step.tool_seconds
                for step in steps
                if step.tool_calls and step.tool_seconds is not None
            ]
        ),
        tools=_summarize_tools(steps),
        tokens=tokens,
        reasoning_tokens=reasoning_tokens,
        cost_usd=cost_usd,
        resources=read_resource_usage(resources_file, steps),
    )


def _read_setup(
    trial_folder: Path,
    result: dict[str, Any] | None,
    summary: TrialSummary,
    steps: list[Step],
) -> RunSetup:
    config = read_json_object(trial_folder / "config.json")
    settings = nested_value(config, "agent", "kwargs")
    return RunSetup(
        agent=summary.agent,
        agent_version=text_or_none(nested_value(result, "agent_info", "version")),
        model=summary.model,
        providers=count_providers(steps),
        settings=without_secrets(settings if isinstance(settings, dict) else {}),
        task_checksum=text_or_none(nested_value(result, "task_checksum")),
    )


def count_providers(steps: list[Step]) -> dict[str, int]:
    """Who served the model, and how many replies each."""
    return dict(Counter(step.provider for step in steps if step.provider))


def without_secrets(settings: dict[str, Any]) -> dict[str, Any]:
    return {
        name: value
        for name, value in settings.items()
        if name != "script" and not any(word in name for word in SECRET_WORDS)
    }


def _read_stages(result: dict[str, Any] | None) -> list[StageTime]:
    stages = []
    for key, name in STAGE_NAMES.items():
        started_at = time_or_none(nested_value(result, key, "started_at"))
        finished_at = time_or_none(nested_value(result, key, "finished_at"))
        if started_at and finished_at:
            stages.append(
                StageTime(name=name, seconds=_between(started_at, finished_at))
            )
    return stages


def _between(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds()


def _summarize_latency(durations: list[float]) -> Latency | None:
    if not durations:
        return None
    return Latency(
        count=len(durations),
        total_seconds=sum(durations),
        median_seconds=median(durations),
        slowest_seconds=max(durations),
    )


def _summarize_tools(steps: list[Step]) -> list[ToolLatency]:
    """Each tool, slowest in total first."""
    durations: dict[str, list[float]] = defaultdict(list)
    for step in steps:
        for call in step.tool_calls:
            if (seconds := number_or_none(call.seconds)) is not None:
                durations[call.tool_name].append(seconds)
    tools = [
        ToolLatency(tool_name=tool_name, **latency.model_dump())
        for tool_name, tool_durations in durations.items()
        if (latency := _summarize_latency(tool_durations))
    ]
    return sorted(tools, key=lambda tool: tool.total_seconds, reverse=True)
