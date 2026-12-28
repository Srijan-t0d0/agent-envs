"""Fill an empty Gitea through its API.

Runs while the image is built, inside the Gitea image, so it uses only the
standard library.
"""

import base64
import json
import sys
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

from gitea_world.model import ORG, REPO, Issue, Label, User, World
from gitea_world.tasks import WORLDS

ApiCall = Callable[..., Any]
REPOSITORY_PATH = f"/repos/{ORG}/{REPO}"


def connect(url: str, token: str) -> ApiCall:
    """Return a function that makes one JSON API call; sudo acts as another user."""

    def call(
        method: str, path: str, body: object = None, sudo: str | None = None
    ) -> Any:
        request = urllib.request.Request(
            f"{url}/api/v1{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"token {token}",
                "Content-Type": "application/json",
                **({"Sudo": sudo} if sudo else {}),
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
        return json.loads(data) if data else None

    return call


def create_people(call: ApiCall, users: tuple[User, ...]) -> None:
    for user in users:
        call(
            "POST",
            "/admin/users",
            {
                "username": user.login,
                "full_name": user.full_name,
                "email": f"{user.login}@harbourline.example",
                "password": f"seed-only-{user.login}",
                "must_change_password": False,
            },
        )


def create_repository(call: ApiCall, world: World) -> None:
    call("POST", "/orgs", {"username": ORG, "visibility": "public"})
    call("POST", f"/orgs/{ORG}/repos", {"name": REPO, "default_branch": "main"})
    for user in world.users:
        if user.maintainer:
            call(
                "PUT",
                f"{REPOSITORY_PATH}/collaborators/{user.login}",
                {"permission": "write"},
            )
    for file_path, text in world.files.items():
        call(
            "POST",
            f"{REPOSITORY_PATH}/contents/{quote(file_path)}",
            {
                "content": base64.b64encode(text.encode()).decode(),
                "message": f"Add {file_path}",
                "branch": "main",
            },
        )


def create_labels(call: ApiCall, labels: tuple[Label, ...]) -> dict[str, int]:
    """Return each label's Gitea id by name."""
    return {
        label.name: call("POST", f"{REPOSITORY_PATH}/labels", asdict(label))["id"]
        for label in labels
    }


def open_issues(call: ApiCall, issues: tuple[Issue, ...]) -> None:
    """Create the bare issues one at a time: the order decides their numbers."""
    for number, issue in enumerate(issues, start=1):
        created = call(
            "POST",
            f"{REPOSITORY_PATH}/issues",
            {"title": issue.title, "body": issue.body},
            sudo=issue.author,
        )
        if created["number"] != number:
            raise RuntimeError(f"expected issue {number}, got {created['number']}")


def add_issue_details(
    call: ApiCall, label_ids: dict[str, int], number: int, issue: Issue
) -> None:
    issue_path = f"{REPOSITORY_PATH}/issues/{number}"
    if issue.labels:
        ids = sorted(label_ids[name] for name in issue.labels)
        call("PUT", f"{issue_path}/labels", {"labels": ids})
    if issue.assignee:
        call("PATCH", issue_path, {"assignees": [issue.assignee]})
    for comment in issue.comments:
        call(
            "POST",
            f"{issue_path}/comments",
            {"body": comment.body},
            sudo=comment.author,
        )
    if issue.closed_at:
        call("PATCH", issue_path, {"state": "closed"})


def fill_server(call: ApiCall, world: World) -> None:
    create_people(call, world.users)
    create_repository(call, world)
    label_ids = create_labels(call, world.labels)
    open_issues(call, world.issues)
    with ThreadPoolExecutor(4) as pool:
        details = [
            pool.submit(add_issue_details, call, label_ids, number, issue)
            for number, issue in enumerate(world.issues, start=1)
        ]
    for detail in details:
        detail.result()


def main() -> None:
    url, token_file, world_name = sys.argv[1:]
    fill_server(connect(url, Path(token_file).read_text().strip()), WORLDS[world_name])


if __name__ == "__main__":
    main()
