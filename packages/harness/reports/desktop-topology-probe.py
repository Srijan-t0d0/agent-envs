"""Pre-implementation runtime gate. No desktop or acting-driver code."""

import asyncio
import json
import sys
import uuid
from pathlib import Path

import httpx

from harness.docker_cli import docker_command
from harness.errors import IsolationError
from harness.evidence import save

IMAGE = "sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30"


async def main():
    ident = uuid.uuid4().hex
    name = f"desktop-probe-{ident}"
    path = Path(sys.argv[1])
    path.mkdir(parents=True, exist_ok=False)
    receipt = {
        "attempt_id": ident,
        "container": name,
        "network": name,
        "image": IMAGE,
        "phase": "intent",
        "cleanup_errors": [],
    }
    save(path / "receipt.json", receipt)
    try:
        receipt["network_id"] = (
            (
                await docker_command(
                    "network",
                    "create",
                    "--internal",
                    "--label",
                    f"desktop.probe={ident}",
                    name,
                )
            )
            .decode()
            .strip()
        )
        save(path / "receipt.json", receipt)
        receipt["container_id"] = (
            (
                await docker_command(
                    "create",
                    "--pull",
                    "never",
                    "--name",
                    name,
                    "--label",
                    f"desktop.probe={ident}",
                    "--network",
                    name,
                    "--user",
                    "1000:1000",
                    "--read-only",
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges:true",
                    "--memory",
                    "128m",
                    "--memory-swap",
                    "128m",
                    "--cpus",
                    "0.5",
                    "--pids-limit",
                    "32",
                    "--tmpfs",
                    "/tmp:rw,nosuid,nodev,noexec,size=16m,mode=1777",
                    "--publish",
                    "127.0.0.1::6080",
                    IMAGE,
                    "python",
                    "-m",
                    "http.server",
                    "6080",
                    "--directory",
                    "/tmp",
                )
            )
            .decode()
            .strip()
        )
        save(path / "receipt.json", receipt)
        await docker_command("start", name)
        details = json.loads(await docker_command("inspect", name))[0]
        save(path / "runtime.json", details)
        save(
            path / "network.json",
            json.loads(await docker_command("network", "inspect", name))[0],
        )
        probe = """import json,socket
results={}
for host,port in [("1.1.1.1",443),("host.docker.internal",3128),("192.168.65.254",3128)]:
 try:
  with socket.create_connection((host,port),timeout=1): results[host+":"+str(port)]="REACHABLE"
 except OSError as e: results[host+":"+str(port)]=type(e).__name__
print(json.dumps(results))"""
        receipt["outbound"] = json.loads(
            await docker_command("exec", name, "python", "-c", probe, timeout=8)
        )
        async with asyncio.timeout(12):
            while True:
                details = json.loads(await docker_command("inspect", name))[0]
                ports = details["NetworkSettings"]["Ports"].get("6080/tcp") or []
                receipt["effective_port_bindings"] = ports
                save(path / "runtime.json", details)
                if ports:
                    break
                receipt["observer_error"] = "NoEffectivePortBinding"
                await asyncio.sleep(0.2)
        port = int(ports[0]["HostPort"])
        receipt["port"] = port
        async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
            async with asyncio.timeout(12):
                while True:
                    try:
                        response = await client.get(f"http://127.0.0.1:{port}/")
                        receipt["observer_status"] = response.status_code
                        if response.status_code == 200:
                            break
                    except httpx.HTTPError as error:
                        receipt["observer_error"] = type(error).__name__
                    await asyncio.sleep(0.2)
        receipt["phase"] = (
            "passed"
            if all(v != "REACHABLE" for v in receipt["outbound"].values())
            else "outbound_failed"
        )
    except (
        IsolationError,
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TimeoutError,
    ) as error:
        receipt["phase"] = "blocked"
        receipt["error"] = type(error).__name__
    finally:
        # Exact receipt-owned identities only; always clean up even if saving fails.
        for kind, key in (("container", "container_id"), ("network", "network_id")):
            if key in receipt:
                try:
                    args = [kind, "rm"] + (["--force"] if kind == "container" else [])
                    await docker_command(*args, receipt[key])
                except (IsolationError, OSError, TimeoutError) as error:
                    receipt["cleanup_errors"].append(
                        {"resource": receipt[key], "error": type(error).__name__}
                    )
        receipt["remaining_containers"] = (
            (
                await docker_command(
                    "ps", "-aq", "--filter", f"label=desktop.probe={ident}"
                )
            )
            .decode()
            .split()
        )
        receipt["remaining_networks"] = (
            (
                await docker_command(
                    "network", "ls", "-q", "--filter", f"label=desktop.probe={ident}"
                )
            )
            .decode()
            .split()
        )
        save(path / "receipt.json", receipt)
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["phase"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
