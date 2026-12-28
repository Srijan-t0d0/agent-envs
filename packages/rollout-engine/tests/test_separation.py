"""Harbor and this engine share the tasks and the agent loops, and nothing else."""

import ast
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]
ENGINE = "packages/rollout-engine/"


def imported(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


def repository_files() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=True,
    )
    return [f for f in listed.stdout.splitlines() if (REPOSITORY / f).is_file()]


def test_nothing_depends_on_the_engine() -> None:
    outside = [name for name in repository_files() if not name.startswith(ENGINE)]
    importing = [
        name
        for name in outside
        if name.endswith(".py") and "rollout_engine" in imported(REPOSITORY / name)
    ]
    assert importing == []
    # Tasks and jobs could also reach it by running a command or copying its files.
    running = [
        name
        for name in outside
        if name.startswith(("tasks/", "evals/"))
        and not name.endswith(".md")
        and any(
            word in (REPOSITORY / name).read_text(errors="ignore")
            for word in ("rollout_engine", "rollout-engine")
        )
    ]
    assert running == []


def test_the_engine_does_not_use_harbor() -> None:
    sources = (REPOSITORY / ENGINE / "src").rglob("*.py")
    used = {name for path in sources for name in imported(path)}
    assert not used & {"harbor", "browser_agent", "desktop_agent", "harness_agent"}
