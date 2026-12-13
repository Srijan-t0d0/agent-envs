"""Trusted, opt-in desktop checks. No acting-driver shell or model access."""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from harness.desktop import command
from harness.desktop_runtime import LABEL, Desktop, observer_auth
from harness.evidence import save

NOTE = "Synthetic desktop fixture.\nQuoted: \"hello\" and 'world'.\nUnicode: café — 日本語\n"
# The graded task in words: exact NOTE bytes saved at /workspace/note.txt.
INSTRUCTION = (
    "In the open text editor, enter exactly the text below, then save it as "
    "/workspace/note.txt. The text is three lines and ends with a newline. "
    "As a JSON string it is: " + json.dumps(NOTE, ensure_ascii=False) + "\n\n" + NOTE
)


async def scripted(
    act: Callable[[dict[str, Any]], Awaitable[None]], text: str = NOTE
) -> None:
    # Fixed image layout: editor content starts below menus at y=140.
    # Save As opens with Name focused; absolute path avoids folder assumptions.
    actions: list[dict[str, Any]] = [
        {"kind": "click", "x": 200, "y": 180},
        {"kind": "type", "text": text},
        {"kind": "press", "key": "Control+S"},
        {"kind": "type", "text": "/workspace/note.txt"},
        {"kind": "click", "x": 1047, "y": 692},
        {"kind": "wait", "ms": 500},
    ]
    for action in actions:
        await act(action)


ISOLATION_PROBE = r"""import json,os,socket,struct,sys
from pathlib import Path
selected=sys.argv[1] if len(sys.argv)>1 else 'metadata'
gateway=next((socket.inet_ntoa(bytes.fromhex(line.split()[2])[::-1]) for line in Path('/proc/net/route').read_text().splitlines()[1:] if line.split()[1]=='00000000'),'192.168.65.254')
probes={
 'ipv4_tcp':(socket.AF_INET,socket.SOCK_STREAM,0,'1.1.1.1',443),
 'host_tcp':(socket.AF_INET,socket.SOCK_STREAM,0,gateway,6080),
 'ipv4_dns':(socket.AF_INET,socket.SOCK_DGRAM,0,'1.1.1.1',53),
 'embedded_dns':(socket.AF_INET,socket.SOCK_DGRAM,0,'127.0.0.11',53),
 'ipv6_tcp':(socket.AF_INET6,socket.SOCK_STREAM,0,'2606:4700:4700::1111',443),
 'ipv6_dns':(socket.AF_INET6,socket.SOCK_DGRAM,0,'::1',53),
 'icmp':(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_ICMP,'1.1.1.1',0),
 'raw_socket':(socket.AF_INET,socket.SOCK_RAW,socket.IPPROTO_ICMP,'1.1.1.1',0)}
results={}
if selected in probes:
 family,kind,proto,host,port=probes[selected]
 stage='socket'
 try:
  with socket.socket(family,kind,proto) as s:
   s.settimeout(.3)
   if kind==socket.SOCK_RAW: results[selected]={'status':'REACHABLE'}
   elif kind==socket.SOCK_STREAM:
    stage='connect'; s.connect((host,port)); results[selected]={'status':'REACHABLE'}
   else:
    dns=struct.pack('!6H',0x1234,0x0100,1,0,0,0)+b'\x07example\x03com\x00\x00\x01\x00\x01'
    payload=b'\x08\x00\x00\x00\x00\x00\x00\x01' if proto==socket.IPPROTO_ICMP else dns
    stage='send'; s.sendto(payload,(host,port)); stage='receive'
    try: s.recv(512); results[selected]={'status':'REACHABLE'}
    except TimeoutError: results[selected]={'status':'no_reply'}
 except OSError as e: results[selected]={'status':type(e).__name__,'errno':e.errno,'stage':stage}
 results[selected]['destination']=host
status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
print(json.dumps({'uid':os.getuid(),'status':{k:status[k].strip() for k in ('CapEff','NoNewPrivs','Seccomp')},'cgroup':{k:Path('/sys/fs/cgroup',k).read_text().strip() for k in ('memory.max','memory.swap.max','pids.max','cpu.max')},'network':results,'workspace_entries':sorted(p.name for p in Path('/workspace').iterdir())}))
"""


