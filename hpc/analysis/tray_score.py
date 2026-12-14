"""Audit finished tray placements. Never import this module from the solver."""

from collections import Counter
from itertools import combinations
import json

import numpy as np
from scipy.spatial import cKDTree

from hpc.analysis.barone_s4_pipeline import score_assembly
from sherd_fit.geometry import Mesh, angle, inverse, move


def _audit_source(names, entries, graph, groups, pure):
    meshes = [Mesh.read(entries[name].mesh) for name in names]
    truth = [np.loadtxt(entries[name].reference) for name in names]
    ids = [entries[name].number - 1 for name in names]
    source = entries[names[0]].source
    # Juglet's supplied graph includes spatially impossible joins (S1).
    # Evaluate it by pose only. Do not call omissions in any graph false
    # contacts without checking the actual surfaces and relative pose.
    adjacency = None
    if source != "Juglet":
        adjacency = graph[np.ix_(ids, ids)]
    slot = {name: k for k, name in enumerate(names)}
    clusters, transforms = [], {}
    for k, g in enumerate(groups):
        if k not in pure:
            continue
        for name, transform in g["members"].items():
            if name in slot:
                i = slot[name]
                clusters.append(dict(slot=i, cluster_id=k))
                transforms[i] = np.asarray(transform) @ entries[name].transform
    scored = score_assembly([(m.v, m.f) for m in meshes], truth, adjacency,
                            dict(clusters=clusters, transforms=transforms),
                            nominal_L=250. if source.startswith("class_") else None)
    scored["names"] = names
    scored["ids"] = [i + 1 for i in ids]
    scored["eligible_edges"] = (None if adjacency is None
                                else int(np.count_nonzero(np.triu(adjacency, k=1))))
    # Independently check the corresponding-point displacement in mm. A
    # tiny fitted surface distance cannot excuse swapping or twisting a piece.
    largest = scored["largest_cluster_id"]
    anchor = scored["anchor_slot"]
    if anchor != -1:
        align = truth[anchor] @ inverse(transforms[anchor])
        for row in scored["per_sherd"]:
            if row["cluster_id"] != largest:
                continue
            i = row["slot"]
            m = meshes[i]
            pts = m.sample(4096, seed=62933+i)[0]
            p, q = move(align @ transforms[i], pts), move(truth[i], pts)
            row["point_mm"] = float(np.median(np.linalg.norm(p-q, axis=1)))
            d1, d2 = cKDTree(p).query(q)[0], cKDTree(q).query(p)[0]
            row["surface_mm"] = float(np.sqrt(.5*(np.mean(d1*d1) + np.mean(d2*d2))))
    links = []
    for k, g in enumerate(groups):
        for a, b in g["links"]:
            if a not in slot or b not in slot:
                continue
            i, j = slot[a], slot[b]
            pose = inverse(np.array(g["members"][a])) @ np.array(g["members"][b])
            rel = inverse(entries[a].transform) @ pose @ entries[b].transform
            err = inverse(truth[j]) @ truth[i] @ rel
            deg = float(angle(err[:3, :3]))
            pts = meshes[j].sample(1024, seed=80331)[0]
            mm = float(np.median(np.linalg.norm(move(err, pts)-pts, axis=1)))
            links.append(dict(a=ids[i]+1, b=ids[j]+1, group=k+1, degrees=deg, shift_mm=mm,
                              listed=None if adjacency is None else bool(adjacency[i, j]),
                              consistent=bool(deg < 20 and mm < .20*scored["unit_mm"])))
    scored["links"] = links
    return scored


def audit(snapshot, entries, graphs):
    frozen = json.loads(snapshot.read_text())
    groups = frozen["groups"]
    members = [name for g in groups for name in g["members"]] + frozen["loose"]
    if Counter(members) != Counter(entries.keys()):
        raise AssertionError("every staged scan must occur once")
    membership = [Counter(entries[name].source for name in g["members"]) for g in groups]
    pure = {k for k, sources in enumerate(membership) if len(sources) == 1}
    mixed = [k+1 for k in range(len(groups)) if k not in pure]
    alien = [[a, b] for g in groups for a, b in g["links"]
             if entries[a].source != entries[b].source]
    sources = {}
    for tag, graph in graphs.items():
        names = sorted((n for n, e in entries.items() if e.source == tag),
                       key=lambda n: entries[n].number)
        if not names:
            continue
        s = _audit_source(names, entries, graph, groups, pure)
        sources[tag] = s
        print(f"{tag}  {s['oriented_30']}/{len(names)} oriented  "
              f"{s['largest_cluster_size']} together  {s['n_clusters']} groups  "
              f"edges {s['paper_edges']}/{s['eligible_edges']}  "
              f"L {s['unit_mm']:.1f} mm", flush=True)
    bad = [(tag, link) for tag, s in sources.items() for link in s["links"]
           if not link["consistent"]]
    totals = {k: sum(s[k] for s in sources.values())
              for k in ("n_sherds", "own_place", "oriented_90", "oriented_30", "paper_edges",
                        "strict_edges", "largest_cluster_size")}
    totals.update(eligible_edges=sum(s["eligible_edges"] or 0 for s in sources.values()),
                  wrong_pose_joins=len(bad), cross_joins=len(alien), mixed=len(mixed),
                  split=sum(s["n_clusters"] > 1 for s in sources.values()),
                  loose=len(frozen["loose"]))
    print("Audit", totals, flush=True)
    return dict(totals=totals, groups=membership, mixed=mixed, cross_joins=alien,
                wrong_pose_joins=bad, sources=sources,
                answer={name: [e.source, e.number] for name, e in entries.items()})
