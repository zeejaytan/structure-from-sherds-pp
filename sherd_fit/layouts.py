"""Export choices shared by the offline client and the compute job.

This module reads only the small receipts. Older maps kept the main and
wall-turn poses plus their repeats. Never reconstruct a missing position
from the nearest saved scale or from a section's rank at another size.
"""

from dataclasses import dataclass
import math


SPLIT = ("separate-gap", "separate-flags")
BOARDS = ("sections", *SPLIT)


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


def unresolved_flags(data):
    """Warnings in this saved assembly without a check at the same pose."""
    flags = data.get("link_review", {}).get("flagged", [])
    if not flags:
        return []
    review = data.get("review", {})
    checked = set(review.get("checked", []))
    positions = review.get("positions", {})
    kept = {c["id"] for g in data["groups"] for c in g.get("contacts", [])
            if c["id"] in checked and c.get("pose_id") and positions.get(c["id"]) == c["pose_id"]}
    return sorted(set(flags) - kept)


def held_links(data, key):
    """The gap-only option leaves second-opinion links together."""
    if key not in SPLIT:
        return []
    flags = unresolved_flags(data)
    if key == "separate-gap":
        gaps = data.get("link_review", {}).get("gap_flags", flags)
        return [k for k in flags if k in gaps]
    return flags


def separated_sections(data, key="separate-flags"):
    """Give every originally placed sherd one display slot after withholding flags.

    Only a bridge may be withheld. A group of one retains its accession.
    Splitting changes presentation only, never the source group or scan.
    """
    flagged = set(held_links(data, key))
    if not flagged:
        raise ValueError("no unchecked unusual joins to separate")
    members = {}
    remaining = flagged.copy()
    for group in data["groups"]:
        key = group["id"]
        items = set(group["members"])
        if len(items) != len(group["members"]) or len(items) < 2 or items.intersection(members):
            raise ValueError("invalid source group membership")
        graph = {i: set() for i in items}
        cuts = []
        for c in group["contacts"]:
            a, b = c["a"], c["b"]
            if a not in items or b not in items or a == b or c["id"] != "-".join(sorted((a, b))):
                raise ValueError("invalid contact in the source group")
            if c["id"] in flagged:
                if c["id"] not in remaining or c["alternate"] is not False:
                    raise ValueError("only a unique sole link can be separated")
                remaining.remove(c["id"])
                cuts.append((a, b))
            else:
                graph[a].add(b)
                graph[b].add(a)

        blocks = []
        unseen = items.copy()
        while unseen:
            todo = [min(unseen)]
            block = set()
            while todo:
                a = todo.pop()
                if a in unseen:
                    unseen.remove(a)
                    block.add(a)
                    todo.extend(graph[a] & unseen)
            blocks.append(sorted(block))
        if len(blocks) != len(cuts)+1:
            raise ValueError("the flagged joins do not divide this assembly as recorded")
        # Check that reinstating the cuts would recover precisely one group.
        owner = {m: j for j, block in enumerate(blocks) for m in block}
        forest = list(range(len(blocks)))
        for a, b in cuts:
            left, right = forest[owner[a]], forest[owner[b]]
            if left == right:
                raise ValueError("a flagged join still has another connection")
            forest = [left if x == right else x for x in forest]
        for j, block in enumerate(sorted(blocks, key=lambda v: (-len(v), v[0])), 1):
            label = key if not cuts else f"{key}.{j}"
            if len(block) == 1:
                label = block[0]
            members.update((m, label) for m in block)
    if remaining:
        raise ValueError("an unusual join is absent from the saved contacts")
    return members


