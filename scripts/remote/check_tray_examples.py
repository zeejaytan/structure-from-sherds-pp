"""Validate a downloaded S5 evidence set and build the local example gallery.

Only small reports, contact measurements and existing renders are used here.
The original scans and 3D models stay on the processing machine.
"""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import html
from itertools import combinations
import json
import math
from pathlib import Path
import re
from statistics import median
import sys


TRAYS = {
    "full100": ("Scans", "Eight vessels in one tray", "Start here. Turn the vessels, choose a sherd and inspect the proposed joins."),
    "gap40": ("Scans", "Two incomplete vases", "Large gaps remain open. One sherd has no surviving neighbour in the supplied contact list."),
    "small51": ("Scans", "Spouts, bowls and a juglet", "Look at the handles and spouts. Check the fit from above and from below."),
    "deliveries/thin40": ("Scans", "A growing tray · 40 scans", "Start with just 40 of 140 scans. Some sherds form a pair or a short section. Others have no surviving neighbour on the list."),
    "deliveries/thin70": ("Scans", "A growing tray · 70 scans", "Another 30 sherds arrive. Look for previously loose pieces that gained a place. S005 keeps its earlier note."),
    "deliveries/thin100": ("Scans", "A growing tray · 100 scans", "A final 30 scans join the same tray. Compare both views at the same scale to see which sections now belong together."),
    "fresh99": ("Scans", "Spot the repeat scan", "Two scans appear to represent the same physical piece. Compare them in All sherds."),
    "gap52": ("Scans", "A disputed position", "The reference for D26 disagrees with where the scanned shape fits. Three joins need separate interpretation."),
    "control": ("Scans", "The eight-piece bowl", "A small example to practise checking a join, measuring a section and saving a note."),
    "sim100": ("Simulated", "One vessel in 100 pieces", "A continuous rim and foot. These pieces were generated independently on different grids."),
    "twins100": ("Simulated", "Two identical vessels", "Two copies of one form, each broken independently into 50 pieces. Check where the breaks meet the rims."),
    "twins80": ("Simulated", "Identical forms with missing clay", "Each vessel has 40 surviving pieces out of 56. A similar shape can make two unrelated breaks look convincing."),
    "worn80": ("Simulated", "Missing and worn edges", "Only 80 of 112 pieces are present. Find the small connected section separate from the main vessel."),
    "sim40": ("Simulated", "One vessel in 40 pieces", "The same general form as the 100-piece example, with a different pattern of breaks."),
    "copies": ("Challenges", "Two of every form", "Two different breakages of each of five digital forms. Similar curves make misleading joins possible."),
    "extra": ("Challenges", "A tray with unrelated pieces", "86 real scans plus 14 single pieces from other digital breakages. Inspect the loose inventory."),
    "similar": ("Challenges", "Nearly identical shapes", "Five digital breakages with extra sherds from other copies of the same forms."),
    "unrelated": ("Challenges", "No matching neighbours", "One sherd per breakage. Every piece should remain loose."),
    "independent": ("Challenges", "A second tray without mates", "Another selection from the same sources. A tray with no assemblies is a valid result."),
    "irregular70": ("Digital", "Handles and tripod feet", "Five digitally broken forms, including a tripod bowl and an asymmetric pitcher."),
    **{f"forms{k}": ("Digital", f"Reserved breakages {k-4} of 5",
                     "Five further breakages of familiar digital forms, withheld as complete sets during development.")
       for k in range(5, 10)},
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def picture(value):
    require(re.fullmatch(r"data:image/(?:png|webp|jpeg);base64,[a-zA-Z0-9+/=]+", value),
            "invalid preview image")
    return value


def read_report(folder):
    report = (folder/"review.html").read_text(encoding="utf8")
    payload = json.loads(report.split('id="payload">', 1)[1].split("</script>", 1)[0])
    require(payload["record"] == load(folder/"placements.json"), "the review and placements differ")
    return payload


def add_readings(root, name, payload):
    """Re-use a saved trial only if each measured cut is the one shown."""
    if not (root/"measured").is_dir():
        return
    checked = load(root/"measured"/f"{name}.json")
    pairs = payload["gallery"]["pairs"]
    require(checked["tray"] == payload["record"]["tray"]
            and checked["joins"].keys() == pairs.keys(), f"{name} has different joins")
    for key, group in pairs.items():
        found = checked["joins"][key]
        require(len(group["sections"]) == len(found), f"{key} has a missing cut")
        for cut, row in zip(group["sections"], found):
            fingerprint = sha256(json.dumps(cut["lines"], separators=(",", ":")).encode()).hexdigest()
            require(fingerprint == row["sha256"] and cut["offset"] == row["offset"],
                    f"{name} {key} has a different section")
            samples = row["samples"]
            require(len(samples) <= 11 and all(math.isfinite(v) for p in samples for v in p),
                    f"{key} has invalid readings")
            values = [b-a for _, a, b in samples]
            value = median(values) if len(values) >= 6 else None
            require(value == row["median_mm"], f"{key} has an incorrect median")
            cut.update(median_mm=value, samples=samples)


def verify(folder):
    """Recount from the accession and pose rows, never the display totals."""
    trial = load(folder/"trial.json")
    frozen = load(folder/"frozen.json")
    audit = load(folder/"score.json")
    payload = read_report(folder)
    data = payload["record"]
    counts = trial["counts"]
    totals = trial["totals"]
    require(data["counts"] == frozen["counts"] == counts and totals == audit["totals"],
            "inconsistent counters")
    pieces = {p["file"]: p for p in data["pieces"]}
    ids = {p["id"]: p["file"] for p in data["pieces"]}
    require(len(pieces) == len(ids) == len(data["pieces"]) == counts["tray"], "repeated accession")
    keys = table(folder/"key.csv")
    require({r["file"]: [r["source"], int(r["piece"])] for r in keys} == audit["answer"]
            and len(keys) == len(ids) and all(ids[r["id"]] == r["file"] for r in keys),
            "the test key does not match this inventory")
    inventory = table(folder/"inventory.csv")
    require(len(inventory) == len(pieces) and {r["id"]: r["file"] for r in inventory} == ids,
            "unaccounted file in inventory")
    require(len(data["groups"]) == len(frozen["groups"]) == counts["groups"], "group count")
    require({p["file"] for p in pieces.values() if p["pose"] is None} == set(frozen["loose"])
            and len(frozen["loose"]) == counts["loose"], "loose inventory")
    assigned, contacts, membership = [], [], []
    for g, snapshot in zip(data["groups"], frozen["groups"]):
        members = snapshot["members"]
        require({ids[k]: pieces[ids[k]]["pose"] for k in g["members"]} == members
                and all(pieces[n]["group"] == g["id"] for n in members), "changed placement")
        require(g["max_export_error_mm"] < .001, "model readback exceeds a micron")
        assigned.extend(members)
        membership.append(Counter(audit["answer"][n][0] for n in members))
        links = Counter(tuple(sorted((ids[c["a"]], ids[c["b"]]))) for c in g["contacts"])
        require(links == Counter(tuple(sorted(pair)) for pair in snapshot["links"])
                and all(set(pair) <= members.keys() for pair in links), "changed contacts")
        for c in g["contacts"]:
            require(c["id"] in payload["gallery"]["pairs"], "join without its section")
            contacts.append((g["id"], c["a"], c["b"]))
    require(Counter(assigned+frozen["loose"]) == Counter(pieces.keys())
            and len(assigned) == counts["placed"] and membership == audit["groups"],
            "lost sherd or wrong assignment")
    listed = [(r["group"], r["a"], r["b"]) for r in table(folder/"joins.csv")]
    require(Counter(listed) == Counter(contacts) and len(contacts) == counts["joins"],
            "contact table mismatch")
    sources = list(audit["sources"].values())
    rows = [r for source in sources for r in source["per_sherd"]]
    seats = sum(r["cd"] is not None and r["cd"] < .01 and
                r["point_pct"] < math.sqrt(.005)*100 and r["turn_deg"] < 30 for r in rows)
    shifts = [r["point_mm"] for r in rows if "point_mm" in r]
    links = [r for source in sources for r in source["links"]]
    good = sum(r["degrees"] < 5 and r["shift_mm"] < 2 for r in links)
    require(len(rows) == len(pieces) and seats == totals["oriented_30"] and
            len(links)+totals["cross_joins"] == len(contacts), "scoring mismatch")
    require(set(payload["gallery"]["thumbs"]) == ids.keys(), "missing inventory thumbnail")
    images = payload["gallery"]
    views = [picture(images["views"][g["id"]][0]["picture"]) for g in data["groups"]]
    before = folder/"tray-before.png"
    sheets = sorted(folder.glob("tray-after-*.png"))
    require(before.is_file() and len(sheets) == max(1, math.ceil(len(views)/5)), "missing plate")
    stats = dict(tray=trial["name"], scans=len(rows), placed=len(assigned), groups=len(views),
                 loose=len(frozen["loose"]), seated=seats, mixed=sum(len(m) > 1 for m in membership),
                 split=totals["split"], cross=totals["cross_joins"], joins=len(contacts),
                 under_5deg_2mm=good, maximum_mm=round(max(shifts), 4) if shifts else None,
                 export_mm=max((g["max_export_error_mm"] for g in data["groups"]), default=None),
                 solve_s=round(data["seconds"]["solve"], 1),
                 with_export_s=round(sum(data["seconds"][k] for k in ("solve", "models", "views")), 1))
    main = views[0] if views else picture(next(iter(images["thumbs"].values())))
    return dict(stats=stats, image=main, views=views, sheets=[p.name for p in sheets],
                counts=[len(g["members"]) for g in data["groups"]], version=data["version"])


def card(name, record):
    family, title, detail = TRAYS[name]
    x = record["stats"]
    blocks = "group" if x["groups"] == 1 else "groups"
    plates = [f'<a href="{name}/{f}">Result{f" {i}" if len(record["sheets"]) > 1 else ""}</a>'
              for i, f in enumerate(record["sheets"], 1)]
    anchor = ' id="growth"' if name == "deliveries/thin40" else ""
    page = record.get("page", name + "/review.html")
    compare = ""
    if "prior" in record:
        compare = f'<a class="compare" href="{page}#compare">Compare with {record["prior"]} scans ↗</a>'
    return f"""<article data-family="{family}"{anchor}>
      <a class="cover" href="{page}" aria-label="Inspect {html.escape(title)}">
        <img width="912" height="760" loading="lazy" src="{record['image']}" alt="">
        <span>{family}</span><b aria-hidden="true">↗</b>
      </a>
      <div class="copy">
        <p class="numbers">{x['placed']} / {x['scans']} placed <i>·</i> {x['groups']} {blocks} <i>·</i> {x['loose']} loose</p>
        <h3><a href="{page}">{html.escape(title)}</a></h3>
        <p>{html.escape(detail)}</p>{compare}
        <footer><a href="{name}/tray-before.png">Before</a>{"".join(plates)}
          <a href="{name}/key.csv" download>Key ↓</a></footer>
      </div>
    </article>"""


def fit_evidence(root, record):
    """Optional physical check, bound to the exact featured placements."""
    folder = root/"physical-full100"
    if not folder.is_dir():
        return ""
    solids, readings = load(folder/"overlap.json"), load(folder/"rays.json")
    require(solids["tray"] == readings["tray"] == record["tray"], "wrong physical check")
    joins = {c["id"]: g["id"] for g in record["groups"] for c in g["contacts"]}
    expected = {p for g in record["groups"] for p in combinations(sorted(g["members"]), 2)}
    pairs = solids["pairs"]
    require({tuple(r["ids"]) for r in pairs} == expected and len(pairs) == len(expected),
            "incomplete pair inventory")
    require(solids["minimum_radius_mm"] == .35, "unexpected ball threshold")
    valid = [r for r in pairs if r["reference"]["status"] != "open or inconsistent"]
    require(all((r["reference"]["status"] != "open or inconsistent") == (r["fit"]["status"] != "open or inconsistent") for r in pairs),
            "different pair selection for the overlap test")
    totals = []
    for side in ("reference", "fit"):
        hits = [r[side] for r in valid if r[side]["status"] == "inside"]
        for row in hits:
            require(row["radius_mm"] >= .35 and len(row["surfaces"]) == 2 and all(
                abs(abs(h["winding"])-1) <= .001 and h["distance"] >= row["radius_mm"]
                for h in row["surfaces"]), "unverified overlap")
        totals.append(len(hits))
    require(readings["confirmed_rays"] == 12*sum(totals), "missing parity check")
    gaps = {}
    for row in readings["links"]:
        a, b = row["crossings"]
        require(len(a) == len(b) == row["n"] == 11 and None not in a+b, "incomplete section")
        gap = median(y-x for x, y in zip(a, b))
        require(abs(gap-row["gap"]) < 1.e-9, "incorrect gap")
        gaps[row["join"]] = gap
    require(gaps.keys() == joins.keys() and len(gaps) == len(readings["links"]), "missing join")
    require((folder/"overlap-reference.png").is_file(), "missing section plate")
    close = sum(abs(v) < .25 for v in gaps.values())
    along = ""
    if (root/"measured"/"full100.json").is_file():
        along = '<a href="featured.html#joins">Compare cuts across all assemblies ↗</a>'
        if (folder/"along-the-break.png").is_file():
            along += '<a href="physical-full100/along-the-break.png">Where two joins open at one end ↗</a>'

    def link(key):
        group = joins[key]
        require(re.fullmatch(r"A[0-9]+", group) and re.fullmatch(r"S[0-9]+-S[0-9]+", key),
                "invalid section link")
        kind = "gap" if gaps[key] > 0 else "overlap"
        return (f'<a href="featured.html#{group}/{key}">{abs(gaps[key]):.2f} mm {kind}'
                f' &nbsp; · &nbsp; {key.replace("-", " and ")} ↗</a>')

    return f"""<details class="evidence">
      <summary>How closely do the pieces meet? <span>Inspect two measured joins</span></summary>
      <div class="guide">
        <div><h3>Through the centre of a join</h3>
          <p>Each join was measured at 11 points across the middle half of the wall in one cut.
          The middle reading was within 0.25 mm of contact at {close} of {len(gaps)} joins.
          Open the two extremes to check them yourself.</p>
          {link(min(gaps, key=gaps.get))}{link(max(gaps, key=gaps.get))}
          {along}
          <p>The viewer also shows an estimate along the whole join. The two measurements can differ.</p>
        </div>
        <div><h3>Can both pieces fit in that space?</h3>
          <p>We looked for a sphere at least 0.70 mm across inside both scans at once.
          Of {len(valid)} testable pairs, {totals[0]} showed this overlap at the supplied reference positions
          and {totals[1]} at the proposed positions.</p>
          <a href="physical-full100/overlap-reference.png">Compare the same cuts side by side ↗</a>
          <p>{len(pairs)-len(valid)} pairs could not be tested because of open or inconsistent surfaces.
          The search can miss overlaps. Check the original pieces before relying on a fit.</p>
        </div>
      </div>
    </details>"""


def revision(root):
    folder = root/"compare-demo"
    if not folder.is_dir():
        return
    payload = read_report(folder)
    example, panels = payload["record"], payload["gallery"]["comparison"]
    before = load(root/"control/placements.json")
    require(before["tray"] == example["tray"], "different revision tray")
    row, = panels["changed"]
    require(row["shared"] == 7 and row["before_only"] == ["S004"] and not row["after_only"]
            and example["counts"]["set_aside"] == 1 and len(row["views"]) == 4,
            "incorrect comparison")
    example["delivery"] = "example"
    for group in example["groups"]:
        group["models"] = []
    return payload


def growing_tray(root, records):
    """Bind each comparison to both the smaller tray and the independently fitted scans."""
    if "deliveries/thin40" not in records:
        return {}
    pages = {}
    prior = load(root/"deliveries/thin40/placements.json")
    for count in (70, 100):
        name = f"deliveries/thin{count}"
        standalone = load(root/name/"placements.json")
        payload = read_report(root/"deliveries/steps"/f"thin{count}")
        current, panels = payload["record"], payload["gallery"]["comparison"]
        require(all(current[k] == standalone[k] for k in ("tray", "groups", "separations")),
                "the larger tray changed a join or group")
        pieces = {p["id"]: p for p in current["pieces"]}
        earlier = {p["id"]: p for p in prior["pieces"]}
        require(len(pieces) == len(current["pieces"]) == count and len(earlier) == count-30
                and {p["id"] for p in pieces.values() if p.get("added")} == pieces.keys()-earlier.keys(),
                "wrong added inventory")
        for tray, keys in ((prior, ("file", "sha256")), (standalone, ("file", "sha256", "group", "pose"))):
            require(all(p["id"] in pieces and all(p[k] == pieces[p["id"]][k] for k in keys)
                        for p in tray["pieces"]), "scan changed identity or pose")
        require(current["review"]["notes"].get("S005") and (count == 70 or
                current["review"]["notes"] == prior["review"]["notes"]), "lost review note")
        gained = sorted(i for i, p in earlier.items() if not p["group"] and pieces[i]["group"])
        lost = sorted(i for i, p in earlier.items() if p["group"] and not pieces[i]["group"])
        require(panels["seated"] == gained and panels["released"] == lost
                and panels["earlier"] == len(prior["groups"]) and panels["current"] == len(current["groups"]),
                "wrong changes between deliveries")
        for row in panels["changed"]:
            require(len(row["views"]) == 4, "incomplete comparison views")
            for left, right in row["views"]:
                require(bool(left) == bool(row["before"]) and bool(right) == bool(row["after"]),
                        "missing comparison view")
                for image in (left, right):
                    if image:
                        picture(image)
        current["delivery"] = "example"
        filename = f"growing-{count}.html"
        records[name].update(page=filename, prior=len(earlier))
        pages[filename] = payload
        prior = current
    return pages


def detailed_example(root):
    """Only offer a richer view if the installed package reproduced the fit."""
    folder = root/"release4"
    if not folder.exists():
        return ""
    trial = load(root/"full100/placements.json")
    payload = read_report(folder)
    record, gallery = payload["record"], payload["gallery"]
    require(record["tray"] == trial["tray"] and record["delivery"] == "example"
            and record["views"] == "fine" and gallery["ring"] == 24,
            "different tray or detail setting")

    def placements(data):
        return [(p["id"], p["file"], p["sha256"], p["pose"], p["group"]) for p in data["pieces"]]

    def contacts(data):
        return {c["id"]: (g["id"], c["section"], c["centre_mm"])
                for g in data["groups"] for c in g["contacts"]}

    require(placements(record) == placements(trial) and contacts(record) == contacts(trial),
            "the detailed example moved a scan or changed a contact")
    require(all(len(gallery["views"][g["id"]]) == gallery["ring"]+2
                and g["max_export_error_mm"] < .001 and not g["models"] for g in record["groups"]),
            "incomplete detailed export")
    for frames in gallery["views"].values():
        for f in frames:
            picture(f["picture"])
            picture(f["mask"])
    # The existing readings in the installed build must agree with the
    # independent replay before the gallery can point to the report.
    measured = load(root/"measured/full100.json")
    require(measured["joins"].keys() == gallery["pairs"].keys(), "missing installed join")
    for name, pair in gallery["pairs"].items():
        expected = measured["joins"][name]
        require(len(pair["sections"]) == len(expected) and
                all(all(s[k] == m[k] for k in ("offset", "samples", "median_mm"))
                    for s, m in zip(pair["sections"], expected)), "different readings")
    add_readings(root, "full100", payload)
    size = (folder/"review.html").stat().st_size / 1_000_000
    return f'<a id="fine" href="release4/review.html#A01">High detail · 24 angles · {size:.0f} MB</a>'


def build(root, records, evidence, revised, growing, fine):
    # Keep the original trial evidence intact. The featured example uses
    # today's review controls with the already checked record and images.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from sherd_fit import __version__
    from sherd_fit.report import page as review_page

    for name, record in records.items():
        key = Path(name).name
        default = "featured.html" if key == "full100" else f"review-{key}.html"
        filename = record.setdefault("page", default)
        payload = growing.get(filename) or read_report(root/name)
        add_readings(root, key, payload)
        report = review_page(payload["record"], payload["gallery"])
        (root/filename).write_text(report, encoding="utf8")
    compare = ""
    if growing:
        compare = '<a href="#growth">Follow one tray from 40 to 100 sherds ↓</a>'
    if revised:
        report = review_page(revised["record"], revised["gallery"])
        (root/"revision.html").write_text(report, encoding="utf8")
        compare += '<a href="revision.html#compare">Compare two fits of the same bowl ↗</a>'
    hero = records["full100"]
    photos, picker = [], []
    for i, (view, count) in enumerate(zip(hero["views"], hero["counts"]), 1):
        photos.append(f'<figure {"" if i == 1 else "hidden"}><img src="{view}" '
                      f'alt="Assembly {i} of 8"><figcaption>A{i:02} &nbsp; / &nbsp; '
                      f'{count} sherds</figcaption></figure>')
        picker.append(f'<button data-index="{i-1}" aria-label="Preview assembly {i}" '
                      f'aria-pressed="{str(i == 1).lower()}">{i:02}</button>')
    cards = "".join(card(n, r) for n, r in records.items())
    path = Path(__file__).with_name("tray_examples.html")
    page = path.read_text(encoding="utf8")
    for tag, text in [("EVIDENCE", evidence), ("CARDS", cards), ("REVISION", compare), ("FINE", fine),
                      ("COUNT", str(len(records))),
                      ("FIGURES", "".join(photos)), ("PICKER", "".join(picker)),
                      ("VERSION", html.escape(__version__))]:
        page = page.replace("<!--"+tag+"-->", text)
    with (root/"results.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=hero["stats"].keys())
        writer.writeheader()
        writer.writerows(r["stats"] for r in records.values())
    (root/"index.html").write_text(page, encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="folder with one review subfolder per trial")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    records = {}
    for name in TRAYS:
        if name.startswith("deliveries/") and not (args.directory/"deliveries").exists():
            continue
        try:
            r = verify(args.directory/name)
            x = r["stats"]
            require(Path(name).name == x["tray"], "wrong case folder")
        except (ValueError, OSError, IndexError, KeyError, TypeError) as exc:
            sys.exit(f"Check {name}. {exc}")
        records[name] = r
        print(f"{name:12}  {x['placed']:3}/{x['scans']:<3} placed "
              f"{x['seated']:3} seated  {x['under_5deg_2mm']:3}/{x['joins']:<3} close links "
              f"max {x['maximum_mm']} mm  {x['with_export_s']:.1f} s")
    evidence = fit_evidence(args.directory, load(args.directory/"full100/placements.json"))
    revised = revision(args.directory)
    growing = growing_tray(args.directory, records)
    fine = detailed_example(args.directory)
    if not args.check_only:
        build(args.directory, records, evidence, revised, growing, fine)
        print("Open", args.directory/"index.html")
    elif (args.directory/"measured").is_dir():
        for name, record in records.items():
            payload = growing.get(record.get("page")) or read_report(args.directory/name)
            add_readings(args.directory, Path(name).name, payload)


if __name__ == "__main__":
    main()
