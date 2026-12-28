"""Describes a rollout that is still running, from the steps saved so far."""

from dashboard.models import LiveRollout, Rollout, Step, TokenUsage


def describe_live_rollout(rollout: Rollout, steps: list[Step]) -> LiveRollout:
    step_tokens = [step.tokens for step in steps if step.tokens]
    step_costs = [step.cost_usd for step in steps if step.cost_usd is not None]
    so_far = {
        "turns": len(steps),
        "cost_usd": sum(step_costs) if step_costs else None,
        "tokens": _add_tokens(step_tokens) if step_tokens else None,
        "latest_message": _describe_latest(steps[-1]) if steps else None,
    }
    return LiveRollout.model_validate(rollout.model_dump() | so_far)


def _add_tokens(usages: list[TokenUsage]) -> TokenUsage:
    return TokenUsage(
        input=sum(usage.input for usage in usages),
        cached=sum(usage.cached for usage in usages),
        output=sum(usage.output for usage in usages),
    )


def _describe_latest(step: Step) -> str | None:
    if step.message:
        return step.message
    if step.action:
        return step.action.kind.replace("_", " ")
    return ", ".join(call.tool_name for call in step.tool_calls) or None