def context_groups(data, row):
    """An inspected join can move each attached section as a single object."""
    pieces = {p["id"]: p for p in data["pieces"]}
    if row["state"] != "review" or "conflicts" not in data["flow"]:
        raise ValueError("the trial needs a whole-section check")
    if any(set(r["pair"]) == {row["a"], row["b"]} for r in data["flow"]["conflicts"]):
        raise ValueError("this trial would overlap another sherd")
    sides = {}
    seen = set()
    for anchor in (row["a"], row["b"]):
        section = pieces[anchor]["group"]
        members = [anchor]
        if section is not None:
            matches = [g["members"] for g in data["groups"] if g["id"] == section]
            if len(matches) != 1:
                raise ValueError("unknown section in review pair")
            members = matches[0]
            expected = {i for i, p in pieces.items() if p["group"] == section}
            if set(members) != expected:
                raise ValueError("incomplete section in review pair")
        if len(set(members)) != len(members) or seen.intersection(members):
            raise ValueError("a trial must connect two different sides")
        sides[anchor] = members
        seen.update(members)
    return sides


def _proposals(data):
    """Inspection choices always require explicit selection."""
    flow = data.get("flow", {})
    for i, row in enumerate(flow.get("seats", []), 1):
        yield Layout(f"flow-seat-{i}", f"Trial {i} · {row['piece']} with neighbours",
                     len(row["section"])+1)
    for i, row in enumerate(flow.get("combinations", []), 1):
        count = len(row["members"])
        yield Layout(f"flow-group-{i}", f"Combined trial {i} · {count} sherds", count)
    for i, row in enumerate(flow.get("held", []), 1):
        yield Layout(f"flow-pair-{i}", f"Review {i} · {row['a']} and {row['b']}", 2)
        if "conflicts" in flow:
            sides = context_groups(data, row)
            n = sum(len(g) for g in sides.values())
            if n > 2:
                yield Layout(f"flow-context-{i}", f"Review {i} · {row['a']} and {row['b']} with neighbours", n)
    for i, row in enumerate(flow.get("observations", []), 1):
        n = len(row["poses"])
        method = row["method"]
        if method not in ("garf", "tora", "moca", "garf-lora", "tora-lora") or type(row["seed"]) is not int or not n:
            raise ValueError("invalid model suggestion")
        title = method.upper().replace("-LORA", " + LoRA")
        label = f"Raw {title} {i} · seed {row['seed']}"
        yield Layout(f"flow-draw-{i}", label, n)


def choices(data, study=None, *, include_flow=False):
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
        flags = unresolved_flags(data)
        if groups and flags:
            count = sum(len(g["members"]) for g in groups)
            gaps = held_links(data, "separate-gap")
            if gaps and len(gaps) < len(flags):
                results.append(Layout("separate-gap", f"Separate gap warnings ({len(gaps)})", count))
            results.append(Layout("separate-flags", "Separate unchecked unusual joins", count))
        if include_flow:
            results.extend(_proposals(data))
        return results
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("invalid 3D export record") from exc


def inspection_members(data, key):
    """Inventory for the dependency-free client, after validating the layout key."""
    option = choose(data, None, key)
    audit = data["flow"]
    if not option.key.startswith("flow-"):
        raise ValueError("select a model proposal")
    _, kind, n = option.key.split("-")
    index = int(n)-1
    if kind == "seat":
        row = audit["seats"][index]
        keys = [*row["section"], row["piece"]]
    elif kind == "group":
        row = audit["combinations"][index]
        keys = row["members"]
        if set(keys) != set(row["poses"]) or not set(row["start"]).issubset(keys):
            raise ValueError("check the members of the combined trial")
    elif kind == "pair":
        row = audit["held"][index]
        keys = [row["a"], row["b"]]
    elif kind == "context":
        sides = context_groups(data, audit["held"][index])
        keys = [i for members in sides.values() for i in members]
    else:
        keys = list(audit["observations"][index]["poses"])
    active = {p["id"] for p in data["pieces"] if p["status"] not in ("possible repeat", "set aside")}
    if len(keys) != len(set(keys)) or len(keys) != option.count or set(keys)-active:
        raise ValueError("check the sherd identifiers in the model proposal")
    return sorted(keys)


def choose(data, study, key):
    options = choices(data, study, include_flow=bool(key and key.startswith("flow-")))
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
        return next(o for o in options if o.key == data["groups"][0]["id"])
    raise ValueError("choose an available 3D layout. Saved choices: "+", ".join(x.key for x in options))
