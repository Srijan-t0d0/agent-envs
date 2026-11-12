# Harbor Chatter post trial

This is a trusted, host-side, single-task environment, not a general shell or
security sandbox. It accepts only the Harbor verifier commands for this task.
The verifier script is a marker; independent SQL grading and owned teardown are
performed by `chatter_rollout.run_attempt`. Reward is 1 only for a true grade
and complete cleanup. A failed or interrupted cleanup can leave resources for
operator recovery; inspect the owned attempt receipt and journals.

Run from the repository root with `PYTHONPATH=evals` and the project virtualenv.
The following creates a real Harbor Trial. Replace image IDs, frontend build,
model, and provider with locally prepared, approved values. This makes paid
provider calls. Use a new attempt ID and trial directory on every run. For
browser code, supply the same attempt ID and prefix to the environment and agent.

```python
import asyncio, uuid
from pathlib import Path
from harbor.models.trial.config import (
    AgentConfig,
    EnvironmentConfig,
    TaskConfig,
    TrialConfig,
)
from harbor.trial.trial import Trial


async def main():
    ident = uuid.uuid4().hex
    mode = "browser_code"  # or "visual"
    provider = "openrouter"  # or "openai"; choose model accordingly
    image = "sha256:" + "..."  # immutable local browser code image ID
    config = TrialConfig(
        task=TaskConfig(path=Path("tasks/chatter-post").resolve()),
        trials_dir=Path("trials/chatter").resolve(),
        agent=AgentConfig(
            import_path=(
                "browser_agent:BrowserCodeAgent"
                if mode == "browser_code"
                else "browser_agent:VisualAgent"
            ),
            model_name="MODEL",
            kwargs={
                "cost_approved": True,
                "provider": provider,
                **(
                    {"image": image, "container_prefix": f"rollout-{ident}-code"}
                    if mode == "browser_code"
                    else {}
                ),
            },
        ),
        environment=EnvironmentConfig(
            import_path="chatter_environment:ChatterEnvironment",
            kwargs={
                "postgres_image": "sha256:...",
                "frontend": "/absolute/frontend/dist",
                "runtime_root": "/absolute/private/attempts",
                "attempt_id": ident,
                "mode": mode,
                "code_image": image if mode == "browser_code" else None,
            },
        ),
    )
    result = await (await Trial.create(config)).run()
    print(result.model_dump_json(indent=2))


asyncio.run(main())
```

Set `OPENROUTER_API_KEY` or `OPENAI_API_KEY` in the runner environment.
For OpenRouter, optionally add `"only": "PROVIDER"` to agent kwargs. Repeat
with each mode and provider for four trials, using fresh IDs each time.
The task and environment
must use a shared verifier; separate verifier environments, shell commands,
mounts, multi-step tasks, arbitrary transfers, and regrading are unsupported.
The browser-code sandbox requires the existing sbx setup. `run_attempt` bounds
the entire external execution phase to 300 seconds; configure agent and Harbor
timeouts to leave time for setup, verification and cleanup. A journal prefix
or image mismatch fails verification and requires operator inspection; never
rewrite resource identities to force cleanup.
