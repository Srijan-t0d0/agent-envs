"""What Kubernetes does not say about a pod stays unknown."""

import pytest

from rollout_engine.pod_times import read_pull_seconds


@pytest.mark.parametrize(
    ("message", "seconds"),
    [
        ('Successfully pulled image "a" in 1.5s (9s including waiting).', 1.5),
        ('Successfully pulled image "a" in 1m2.5s (1m3s including waiting).', 62.5),
        ('Successfully pulled image "a" in 850ms (850ms including waiting).', 0.85),
        ('Container image "a" already present on machine', 0),
        ("Created container: main", None),
    ],
)
def test_the_time_of_a_pull_comes_from_its_event(
    message: str, seconds: float | None
) -> None:
    assert read_pull_seconds([message]) == seconds
