"""Recount nested incomplete-tray trials from frozen records, without fitting.

Pass one or more keep directories containing thin40, thin70 and thin100.
Each directory is one draw. Identical draws must not count as independent
tries. A missing relationship in a supplied graph is not evidence against a
proposed contact.
"""

import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import sys

from check_tray_examples import load, require


def pair(a, b):
    return tuple(sorted((a, b)))


def recount(folder, size, before):
    frozen, trial, score = (load(folder/f"{f}.json") for f in ("frozen", "trial", "score"))
    require(trial["name"] == f"thin{size}" and trial["counts"] == frozen["counts"]
            and trial["totals"] == score["totals"], "wrong or inconsistent trial")
    key, graph = score["answer"], score["surviving_neighbours"]
    require(key.keys() == graph.keys() and len(key) == len(set(map(tuple, key.values()))) == size,
            "missing or duplicate accession")
    groups, loose = frozen["groups"], set(frozen["loose"])
    occupants = [Counter(key[k][0] for k in g["members"]) for g in groups]
    require(occupants == score["groups"] and all(len(g["members"]) >= 2 for g in groups),
            "group membership changed")
    placed = {k: i for i, g in enumerate(groups, 1) for k in g["members"]}
    require(Counter([k for g in groups for k in g["members"]] + frozen["loose"]) == Counter(key.keys()),
            "an input is missing or repeated")
    links = [pair(a, b) for g in groups for a, b in g["links"]]
    require(len(set(links)) == len(links) and all(
        a != b and a in g["members"] and b in g["members"] for g in groups for a, b in g["links"]),
        "invalid direct contact")
    counts = trial["counts"]
    require([counts[k] for k in ("tray", "placed", "loose", "groups", "joins")] ==
            [size, len(placed), len(loose), len(groups), len(links)], "inventory counts disagree")
    require(all(a not in bs and len(set(bs)) == len(bs) and
                all(a in graph[b] and key[b][0] == key[a][0] for b in bs) for a, bs in graph.items()),
            "nonreciprocal neighbour inventory")
    listed = {pair(a, b) for a, bs in graph.items() for b in bs}
    together = {p for p in listed if p[0] in placed and placed[p[0]] == placed.get(p[1])}
    isolated = {a for a, bs in graph.items() if not bs}
    checked, eligible, seats, close, wrong = [], set(), 0, 0, 0
    measured = []
    for source, stats in score["sources"].items():
        names = stats["names"]
        lookup = dict(zip(stats["ids"], names))
        require(all(key[n] == [source, i] for i, n in lookup.items()), "source assignment disagrees")
        eligible.update(pair(names[e["i"]], names[e["j"]]) for e in stats["per_edge"])
        for r in stats["per_sherd"]:
            measured.append(names[r["slot"]])
            seats += int(r["cd"] is not None and r["cd"] < .01 and
                         r["point_pct"] < math.sqrt(.005)*100 and r["turn_deg"] < 30)
        for r in stats["links"]:
            a, b = lookup[r["a"]], lookup[r["b"]]
            checked.append(pair(a, b))
            require(r["group"] == placed[a] == placed[b] and r["listed"] == (b in graph[a]),
                    "scored contact does not match the frozen group or graph")
            wrong += int(not (r["degrees"] < 20 and r["shift_mm"] < .20*stats["unit_mm"]))
            close += int(r["degrees"] < 5 and r["shift_mm"] < 2)
    cross = [p for p in links if key[p[0]][0] != key[p[1]][0]]
    mixed = sum(len(c) > 1 for c in occupants)
    require(Counter(checked + cross) == Counter(links) and Counter(measured) == Counter(key.keys())
            and eligible == listed, "missing assessment or neighbour")
    totals = score["totals"]
    require([totals[k] for k in ("oriented_30", "mixed", "cross_joins", "wrong_pose_joins", "eligible_edges")]
            == [seats, mixed, len(cross), wrong, len(listed)], "scores disagree with contact measurements")
    gained = lost = new_placed = None
    if before:
        old, old_placed, old_edges = before
        require(all(key[k] == v for k, v in old.items()) and
                old_edges == {p for p in listed if set(p) <= old.keys()}, "different earlier scans or graph")
        gained = len((old.keys() - old_placed) & placed.keys())
        lost = len(old_placed - placed.keys())
        new_placed = len(placed.keys() - old.keys())
        require(len(old_placed) + gained - lost + new_placed == len(placed), "incorrect change count")
    row = dict(
        seed=trial["seed"], scans=size, sources=len({v[0] for v in key.values()}),
        placed=len(placed), seated=seats, groups=len(groups), loose=len(loose),
        no_listed_neighbour=len(isolated), isolated_loose=len(isolated & loose),
        listed_pairs=len(listed), together=len(together), joins=len(links), listed_joins=len(listed & set(links)),
        close=close, mixed=mixed, cross=len(cross), wrong_pose=wrong, gained=gained, lost=lost,
        new_placed=new_placed)
    return row, (key, set(placed), listed)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("draw", type=Path, nargs="+")
    cli.add_argument("--require-clean", action="store_true",
                     help="fail on a mixed group or a direct join outside the broad pose limits")
    args = cli.parse_args()
    results, seen = [], set()
    for root in args.draw:
        previous = None
        seed = None
        for size in (40, 70, 100):
            folder = root/f"thin{size}"
            try:
                row, previous = recount(folder, size, previous)
                if seed is None:
                    seed = row["seed"]
                    require(seed not in seen, "duplicate draw")
                    seen.add(seed)
                require(row["seed"] == seed, "different draws within this series")
                results.append(row)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                cli.error(f"{folder} - {exc}")
    writer = csv.DictWriter(sys.stdout, fieldnames=results[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(results)
    if args.require_clean and any(r["mixed"] or r["cross"] or r["wrong_pose"] for r in results):
        cli.error("inspect the mixed groups and large pose discrepancies in these trials")


if __name__ == "__main__":
    main()
