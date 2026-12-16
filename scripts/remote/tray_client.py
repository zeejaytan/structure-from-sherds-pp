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
            time.strptime(path.parent.name[:13], "%Y%m%d-%H%M")
            if record.get("complete") and (not isinstance(record["tray"], str)
                    or not all(isinstance(record["counts"][k], int)
                               for k in ("tray", "placed", "loose", "repeats", "groups"))):
                continue
        except (OSError, KeyError, ValueError, TypeError):
            continue
        yield path.parent, record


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


def submit(source, *, units="mm", title="", quality="standard", local=False, confirmed=None,
           review=None, placements=None, preview=False, ticket="", progress=print):
    """No raw paths, review text or scan names enter an SSH command."""
    _poll_command("0")
    token = uuid.uuid4().hex
    if ticket and not TICKET.fullmatch(ticket):
        raise ValueError("Use a workspace ticket path such as .scratch/tray/issues/01-fit.md.")
    # A conservator running the tool outside a code ticket gets a separate,
    # named operator run in the same registry. Tests always supply their ticket.
    owner = ticket or "maintenance/sherd-fit-"+token[:10]
    if units not in ("mm", "cm", "m", "in") or quality not in ("quick", "standard", "fine"):
        raise ValueError("Check the scan units and report quality.")
    if placements and (review or preview):
        raise ValueError("Use either a review for a new fit or placements to recover models.")
    if review:
        _document(review, "review-1")
    if placements:
        saved = _document(placements, "tray-1")
        if saved.get("input_units") != units or not saved.get("groups"):
            raise ValueError("Use the saved scan units and placements containing an assembly.")
    scans = scan_list(source) if local else []
    expected = selection(scans)
    if confirmed is not None and confirmed != expected:
        raise ValueError("The selected scans changed. Check the folder and try again.")
    inbox = AREA+"/inputs/sherd-fit/"+token
    if local:
        title = title.strip() or Path(source).name
        source = inbox+"/scans"
    elif not PurePosixPath(source).is_absolute() or any(c in source for c in "\n\r\0"):
        raise ValueError("Enter an absolute Spartan folder, starting with /.")
    title = title.strip() or PurePosixPath(source).name or "Tray"
    cfg = dict(source=str(source), title=title, units=units, quality=quality,
               preview=bool(preview), review=bool(review), rebuild=bool(placements),
               input_sizes={name: size for name, (size, _) in expected.items()})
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
    k = 0
    for chunk in _chunks(scans):
        progress(f"Transferring files {k+1} to {k+len(chunk)} of {len(scans)}")
        call(["scp", "-q", *SSH, "--", *(str(p.resolve()) for p in chunk),
              "spartan:"+source+"/"], timeout=7200, retry=True)
        k += len(chunk)
    if scans and expected != selection(scan_list(scans[0].parent)):
        raise ValueError("The scan folder changed during transfer. No fit was submitted.")
    progress("Submitting the assembly to Spartan")
    # Use the exact script from the pushed laptop revision, never a mutable
    # branch tip after queuing. No edits are made in the Spartan checkout.
    command = f"""set -eu
umask 077
cd {PROJECT}
c={CANONICAL}
git -C "$c" fetch --quiet origin
job=$(mktemp /tmp/sherd-fit-XXXXXXXX)
git -C "$c" show {rev}:hpc/sbatch/tray.sbatch > "$job"
bash {WORKSPACE}/scripts/new_run.sh {AREA} "$c" {rev} fit-{token[:10]} "$job" ticket={owner} mode=fit request={token}
"""
    name, job = _receipt(command, rev, "fit-"+token[:10], progress)
    dest = ARTIFACTS/name
    dest.mkdir(parents=True, exist_ok=False)
    record = dict(job=job, run=name, ticket=owner, title=title, status="submitted",
                  source=source, units=units, rebuild=bool(placements), preview=preview,
                  quality=quality, revision=rev, input_sizes=cfg["input_sizes"])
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
    if not record["rebuild"] and (folder/"review.html").stat().st_size < 1024:
        raise RuntimeError("The report was incomplete. Resume to fetch it again.")


def _receive(dest, run, record):
    files = ("spartan.json", "placements.json") if record["rebuild"] else FILES
    if not record["rebuild"] and record.get("revision"):
        files += ("preview.png",)
    incoming = dest/".incoming"
    incoming.mkdir(exist_ok=True)
    _get(run, incoming, files)
    try:
        summary = json.loads((incoming/"spartan.json").read_text(encoding="utf8"))
        if summary.get("thumbnail") and "preview.png" not in files:
            _get(run, incoming, ("preview.png",))
            files += ("preview.png",)
        _verify(incoming, files, record, summary)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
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
    parser.add_argument("--placements", type=Path, help="rebuild from placements.json")
    parser.add_argument("--ticket", default="", help="active code ticket, if applicable")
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
