"""The assembler takes only scans, their scale and optional review decisions."""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
import json
from multiprocessing import get_context
import sys
import threading
import time

import numpy as np

from .assembly import Group, assemble, shortlist
from .bridges import separate
from .contact import FaceContact, measure
from .relief import review_geometry
from . import corners, facets, loops, solid
from .intake import Piece, UNITS, prepare
from .openings import complete
from .orient import upright
from .proposals import propose
from .repeats import Repeat, detect
from .slide import slide, unresolved
from .validation import settle, validate_partition


@dataclass
class Decisions:
    aside: set[str] = field(default_factory=set)
    apart: set[tuple[str, str]] = field(default_factory=set)
    distinct: set[tuple[str, str]] = field(default_factory=set)
    tray: str | None = None
    notes: dict[str, str] = field(default_factory=dict)
    checked: set[str] = field(default_factory=set)
    positions: dict[str, str] = field(default_factory=dict)
    inventory: tuple[str, ...] = ()
    allow_additions: bool = False


@dataclass
class Result:
    pieces: list[Piece]
    units: str
    groups: list[Group]
    loose: list[int]
    decisions: Decisions
    counts: dict
    timings: dict
    repeats: list[Repeat] = field(default_factory=list)
    separations: list[dict] = field(default_factory=list)
    flow: dict | None = None

    @property
    def factor(self):
        return UNITS[self.units]

    @property
    def tray_id(self):
        return inventory_id([(self.pieces[i].name, self.pieces[i].digest)
                             for i in self.accessions], self.units)

    @property
    def accessions(self):
        # The order on a bench sheet must survive a later delivery of scans.
        # It is independent of the order in which matching processes pieces.
        ids = {p.name: i for i, p in enumerate(self.pieces)}
        previous = self.decisions.inventory
        new = sorted(ids.keys()-set(previous), key=lambda f: (f.casefold(), f))
        return [ids[name] for name in (*previous, *new)]


def inventory_id(files, units):
    """Bind decisions to scan names, contents, units and their printed order."""
    names = [f for f, _ in files]
    # Preserve existing fingerprints when IDs follow the original filename order.
    payload = [units, sorted(files)]
    if names != sorted(names, key=lambda f: (f.casefold(), f)):
        payload.append(names)
    return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def _match_inventory(pieces, units, choices, progress):
    if choices.tray is None:
        if choices.inventory or choices.allow_additions:
            raise ValueError("a previous inventory needs a tray fingerprint")
        return
    actual = {p.name: p.digest for p in pieces}
    previous = choices.inventory or sorted(actual, key=lambda f: (f.casefold(), f))
    old = set(previous)
    if (len(old) != len(previous) or not old <= actual.keys()
            or (not choices.allow_additions and old != actual.keys())
            or inventory_id([(n, actual[n]) for n in previous], units) != choices.tray):
        raise ValueError("review belongs to different scans, filenames or units. "
                         "To add scans, use Save for a larger tray in the earlier report.")
    if len(previous) < len(actual):
        named = choices.aside | {n for pair in choices.distinct | choices.apart for n in pair}
        old_ids = {f"S{i+1:03}" for i in range(len(old))}
        labels = set(choices.notes) | choices.checked | choices.positions.keys()
        if not named <= old or any(not set(label.split("-")) <= old_ids for label in labels):
            raise ValueError("the earlier review refers to scans outside its inventory")
        progress(f"Verified {len(old)} earlier scans. Adding {len(actual)-len(old)} new scans")


def _proposals(indices, active, workers):
    def search(ids, radii, neighbors):
        if len(ids) < 2:
            return []
        offered = propose([indices[i].edge for i in ids], workers, radii, neighbors)
        for p in offered:
            p.i, p.j = ids[p.i], ids[p.j]
        return offered

    result = search(active, (8., 15.), 12)
    # The smallest sections rarely get a vote when longer rims compete for
    # the same neighbours. Revisit short sections within the thin ware.
    thin = [i for i in active if indices[i].scan.area < 8500
            and len(indices[i].edge) and np.median(indices[i].edge.width) < 4.2]
    result.extend(search(thin, (4., 7., 12.), 28))
    return result


