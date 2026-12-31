"""Translate a task's Compose services into Kubernetes objects.

An attempt gets a namespace of its own. In it, every service is one pod with the
service's name as its host name, and every Compose network is a rule about which pods
may talk. A setting that is not translated is refused, never ignored.
"""

import re
from graphlib import TopologicalSorter
from typing import Any

from harness import desktop_server
from rollout_engine.world import project_name

Manifest = dict[str, Any]

ATTEMPT_LABEL = "rollout/attempt"
SERVICE_LABEL = "rollout/service"
TRANSLATED = {
    *("image", "build", "pull_policy", "entrypoint", "command", "environment"),
    *("healthcheck", "depends_on", "networks", "tmpfs"),
    *("mem_limit", "cpus"),
    "pids_limit",  # a machine's setting, which kubernetes_world.py checks
    "ports",  # for browsers on this machine, which reach a pod through a tunnel
}
# What a pod does for these values, and only for these.
FIXED = {
    "network_mode": "none",  # a pod in no network can reach nothing
    "init": False,
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true"],
}
# What a pod with a CPU limit is sure to get. It may use more, up to its limit, while the
# machine has it to spare. An estimate from single desktops, not yet from a full machine.
RESERVED_CPUS = 0.4
# Without a stop signal's grace, a sleeping container would take 30 seconds to end.
STOP_SECONDS = 2


def refuse_untranslated(services: dict[str, Manifest]) -> None:
    for name, service in services.items():
        # Pods get no swap, which Compose says by giving both limits the same value.
        fixed = {**FIXED, "memswap_limit": service.get("mem_limit")}
        unknown = sorted(
            key
            for key, value in service.items()
            if value is not None
            and key not in TRANSLATED
            and (key not in fixed or value != fixed[key])
        )
        if unknown:
            raise ValueError(f"{name}: a cluster does not support {', '.join(unknown)}")


def start_order(services: dict[str, Manifest]) -> list[str]:
    return list(
        TopologicalSorter(
            {
                name: set(service.get("depends_on") or {})
                for name, service in services.items()
            }
        ).static_order()
    )


def namespace(ident: str) -> Manifest:
    labels = {ATTEMPT_LABEL: ident}
    return {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {"name": project_name(ident), "labels": labels},
    }


def host_name(service: str) -> Manifest:
    """Lets other pods find this one by its Compose name, on any port."""
    return {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": service},
        "spec": {
            "clusterIP": "None",
            "selector": {SERVICE_LABEL: service},
            # In Compose too, a name works before its service is healthy.
            "publishNotReadyAddresses": True,
        },
    }


def network_label(network: str) -> str:
    return f"rollout/network-{network}"


def network_policies(networks: dict[str, Manifest]) -> list[Manifest]:
    """Nothing may talk unless a network that both pods are in allows it."""
    return [
        _policy("closed", {}, ingress=[], egress=[]),
        *(
            _network_policy(name, internal=bool((network or {}).get("internal")))
            for name, network in networks.items()
        ),
    ]


def _network_policy(network: str, *, internal: bool) -> Manifest:
    members = {"podSelector": {"matchLabels": {network_label(network): "yes"}}}
    name_server = {
        "namespaceSelector": {
            "matchLabels": {"kubernetes.io/metadata.name": "kube-system"}
        }
    }
    dns = [{"protocol": protocol, "port": 53} for protocol in ("UDP", "TCP")]
    egress: list[Manifest] = [{"to": [members]}, {"to": [name_server], "ports": dns}]
    if not internal:
        # The cloud's metadata address hands out the machine's own credentials.
        internet = {"cidr": "0.0.0.0/0", "except": ["169.254.0.0/16"]}
        egress.append({"to": [{"ipBlock": internet}]})
    return _policy(
        f"network-{network}",
        members["podSelector"],
        ingress=[{"from": [members]}],
        egress=egress,
    )


def desktop_server_policy(service: str, engine: str) -> Manifest:
    """Lets the engine's machine, and nothing else, connect to the desktop's server."""
    return _policy(
        "desktop-server",
        {"matchLabels": {SERVICE_LABEL: service}},
        ingress=[
            {
                "from": [{"ipBlock": {"cidr": engine}}],
                "ports": [{"protocol": "TCP", "port": desktop_server.PORT}],
            }
        ],
        egress=[],
    )