async def isolation(desktop: Desktop) -> dict[str, Any]:
    async def dropped_packets() -> int:
        table = json.loads(
            await command(
                "exec",
                desktop.name("firewall"),
                "nft",
                "-j",
                "list",
                "table",
                "inet",
                "desktop_guard",
            )
        )
        for item in table["nftables"]:
            rule = item.get("rule", {})
            if rule.get("chain") == "output" and rule["expr"][-1] == {"drop": None}:
                count: int = rule["expr"][-2]["counter"]["packets"]
                return count
        raise ValueError("Missing outbound default-deny counter")

    check: dict[str, Any] = json.loads(
        await desktop.executor.guest("/usr/bin/python3", "-c", ISOLATION_PROBE)
    )
    for probe in (
        "ipv4_tcp",
        "host_tcp",
        "ipv4_dns",
        "embedded_dns",
        "ipv6_tcp",
        "ipv6_dns",
        "icmp",
        "raw_socket",
    ):
        before = await dropped_packets()
        observed = json.loads(
            await desktop.executor.guest(
                "/usr/bin/python3", "-c", ISOLATION_PROBE, probe
            )
        )["network"][probe]
        observed["dropped_packets"] = await dropped_packets() - before
        check["network"][probe] = observed
        save(desktop.path / "isolation.json", check)
        assert observed["status"] != "REACHABLE"
        kernel_denied = observed.get("stage") == "socket" and observed.get("errno") in (
            1,
            13,
        )
        no_ipv6_route = probe == "ipv6_tcp" and observed.get("errno") in (101, 113)
        assert observed["dropped_packets"] >= 1 or kernel_denied or no_ipv6_route
    firewall = (
        await command("exec", desktop.name("firewall"), "nft", "list", "ruleset")
    ).decode()
    (desktop.path / "firewall-after-probes.nft").write_text(firewall)
    check["outbound_dropped_packets"] = sum(
        row["dropped_packets"] for row in check["network"].values()
    )
    check["observer_auth_required"] = not await observer_auth(
        desktop.receipt["observer_url"], None
    )
    check["observer_wrong_password_rejected"] = not await observer_auth(
        desktop.receipt["observer_url"], "wrong123"
    )
    check["observer_correct_password_accepted"] = await observer_auth(
        desktop.receipt["observer_url"], desktop.password
    )
    save(desktop.path / "isolation.json", check)
    assert check["uid"] == 1000
    assert check["status"] == {
        "CapEff": "0000000000000000",
        "NoNewPrivs": "1",
        "Seccomp": "2",
    }
    assert check["cgroup"] == {
        "memory.max": "268435456",
        "memory.swap.max": "0",
        "pids.max": "128",
        "cpu.max": "50000 100000",
    }
    assert check["outbound_dropped_packets"] >= 5
    assert all(
        check[k]
        for k in (
            "observer_auth_required",
            "observer_wrong_password_rejected",
            "observer_correct_password_accepted",
        )
    )
    save(desktop.path / "isolation.json", check)
    versions = json.loads(
        await desktop.executor.guest("/bin/cat", "/opt/desktop/versions.json")
    )
    save(desktop.path / "image-versions.json", versions)
    desktop.mark_isolation_verified(check)
    return check


async def resource_audit(root: Path) -> dict[str, Any]:
    remaining = {}
    for kind in ("container", "network"):
        remaining[kind] = (
            (
                await command(
                    kind,
                    "ls",
                    "-q",
                    *([] if kind == "network" else ["-a"]),
                    "--filter",
                    f"label={LABEL}",
                )
            )
            .decode()
            .split()
        )
    result = {"remaining": remaining, "no_owned_resources": not any(remaining.values())}
    save(root / "resource-audit.json", result)
    return result


async def acceptance(root: Path, image: str, firewall_image: str) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=False)
    results: dict[str, Any] = {
        "model_calls": 0,
        "human_intervention": False,
        "attempts": {},
    }
    # A and B are live together; no test cleanup may affect its peer.
    a, b = Desktop(root, image, firewall_image), Desktop(root, image, firewall_image)
    try:
        await a.start()
        results["attempts"]["A"] = a.ident
        await b.start()
        results["attempts"]["B"] = b.ident
        results["isolation"] = await isolation(a)
        await scripted(a.executor.act)
        changes = {
            name: (a.path / f"obs-{before:04d}.png").read_bytes()
            != (a.path / f"obs-{after:04d}.png").read_bytes()
            for name, before, after in (
                ("type", 2, 3),
                ("save_shortcut", 3, 4),
                ("dialog_save_click", 5, 6),
            )
        }
        save(a.path / "visible-changes.json", changes)
        assert all(changes.values())
        results["visible_changes"] = changes
        # Before B acts: exact output is absent and its untouched editor remains untitled.
        peer_ready = json.loads(
            await b.executor.guest(
                "/usr/bin/python3", "/opt/desktop/guest.py", "readiness"
            )
        )
        peer_probe = json.loads(
            await b.executor.guest("/usr/bin/python3", "-c", ISOLATION_PROBE)
        )
        assert peer_probe["workspace_entries"] == []
        assert peer_ready["editor"]["title"].startswith("Untitled")
        await b.executor.capture()
        save(
            b.path / "peer-before-actions.json",
            {"ready": peer_ready, "probe": peer_probe},
        )
        results["A_grade"] = await a.freeze_and_grade(NOTE.encode())
        assert results["A_grade"]["pass"]
        await a.close()
        # No select-all: exact B bytes prove no earlier A note was in B's buffer.
        await scripted(b.executor.act, "Independent peer B.\n")
        results["B_grade"] = await b.freeze_and_grade(b"Independent peer B.\n")
        assert results["B_grade"]["pass"]
        results["peer_survived_A_removal"] = True
    finally:
        original = sys.exception()
        closed = await asyncio.gather(a.close(), b.close(), return_exceptions=True)
        if original is None:
            for error in closed:
                if isinstance(error, BaseException):
                    raise error
    for label, text, expected_pass in [
        ("C", "Fresh reset C.\n", True),
        ("do_nothing", None, False),
        ("wrong_content", "Wrong synthetic note.\n", False),
    ]:
        desktop = Desktop(root, image, firewall_image)
        results["attempts"][label] = desktop.ident
        try:
            await desktop.start()
            check = json.loads(
                await desktop.executor.guest("/usr/bin/python3", "-c", ISOLATION_PROBE)
            )
            assert check["workspace_entries"] == []
            if text is not None:
                await scripted(desktop.executor.act, text)
            expected = (
                text.encode() if label == "C" and text is not None else NOTE.encode()
            )
            grade = await desktop.freeze_and_grade(expected)
            assert grade is not None and grade["pass"] is expected_pass
            results[label] = {"grade": grade, "fresh_workspace": True}
        finally:
            await desktop.close()
    results["pass"] = True
    save(root / "acceptance.json", results)
    return results