def _initialise(indices, function):
    global _index, _function
    _index = indices
    _function = function


def _measure(proposal):
    return _function(proposal, _index)


def _evaluate(offers, indices, workers, progress, function=measure, retry=None):
    fits = []
    if not offers:
        return fits
    # Linux compute nodes can share the read-only spatial indices via
    # copy-on-write. On spawn-only hosts and in threaded clients use shared
    # memory threads instead of replicating the tray in every process.
    tasks = min(workers, len(offers))
    parallel = None
    worker = partial(function, indices=indices)
    if tasks > 1:
        if sys.platform.startswith("linux") and threading.active_count() == 1:
            parallel = ProcessPoolExecutor(tasks, mp_context=get_context("fork"),
                                           initializer=_initialise, initargs=(indices, function))
            worker = _measure
        else:
            parallel = ThreadPoolExecutor(tasks)
    try:
        chunk = 1 if function is slide else 8
        results = parallel.map(worker, offers, chunksize=chunk) if parallel else map(worker, offers)
        for i, f in enumerate(results, 1):
            if f is not None and f.score >= .42:
                fits.append(f)
            elif (retry is not None and f is not None and f.length >= 25
                  and f.coverage >= .9 and f.roughness <= .18 and f.tilt <= .12
                  and f.wall_step <= .55 and abs(f.gap) <= .25):
                # A long face can slide past its mate when the initial
                # votes change on a larger tray. Only retry its geometry.
                # This pose must never enter the assembly candidate list.
                retry.append(f)
            if i % 1000 == 0 or i == len(offers):
                progress(f"Checked {i}/{len(offers)} possible joins")
    finally:
        if parallel:
            parallel.shutdown(cancel_futures=True)
    return fits


def _decisions(pieces, choices):
    ids = {piece.name: i for i, piece in enumerate(pieces)}
    pairs = choices.apart | choices.distinct
    missing = (set(choices.aside) | {p for pair in pairs for p in pair}) - ids.keys()
    if missing:
        raise ValueError("review mentions missing files: " + ", ".join(sorted(missing)))
    active = [i for i, p in enumerate(pieces) if p.name not in choices.aside]
    apart = {tuple(sorted((ids[a], ids[b]))) for a, b in choices.apart}
    distinct = {tuple(sorted((ids[a], ids[b]))) for a, b in choices.distinct}
    if any(i == j for i, j in apart | distinct):
        raise ValueError("a decision must name two different sherds")
    return active, apart, distinct


