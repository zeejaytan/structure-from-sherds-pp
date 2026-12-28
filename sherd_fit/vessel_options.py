"""Shared model-size controls. No numeric dependencies on the laptop."""

import json
from pathlib import Path
import re

DEFAULT_SIZES = (80, 90, 100, 110, 120)


def sizes_to_scales(sizes):
    """Accept percentages and retain the authored size as a comparison."""
    if isinstance(sizes, str):
        sizes = sizes.split(",")
    try:
        numbers = [float(value) for value in sizes]
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("enter model sizes as percentages, for example 80,90,100,110,120") from error
    if (not numbers or not all(25 <= v <= 400 for v in numbers)
            or len(set(numbers) | {100}) > 21):
        raise ValueError("choose up to 21 sizes including 100%, from 25 to 400 percent")
    return [v/100 for v in sorted(set(numbers) | {100.})]


def region_record(raw, units, guide_hash=None):
    """Strict, portable coordinates relative to the original guide's bounds."""
    if isinstance(raw, (str, Path)):
        path = Path(raw)
        try:
            with path.open("rb") as stream:
                content = stream.read(16385)
            if len(content) > 16384:
                raise ValueError("oversized selection")
            raw = json.loads(content.decode("utf-8-sig"))
        except (OSError, ValueError, RecursionError) as exc:
            raise ValueError("choose a small regions JSON saved from a vessel map") from exc
    if (not isinstance(raw, dict) or set(raw) != {"schema", "guide_sha256", "units", "boxes"}
            or raw.get("schema") != "sherd-fit/regions-1"
            or not isinstance(raw["guide_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", raw["guide_sha256"])):
        raise ValueError("expected a regions JSON saved from a vessel map")
    if raw["units"] != units or units not in ("mm", "cm", "m", "in"):
        raise ValueError("use the same guide units as the saved regions")
    if guide_hash is not None and raw["guide_sha256"] != guide_hash:
        raise ValueError("the saved regions belong to a different guide file")
    boxes = raw["boxes"]
    if not isinstance(boxes, list) or not 1 <= len(boxes) <= 12:
        raise ValueError("choose one to twelve regions on the drawing")
    for box in boxes:
        if (not isinstance(box, list) or len(box) != 2
                or not all(isinstance(v, list) and len(v) == 3 for v in box)
                or not all(type(v) in (int, float) and 0 <= v <= 1 for a in box for v in a)
                or not all(x < y for x, y in zip(*box))):
            raise ValueError("a selected region has invalid limits")
    return dict(schema=raw["schema"], guide_sha256=raw["guide_sha256"], units=units,
                boxes=[[list(map(float, corner)) for corner in box] for box in boxes])
