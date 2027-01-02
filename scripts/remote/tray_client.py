"""Laptop side of Sherd Fit. Transfer selected inputs, submit, watch and collect.

This module has no numeric or 3D dependencies. It never processes meshes.
The same functions serve the Windows window and a command-line client.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import uuid

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from sherd_fit.flow_profiles import PROFILES, model_request

ARTIFACTS = REPO/"artifacts"/"sherd-fit"
PROJECT = "/data/gpfs/projects/punim2657"
AREA = PROJECT + "/SfSpp"
CANONICAL = PROJECT + "/sfs_main/sfspreproc-docker"
WORKSPACE = PROJECT + "/agent/pr-workspace"
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=18"]
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SCAN_FORMATS = {".obj", ".ply", ".stl"}
TICKET = re.compile(r"(?:[A-Za-z0-9_-]+/)?\.scratch/[A-Za-z0-9_-]+/issues/[A-Za-z0-9_-]+\.md")
RUN = re.compile(r"\d{8}-\d{4}_[a-f0-9]{7}_fit-[a-f0-9]{10}")
MAP_FILES = ("spartan.json", "START-HERE.txt", "review.html", "placements.json",
             "map.csv", "sizes.csv", "vessel.json")
FILES = ("spartan.json", "START-HERE.txt", "review.html", "placements.json",
         "inventory.csv", "joins.csv", "review.json")


def call(args, content=None, timeout=90, retry=False, cwd=None):
    transient = ("resolve hostname", "timed out", "connection reset", "connection closed",
                 "broken pipe", "connection aborted", "lost connection", "network is unreachable")
    for attempt in range(3 if retry else 1):
        try:
            result = subprocess.run(args, input=content, capture_output=True, timeout=timeout,
                                    creationflags=HIDDEN, cwd=cwd)
        except subprocess.TimeoutExpired:
            if not retry or attempt == 2:
                raise
            time.sleep(2+3*attempt)
            continue
        if not result.returncode:
            return result.stdout.decode("utf8", errors="replace").strip()
        error = result.stderr.decode("utf8", errors="replace").strip()
        if attempt < 2 and retry and any(s in error.lower() for s in transient):
            time.sleep(2+3*attempt)
            continue
        if "resolve hostname" in error:
            raise RuntimeError("Cannot reach Spartan. Check the network and try again.")
        raise RuntimeError(error[-800:] or f"{args[0]} failed, code {result.returncode}")


def remote(command, content=None, retry=False):
    return call(["ssh", *SSH, "-T", "spartan", command], content, retry=retry)


def scan_list(directory):
    folder = Path(directory)
    if not directory or not folder.is_dir():
        raise ValueError("Choose a scan folder.")
    scans = sorted(path for path in folder.iterdir()
                   if not path.name.startswith(".") and path.is_file()
                   and path.suffix.lower() in SCAN_FORMATS)
    if not scans:
        raise ValueError("Choose a folder containing OBJ, PLY or STL files at its top level.")
    if any(f.is_symlink() or "\n" in f.name or "\r" in f.name for f in scans):
        raise ValueError("Use ordinary scan files with single-line filenames.")
    return scans


def selection(scans):
    """Bind confirmation to the files that were shown in the transfer prompt."""
    table = {}
    for path in scans:
        info = path.stat()
        table[path.name] = (info.st_size, info.st_mtime_ns)
    return table


def _chunks(scans):
    # Respect the Windows command-line length even for long Unicode paths.
    chunk, length = [], 0
    for path in scans:
        size = len(str(path.resolve()).encode("utf-16-le"))//2+4
        if chunk and (len(chunk) >= 30 or length+size > 28000):
            yield chunk
            chunk, length = [], 0
        chunk.append(path)
        length += size
    if chunk:
        yield chunk


def _write(path, record):
    pending = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    pending.write_text(json.dumps(record, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    pending.replace(path)


def history():
    """Only show folders with a matching submission receipt."""
    def updated(path):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0
    for path in sorted(ARTIFACTS.glob("*/job.json"), key=updated, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf8"))
            if not (RUN.fullmatch(path.parent.name) and record["run"] == path.parent.name
                    and str(record["job"]).isdigit() and isinstance(record["title"], str)
                    and isinstance(record["source"], str)
                    and isinstance(record["status"], str) and isinstance(record["rebuild"], bool)
                    and record["units"] in ("mm", "cm", "m", "in")):
                continue
            if record.get("mapped"):
                if record["rebuild"] or not isinstance(record["guide"]["file"], str):
                    continue
                if record.get("complete"):
                    m = record["mapping"]
                    if (not isinstance(m["reference"], str) or not isinstance(m["scale"], (int, float))
                            or not all(isinstance(m[k], int) for k in ("count", "eligible", "ambiguous"))):
                        continue
            time.strptime(path.parent.name[:13], "%Y%m%d-%H%M")
            if record.get("complete") and (not isinstance(record["tray"], str)
                    or not all(isinstance(record["counts"][k], int)
                               for k in ("tray", "placed", "loose", "repeats", "groups"))):
                continue
        except (OSError, KeyError, ValueError, TypeError):
            continue
        yield path.parent, record


def compare_saved(selected, records):
    """Open the selected map beside recent compatible guides. No network or mesh reads."""
    from sherd_fit.compare_maps import comparison
    folder, first = selected
    if not (first.get("complete") and first.get("mapped") and first.get("surface_checks")):
        raise ValueError("Select a completed vessel study with the surface checks.")
    expected, guides = {}, set()
    for dest, info in (selected, *records):
        if (not info.get("complete") or not info.get("mapped") or not info.get("surface_checks")
                or info.get("tray") != first["tray"]
                or info.get("placements_sha256") != first["placements_sha256"]
                or info["guide"].get("tolerance_mm") != first["guide"]["tolerance_mm"]):
            continue
        key = (info["mapping"].get("sha256"), info["guide"].get("units"),
               info["guide"].get("ignore_marked", False),
               json.dumps(info["guide"].get("regions"), sort_keys=True))
        path = dest/"review.html"
        if key in guides:
            continue
        receipt = info.get("sha256", {}).get("review.html")
        if dest != folder:
            # A missing or edited neighbour must not prevent the chosen map
            # from opening. Recheck receipts on the actual bytes used below.
            try:
                if not receipt or _digest(path) != receipt:
                    continue
            except OSError:
                continue
        expected[path] = receipt
        guides.add(key)
        if len(expected) == 4:  # Bound the initial page. More maps can be opened in the browser.
            break
    data = comparison(list(expected), expected=expected)
    cache = ARTIFACTS.parent/"sherd-fit-comparisons"
    cache.mkdir(parents=True, exist_ok=True)
    page = cache/("compare-" + sha256(data).hexdigest()[:20] + ".html")
    try:
        with page.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if _digest(page) != sha256(data).hexdigest():
            raise ValueError(f"A saved comparison changed. Check {page} before reopening.")
    return page


def _poll_command(job):
    script = REPO.parent/"scripts"/"slurm_poll.ps1"
    if not script.is_file():
        script = Path("C:/PR/scripts/slurm_poll.ps1")
    if not script.is_file():
        raise RuntimeError("This launcher requires the workspace scripts/slurm_poll.ps1.")
    ps = shutil.which("pwsh") or shutil.which("powershell")
    if not ps:
        raise RuntimeError("PowerShell is needed to watch a Spartan job.")
    return [ps, "-NoProfile", "-File", str(script), str(job), "35"]


def _upload(path, destination):
    call(["scp", "-q", *SSH, "--", str(path.resolve()), "spartan:"+destination],
         timeout=3600, retry=True)


def _document(file, schema):
    data = json.loads(Path(file).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("schema") != "sherd-fit/"+schema:
        raise ValueError(f"Choose a Sherd Fit {schema.split('-')[0]} file.")
    return data


def _receipt(command, rev, tag, progress):
    """Submit once. Only a read-only lookup may follow a lost reply."""
    issue = ""
    try:
        reply = remote(command)
        match = re.search(r"new_run: (\S+) submitted as job (\d+)", reply)
        if match and RUN.fullmatch(match[1]) and match[1].endswith(f"_{rev[:7]}_{tag}"):
            return match.groups()
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        issue = str(exc)
    progress("Checking Spartan for a job receipt after an interrupted submission")
    lookup = (f"awk -F '\\t' '$3 == \"{rev}\" && $4 == \"{tag}\" "
              f"{{print $1, $2}}' {AREA}/runs/index.tsv")
    try:
        rows = remote(lookup, retry=True).split()
        if (len(rows) == 2 and RUN.fullmatch(rows[0]) and rows[1].isdigit()
                and rows[0].endswith(f"_{rev[:7]}_{tag}")):
            return tuple(rows)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        issue = str(exc)
    raise RuntimeError(f"No confirmed job for {tag}. Check the run index before retrying.\n{issue}")


def reference_request(reference, local, units, sizes, tolerance, inbox, confirmed=None, *,
                      ignore_marked=False, regions=None):
    """Only the fixed upload name is used on the wire. A remote path stays in JSON."""
    from sherd_fit.vessel_options import region_record, sizes_to_scales
    if units not in ("mm", "cm", "m", "in"):
        raise ValueError("Choose the length unit of the reference mesh separately.")
    if not .25 <= tolerance <= 15.:
        raise ValueError("Use a wall tolerance from 0.25 to 15 mm.")
    scales = sizes_to_scales(sizes)
    path = Path(reference) if local else PurePosixPath(reference)
    if (not path.name or path.suffix.lower() not in SCAN_FORMATS
            or any(c in str(reference) for c in "\n\r\0") or "\\" in path.name):
        raise ValueError("Choose one OBJ, PLY or STL vessel model.")
    if ignore_marked and path.suffix.lower() != ".ply":
        raise ValueError("To ignore marked areas, choose a PLY with a guessed vertex field.")
    fingerprint = None
    if local:
        if not path.is_file() or path.is_symlink():
            raise ValueError("Choose a regular model file on this computer.")
        if confirmed is not None and confirmed != selection([path]):
            raise ValueError("The selected guide has changed. Choose it again.")
        fingerprint = _digest(path)
        location = inbox+"/guide"+path.suffix.lower()
    else:
        if not path.is_absolute():
            raise ValueError("Enter the full Spartan path to the guide, starting with /.")
        location = str(path)
    selected = region_record(regions, units, fingerprint) if regions is not None else None
    return dict(file=path.name, path=location, sha256=fingerprint, units=units, regions=selected,
                sizes=[round(v*100, 8) for v in scales], tolerance_mm=tolerance, ignore_marked=ignore_marked)


def export_choices(folder, info):
    """Describe saved nonempty layouts without touching any source mesh."""
    from sherd_fit.layouts import choices
    folder = Path(folder)
    if not info.get("complete") or info.get("export"):
        raise ValueError("Select a finished assembly or map.")
    data = _document(folder/"placements.json", "tray-1")
    if data["tray"] != info["tray"] or data["input_units"] != info["units"]:
        raise ValueError("The saved assembly does not match this tray.")
    files = ["placements.json"]
    study = None
    if info.get("mapped"):
        files.append("vessel.json")
        study = _document(folder/"vessel.json", "vessel-1")
        if study.get("placements_sha256") != _digest(folder/"placements.json"):
            raise ValueError("Choose the original assembly saved with this map.")
    hashes = info.get("sha256") or {}
    if any(file in hashes and hashes[file] != _digest(folder/file) for file in files):
        raise ValueError("These saved positions have changed. Collect the original result again.")
    return choices(data, study, include_flow=study is None)


def export_options(folder, info, key, include=False):
    option = next((x for x in export_choices(folder, info) if x.key == key), None)
    if option is None or (include and option.trial is None):
        raise ValueError("Select a saved 3D layout. Only a vessel map can include a guide.")
    return dict(source=info["source"], units=info["units"], title=info["title"],
                placements=folder/"placements.json", export=key,
                vessel=folder/"vessel.json" if option.trial is not None else None,
                overlay=info["guide"]["path"] if include else None)


def _export_request(data, placements, key, vessel, overlay):
    from sherd_fit.layouts import BOARDS, choose
    study = None
    if vessel:
        study = _document(vessel, "vessel-1")
        if study.get("placements_sha256") != _digest(Path(placements)):
            raise ValueError("Choose the original assembly saved with this map.")
    option = choose(data, study, key)
    if bool(vessel) != (option.trial is not None):
        raise ValueError("For a section export, omit the vessel record.")
    if overlay is not None and (not study or not isinstance(overlay, str)
                                or not PurePosixPath(overlay).is_absolute() or any(c in overlay for c in "\n\r\0")):
        raise ValueError("A guide overlay needs a vessel map and the original absolute guide path on Spartan.")
    owners = {g["id"]: g["members"] for g in data["groups"]}
    if option.key.startswith("flow-"):
        from sherd_fit.layouts import inspection_members
        owners = {option.key: inspection_members(data, option.key)}
        selected = [option.key]
    elif study:
        owners = {s["id"]: s["members"] for s in study["sections"]}
        if option.repeat is None:
            selected = study["trials"][option.trial]["selected"]
        else:
            selected = study["stability"][str(option.trial)]["repeats"][option.repeat]["poses"]
    else:
        selected = owners if option.key in BOARDS else [option.key]
    members = sorted(m for group in selected for m in owners[group])
    if len(set(members)) != option.count or len(members) != option.count:
        raise ValueError("Saved positions and the recorded number of sherds disagree.")
    return dict(key=option.key, description=option.description, ids=members, count=option.count,
                vessel_sha256=_digest(Path(vessel)) if study else None, overlay=overlay,
                reference_sha256=study["reference"]["sha256"] if study else None)


def submit(source, *, units="mm", title="", quality="standard", local=False, confirmed=None,
           review=None, placements=None, preview=False, ticket="", progress=print,
           reference=None, reference_units=None, reference_local=False, confirmed_reference=None,
           sizes="80,90,100,110,120", tolerance=4., ignore_marked=False, regions=None,
           export=None, vessel=None, overlay=None, models="none", draws=3, extend=False):
    """No raw paths, review text or scan names enter an SSH command."""
    request = model_request(models, draws, extend)
    if request and (placements or reference or export):
        raise ValueError("Model checks apply only to a new fit.")
    _poll_command("0")
    token = uuid.uuid4().hex
    if ticket and not TICKET.fullmatch(ticket):
        raise ValueError("Use a workspace ticket path such as .scratch/tray/issues/01-fit.md.")
    # A conservator running the tool outside a code ticket gets a separate,
    # named operator run in the same registry. Tests always supply their ticket.
    owner = ticket or "maintenance/sherd-fit-"+token[:10]
    if units not in ("mm", "cm", "m", "in") or quality not in ("quick", "standard", "fine"):
        raise ValueError("Check the scan units and report quality.")
    if export is not None and (not placements or not export or reference is not None or local or preview or review):
        raise ValueError("Export from saved positions and the original scan folder on Spartan.")
    if (vessel or overlay is not None) and not export:
        raise ValueError("Choose --export with a saved layout for a 3D model.")
    if reference is not None and not str(reference).strip():
        raise ValueError("Choose one vessel guide.")
    if reference and not placements:
        raise ValueError("A vessel study needs the original placements.json.")
    if not reference and (reference_units or reference_local or confirmed_reference or ignore_marked
                          or regions is not None
                          or sizes != "80,90,100,110,120" or tolerance != 4.):
        raise ValueError("Select a reference file for a vessel study.")
    if placements and (review or preview):
        raise ValueError("Use a saved assembly separately from a new fit or a preview.")
    if review:
        _document(review, "review-1")
    if placements:
        saved = _document(placements, "tray-1")
        if saved.get("input_units") != units or not saved.get("pieces") or (
                not reference and not export and not saved.get("groups")):
            raise ValueError("Check the saved scan units and assembly. A rebuild needs at least one group.")
    model = _export_request(saved, placements, export, vessel, overlay) if export else None
    if model:
        title = title.strip() or saved["title"]
    scans = scan_list(source) if local else []
    expected = selection(scans)
    if confirmed is not None and confirmed != expected:
        raise ValueError("The selected scans changed. Check the folder and try again.")
    inbox = AREA+"/inputs/sherd-fit/"+token
    guide = None
    if reference:
        guide = reference_request(reference, reference_local, reference_units, sizes, tolerance,
                                  inbox, confirmed_reference, ignore_marked=ignore_marked, regions=regions)
        if local and reference_local and Path(reference).resolve() in {p.resolve() for p in scans}:
            raise ValueError("Keep the guide separate from the original scan folder.")
        title = title.strip() or saved["title"]
    if local:
        title = title.strip() or Path(source).name
        source = inbox+"/scans"
    elif not PurePosixPath(source).is_absolute() or any(c in source for c in "\n\r\0"):
        raise ValueError("Enter an absolute Spartan folder, starting with /.")
    title = title.strip() or PurePosixPath(source).name or "Tray"
    cfg = dict(source=str(source), title=title, units=units, quality=quality,
               preview=bool(preview), review=bool(review), rebuild=bool(placements and not guide and not model),
               guide=guide, placements_sha256=_digest(Path(placements)) if placements else None,
               input_sizes={name: size for name, (size, _) in expected.items()})
    if request:
        cfg["prediction"] = request
    if model:
        cfg["export"] = model
    rev = call(["git", "-C", str(REPO), "rev-parse", "HEAD"])
    if not re.fullmatch("[a-f0-9]{40}", rev):
        raise RuntimeError("Cannot identify the installed source revision.")
    progress("Checking Spartan and preparing the input record")
    setup = ("set -e; umask 077; mkdir -p "+inbox+"; "
             +("mkdir -p "+source+"; " if local else "")+"cat > "+inbox+"/request.json")
    remote(setup, json.dumps(cfg).encode("utf8"), retry=True)
    if review:
        _upload(Path(review), inbox+"/review.json")
    if placements:
        _upload(Path(placements), inbox+"/placements.json")
    if vessel:
        _upload(Path(vessel), inbox+"/vessel.json")
    if guide and reference_local:
        progress("Transferring the selected reference mesh")
        _upload(Path(reference), guide["path"])
        if _digest(Path(reference)) != guide["sha256"]:
            raise ValueError("The guide changed during transfer. No study was submitted.")
    k = 0
    for chunk in _chunks(scans):
        progress(f"Transferring files {k+1} to {k+len(chunk)} of {len(scans)}")
        call(["scp", "-q", *SSH, "--", *(str(p.resolve()) for p in chunk),
              "spartan:"+source+"/"], timeout=7200, retry=True)
        k += len(chunk)
    if scans and expected != selection(scan_list(scans[0].parent)):
        raise ValueError("The scan folder changed during transfer. No fit was submitted.")
    product = "3D export" if model else "vessel study" if guide else "assembly"
    progress(f"Submitting the {product} to Spartan")
    # Use the exact script from the pushed laptop revision, never a mutable
    # branch tip after queuing. No edits are made in the Spartan checkout.
    script = "tray_models" if request else "tray"
    command = f"""set -eu
