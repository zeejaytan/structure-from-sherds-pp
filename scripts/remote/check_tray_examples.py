"""Validate a downloaded S5 evidence set and build the local example gallery.

Only small reports, contact measurements and existing renders are used here.
The original scans and 3D models stay on the processing machine.
"""

import argparse
from collections import Counter
import csv
import html
import json
import math
from pathlib import Path
import re
import sys


TRAYS = {
    "full100": ("Scans", "Eight vessels in one tray", "Start here. Turn the vessels, choose a sherd and inspect the proposed joins."),
    "gap40": ("Scans", "Two incomplete vases", "Large gaps remain open. One sherd has no surviving neighbour in the supplied contact list."),
    "small51": ("Scans", "Spouts, bowls and a juglet", "Look at the handles and spouts. Check the fit from above and from below."),
    "fresh99": ("Scans", "Spot the repeat scan", "Two scans appear to represent the same physical piece. Compare them in All sherds."),
    "gap52": ("Scans", "A disputed position", "The reference for D26 disagrees with where the scanned shape fits. Three joins need separate interpretation."),
    "control": ("Scans", "The eight-piece bowl", "A small example to practise checking a join, measuring a section and saving a note."),
    "sim100": ("Simulated", "One vessel in 100 pieces", "A continuous rim and foot. These pieces were generated independently on different grids."),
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


def verify(folder):
    """Recount from the accession and pose rows, never the display totals."""
    trial = load(folder/"trial.json")
    frozen = load(folder/"frozen.json")
    audit = load(folder/"score.json")
    data = load(folder/"placements.json")
    report = (folder/"review.html").read_text(encoding="utf8")
    payload = json.loads(report.split('id="payload">', 1)[1].split("</script>", 1)[0])
    require(payload["record"] == data, "the review and placements differ")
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
    return f"""<article data-family="{family}">
      <a class="cover" href="{name}/review.html" aria-label="Inspect {html.escape(title)}">
        <img width="912" height="760" loading="lazy" src="{record['image']}" alt="">
        <span>{family}</span><b aria-hidden="true">↗</b>
      </a>
      <div class="copy">
        <p class="numbers">{x['placed']} / {x['scans']} placed <i>·</i> {x['groups']} {blocks} <i>·</i> {x['loose']} loose</p>
        <h3><a href="{name}/review.html">{html.escape(title)}</a></h3>
        <p>{html.escape(detail)}</p>
        <footer><a href="{name}/tray-before.png">Before</a>{"".join(plates)}
          <a href="{name}/key.csv" download>Key ↓</a></footer>
      </div>
    </article>"""


def build(root, records):
    # Keep the original trial evidence intact. The featured example uses
    # today's review controls with the already checked record and images.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from sherd_fit.report import page as review_page

    raw = (root/"full100/review.html").read_text(encoding="utf8")
    payload = json.loads(raw.split('id="payload">', 1)[1].split("</script>", 1)[0])
    (root/"featured.html").write_text(review_page(payload["record"], payload["gallery"]), encoding="utf8")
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
    for tag, text in [("CARDS", cards), ("FIGURES", "".join(photos)), ("PICKER", "".join(picker)),
                      ("VERSION", html.escape(hero["version"]))]:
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
        try:
            r = verify(args.directory/name)
            x = r["stats"]
            require(name == x["tray"], "wrong case folder")
        except (ValueError, OSError, IndexError, KeyError, TypeError) as exc:
            sys.exit(f"Check {name}. {exc}")
        records[name] = r
        print(f"{name:12}  {x['placed']:3}/{x['scans']:<3} placed "
              f"{x['seated']:3} seated  {x['under_5deg_2mm']:3}/{x['joins']:<3} close links "
              f"max {x['maximum_mm']} mm  {x['with_export_s']:.1f} s")
    if not args.check_only:
        build(args.directory, records)
        print("Open", args.directory/"index.html")


if __name__ == "__main__":
    main()
