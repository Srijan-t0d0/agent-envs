"""Translating a Compose file must not lose a rule or guess at a setting."""

from typing import Any

import pytest

from rollout_engine import manifests


def rules(networks: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        policy["metadata"]["name"]: policy["spec"]
        for policy in manifests.network_policies(networks)
    }


def test_a_pod_in_no_network_can_reach_nothing() -> None:
    closed = rules({})["closed"]
    assert closed["podSelector"] == {}  # every pod
    assert closed["ingress"] == closed["egress"] == []
    assert closed["policyTypes"] == ["Ingress", "Egress"]


def test_only_a_network_that_is_not_internal_reaches_the_internet() -> None:
    found = rules({"default": {}, "world": {"internal": True}})

    def outside(name: str) -> list[Any]:
        return [
            target["ipBlock"]["except"]
            for rule in found[name]["egress"]
            for target in rule["to"]
            if "ipBlock" in target
        ]

    assert outside("network-default") == [["169.254.0.0/16"]]
    assert outside("network-world") == []


def test_a_setting_that_is_not_translated_is_refused() -> None:
    with pytest.raises(ValueError, match="main: .* cap_add, init$"):
        manifests.refuse_untranslated(
            {"main": {"cap_add": ["ALL"], "init": True, "command": None}}
        )


def test_swap_is_refused_because_pods_have_none() -> None:
    limits = {"mem_limit": "1024", "memswap_limit": "1024"}
    manifests.refuse_untranslated({"main": limits})
    with pytest.raises(ValueError, match="memswap_limit"):
        manifests.refuse_untranslated({"main": {**limits, "memswap_limit": "2048"}})


def test_a_pod_keeps_the_limits_of_its_service() -> None:
    service = {
        "mem_limit": "1024",
        "cpus": 2,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
    }
    made = manifests.pod("a" * 32, "main", service, "image", 60.0)
    (container,) = made["spec"]["containers"]
    assert container["resources"]["limits"] == {"memory": "1024", "cpu": "2"}
    assert container["resources"]["requests"] == {"cpu": "0.4"}
    assert container["securityContext"] == {
        "seccompProfile": {"type": "RuntimeDefault"},
        "capabilities": {"drop": ["ALL"]},
        "allowPrivilegeEscalation": False,
    }


def test_a_pod_never_reserves_more_than_its_limit() -> None:
    made = manifests.pod("a" * 32, "main", {"cpus": 0.25}, "image", 60.0)
    assert made["spec"]["containers"][0]["resources"]["requests"] == {"cpu": "0.25"}


def test_a_service_starts_after_what_it_depends_on() -> None:
    services: dict[str, Any] = {
        "main": {"depends_on": {"tools": {}}},
        "tools": {"depends_on": {"db": {}}},
        "db": {},
    }
    assert manifests.start_order(services) == ["db", "tools", "main"]


def test_a_pod_keeps_the_meaning_of_its_service() -> None:
    service = {
        "entrypoint": ["run"],
        "command": ["--fast"],
        "tmpfs": ["/data:size=512m"],
        "networks": {"world": None},
        "healthcheck": {"test": ["CMD", "ok"], "interval": "1m30s", "timeout": "5s"},
    }
    made = manifests.pod("a" * 32, "db", service, "image", 60.0)
    (container,) = made["spec"]["containers"]
    assert (container["command"], container["args"]) == (["run"], ["--fast"])
    assert container["readinessProbe"]["periodSeconds"] == 90
    assert made["spec"]["volumes"][0]["emptyDir"]["sizeLimit"] == "512Mi"
    assert made["metadata"]["labels"]["rollout/network-world"] == "yes"


@pytest.mark.parametrize("duration", ["", "500ms", "1h"])
def test_an_unknown_duration_is_refused(duration: str) -> None:
    with pytest.raises(ValueError, match="duration"):
        manifests.seconds(duration)


def test_only_the_engine_may_reach_the_desktops_server() -> None:
    policy = manifests.desktop_server_policy("main", "10.0.1.5/32")["spec"]
    assert policy["podSelector"]["matchLabels"] == {"rollout/service": "main"}
    assert policy["ingress"] == [
        {
            "from": [{"ipBlock": {"cidr": "10.0.1.5/32"}}],
            "ports": [{"protocol": "TCP", "port": 8081}],
        }
    ]
    assert policy["egress"] == []
