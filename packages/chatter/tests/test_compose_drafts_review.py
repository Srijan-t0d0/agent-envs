"""Independent compose draft authorization and first-write race checks."""

import asyncio

import httpx

from chatter.ui import create_ui_app


def test_first_write_race_isolated_and_exact_send(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer xoxp-ana"},
            ) as client,
        ):
            base = {
                "id": "0f462fa4-600b-4b39-b54c-e15ac3f8430a",
                "users": ["U0000BEN"],
                "channel": "",
                "name": "",
                "expected_name": "",
                "text": "first",
                "revision": 0,
                "deleted": False,
            }
            first, second = [
                r.json()
                for r in await asyncio.gather(
                    client.post("/ui/compose-draft", json=base),
                    client.post("/ui/compose-draft", json=base | {"text": "second"}),
                )
            ]
            assert sorted([first["ok"], second["ok"]]) == [False, True]
            winner = first if first["ok"] else second
            loser = second if first["ok"] else first
            assert (
                loser["error"] == "draft_conflict" and loser["draft"] == winner["draft"]
            )
            saved = winner["draft"]
            isolated = (
                await client.get(
                    "/ui/compose-draft",
                    params={"id": saved["id"]},
                    headers={"Authorization": "Bearer xoxp-ben"},
                )
            ).json()
            assert (
                isolated["draft"]["text"] == "" and isolated["draft"]["revision"] == 0
            )
            for patch in (
                {"text": "different"},
                {"users": ["U0000DIA"]},
                {"name": "different"},
                {"expected_name": "different"},
                {"deleted": True, "text": ""},
            ):
                result = (
                    await client.post("/ui/compose-send", json=saved | patch)
                ).json()
                assert not result["ok"]
            assert (
                await client.get("/ui/compose-draft", params={"id": saved["id"]})
            ).json()["draft"] == saved
            hidden = base | {
                "id": "7f462fa4-600b-4b39-b54c-e15ac3f8430a",
                "users": [],
                "channel": "C0000LDS",
            }
            result = (
                await client.post(
                    "/ui/compose-draft",
                    json=hidden,
                    headers={"Authorization": "Bearer xoxp-ben"},
                )
            ).json()
            assert result["error"] == "channel_not_found"
            assert (
                await client.post(
                    "/ui/compose-send",
                    json=saved,
                    headers={"Authorization": "Bearer invalid"},
                )
            ).status_code == 401

    asyncio.run(run())