umask 077
cd {PROJECT}
c={CANONICAL}
git -C "$c" fetch --quiet origin
job=$(mktemp /tmp/sherd-fit-XXXXXXXX)
git -C "$c" show {rev}:hpc/sbatch/{script}.sbatch > "$job"
bash {WORKSPACE}/scripts/new_run.sh {AREA} "$c" {rev} fit-{token[:10]} "$job" ticket={owner} mode=fit request={token}
"""
    name, job = _receipt(command, rev, "fit-"+token[:10], progress)
    dest = ARTIFACTS/name
    dest.mkdir(parents=True, exist_ok=False)
    record = dict(job=job, run=name, ticket=owner, title=title, status="submitted",
                  source=source, units=units, rebuild=cfg["rebuild"], preview=preview,
                  mapped=bool(guide), guide=guide, placements_sha256=cfg["placements_sha256"],
                  require_surface_checks=bool(guide),
                  quality=quality, revision=rev, input_sizes=cfg["input_sizes"])
    if request:
        record["prediction"] = request
    if model:
        record["export"] = model
    _write(dest/"job.json", record)
    progress(f"Job {job} submitted. You can resume it from Recent trays.")
    return dest


def _get(run, dest, files):
    # One connection for the whole report. Use fixed ASCII paths on the
    # wire, even on computers with spaces or Unicode in the checkout path.
    if shutil.which("sftp"):
        batch = "".join(f"get {run}/keep/{name} {name}\n" for name in files)
        call(["sftp", "-q", *SSH, "-b", "-", "spartan"], batch.encode("ascii"),
             timeout=600, retry=True, cwd=dest)
    else:
        downloads = ["spartan:"+run+"/keep/"+name for name in files]
        call(["scp", "-q", *SSH, *downloads, str(dest)], timeout=600, retry=True)


def _digest(path):
    checksum = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def _verify_map(folder, record, summary, recipe):
    study = _document(folder/"vessel.json", "vessel-1")
    selection = study["trials"][study["preferred"]]
    reference = study["reference"]
    guide = record["guide"]
    listed = {p["id"]: p for p in recipe["pieces"]}
    active = {k for k, p in listed.items() if p["status"] not in ("possible repeat", "set aside")}
    metadata = summary["mapping"]
    expected = {k for row in study["sections"] if row["choice"] is not None for k in row["members"]}
    poses = {k for k, s in study["scans"].items() if s.get("pose") is not None}
    if record.get("require_surface_checks"):
        if not summary.get("surface_checks"):
            raise RuntimeError("Missing surface checks in the returned study.")
        sections = {s["id"]: s["members"] for s in study["sections"]}
        if (sum(map(len, sections.values())) != len(active)
                or {k for group in sections.values() for k in group} != active):
            raise RuntimeError("Map sections differ from the measured inventory.")
        for trial in study["trials"]:
            sizes = [len(sections[k]) for k in trial["selected"]]
            n = sum(sizes)
            pairs = (n*n-sum(x*x for x in sizes))//2
            if (trial["count"] != n or trial["overlap"]["surface_pairs"] != pairs
                    or trial["overlap"]["found"]):
                raise RuntimeError("A layout is missing crossing checks or has an unresolved conflict.")
    alternate = study.get("alternative")
    if bool(alternate) != bool(summary.get("turn_models")):
        raise RuntimeError("Missing or unexpected second layout in the vessel study.")
    if alternate:
        turn = study["trials"][alternate["preferred"]]
        included = {k for row in alternate["sections"] if row["choice"] is not None for k in row["members"]}
        actual = {k for k, s in alternate["scans"].items() if s.get("pose") is not None}
        if (alternate["preferred"] != study["turn_check"]["preferred"] or included != actual
                or not included <= active or set(alternate["scans"]) != set(listed)
                or any(alternate["scans"][k]["sha256"] != p["sha256"] for k, p in listed.items())
                or len(actual) != turn["count"] or summary["turn_map"]["scale"] != turn["scale"]
                or summary["turn_map"]["count"] != turn["count"]
                or summary["turn_map"]["ambiguous"] != turn["ambiguous_count"]
                or not (folder/"turns.csv").is_file()):
            raise RuntimeError("The second layout differs from the saved map.")
    if (study["placements_sha256"] != _digest(folder/"placements.json")
            or study["placements_sha256"] != record["placements_sha256"]
            or study["tray"] != recipe["tray"] or set(study["scans"]) != set(listed)
            or any(study["scans"][k]["sha256"] != p["sha256"] for k, p in listed.items())
            or study["eligible"] != len(active) or expected != poses or not poses <= active
            or selection["count"] != len(poses) or study["tolerance_mm"] != guide["tolerance_mm"]
            or [round(t["scale"]*100, 8) for t in study["trials"]] != guide["sizes"]
            or reference["units"] != guide["units"] or reference["file"] != guide["file"]
            or reference.get("regions") != guide.get("regions")
            or metadata.get("regions") != guide.get("regions")
            or (guide.get("regions") and reference["sha256"] != guide["regions"]["guide_sha256"])
            or reference.get("ignore_marked", False) != guide.get("ignore_marked", False)
            or metadata.get("ignore_marked", False) != guide.get("ignore_marked", False)
            or (guide["sha256"] and reference["sha256"] != guide["sha256"])
            or metadata["reference"] != reference["file"] or metadata["sha256"] != reference["sha256"]
            or metadata["count"] != selection["count"] or metadata["eligible"] != study["eligible"]
            or metadata["scale"] != selection["scale"] or metadata["ambiguous"] != selection["ambiguous_count"]):
        raise RuntimeError("The vessel map does not agree with the saved assembly or guide.")


def save_display(path, info, target):
    """Save the bounded, validated sherd-only file. Never replace an existing file."""
    meta = info["exported"]["portable"]["Sherds.glb"]
    if target.suffix.lower() != ".glb":
        raise ValueError("Choose a filename ending in .glb.")
    if path.stat().st_size != meta["bytes"] or not 28 <= meta["bytes"] <= 4_500_000:
        raise ValueError("The display copy is incomplete. Collect it again.")
    data = path.read_bytes()
    if sha256(data).hexdigest() != meta["sha256"]:
        raise ValueError("The display copy has changed. Collect it again.")
    try:
        with target.open("xb") as stream:
            stream.write(data)
    except FileExistsError as exc:
        raise ValueError("Choose a new name. The existing file was left unchanged.") from exc
    if _digest(target) != meta["sha256"]:
        raise RuntimeError("The saved display file could not be verified.")


def _verify_glb(file, names):
    """Receipt check only. Actual vertices and triangles are verified on Spartan."""
    import struct
    with file.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("incomplete 3D header")
        magic, version, length, count, kind = struct.unpack("<4sIII4s", header)
        if (magic != b"glTF" or version != 2 or kind != b"JSON" or count > length-28
                or length != file.stat().st_size or length > 4_500_000):
            raise ValueError("invalid 3D file")
        tree = json.loads(stream.read(count))
        block = stream.read(8)
        nodes = tree["nodes"]
        if (len(block) != 8 or block[4:] != b"BIN\0" or int.from_bytes(block[:4], "little") != length-count-28
                or tree["buffers"] != [{"byteLength": length-count-28}]
                or len(tree["meshes"]) != len(names)
                or sorted(n["name"] for n in nodes) != sorted(names)
                or [n["mesh"] for n in nodes] != list(range(len(names)))
                or tree["scenes"][tree["scene"]]["nodes"] != list(range(len(names)))):
            raise ValueError("unexpected 3D objects")


def _verify_export(folder, record, summary, pieces):
    task = record["export"]
    manifest = _document(folder/"export.json", "export-1")
    ids = task["ids"]
    files = summary["exported"]["portable"]
    guide = bool(task["overlay"])
    if (manifest["tray"] != summary["tray"] or manifest["guide"] != guide
            or manifest["vessel_sha256"] != task["vessel_sha256"]
            or manifest["placements_sha256"] != record["placements_sha256"]
            or manifest["placements_sha256"] != _digest(folder/"placements.json")
            or manifest["layout"]["key"] != task["key"] or manifest["layout"]["count"] != len(ids)
            or manifest["description"] != task["description"]
            or (manifest.get("reference") or {}).get("sha256") != task["reference_sha256"]
            or sorted(p["id"] for p in manifest["pieces"]) != ids
            or sorted(p["id"] for p in manifest["omitted"]) != sorted(set(pieces)-set(ids))
            or any(p["sha256"] != pieces[p["id"]]["sha256"] for p in manifest["pieces"])
            or files != manifest["portable"]
            or (not files and not manifest.get("notice"))
            or ("With-guide.glb" in files and (not guide or "Sherds.glb" not in files))
            or summary["models"] != AREA+"/runs/"+summary["run"]+"/out/fit/models"):
        raise RuntimeError("The returned model differs from the selected layout.")
    from sherd_fit.layouts import SPLIT, held_links, separated_sections, unresolved_flags
    if task["key"] in SPLIT or "unchecked_links" in manifest:
        recipe = _document(folder/"placements.json", "tray-1")
        flags = ([] if task["key"].startswith("flow-") else
                 [k for k in unresolved_flags(recipe) if set(k.split("-")) <= set(ids)])
        separate = task["key"] in SPLIT
        old = flags if task["key"] == "separate-flags" else []
        if (manifest.get("links_separated") is not separate or manifest.get("unchecked_links") != flags
                or manifest.get("held_links", old) != held_links(recipe, task["key"])):
            raise RuntimeError("The returned model does not match the saved join checks.")
        if separate:
            slots = {p["id"]: p["group"] or p["id"] for p in manifest["pieces"]}
            if slots != separated_sections(recipe, task["key"]) or set(slots.values()) != set(manifest["offsets_mm"]):
                raise RuntimeError("The model shows different sections from the selected join checks.")
    for name, meta in files.items():
        path = folder/name
        if meta["bytes"] != path.stat().st_size or meta["sha256"] != _digest(path):
            raise RuntimeError("The returned model is incomplete. Resume to collect it again.")
        _verify_glb(path, ids+(["Reference_guide"] if name == "With-guide.glb" else []))


def _verify(folder, files, record, summary):
    hashes = summary.get("sha256", {})
    if record.get("revision") or hashes:
        if (summary["commit"] != record.get("revision", summary["commit"])
                or not isinstance(hashes, dict)
                or any(hashes.get(f) != _digest(folder/f) for f in files if f != "spartan.json")):
            raise RuntimeError("A report file is missing or changed. Resume to fetch it again.")
    recipe = _document(folder/"placements.json", "tray-1")
    counts = summary["counts"]
    pieces = {p["id"]: p for p in recipe["pieces"]}
    groups = {g["id"]: g for g in recipe["groups"]}
    members = [key for g in groups.values() for key in g["members"]]
    if (summary["run"] != record["run"] or summary["tray"] != recipe["tray"]
            or summary["units"] != recipe["input_units"] or record["units"] != summary["units"]
            or counts != recipe["counts"] or len(pieces) != len(recipe["pieces"])
            or len(groups) != len(recipe["groups"]) or len(groups) != counts["groups"]
            or len(pieces) != counts["tray"] or len(members) != counts["placed"]
            or len(pieces)-len(members) != counts["loose"] or len(set(members)) != len(members)
            or sum(len(g["contacts"]) for g in groups.values()) != counts["joins"]
            or set(members) != {k for k, p in pieces.items() if p["group"] is not None}
            or any(pieces[k]["group"] != g["id"] for g in groups.values() for k in g["members"])
            or (record.get("input_sizes") and
                {p["file"] for p in pieces.values()} != set(record["input_sizes"]))):
        raise RuntimeError("The returned records do not agree. Resume to fetch them again.")
    if record.get("prediction"):
        task = record["prediction"]
        result = recipe["flow"]
        audit = json.loads((folder/"predictions.json").read_text(encoding="utf-8"))
        expected = set(PROFILES[task["models"]].models)
        if (task != audit["settings"] or expected != set(audit["models"])
                or set(result["models"]) != expected
                or result["mode"] != ("assist" if task["extend"] else "audit")
                or (not task["extend"] and result["added_joins"] != 0)):
            raise RuntimeError("The model checks differ from this request.")
        for name, row in result["models"].items():
            source = audit["models"][name]
            profile = PROFILES[task["models"]]
            if (("context" in source or task["models"] == "combined")
                    and source.get("context") != profile.context_for(name)):
                raise RuntimeError("The returned search strategy differs from this request.")
            adapter = source["adapter"]
            if task["models"] == "centred" and name == "tora-lora":
                if (source.get("anchor_sha256") != audit["models"]["garf-lora"]["sha256"]
                        or row["contexts"] != ["standard-garf-centred"]):
                    raise RuntimeError("The TORA reference did not match the requested GARF run.")
            if (row["checkpoints"] != [source["base"]]
                    or row["adapters"] != ([adapter] if adapter else [])
                    or row["windows"] != source["windows"]
                    or name.endswith("-lora") != bool(adapter)
                    or row["seeds"] != list(range(101, 101+task["draws"]))):
                raise RuntimeError("The returned model versions or draws changed.")
    if bool(summary.get("mapped")) != bool(record.get("mapped")):
        raise RuntimeError("The returned product does not match this request.")
    if bool(record.get("export")) != bool(summary.get("exported")):
        raise RuntimeError("The returned model does not match this request.")
    if record.get("export"):
        _verify_export(folder, record, summary, pieces)
    if record.get("mapped"):
        _verify_map(folder, record, summary, recipe)
    if not record["rebuild"] and (folder/"review.html").stat().st_size < 1024:
        raise RuntimeError("The report was incomplete. Resume to fetch it again.")


def _receive(dest, run, record):
    files = ("spartan.json", "placements.json") if record["rebuild"] else FILES
    if record.get("export"):
        files = ("spartan.json", "START-HERE.txt", "review.html", "placements.json", "export.json")
    elif record.get("mapped"):
        files = MAP_FILES
    if record.get("prediction"):
        files += ("predictions.json", "flow.csv")
    if not record["rebuild"] and record.get("revision"):
        files += ("preview.png",)
    incoming = dest/".incoming"
    incoming.mkdir(exist_ok=True)
    _get(run, incoming, files)
    try:
        summary = json.loads((incoming/"spartan.json").read_text(encoding="utf8"))
        if record.get("export"):
            portable = summary["exported"]["portable"]
            if not isinstance(portable, dict) or set(portable)-{"Sherds.glb", "With-guide.glb"} or any(
                    type(meta["bytes"]) is not int or not 28 <= meta["bytes"] <= 4_500_000
                    for meta in portable.values()):
                raise ValueError("Invalid 3D preview manifest.")
            if portable:
                _get(run, incoming, tuple(portable))
                files += tuple(portable)
        if summary.get("thumbnail") and "preview.png" not in files:
            _get(run, incoming, ("preview.png",))
            files += ("preview.png",)
        if record.get("mapped") and summary.get("turn_models"):
            _get(run, incoming, ("turns.csv",))
            files += ("turns.csv",)
        _verify(incoming, files, record, summary)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        raise RuntimeError("Unreadable result record. Resume to fetch it again.") from exc
    for f in files:
        (incoming/f).replace(dest/f)
    return summary


def collect(dest, progress=print):
    """Watch a submitted run or reconnect from its small, persistent receipt."""
    dest = Path(dest)
    record = json.loads((dest/"job.json").read_text(encoding="utf8"))
    name, job = record["run"], str(record["job"])
    if not RUN.fullmatch(name) or not job.isdigit() or name != dest.name:
        raise ValueError("Choose a Sherd Fit job receipt from Recent trays.")
    run = AREA+"/runs/"+name
    progress(f"Watching job {job}")
    with (dest/"monitor.log").open("a", encoding="utf8") as log:
        process = subprocess.Popen(_poll_command(job), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   creationflags=HIDDEN, text=True, errors="replace")
        for line in process.stdout:
            log.write(line)
            log.flush()
            if "RUNNING" in line:
                try:
                    stage = remote(f"tail -1 {run}/logs/progress.txt 2>/dev/null || true")
                except (RuntimeError, subprocess.TimeoutExpired):
                    stage = ""
                progress(stage or f"Processing on Spartan · job {job}")
            elif "PENDING" in line:
                progress(f"Queued on Spartan · job {job}")
            elif "still watching" in line:
                progress("Waiting for Spartan to reconnect")
        process.wait()
    state = remote(f"sacct -X -j {job} -n -P -o State,ExitCode", retry=True)
    record["status"] = state.splitlines()[0] if state else "unknown"
    _write(dest/"job.json", record)
    if record["status"] != "COMPLETED|0:0":
        last = remote(f"tail -3 {run}/logs/*-{job}.out 2>/dev/null || true", retry=True)
        raise RuntimeError(f"Job {job} · {record['status']}\n{last[-440:]}")
    progress("Collecting the result and checking its inventory")
    summary = _receive(dest, run, record)
    record.update(summary, complete=True)
    _write(dest/"job.json", record)
    progress(f"Ready in {dest}")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description="Submit a tray to Spartan and collect the review.")
    parser.add_argument("source", nargs="?", help="absolute directory on Spartan")
    parser.add_argument("--local", action="store_true", help="copy selected local scans to Spartan")
    parser.add_argument("--units", choices=("mm", "cm", "m", "in"))
    parser.add_argument("--title", default="")
    parser.add_argument("--quality", choices=("quick", "standard", "fine"), default="standard")
    parser.add_argument("--review", type=Path, help="saved review on this computer")
    parser.add_argument("--placements", type=Path, help="original placements.json for a rebuild or map")
    parser.add_argument("--export", help="3D layout from saved placements, e.g. sections, separate-gap, separate-flags, A01, map or turns")
    parser.add_argument("--vessel", type=Path, help="saved vessel.json for a 3D map export")
    parser.add_argument("--overlay", help="unchanged guide file on Spartan for a 3D map export")
    parser.add_argument("--reference", help="vessel mesh on Spartan or on this computer with --reference-local")
    parser.add_argument("--reference-local", action="store_true", help="copy this one guide to Spartan")
    parser.add_argument("--reference-units", choices=("mm", "cm", "m", "in"))
    parser.add_argument("--sizes", default="80,90,100,110,120", help="reference sizes in percent")
    parser.add_argument("--tolerance-mm", type=float, dest="tolerance", default=4.)
    parser.add_argument("--regions", type=Path, help="saved drawing areas to omit from this fit")
    parser.add_argument("--ignore-marked", action="store_true", help="fit only unmarked faces of a marked PLY")
    parser.add_argument("--ticket", default="", help="active code ticket, if applicable")
    parser.add_argument("--models", choices=list(PROFILES), default="none",
                        help="optional model checks on the host")
    parser.add_argument("--draws", type=int, default=3, help="draws per model (1–10)")
    parser.add_argument("--allow-model-joins", action="store_true", dest="extend",
                        help="allow additional contacts after the normal geometry checks")
    parser.add_argument("--preview", action="store_true", help="keep records only, discard temporary models")
    parser.add_argument("--resume", type=Path, help="resume watching or retrieving an existing job folder")
    args = vars(parser.parse_args(argv))
    dest = args.pop("resume")
    if dest is None and not (args["source"] and args["units"]):
        parser.error("supply the input folder and --units, or use --resume")
    try:
        def say(message):
            print(message, flush=True)
        if dest is None:
            dest = submit(**args, progress=say)
        record = collect(dest, say)
        if not record["rebuild"]:
            say(f"Open {dest/'review.html'}")
        if record.get("exported"):
            for name in record["exported"]["portable"]:
                say(f"Display copy in {dest/name}")
        if record.get("models"):
            say("Models on Spartan in "+record["models"])
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        if dest is not None:
            print(f'Reconnect with --resume "{dest}"', file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
