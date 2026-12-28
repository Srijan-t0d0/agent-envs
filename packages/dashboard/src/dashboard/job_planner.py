"""Offers what a job can be made of, and checks a job before the engine queues it.

Nothing here can cost money: a job names a fixed agent or a script, never a model.
"""

from pathlib import Path
from typing import Any

from dashboard.engine_models import JobChoices, JobRequest, TaskChoice, UnpaidAgent
from dashboard.errors import InvalidJobError

# Where evals/ keeps the scripts for a task called FAMILY-REST, such as chatter-post.
SCRIPT_PATTERNS = {
    UnpaidAgent.PYTHON: "{family}-{rest}/*.py",
    UnpaidAgent.TOOLS: "{family}/{rest}*-mcp.json",
    UnpaidAgent.VISUAL: "{family}/{rest}*-visual.json",
    UnpaidAgent.DESKTOP: "desktop/{rest}*.json",
}
# A desktop script has more steps than the engine allows without these.
AGENT_LIMITS = {UnpaidAgent.DESKTOP: {"action_limit": 50, "timeout": 600}}


class JobPlanner:
    def __init__(self, repository: Path) -> None:
        self.repository = repository.resolve()

    def list_choices(self) -> JobChoices:
        task_files = sorted(self.repository.glob("tasks/*/task.toml"))
        return JobChoices(
            tasks=[
                TaskChoice(
                    path=self._relative(task_file.parent),
                    name=task_file.parent.name,
                    scripts=self._list_scripts(task_file.parent.name),
                )
                for task_file in task_files
            ]
        )

    def plan(self, request: JobRequest) -> dict[str, Any]:
        """The job in the form that `rollout_engine submit` reads."""
        task_folders = [self._find_inside(path) for path in request.tasks]
        for path, folder in zip(request.tasks, task_folders, strict=True):
            if not (folder / "task.toml").is_file():
                raise InvalidJobError(f"{path} is not a task folder")
        agent: dict[str, Any] = {
            "kind": request.agent.value,
            **AGENT_LIMITS.get(request.agent, {}),
        }
        if request.agent in SCRIPT_PATTERNS:
            agent["script"] = {
                folder.name: self._find_script(request, path)
                for path, folder in zip(request.tasks, task_folders, strict=True)
            }
        return {
            "tasks": [self._relative(folder) for folder in task_folders],
            "agents": [agent],
            "repeats": request.repeats,
        }

    def _list_scripts(self, task_name: str) -> dict[UnpaidAgent, list[str]]:
        """Good scripts come first, because the first one is the page's choice."""
        family, _, rest = task_name.partition("-")
        return {
            agent: [
                self._relative(script)
                for folder in ("evals/good", "evals/bad")
                for script in sorted(
                    (self.repository / folder).glob(
                        pattern.format(family=family, rest=rest)
                    )
                )
            ]
            for agent, pattern in SCRIPT_PATTERNS.items()
        }

    def _find_script(self, request: JobRequest, task_path: str) -> str:
        script_path = request.scripts.get(task_path)
        if script_path is None:
            raise InvalidJobError(f"Choose a script for {task_path}")
        # Only what the page offers: other files here can be what an agent once wrote.
        script = self._relative(self._find_inside(script_path))
        offered = self._list_scripts(Path(task_path).name)[request.agent]
        if script not in offered:
            raise InvalidJobError(f"{script_path} is not a script for this agent")
        return script

    def _find_inside(self, path: str) -> Path:
        """Links are followed first, so one cannot lead out of the repository."""
        try:
            found = (self.repository / path).resolve()
        except (OSError, ValueError):  # such as a null byte
            raise InvalidJobError("This is not a path") from None
        if not found.is_relative_to(self.repository):
            raise InvalidJobError(f"{path} is outside the repository")
        return found

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.repository).as_posix()