def solve(paths, units="mm", workers=1, decisions=None, progress=lambda message: None,
          *, flow=(), audit_only=False, capture_offers=None):
    if units not in UNITS or workers < 1:
        raise ValueError("choose mm, cm, m or in and at least one worker")
    start = time.perf_counter()
    choices = decisions or Decisions()
    pieces, indices = prepare(list(paths), UNITS[units], workers, progress)
    _match_inventory(pieces, units, choices, progress)
    active, apart, distinct = _decisions(pieces, choices)
    active, repeats = detect(pieces, indices, active, distinct)
    if repeats:
        progress(f"Possible repeat scans held for review: {len(repeats)}")
    if audit_only and not flow:
        raise ValueError("--audit-only requires at least one --flow file")
    if flow:
        from .flow import load
        frames = load(flow, pieces, units)
        progress(f"Read {len(frames)} model observations. Fitting the geometry control first")
    loaded = time.perf_counter()
    progress(f"Comparing break profiles across {len(active)} sherds")
    offers = [p for p in _proposals(indices, active, workers) if (p.i, p.j) not in apart]
    if capture_offers is not None:
        capture_offers(offers)
    flat = facets.candidates(indices, active, apart)
    offered = time.perf_counter()
    for i in active:
        _ = indices[i].surface
    retry = []
    fits = _evaluate(offers, indices, workers, progress, retry=retry)
    if flat:
        progress("Checking complete outlines of flat breaks")
        fits.extend(_evaluate(flat, indices, workers, progress, facets.measure))
    compared = time.perf_counter()
    progress("Checking neighbouring sherds and shared openings")
    initial = assemble(indices, fits, apart)
    safe = [g for parent in initial for g in settle(parent, indices)]
    placed = {i for group in safe for i in group.poses}
    fallback = [f for f in retry if (f.i in placed) != (f.j in placed)]
    seeds = unresolved(safe, indices, fits+fallback, apart)
    if seeds:
        progress(f"Rechecking {len(seeds)} exposed sections along the breaks")
        additional = _evaluate(seeds, indices, workers, progress, function=slide)
        if additional:
            fits.extend(additional)
            safe = [g for parent in assemble(indices, fits, apart) for g in settle(parent, indices)]
    # Try independently supported openings before adjusting the common
    # separation. Even a fraction of a millimetre can change which walls are
    # near an unplaced piece. Retest after finding additional short breaks.
    safe = complete(safe, fits, indices, apart)
    short = loops.search(safe, indices, active, apart, workers)
    worn = []
    if short:
        progress("Looking for shorter contacts between exposed breaks")
        extra = _evaluate(short, indices, workers, progress)
        worn = shortlist(loops.wear_seeds(safe, fits+extra), indices)
        if worn:
            progress("Checking whether worn faces still line up along both walls")
            extra.extend(_evaluate(worn, indices, workers, progress, loops.allow_loss))
        progress("Checking alignment around the vessel")
        safe = loops.tighten(safe, extra, indices, apart)
        fits.extend(extra)
    groups = complete(safe, fits, indices, apart) if short else safe
    groups, separations = separate(groups, indices)
    if separations:
        progress("Kept sections apart where the vessel walls contradicted a single join")
    seated = corners.attach(groups, indices, active, apart, workers, progress)
    supported = solid.attach(groups, indices, active, apart, workers, progress)
    if seated or supported or separations:
        groups.sort(key=lambda g: (-len(g.poses), min(g.poses)))
    evidence = None
    if flow:
        from .flow_assist import search, finish
        trial = search(groups, indices, active, apart, separations, frames, workers, progress)
        groups, evidence = finish(groups, indices, active, trial, audit=audit_only)
        progress(f"Flow comparison · {evidence['added_joins']} contacts added · "
                 f"{len(evidence['held'])} held for review")
    for g in groups:
        display = upright(g, indices)
        # Seats stay in their parent frame, including the final display rotation.
        for seat in evidence["seats"] if evidence else ():
            if seat["section"][0] in g.poses:
                seat["pose"] = (display @ np.asarray(seat["pose"])).tolist()
    validate_partition(groups, len(pieces), apart)
    for group in groups:
        for f in group.joins:
            if not isinstance(f, FaceContact):
                review_geometry(indices[f.i], indices[f.j], f)
    used = {i for g in groups for i in g.poses}
    if not used.issubset(active):
        raise RuntimeError("a sherd set aside was placed")
    loose = [i for i in range(len(pieces)) if i not in used]
    progress(f"Placed {len(used)}/{len(pieces)} sherds in {len(groups)} "
             f"{'group' if len(groups) == 1 else 'groups'}. "
             f"{len(loose)} unplaced")
    finished = time.perf_counter()
    counts = dict(tray=len(pieces), proposals=len(offers), flat=len(flat),
                  rechecked=len(seeds), short=len(short), worn=len(worn), placed=len(used),
                  planar_additions=supported, corner_additions=seated,
                  groups=len(groups), joins=sum(len(g.joins) for g in groups),
                  loose=len(loose), set_aside=len(choices.aside), repeats=len(repeats))
    timings = dict(prepare=loaded-start, propose=offered-loaded,
                   measure=compared-offered, assemble=finished-compared, solve=finished-start)
    return Result(pieces, units, groups, loose, choices, counts, timings, repeats, separations, evidence)
