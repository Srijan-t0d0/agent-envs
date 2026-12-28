"""Compares a step's screenshots, to show what changed and which input did nothing."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, UnidentifiedImageError

from dashboard.models import (
    ScreenChange,
    ScreenRegion,
    Step,
    StepOutcome,
    TrialFile,
)

# A blinking text cursor or a thin scrollbar changes fewer pixels than this.
SMALLEST_VISIBLE_CHANGE = 50
BRIGHTNESS_TOLERANCE = 16  # out of 255
INPUT_ACTIONS = {
    "click", "double_click", "right_click", "drag", "scroll", "press", "type",
}  # fmt: skip

# These work without a visible sign, or only move the text cursor.
QUIET_KEYS = {
    "Control+C", "Home", "End", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown",
}  # fmt: skip

FindFile = Callable[[TrialFile], Path | None]


def add_screen_changes(steps: list[Step], find_file: FindFile) -> list[Step]:
    with ThreadPoolExecutor(4) as pool:
        changes = pool.map(lambda step: _compare_step(step, find_file), steps)
        return [
            _add_change(step, change)
            for step, change in zip(steps, changes, strict=True)
        ]


def _add_change(step: Step, change: ScreenChange | None) -> Step:
    compared_step = step.model_copy(update={"screen_change": change})
    had_no_effect = (
        was_effect_judged(compared_step)
        and change is not None
        and change.region is None
    )
    return compared_step.model_copy(update={"had_no_effect": had_no_effect})


def was_effect_judged(step: Step) -> bool:
    """Whether the step sent input that should show on screen, and we could look."""
    return (
        step.action is not None
        and step.action.kind in INPUT_ACTIONS
        and step.action.text not in QUIET_KEYS
        and step.outcome is StepOutcome.DONE
        and step.screen_change is not None
    )


def _compare_step(step: Step, find_file: FindFile) -> ScreenChange | None:
    if step.screenshot_before is None or step.screenshot_after is None:
        return None
    before = find_file(step.screenshot_before)
    after = find_file(step.screenshot_after)
    if before is None or after is None:
        return None
    return compare_screenshots(before, after)


@lru_cache(maxsize=5_000)
def compare_screenshots(before: Path, after: Path) -> ScreenChange | None:
    """None when either image cannot be read or their sizes differ.

    Saved screenshots never change, so an answer can be kept by path.
    """
    try:
        with Image.open(before) as before_image, Image.open(after) as after_image:
            if before_image.size != after_image.size:
                return None
            difference = ImageChops.difference(
                before_image.convert("L"), after_image.convert("L")
            )
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return None
    changed = difference.point(
        [255 * (level > BRIGHTNESS_TOLERANCE) for level in range(256)]
    )
    changed_pixels = changed.histogram()[255]
    bounds = changed.getbbox()
    region = None
    if bounds is not None and changed_pixels >= SMALLEST_VISIBLE_CHANGE:
        left, top, right, bottom = bounds
        region = ScreenRegion(
            left=left, top=top, width=right - left, height=bottom - top
        )
    return ScreenChange(
        changed_pixels=changed_pixels,
        changed_share=changed_pixels / (changed.width * changed.height),
        region=region,
    )
