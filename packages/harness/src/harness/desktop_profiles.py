"""The two desktops: their limits, and what must be on screen before an attempt."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from harness.png import HEIGHT, WIDTH

DISPLAY = f"{WIDTH} {HEIGHT}"  # As xdotool prints it.


class ReadinessMismatch(ValueError):
    pass


EDITOR_LAYOUT = {"x": 42, "y": 80, "width": 1000, "height": 600}


def check_readiness(ready: Any) -> None:
    """Scripted coordinates assume this exact display, window manager and editor."""
    try:
        editor = ready["editor"]
        problems = [
            name
            for name, ok in (
                ("display", ready["display"] == DISPLAY),
                ("depth", ready["depth"] == 24),
                ("wm", ready["wm"].endswith('= "Openbox"')),
                ("editor_title", editor["title"].startswith("Untitled")),
                *(
                    (f"editor_{key}", editor[key] == value)
                    for key, value in EDITOR_LAYOUT.items()
                ),
            )
            if not ok
        ]
    except (KeyError, TypeError, AttributeError) as error:
        raise ReadinessMismatch(f"malformed readiness: {error!r}") from None
    if problems:
        raise ReadinessMismatch("readiness mismatch: " + ",".join(problems))


# Where the XFCE guest places the file manager, inside xfwm4's frame.
FILES_LAYOUT = {"width": 960, "height": 520}


def check_xfce_readiness(ready: Any) -> None:
    """The panel, desktop and file manager are up; a browser is checked if started."""
    try:
        files = ready["files"] or {}
        problems = [
            name
            for name, ok in (
                ("display", ready["display"] == DISPLAY),
                ("depth", ready["depth"] == 24),
                ("wm", ready["wm"].endswith('= "Xfwm4"')),
                ("panel", ready["panel"] is True),
                ("desktop", ready["desktop"] is True),
                ("started", ready["started"] is True),
                *(
                    (f"files_{key}", files.get(key) == value)
                    for key, value in FILES_LAYOUT.items()
                ),
            )
            if not ok
        ]
    except (KeyError, TypeError, AttributeError) as error:
        raise ReadinessMismatch(f"malformed readiness: {error!r}") from None
    if problems:
        raise ReadinessMismatch("readiness mismatch: " + ",".join(problems))


@dataclass(frozen=True)
class Profile:
    """What differs between desktops: limits, writable space and the ready check."""

    name: str
    memory_mb: int
    cpus: float
    pids: int
    home_mb: int
    tmp_mb: int
    check: Callable[[Any], None]


OPENBOX = Profile("openbox", 256, 0.5, 128, 32, 64, check_readiness)


# Limits are ceilings, not reservations: XFCE alone uses under 200 MB, Firefox the rest.
XFCE = Profile("xfce", 1536, 2, 512, 256, 128, check_xfce_readiness)


PROFILES = {profile.name: profile for profile in (OPENBOX, XFCE)}
