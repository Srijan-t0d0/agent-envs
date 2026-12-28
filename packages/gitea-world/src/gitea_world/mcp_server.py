"""The agent's tools: a small set of typed calls to Gitea, made as one maintainer.

Gitea quietly ignores some mistakes, such as filtering by a label that does not
exist. The tools check those first, so an agent is never told something untrue.

Each time Gitea cannot be reached, a line goes to the outage log. The verifier reads
it, because such an attempt says nothing about the agent.
"""

import base64
import sys
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from gitea_world.model import ORG, REPO

PAGE_SIZE = 20


def summarize_issue(issue: dict[str, Any]) -> dict[str, object]:
    return {
        "number": issue["number"],
        "title": issue["title"],
        "state": issue["state"],
        "author": issue["user"]["login"],
        "labels": sorted(label["name"] for label in issue["labels"]),
        "assignees": sorted(user["login"] for user in issue["assignees"] or []),
        "created_at": issue["created_at"],
        "comments": issue["comments"],
    }


def build_server(http: httpx.Client, outage_log: Path) -> MCPServer:
    """Build the tools over a client whose base URL and token are already set."""
    server = MCPServer("Gitea")
    repository_path = f"/api/v1/repos/{ORG}/{REPO}"

    def request_gitea(method: str, path: str, **options: Any) -> httpx.Response:
        try:
            response = http.request(method, f"{repository_path}{path}", **options)
        except httpx.TransportError as error:
            with outage_log.open("a") as log:
                log.write(f"{type(error).__name__} on {method} {path}\n")
            raise ToolError(f"gitea_unreachable: {type(error).__name__}") from error
        if response.is_success:
            return response
        try:
            detail = response.json().get("message") or response.reason_phrase
        except ValueError:
            detail = response.reason_phrase
        raise ToolError(f"gitea_{response.status_code}: {detail}")

    def check_labels(names: list[str]) -> None:
        known = {
            label["name"]
            for label in request_gitea("GET", "/labels", params={"limit": 50}).json()
        }
        unknown = sorted(set(names) - known)
        if unknown:
            raise ToolError(
                f"unknown_label: {', '.join(unknown)}. Known: {', '.join(sorted(known))}"
            )

    def read_issue(number: int) -> dict[str, object]:
        issue = request_gitea("GET", f"/issues/{number}").json()
        comments = request_gitea("GET", f"/issues/{number}/comments").json()
        return {
            **summarize_issue(issue),
            "body": issue["body"],
            "comments": [
                {
                    "author": comment["user"]["login"],
                    "created_at": comment["created_at"],
                    "body": comment["body"],
                }
                for comment in comments
            ],
        }

    @server.tool()
    def search_issues(
        state: Literal["open", "closed", "all"] = "open",
        labels: list[str] | None = None,
        text: str | None = None,
        page: int = 1,
    ) -> dict[str, object]:
        """List issues, newest first. An issue must have every label given."""
        if page < 1:
            raise ToolError("bad_page: pages start at 1")
        if labels:
            check_labels(labels)
        response = request_gitea(
            "GET",
            "/issues",
            params={
                "state": state,
                "type": "issues",
                "labels": ",".join(labels or []),
                "q": text or "",
                "page": page,
                "limit": PAGE_SIZE,
            },
        )
        total = int(response.headers["X-Total-Count"])
        return {
            "issues": [summarize_issue(issue) for issue in response.json()],
            "total": total,
            "next_page": page + 1 if page * PAGE_SIZE < total else None,
        }

    @server.tool()
    def get_issue(number: int) -> dict[str, object]:
        """Read one issue in full, with its comments, oldest first."""
        return read_issue(number)

    @server.tool()
    def read_file(path: str) -> str:
        """Read a text file from the repository's main branch."""
        data = request_gitea("GET", f"/contents/{quote(path)}").json()
        if not isinstance(data, dict) or data.get("type") != "file":
            raise ToolError(f"not_a_file: {path}")
        return base64.b64decode(data["content"]).decode()

    @server.tool()
    def set_labels(number: int, labels: list[str]) -> dict[str, object]:
        """Replace all of an issue's labels with the ones given."""
        check_labels(labels)
        request_gitea("PUT", f"/issues/{number}/labels", json={"labels": labels})
        return read_issue(number)

    @server.tool()
    def set_assignees(number: int, assignees: list[str]) -> dict[str, object]:
        """Replace everyone assigned to an issue with the logins given."""
        request_gitea("PATCH", f"/issues/{number}", json={"assignees": assignees})
        return read_issue(number)

    @server.tool()
    def set_state(number: int, state: Literal["open", "closed"]) -> dict[str, object]:
        """Close or reopen an issue."""
        request_gitea("PATCH", f"/issues/{number}", json={"state": state})
        return read_issue(number)

    @server.tool()
    def add_comment(number: int, body: str) -> dict[str, object]:
        """Post a comment on an issue."""
        request_gitea("POST", f"/issues/{number}/comments", json={"body": body})
        return read_issue(number)

    return server


def main() -> None:
    url, token_file, outage_log = sys.argv[1:]
    token = Path(token_file).read_text().strip()
    Path(
        outage_log
    ).touch()  # an empty log means "no outage"; a missing one, no evidence
    with httpx.Client(
        base_url=url, headers={"Authorization": f"token {token}"}, timeout=15
    ) as http:
        build_server(http, Path(outage_log)).run(
            transport="streamable-http", host="0.0.0.0"
        )


if __name__ == "__main__":
    main()
