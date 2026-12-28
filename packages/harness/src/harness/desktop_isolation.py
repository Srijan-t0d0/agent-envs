"""Prove from inside a started desktop that it is confined, before any agent runs."""

import json
from typing import Any

from harness.code_container import IsolationError
from harness.desktop import command
from harness.desktop_observer import observer_auth
from harness.desktop_runtime import Desktop
from harness.evidence import save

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
if len(sys.argv)>3: probes[selected]=(socket.AF_INET,socket.SOCK_STREAM,0,sys.argv[2],int(sys.argv[3]))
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


def require(confined: bool, problem: str) -> None:
    # Not assert: python -O removes those, and the desktop would then pass unchecked.
    if not confined:
        raise IsolationError(problem)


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
    probes: dict[str, list[str]] = {
        name: []
        for name in (
            "ipv4_tcp",
            "host_tcp",
            "ipv4_dns",
            "embedded_dns",
            "ipv6_tcp",
            "ipv6_dns",
            "icmp",
            "raw_socket",
        )
    }
    if desktop.app_port is not None:
        host, port = desktop.receipt["app_host"], desktop.app_port
        app = json.loads(
            await desktop.executor.guest(
                *("/usr/bin/python3", "-c", ISOLATION_PROBE),
                *("app", "127.0.0.1", str(port)),
            )
        )["network"]["app"]
        require(app["status"] == "REACHABLE", "the offered app is unreachable")
        check["app"] = app
        # Only the sidecar's forwarder may use the path: not the desktop itself,
        # and not for another port on the host.
        probes["app_direct"] = [host, str(port)]
        probes["host_other_port"] = [host, str(port + 1 if port < 65535 else port - 1)]
    for probe, target in probes.items():
        before = await dropped_packets()
        observed = json.loads(
            await desktop.executor.guest(
                "/usr/bin/python3", "-c", ISOLATION_PROBE, probe, *target
            )
        )["network"][probe]
        observed["dropped_packets"] = await dropped_packets() - before
        check["network"][probe] = observed
        save(desktop.path / "isolation.json", check)
        require(observed["status"] != "REACHABLE", f"{probe} reached its destination")
        kernel_denied = observed.get("stage") == "socket" and observed.get("errno") in (
            1,
            13,
        )
        no_ipv6_route = probe == "ipv6_tcp" and observed.get("errno") in (101, 113)
        require(
            observed["dropped_packets"] >= 1 or kernel_denied or no_ipv6_route,
            f"nothing shows that {probe} was blocked",
        )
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
    require(check["uid"] == 1000, "unexpected user")
    require(
        check["status"]
        == {"CapEff": "0000000000000000", "NoNewPrivs": "1", "Seccomp": "2"},
        "unexpected process privileges",
    )
    profile = desktop.profile
    require(
        check["cgroup"]
        == {
            "memory.max": str(profile.memory_mb * 1024 * 1024),
            "memory.swap.max": "0",
            "pids.max": str(profile.pids),
            "cpu.max": f"{int(profile.cpus * 100000)} 100000",
        },
        "unexpected resource limits",
    )
    require(check["outbound_dropped_packets"] >= 5, "too few packets were dropped")
    for name in (
        "observer_auth_required",
        "observer_wrong_password_rejected",
        "observer_correct_password_accepted",
    ):
        require(check[name], f"{name} is false")
    save(desktop.path / "isolation.json", check)
    versions = json.loads(
        await desktop.executor.guest("/bin/cat", "/opt/desktop/versions.json")
    )
    save(desktop.path / "image-versions.json", versions)
    desktop.mark_isolation_verified(check)
    return check
