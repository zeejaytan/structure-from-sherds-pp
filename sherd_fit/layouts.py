"""Export choices shared by the offline client and the compute job.

This module reads only the small receipts. Older maps kept the main and
wall-turn poses plus their repeats. Never reconstruct a missing position
from the nearest saved scale or from a section's rank at another size.
"""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Layout:
    key: str
    label: str
    count: int
    trial: int | None = None
    repeat: int | None = None
    scale: float | None = None
    ambiguous: int | None = None

    @property
    def description(self):
        size = "" if self.scale is None else f" · {100*self.scale:g}%"
        return f"{self.label}{size} · {self.count} sherd"+("s" if self.count != 1 else "")


def _maps(study):
    trials = study["trials"]
    best = study["preferred"]
    second = (study.get("alternative") or {}).get("preferred")
    order = [best] if second is None else [best, second]

    def layout(i, key, title, repeat=None):
        if type(i) is not int or not 0 <= i < len(trials):
            raise ValueError("invalid position in the saved guide study")
        trial = trials[i]
        scale = trial["scale"]
        if not isinstance(scale, (float, int)) or not math.isfinite(scale) or scale <= 0:
            raise ValueError("invalid size in the saved guide study")
        row = trial if repeat is None else study["stability"][str(i)]["repeats"][repeat]
        if row["count"]:
            yield Layout(key, title, row["count"], i, repeat, scale, row.get("ambiguous_count"))

    yield from layout(best, "map", "Vessel map")
    if second is not None:
        yield from layout(second, "turns", "Wall turns")
    if "layouts" in study:
        if len(study["layouts"]) != len(trials):
            raise ValueError("missing saved layout for a guide size")
        for i in range(len(trials)):
            if i not in order:
                yield from layout(i, f"size-{i+1}", "Other size")
    for i in order:
        for j, _ in enumerate(study.get("stability", {}).get(str(i), {}).get("repeats", [])):
            yield from layout(i, f"repeat-{i+1}-{j+2}", f"Search {j+2}", j)


def choices(data, study=None):
    """All available *nonempty* layouts, in display order."""
    try:
        results = []
        if study is not None:
            if (study["schema"] != "sherd-fit/vessel-1" or study["tray"] != data["tray"]
                    or study["input_units"] != data["input_units"]):
                raise ValueError("the vessel map belongs to a different assembly")
            results.extend(_maps(study))
        groups = data["groups"]
        if len(groups) > 1:
            results.append(Layout("sections", "Sections laid apart", sum(len(g["members"]) for g in groups)))
        for group in groups:
            results.append(Layout(group["id"], "Section "+group["id"], len(group["members"])))
        return results
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("invalid 3D export record") from exc


def choose(data, study, key):
    options = choices(data, study)
    if not options:
        raise ValueError("this result contains no placed sherds to export")
    if not key:
        if study is not None and options[0].key != "map":
            raise ValueError("the main map is empty. Choose an available layout explicitly")
        return options[0]
    for layout in options:
        if layout.key == key:
            return layout
    if key == "sections" and len(data["groups"]) == 1:
        return options[-1]
    raise ValueError("choose an available 3D layout. Saved choices: "+", ".join(x.key for x in options))