def _policy(name: str, pods: Manifest, **rules: list[Manifest]) -> Manifest:
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": name},
        "spec": {"podSelector": pods, "policyTypes": ["Ingress", "Egress"], **rules},
    }


def pod(
    ident: str, name: str, service: Manifest, image: str, longest_seconds: float
) -> Manifest:
    container: Manifest = {
        "name": name,
        "image": image,
        "env": [
            {"name": key, "value": "" if value is None else str(value)}
            for key, value in (service.get("environment") or {}).items()
        ],
    }
    # The two systems use "command" for different things.
    if service.get("entrypoint"):
        container["command"] = service["entrypoint"]
    if service.get("command"):
        container["args"] = service["command"]
    if service.get("healthcheck"):
        container["readinessProbe"] = readiness_probe(service["healthcheck"])
    limits = {"memory": service.get("mem_limit"), "cpu": service.get("cpus")}
    container["resources"] = {
        "limits": {name: str(limit) for name, limit in limits.items() if limit}
    }
    if limits["cpu"]:
        # Without this, Kubernetes keeps the whole limit free for each pod. Its memory it
        # does keep: a machine that runs out of that kills pods, and a busy one is slow.
        reserved = min(float(limits["cpu"]), RESERVED_CPUS)
        container["resources"]["requests"] = {"cpu": str(reserved)}
    # Docker filters system calls unless told otherwise, and Kubernetes does not.
    security: Manifest = {"seccompProfile": {"type": "RuntimeDefault"}}
    if service.get("cap_drop"):
        security["capabilities"] = {"drop": service["cap_drop"]}
    if service.get("security_opt"):
        security["allowPrivilegeEscalation"] = False
    container["securityContext"] = security
    volumes = []
    for index, value in enumerate(service.get("tmpfs") or []):
        path, _, options = value.partition(":")
        volumes.append({"name": f"tmpfs-{index}", "emptyDir": memory_folder(options)})
        container.setdefault("volumeMounts", []).append(
            {"name": f"tmpfs-{index}", "mountPath": path}
        )
    networks = {
        network_label(network): "yes" for network in service.get("networks") or {}
    }
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": name,
            "labels": {ATTEMPT_LABEL: ident, SERVICE_LABEL: name, **networks},
        },
        "spec": {
            "containers": [container],
            "volumes": volumes,
            "restartPolicy": "Never",  # a restarted service would have lost its state
            "terminationGracePeriodSeconds": STOP_SECONDS,
            # Ends the pod even if this engine is killed and never started again.
            "activeDeadlineSeconds": int(longest_seconds),
            # The agent must not get a way to talk to the cluster.
            "automountServiceAccountToken": False,
            "enableServiceLinks": False,
        },
    }


def readiness_probe(healthcheck: Manifest) -> Manifest:
    kind, *command = healthcheck["test"]
    if kind == "CMD-SHELL":
        command = ["sh", "-c", *command]
    elif kind != "CMD":
        raise ValueError(f"unsupported health check: {kind}")
    return {
        "exec": {"command": command},
        "periodSeconds": seconds(healthcheck.get("interval", "30s")),
        "timeoutSeconds": seconds(healthcheck.get("timeout", "30s")),
    }


def seconds(duration: str) -> int:
    """Compose's 1m30s as whole seconds, the smallest step that Kubernetes has."""
    match = re.fullmatch(r"(?:(\d+)m)?(?:(\d+)s)?", duration)
    if not duration or match is None:
        raise ValueError(f"unsupported duration: {duration}")
    minutes, rest = (int(part or 0) for part in match.groups())
    return max(1, minutes * 60 + rest)


def memory_folder(options: str) -> Manifest:
    folder = {"medium": "Memory"}
    for option in filter(None, options.split(",")):
        size = re.fullmatch(r"size=(\d+)([kmg])", option)
        if size is None:
            raise ValueError(f"unsupported tmpfs option: {option}")
        folder["sizeLimit"] = f"{size[1]}{size[2].upper()}i"
    return folder
