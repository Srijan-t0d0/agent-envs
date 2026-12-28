"""The task's Compose file, together with the settings Harbor adds to it."""

import json
from pathlib import Path

from rollout_engine.task import MAIN, Task

# Harbor's base Compose file, which the task's own file is written to extend.
BASE = {
    MAIN: {
        "build": {"context": ""},
        "pull_policy": "build",
        "command": ["sh", "-c", "sleep infinity"],
    }
}


def compose_arguments(project: str, task: Path, folder: Path) -> list[str]:
    environment = task / "environment"
    return [
        *("compose", "--project-name", project),
        *("--project-directory", str(environment)),
        *("-f", str(folder / "compose.json")),
        *("-f", str(environment / "docker-compose.yaml")),
    ]


def save_base(task: Task, folder: Path) -> None:
    main = {**BASE[MAIN], "build": {"context": str(task.path / "environment")}}
    (folder / "compose.json").write_text(json.dumps({"services": {MAIN: main}}))
