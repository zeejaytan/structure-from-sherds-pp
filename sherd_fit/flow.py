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
SECTION_SCHEMA = "sherd-fit/flow-sections-1"
SEARCH_SCHEMA = "sherd-fit/flow-search-1"
METHODS = ("garf", "tora", "moca")


@dataclass
class Frame:
    method: str
    seed: int
    groups: list[dict[int, np.ndarray]]
    checkpoint: str
    adapter: str | None = None
    context: str = "standard"

    blocks: tuple[frozenset[int], ...] = ()

    def pairs(self):
        units = {i: n for n, block in enumerate(self.blocks) for i in block}
        for group in self.groups:
            for i, j in combinations(sorted(group), 2):
                if units and units[i] == units[j]:
                    continue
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


def _read_blocks(data, names):
    if data["schema"] == SEARCH_SCHEMA and "fixed_blocks" not in data:
        return ()
    if data["schema"] not in (SECTION_SCHEMA, SEARCH_SCHEMA):
        if "fixed_blocks" in data:
            raise ValueError("measured sections require a section prediction record")
        return ()
    blocks = data.get("fixed_blocks")
    if (data["method"] == "moca" or data.get("anchor_sha256")
            or not isinstance(blocks, list) or len(blocks) < 2):
        raise ValueError("invalid fixed sections in a prediction")
    seen = set()
    result = []
    for block in blocks:
        if not isinstance(block, list) or not block:
            raise ValueError("expected a nonempty section")
        for name in block:
            if not isinstance(name, str) or name not in names or name in seen:
                raise ValueError("invalid or repeated piece in fixed sections")
            seen.add(name)
        result.append(frozenset(names[name] for name in block))
    return tuple(result)


def decode(data, pieces, units):
    if (not isinstance(data, dict) or data.get("schema") not in (SCHEMA, SECTION_SCHEMA, SEARCH_SCHEMA)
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
    adapter = data.get("adapter_sha256")
    if adapter is not None and (data["method"] == "moca" or not isinstance(adapter, str)
                                or not re.fullmatch("[0-9a-f]{64}", adapter) or adapter == checkpoint):
        raise ValueError("invalid LoRA fingerprint or method")
    method = data["method"] + ("-lora" if adapter else "")
    context = ("local" if data.get("neighbours") else "sorted" if data.get("sort_sha256")
               else "standard")
    if data.get("free_anchor"):
        context += "-free"
    search = data["schema"] == SEARCH_SCHEMA
    if search and (data["method"] == "moca" or data.get("window") != 16
                   or data.get("local_window") != 5 or data.get("neighbours")
                   or data.get("free_anchor") or data.get("sort_sha256") or data.get("anchor_sha256")):
        raise ValueError("invalid settings for an extended search")
    blocks = _read_blocks(data, names)
    if blocks and not search:
        context += "-sections"
    anchor = data.get("anchor_sha256")
    if anchor is not None:
        if (data["method"] != "tora" or data.get("free_anchor")
                or not isinstance(anchor, str) or not re.fullmatch("[0-9a-f]{64}", anchor)):
            raise ValueError("invalid GARF reference for TORA")
        context += "-garf-centred"
    frames = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("seed")) is not int
                or not 0 <= row["seed"] < 2**32 or not isinstance(row.get("groups"), list)
                or not row["groups"] or not isinstance(row.get("poses"), dict)):
            raise ValueError("invalid flow observation")
        if anchor is not None or "anchor_offset_mm" in row:
            shift = row.get("anchor_offset_mm")
            if (anchor is None or not isinstance(shift, list) or len(shift) != 3
                    or any(type(x) not in (int, float) or not -10000 <= x <= 10000 for x in shift)
                    or np.linalg.norm(shift) > 10000):
                raise ValueError("invalid GARF reference movement")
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
        # Only the pooled observations inherit the fitted section poses. Individual
        # observations remain independent checks, even if the same sherds appear.
        mode, fixed = context, blocks
        if search:
            mode = row.get("context")
            if mode not in ("standard", "local", "local-sections"):
                raise ValueError("missing or invalid search context")
            if mode == "local-sections":
                if not fixed:
                    raise ValueError("section observations require a fixed partition")
            else:
                fixed = ()
                if len(seen) > (16 if mode == "standard" else 5):
                    raise ValueError("too many sherds in a search window")
        elif "context" in row:
            raise ValueError("per-window context requires an extended search")
        if fixed:
            visible = [b for b in fixed if not b.isdisjoint(groups[0])]
            if search and len(visible) > 5:
                raise ValueError("too many units in a search window")
            if len(visible) < 2 or set(groups[0]) != set().union(*visible):
                raise ValueError("a prediction must contain at least two complete moving units")
        frames.append(Frame(method, row["seed"], groups, checkpoint, adapter, mode, fixed))
    if search:
        loose = {f.seed for f in frames if f.context == "standard"}
        pooled = {f.seed for f in frames if f.blocks}
        if loose != {f.seed for f in frames} or (blocks and pooled != loose):
            raise ValueError("incomplete extended search")
    return frames


def load(paths, pieces, units):
    """Overlapping contexts may offer alternatives, but a copied run is not a new draw."""
    kept, seen, sources = [], set(), {}
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        for frame in decode(data, pieces, units):
            ids = tuple(sorted(i for group in frame.groups for i in group))
            version = (frame.checkpoint, frame.adapter)
            if sources.setdefault(frame.method, version) != version:
                raise ValueError("compare one checkpoint per model and variant at a time")
            key = frame.method, frame.seed, frame.context, ids
            if key not in seen:
                seen.add(key)
                kept.append(frame)
    return sorted(kept, key=lambda f: (f.method, f.seed, f.context,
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
