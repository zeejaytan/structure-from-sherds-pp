"""Build a portable comparison from saved vessel views, without loading meshes."""

import argparse
import base64
import hashlib
import json
from pathlib import Path


ASSETS = Path(__file__).with_name("review")
TAG = '<script type="application/json" id="payload">'
VIEWS = ("angle", "plan", "side", "end", "base")


def _select(row, fields):
    return {key: row[key] for key in fields.split()}


def _extract(source):
    """Retain the measured layouts and basic views, never the input page's scripts."""
    _, found, tail = source.partition(TAG)
    payload, closed, _ = tail.partition("</script>")
    if not (found and closed):
        raise ValueError("Choose review.html from a complete vessel study.")
    obj = json.loads(payload)
    r, g = obj["record"], obj["gallery"]
    if r["schema"] != "sherd-fit/vessel-1":
        raise ValueError("Choose a vessel map, rather than an assembly review.")
    if "suspected" not in r["internal"] or "crossings" not in r["internal"]:
        raise ValueError("Earlier study without the surface checks. Run Map to vessel again.")
    keep = _select(r, "schema title tray placements_sha256 mm_per_unit eligible tolerance_mm preferred")
    keep["reference"] = _select(r["reference"], "file sha256 has_flags")
    keep["reference"]["units"] = r["reference"].get("units")
    keep["reference"]["ignore_marked"] = r["reference"].get("ignore_marked", False)
    if "regions" in r["reference"]:
        for key in ("regions", "region_share", "fit_share"):
            keep["reference"][key] = r["reference"][key]
    keep["turn_check"] = _select(r["turn_check"], "preferred min_mm angle_deg draws population")
    keep["internal"] = _select(r["internal"], "crossings suspected")
    keep["sections"] = [_select(group, "id members") for group in r["sections"]]
    keep["scans"] = {k: _select(v, "sha256 section") for k, v in r["scans"].items() if v.get("section")}
    if "clay" in r and "self_crossing_mm" in r["reference"]:
        clay = r["clay"]
        keep["reference"]["self_crossing_mm"] = r["reference"]["self_crossing_mm"]
        keep["clay"] = dict(total_mm3=clay["total_mm3"], guide_usable=clay["guide_usable"],
                            margins=[_select(v, "margin_mm upper_mm3") for v in clay.get("margins", [])],
                            sizes=[dict(exceeds_enclosures=v["exceeds_enclosures"],
                                        exceeds_bands=v.get("exceeds_bands", [])) for v in clay["sizes"]])
    # Preserve the repeat measurements without copying poses or extra renders.
    keep["stability"] = {
        key: dict(radius_mm=check["radius_mm"], consistent_count=check["consistent_count"],
                  count=len(check["repeats"]),
                  groups={k: _select(v, "seen returned rms_mm z_rms_mm")
                          for k, v in check["groups"].items()})
        for key, check in r.get("stability", {}).items()
    }
    keep["trials"] = []
    views = dict(dims=g["dims"], cameras={}, backgrounds={}, frames={})
    for k in VIEWS:
        views["backgrounds"][k] = g["backgrounds"][k]
        views["cameras"][k] = g["cameras"][k][:3]
    for i, t in enumerate(r["trials"]):
        if "surface_pairs" not in t["overlap"] or t["overlap"]["found"]:
            raise ValueError("A layout lacks a clear surface crossing check.")
        trial = _select(t, "scale extent_mm count ambiguous_count observed_support close_support "
                        "footprint departures selected states overlap sensitivity")
        trial["turns"] = _select(t["turns"], "fraction")
        if "volume_mm3" in t:
            trial["volume_mm3"] = t["volume_mm3"]
        keep["trials"].append(trial)
        key = "size" + str(i)
        photos = g["frames"][key]["views"]
        layers = {}
        for k in VIEWS:
            photo = photos[k]
            layers[k] = None if photo is None else {
                f: photo[f] for f in ("image", "labels", "background", "ppm") if f in photo}
        views["frames"][key] = dict(views=layers)
    return dict(record=keep, gallery=views)


def comparison(paths, expected=None):
    """Return a single offline HTML page. Check receipt hashes when launched from history."""
    maps = []
    for path in paths:
        path = Path(path)
        raw = path.read_bytes()
        if expected is not None and hashlib.sha256(raw).hexdigest() != expected.get(path):
            raise ValueError(f"{path.parent.name} no longer matches its saved map receipt.")
        try:
            part = _extract(raw.decode("utf-8-sig"))
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError(f"Could not read the saved vessel map in {path.parent.name}.") from exc
        if maps:
            original, other = maps[0]["record"], part["record"]
            for field, label in [("tray", "scans"), ("placements_sha256", "saved joins"),
                                 ("mm_per_unit", "scan units"), ("tolerance_mm", "wall distance")]:
                if original[field] != other[field]:
                    raise ValueError(f"The {label} must match between maps.")
        maps.append(part)
    if not maps:
        raise ValueError("Supply at least one saved vessel map.")
    text = (ASSETS/"compare_maps.html").read_text(encoding="utf-8")
    for name in ("vessel.css", "compare_maps.css"):
        css = (ASSETS/name).read_text(encoding="utf-8")
        text = text.replace(f'<link rel="stylesheet" href="{name}">', f"<style>{css}</style>")
    script = (ASSETS/"compare_maps.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    text = text.replace("script-src 'self'", f"script-src 'sha256-{digest}'")
    text = text.replace('<script src="compare_maps.js"></script>', f"<script>{script}</script>")
    data = json.dumps(maps, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return text.replace('id="initial">[]', 'id="initial">' + data, 1).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", type=Path, nargs="+", metavar="review.html")
    parser.add_argument("--out", type=Path, required=True, help="New offline HTML file")
    args = parser.parse_args()
    try:
        if args.out.suffix.lower() != ".html":
            raise ValueError("Choose a new .html file for the comparison.")
        data = comparison(args.maps)
        with args.out.open("xb") as file:
            file.write(data)
        print("Open", args.out.resolve())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
