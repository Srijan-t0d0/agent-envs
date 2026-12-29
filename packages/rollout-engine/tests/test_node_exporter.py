"""A rate that is not known must not look like a quiet machine."""

import re
from pathlib import Path

import pytest

from rollout_engine.node_exporter import LoadMeter

MANIFEST = Path(__file__).resolve().parents[1] / "infra" / "node-exporter.yaml"


def exported(**received_bytes: int) -> str:
    lines = ["# TYPE node_network_receive_bytes_total counter"]
    for device, count in received_bytes.items():
        name = f'node_network_receive_bytes_total{{device="{device}"}}'
        lines.append(f"{name} {count:e}")
    return "\n".join(lines) + "\n"


def test_a_rate_needs_two_readings_of_the_same_counter() -> None:
    meter = LoadMeter()
    readings = [
        (100, exported(ens5=1000)),
        (105, exported(ens5=2000)),
        (110, exported(ens5=3000, ens6=9_000_000)),  # EKS added a network card
        (115, exported(ens5=10, ens6=9_000_000)),  # the machine started again
        (120, exported(ens5=510, ens6=9_000_500)),
        (120.1, exported(ens5=520, ens6=9_000_500)),  # too soon to say
        (125, exported(ens5=1010, ens6=9_000_500)),
        (130, ""),
    ]
    rates = [
        meter.measure(text, read_at).network_received_bytes_per_second
        for read_at, text in readings
    ]
    assert rates == [None, 200, 200, None, 200, None, 100, None]


@pytest.mark.parametrize(
    ("option", "counted", "left_out"),
    [
        (
            "netdev.device-include",
            ["eth0", "ens5", "enp0s1"],
            ["lo", "eni0a1b2c3d4e5", "veth5f343b46", "cni0", "docker0"],
        ),
        (
            "diskstats.device-include",
            ["nvme0n1", "nvme10n1", "vda", "sda", "xvda"],
            ["nvme0n1p1", "vda1", "sda1", "loop0", "dm-0"],
        ),
    ],
)
def test_nothing_is_counted_twice(
    option: str, counted: list[str], left_out: list[str]
) -> None:
    (pattern,) = re.findall(rf"--collector\.{option}=(\S+)", MANIFEST.read_text())
    names = [*counted, *left_out]
    assert [name for name in names if re.search(pattern, name)] == counted
