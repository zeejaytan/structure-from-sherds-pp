"""Portable flow suggestions. Poses map the original scan in mm into a local frame.

A group is scoped to a single observation. No geometric relationship exists
between different groups, windows or draws, even with equal numeric labels.
"""

from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
import re

import numpy as np

from .geometry import checked_pose, inverse


SCHEMA = "sherd-fit/flow-1"
METHODS = ("garf", "tora", "moca")


@dataclass
class Frame:
    method: str
    seed: int
    groups: list[dict[int, np.ndarray]]
    checkpoint: str

    def pairs(self):
        for group in self.groups:
            for i, j in combinations(sorted(group), 2):
                yield i, j, inverse(group[i]) @ group[j]


def inventory(pieces):
    return sorted([p.name, p.digest] for p in pieces)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key in flow file: {key}")
        result[key] = value
    return result


def decode(data, pieces, units):
    if (not isinstance(data, dict) or data.get("schema") != SCHEMA
            or data.get("method") not in METHODS or data.get("pose_units") != "mm"):
        raise ValueError("expected a Sherd Fit flow-1 file with poses in mm")
    if data.get("units") != units or data.get("inventory") != inventory(pieces):
        raise ValueError("flow predictions belong to different scans, filenames or units")
    names = {p.name: i for i, p in enumerate(pieces)}
    checkpoint = data.get("checkpoint_sha256")
    rows = data.get("predictions")
    if (not isinstance(checkpoint, str) or not re.fullmatch("[0-9a-f]{64}", checkpoint)
            or not isinstance(rows, list) or not rows):
        raise ValueError("invalid checkpoint fingerprint or empty flow record")
    frames = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("seed")) is not int
                or not 0 <= row["seed"] < 2**32 or not isinstance(row.get("groups"), list)
                or not row["groups"] or not isinstance(row.get("poses"), dict)):
            raise ValueError("invalid flow observation")
        if data["method"] != "moca" and len(row["groups"]) != 1:
            raise ValueError("only MOCA predicts multiple groups")
        groups, seen = [], set()
        for members in row["groups"]:
            if not isinstance(members, list) or not members:
                raise ValueError("empty or invalid flow group")
            group = {}
            for name in members:
                if (not isinstance(name, str) or name not in names or name in seen
                        or name not in row["poses"]):
                    raise ValueError("unknown, repeated or unpositioned sherd in flow group")
                seen.add(name)
                group[names[name]] = checked_pose(row["poses"][name], name)
            groups.append(group)
        if len(seen) < 2 or seen != row["poses"].keys():
            raise ValueError("flow groups and poses disagree or contain too few sherds")
        frames.append(Frame(data["method"], row["seed"], groups, checkpoint))
    return frames


def load(paths, pieces, units):
    """Overlapping contexts may offer alternatives, but a copied run is not a new draw."""
    kept, seen = [], set()
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        for frame in decode(data, pieces, units):
            ids = tuple(sorted(i for group in frame.groups for i in group))
            key = frame.method, frame.seed, frame.checkpoint, ids
            if key not in seen:
                seen.add(key)
                kept.append(frame)
    return sorted(kept, key=lambda f: (f.method, f.seed, f.checkpoint,
                                        sorted(i for group in f.groups for i in group)))


def affinities(frames, n):
    """Co-assignment frequency is a search hint only. Keep unknown pairs neutral."""
    together = np.zeros((n, n))
    seen = np.zeros_like(together)
    for frame in frames:
        if frame.method != "moca":
            raise ValueError("sorting a window requires a MOCA flow file")
        ids = [i for group in frame.groups for i in group]
        seen[np.ix_(ids, ids)] += 1
        for group in frame.groups:
            together[np.ix_(list(group), list(group))] += 1
    return np.divide(together, seen, out=np.full_like(together, .5), where=seen > 0)
