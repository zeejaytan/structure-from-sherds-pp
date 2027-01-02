"""Reversible inspection of several repeated contacts in a single frame.

The measured assembly is never edited. Edges refer to the saved break
measurements, so the exported positions can be reconstructed without inference.
"""

from dataclasses import dataclass

import numpy as np

from .flow_assist import difference, near
from .geometry import checked_pose, inverse


@dataclass
class Edge:
    key: str
    left: str
    right: str
    motion: np.ndarray
    repeats: int
    length: float
    seat: bool

    def rank(self):
        return -int(self.seat), -self.repeats, -self.length, self.key


def _clear(row):
    check = row.get("inspection")
    return bool(check and not check["skipped"] and not check["warnings"])


def _starts(row):
    # Never sum votes across adapters, models or overlapping windows.
    return max((v["near"] for v in row["support"].values()), default=0)


class TrialGraph:
    def __init__(self, data):
        self.pieces = {p["id"]: p for p in data["pieces"]}
        members = {}
        self.original = {}
        for i, p in self.pieces.items():
            if p["status"] in ("set aside", "possible repeat"):
                continue
            if p["group"]:
                members.setdefault(p["group"], []).append(i)
                self.original[i] = checked_pose(p["pose"], i)
            else:
                members[i] = [i]
                self.original[i] = np.eye(4)
        if any(set(g["members"]) != set(members.get(g["id"], ())) for g in data["groups"]):
            raise ValueError("a trial requires complete fitted sections")
        self.members = members
        self.unit = {i: key for key, group in members.items() for i in group}
        self.apart = [{r["a"], r["b"]} for r in data.get("separations", [])]
        ids = {p["file"]: i for i, p in self.pieces.items()}
        self.apart.extend({ids[a], ids[b]} for a, b in data["review"]["apart"])
        self.edges = list(self._edges(data["flow"]))

    def _edges(self, audit):
        repeated = {}
        for i, row in enumerate(audit["held"], 1):
            n = _starts(row)
            if n < 2 or row["state"] != "review":
                continue
            a, b = row["a"], row["b"]
            u, v = self.unit[a], self.unit[b]
            if u == v:
                raise ValueError("a trial must connect different sections")
            repeated[frozenset([a, b])] = n
            if _clear(row):
                motion = self.original[a] @ checked_pose(row["pose"], b) @ inverse(self.original[b])
                yield Edge(f"pair-{i}", u, v, motion, n, row["length_mm"], False)
        for i, seat in enumerate(audit["seats"], 1):
            if not _clear(seat):
                continue
            loose = seat["piece"]
            u = self.unit[seat["section"][0]]
            neighbours = {c["neighbour"] for c in seat["contacts"]}
            if (self.unit[loose] != loose or len(neighbours) < 2
                    or len(seat["contacts"]) != len(neighbours)
                    or set(self.members[u]) != set(seat["section"])
                    or not neighbours.issubset(self.members[u])):
                raise ValueError("invalid multi-contact trial")
            n = min(repeated.get(frozenset([loose, j]), 0) for j in neighbours)
            if n >= 2:
                yield Edge(f"seat-{i}", u, loose, checked_pose(seat["pose"], loose), n,
                           sum(c["length_mm"] for c in seat["contacts"]), True)

    def _components(self):
        neighbours = {}
        for e in self.edges:
            neighbours.setdefault(e.left, set()).add(e.right)
            neighbours.setdefault(e.right, set()).add(e.left)
        remaining = set(neighbours)
        while remaining:
            group = set()
            todo = {min(remaining)}
            while todo:
                u = todo.pop()
                group.add(u)
                todo.update(neighbours[u]-group)
            remaining -= group
            if len(group) >= 3:
                yield group

    def _build(self, units):
        def order(k):
            return (-len(self.members[k]), -sum(self.pieces[i]["area_mm2"] for i in self.members[k]), k)

        root = min(units, key=order)
        edges = sorted((e for e in self.edges if e.left in units), key=Edge.rank)
        transforms, links = {root: np.eye(4)}, []
        # Maximum spanning tree, rooted at the largest starting section.
        while len(transforms) < len(units):
            for edge in edges:
                a, b = edge.left, edge.right
                if (a in transforms) == (b in transforms):
                    continue
                if a in transforms:
                    transforms[b] = transforms[a] @ edge.motion
                else:
                    transforms[a] = transforms[b] @ inverse(edge.motion)
                links.append(edge.key)
                break
            else:
                raise ValueError("disconnected trial")
        poses = {i: transforms[k] @ self.original[i] for k in transforms for i in self.members[k]}
        row = dict(members=sorted(poses), start=sorted(self.members[root]), links=links,
                   units=len(units), min_starts=min(e.repeats for e in edges))
        return row, poses, transforms, [e for e in edges if e.key not in links]

    def _allowed(self, row):
        members = set(row["members"])
        return not any(pair <= members for pair in self.apart)

    def candidates(self, samples):
        """Check every redundant edge before trying a whole component."""
        for units in self._components():
            row, poses, changes, rest = self._build(units)
            if not self._allowed(row):
                yield row, None, "separation"
                continue
            checks = []
            for e in rest:
                expected = inverse(changes[e.left]) @ changes[e.right]
                mm, deg = difference(e.motion, expected, samples(self.members[e.left]),
                                     samples(self.members[e.right]))
                checks.append(dict(link=e.key, mm=round(mm, 3), degrees=round(deg, 3)))
                if not near((mm, deg)):
                    break
            else:
                row["checks"] = checks
                yield row, poses, None
                continue
            row["checks"] = checks
            yield row, None, "disagreement"

    def replay(self, trial):
        """Read only a full component, preserving the saved evidence and its order."""
        for units in self._components():
            row, poses, _, rest = self._build(units)
            if (row["members"] == trial["members"] and self._allowed(row)
                    and all(row[k] == trial[k] for k in row)
                    and [e.key for e in rest] == [c["link"] for c in trial["checks"]]
                    and _clear(trial)):
                if all(np.allclose(checked_pose(trial["poses"][i], i), p, rtol=0, atol=1.e-6)
                       for i, p in poses.items()) and set(trial["poses"]) == set(poses):
                    return poses
        raise ValueError("changed or incomplete combined trial")
