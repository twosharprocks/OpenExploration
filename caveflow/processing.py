"""Guided local pilots. Only a fully validated stage can be reused."""
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from uuid import uuid4

from . import __version__, doctor, inspection, planning, project, pilots
from .__main__ import sha, write
from .storage import child_flags


def _safe(path):
    if path.resolve() != path or path.is_symlink():
        raise ValueError(f"Unexpected link in processing path {path}")
    return path


def _read(file):
    return json.loads(_safe(file).read_bytes())


@contextmanager
def _exclusive(directory):
    """The OS releases this advisory lock even on unexpected process exit."""
    directory.mkdir(parents=True, exist_ok=True)
    path = _safe(directory/"writer.lock")
    with path.open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Processing in another window. Wait, then refresh.") from exc
        yield


def _commit(directory, data):
    # Keep earlier attempts and their results. Publish the new state atomically.
    temp = directory/(uuid4().hex+".tmp")
    with temp.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, _safe(directory/"state.json"))


def _snapshot(info):
    digest = hashlib.sha256()
    stages = [("inspect", "Inspect sources", None), ("plan", "Check software and plan", None)]
    errors = []
    for n, src in enumerate(info["sources"], 1):
        root = Path(src["folder"])
        media = []
        for p, s in inspection.entries(root, errors):
            ext = p.suffix.casefold()
            identity = [n, p.relative_to(root).as_posix(), s.st_size, s.st_mtime_ns]
            if ext in (".csv", ".ply"):
                identity.append(sha(p))
            digest.update(json.dumps(identity).encode()+b"\n")
            if ext == ".bag":
                stages.append(("bag", "Raven index", p))
            if ext == ".ply":
                stages.append(("surface", "Surface model and map", p))
            if ext == ".csv" and (src["kind"] == "survey" or
                    (src["kind"] == "auto" and inspection.identify(p) == "survey")):
                stages.append(("survey", "Survey model and map", p))
            if ext in inspection.MOVIES | inspection.PHOTOS and len(media) < 5:
                media.append(p)
        if media:
            stages.append(("media", f"Camera sample • folder {n}", media))
    if errors:
        raise ValueError("Check source access. "+" / ".join(errors[:3]))
    stages.append(("validate", "Verify outputs and report", None))
    return digest.hexdigest(), stages


def _details(stage):
    kind, title, source = stage
    hint = {
        "inspect":"Count files, check folder selections and capture clues.",
        "plan":"Test installed tools and available space against the selected inputs.",
        "bag":"Check the recording index, time order and message counts. Tracking still needs review.",
        "media":"Read metadata from up to five files. Inspect the sample before choosing calibration.",
        "survey":"Adjust a shot CSV and test raw loops and leg corrections against the limit.",
        "surface":"Export the existing PLY in its declared coordinate frame. Confirm metres and Z up first.",
        "validate":"Check saved files and their SHA-256 hashes. List outstanding field checks.",
    }
    hint.update(pilots.HINTS)
    if isinstance(source, Path):
        title += " • "+source.name
        detail = hint[kind]+"\n"+str(source)
    else:
        detail = hint[kind]
    return dict(kind=kind, title=title, status="Waiting", detail=detail)


def _export(kind, source, dest, options, layout):
    if kind == "surface" and not options["metric"]:
        raise ValueError("Check the PLY units and axes. Confirm metres and Z up to continue, or register it with controls separately.")
    if shutil.disk_usage(dest).free < 64*2**20 + 5*source.stat().st_size:
        raise ValueError("Check local free space for this export before retrying.")
    flags = (["--metres-z-up"] if kind == "surface" else ["--limit", str(options["limit"])])
    # Use the installed command's own validation and export path in a separate interpreter.
    output = dest/"export"
    worker = ["--export-worker"] if getattr(sys,"frozen",False) else ["-B","-m","caveflow"]
    command = [sys.executable, *worker, *child_flags(layout),
               kind, str(source), str(output), "--title", options.get("title","CaveFlow review"), *flags]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("CAVEFLOW_CONFIG", None)
    env.pop("PYTHONPATH", None)
    proc = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if not (output/"run.json").is_file():
        raise ValueError(proc.stdout.decode("utf8","replace")[-900:] or "Export interrupted. Retry this stage.")
    meta = _read(output/"run.json")
    if meta["sha256"] != sha(source):
        raise ValueError("Source changed during export. Check the original and start a new run.")
    if kind == "survey":
        gap = max(meta["raw_cycle_misclosures_m"].values(), default=0)
        detail = (f"{meta['stations']} stations, {meta['legs']} legs. Loops checked • {meta['cycles']}. "
                  f"Largest raw gap {gap:.3f} m. Largest correction {meta['max_adjustment_m']:.3f} m. "
                  f"Limit {options['limit']:g} m.")
        if meta["status"] == "REVIEW":
            raise ValueError(detail+" Outside tolerance. Check the measurements and station IDs before continuing.")
        if not meta["cycles"]:
            detail += " No closed loop. Check independent controls."
    else:
        detail = f"{meta['vertices']:,} vertices. Operator confirmed metres and Z up. Registration needs independent checks."
    if proc.returncode:
        raise ValueError(f"Export failed with code {proc.returncode}")
    _validate_export(output, kind)
    return detail, kind == "surface" or not meta["cycles"]


def _validate_export(folder, kind):
    record = _read(folder/"run.json")
    expected = {"model.glb","map.pdf"}
    if kind == "survey":
        expected.add("stations.csv")
    if set(record["outputs"]) != expected:
        raise ValueError("Incomplete export manifest")
    for name in expected:
        if sha(_safe(folder/name)) != record["outputs"][name]:
            raise ValueError(f"Checksum mismatch for {name}")
    model = folder/"model.glb"
    with model.open("rb") as f:
        if f.read(12) != struct.pack("<4sII",b"glTF",2,model.stat().st_size):
            raise ValueError("Invalid GLB header or length")
    with (folder/"map.pdf").open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError("Expected a PDF map")
        f.seek(max(0, f.seek(0,2)-1024))
        if b"%%EOF" not in f.read():
            raise ValueError("Incomplete PDF map")


def _stage(stage, dest, info, state, layout, progress):
    kind, _, source = stage
    rows = state["rows"]
    if kind == "inspect":
        report = inspection.inspect(info)
        write(dest/"inspection.json", report)
        problems = report["issues"]+[s for r in report["sources"] for s in r["errors"]]
        if problems:
            raise ValueError(" / ".join(problems[:4]))
        warnings = [s for r in report["sources"] for s in r["warnings"]]
        files = sum(r["files"] for r in report["sources"])
        if report["possible_duplicates"]:
            warnings.append("Check possible duplicates in inspection.json.")
        return f"Files • {files:,}    Folders • {len(info['sources'])}    "+" ".join(warnings[:3]), bool(warnings)
    if kind == "plan":
        report = _read(Path(rows[0]["folder"])/"inspection.json")
        plan = planning.plan(info, report, doctor.diagnose(info["project"],layout))
        write(dest/"plan.json", plan)
        if plan["blockers"]:
            raise ValueError(" ".join(plan["blockers"]))
        return "Available tools • "+", ".join(plan["required"])+". Review plan.json for field checks.", False
    if kind == "bag":
        from .bag_index import inspect
        data = inspect(source)
        write(dest/"index.json", data)
        count = sum(c["messages"] for c in data["connections"].values())
        if not count or data["reversed_starts"]:
            raise ValueError("Empty recording or reversed timestamps. Check index.json before continuing.")
        gaps = len(data["gaps_over_1s"])
        return f"{count:,} messages across {data['duration_s']:.1f} s. {gaps} gaps over one second. Check tracking separately.", bool(gaps)
    if kind == "media":
        samples = []
        for i, p in enumerate(source, 1):
            progress(f"Reading {i} of {len(source)} • {p.name}")
            try:
                stamp, gps, device = inspection.metadata(p)
                samples.append(dict(file=str(p), time=stamp, gps_present=gps, camera=device))
            except Exception as e:
                samples.append(dict(file=str(p), error=str(e)))
        write(dest/"samples.json", samples)
        read = sum("error" not in r for r in samples)
        if not read:
            raise ValueError("No readable metadata samples. Check the files and codecs in samples.json.")
        return f"Read {read} of {len(samples)} samples. Check camera clocks, calibration and overlap separately.", read != len(samples)
    if kind in ("survey","surface"):
        return _export(kind,source,dest,state["options"],layout)
    if kind in pilots.HINTS:
        return pilots.run(kind,source,dest,state,layout,progress,_export)
    exports = 0
    for i, row in enumerate(rows[:-1],1):
        progress(f"Verifying {i} of {len(rows)-1} • {row['title']}")
        folder = Path(row["folder"])
        if pilots.files(row["kind"],folder,layout) != row["files"]:
            raise ValueError("Output changed. Refresh to locate the first affected stage.")
        if row["kind"] in ("survey","surface","preview"):
            _validate_export(folder/"export", row["kind"])
            exports += 1
    plan = _read(Path(rows[1]["folder"])/"plan.json")
    detail = f"Verified stages • {len(rows)-1}. Separate model/map pairs • {exports}. "
    if any(r["kind"] in pilots.HINTS for r in rows):
        detail += "Reconstruction outputs remain separate. Check tracking, scale and coverage. "
    elif not exports or any(r["kind"] in ("media","bag") for r in rows):
        detail += "Raw sources still require reconstruction. "
    detail += "Review field checks in summary.json."
    write(dest/"summary.json", dict(project_sha256=info["sha256"], snapshot=state["snapshot"],
          options=state["options"], pilots=state["pilots"], stages=rows[:-1], review=plan["steps"], result=detail))
    return detail, False



def _base(info, layout):
    root = Path(info["project"])
    part = f"r{info['revision']:06d}"
    local = _safe(root/"guided"/part)
    if layout:
        folder = Path("guided")/info["sha256"][:20]/part
        output = layout.write(folder)
        if output != layout.output/folder:
            raise ValueError("Unexpected link in output root")
    else:
        output = local
    return local, output


def _runs(directory):
    return sorted(p for p in directory.iterdir() if re.fullmatch(r"run-\d{6}",p.name)) if directory.exists() else []


def _prepare(info, layout, fresh, reconstruction=None, *, review=False):
    root, output = _base(info,layout)
    runs = _runs(root)
    seq = int(runs[-1].name[4:]) if runs else 0
    if not runs or fresh:
        seq += 1
    directory = _safe(root/f"run-{seq:06d}")
    dest = _safe(output/directory.name)
    fingerprint, stages = _snapshot(info)
    if runs and not fresh and reconstruction is None:
        try:
            reconstruction=_read(directory/"state.json").get("pilots")
        except (ValueError,OSError,AttributeError):
            pass
    cfg=pilots.settings(reconstruction)
    stages[-1:-1]=pilots.stages(info,stages,cfg)
    rows = [_details(stage) for stage in stages]
    state = dict(version=__version__, project_sha256=info["sha256"], snapshot=fingerprint,
                 rows=rows, done=0, number=seq, status="Ready", options={}, pilots=cfg, output=str(dest))
    if not runs or fresh:
        return state, stages, directory
    try:
        old = _read(directory/"state.json")
        compatible = old["version"]==__version__ or (review and old["version"] in
                                                    ("0.2.0a5","0.2.0a6","0.2.0a7","0.2.0a8","0.2.0a9",
                                                     "0.2.0a10","0.2.0a11","0.2.0a12","0.2.0a13"))
        if not compatible or any(old[k] != state[k] for k in ("project_sha256","snapshot","number","output")):
            raise ValueError("Project, inputs, version or storage changed.")
        if old.get("pilots")!=cfg:
            raise ValueError("Reconstruction settings changed.")
        if len(old["rows"]) != len(rows):
            raise ValueError("Stage list changed.")
        state["options"] = old["options"]
        for i, current in enumerate(rows):
            saved = old["rows"][i]
            if saved["kind"] != current["kind"] or saved["title"] != current["title"]:
                raise ValueError("Processing stages changed.")
            if saved["status"] == "Waiting":
                state["status"] = "Paused" if i else "Ready"
                break
            if not re.fullmatch(r"[0-9a-f]{32}", saved["attempt"]):
                raise ValueError("Unexpected attempt ID")
            folder = _safe(dest/saved["attempt"])
            if str(folder) != saved["folder"]:
                raise ValueError("Unexpected output path")
            if saved["status"] in ("Running","Stopped"):
                status = "Interrupted" if saved["status"] == "Running" else "Stopped"
                state["status"] = status
                current.update(status=status, folder=str(folder), attempt=saved["attempt"],
                               detail="Unfinished attempt. Resume to retry." if status=="Interrupted" else saved["detail"])
                break
            try:
                valid = saved["status"] in ("Passed","Review") and pilots.files(saved["kind"],folder,layout) == saved["files"]
            except (OSError, ValueError):
                valid = False
            if not valid:
                current.update(status="Retry",detail="Output missing or changed. Resume to rebuild this stage and all later stages.")
                state["status"] = "Retry"
                break
            rows[i] = saved
            state["done"] += 1
        else:
            state["status"] = "Complete"
    except (OSError, ValueError, TypeError, KeyError, IndexError) as e:
        state.update(status="Changed", done=0, rows=[_details(s) for s in stages],
                     message=f"{e} Check inputs and choose New run to keep the old results separate.")
    return state, stages, directory


def run(info, layout=None, *, action="status", metric=None, limit=None, fresh=False, reconstruction=None, title=None,
        notify=lambda state, text: None, pause=lambda: False):
    """Refresh, run one stage, or continue to completion. Caller supplies a saved project."""
    from copy import deepcopy
    if action not in ("status","next","run"):
        raise ValueError("Choose status, next or run")
    layout = layout.checked() if layout else None

    def check():
        if project.load(info["project"],layout) != info:
            raise ValueError("Reopen the latest project revision before processing.")
    check()
    if action == "status":
        return _prepare(info,layout,fresh,reconstruction)[0]
    root, _ = _base(info,layout)
    with _exclusive(root):
        check()
        state, stages, directory = _prepare(info,layout,fresh,reconstruction)
        if state["status"] in ("Complete","Changed"):
            return state
        options = state["options"]
        value = float(limit if limit is not None else options.get("limit",0.1))
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Enter a positive survey tolerance in metres.")
        if any(s[0]=="survey" for s in stages) and value != options.get("limit",value):
            raise ValueError("Use New run to change the survey limit.")
        confirmed = options.get("metric",False) if metric is None else metric
        if not isinstance(confirmed,bool) or (options.get("metric") and not confirmed):
            raise ValueError("Use New run to change the confirmed PLY frame.")
        state["options"] = dict(metric=confirmed,limit=value)
        if title is not None and (not isinstance(title,str) or not title.strip() or len(title)>80
                                  or not title.isprintable() or title.startswith("-")):
            raise ValueError("Use a short printable title.")
        if options and title is not None and title!=options.get("title"):
            raise ValueError("Use New run to change the map title.")
        if title or options.get("title"):
            state["options"]["title"]=title or options["title"]
        dest = Path(state["output"])
        directory.mkdir(parents=True, exist_ok=True)
        _safe(dest).mkdir(parents=True,exist_ok=True)

        def commit(message):
            state["updated_utc"] = project.now()
            _commit(directory,state)
            notify(deepcopy(state),message)

        while state["done"] < len(stages):
            index = state["done"]
            stage = stages[index]
            row = state["rows"][index] = _details(stage)
            folder = _safe(dest/uuid4().hex)
            folder.mkdir()
            row.update(attempt=folder.name,folder=str(folder),status="Running")
            state["status"] = "Running"
            commit(row["title"])
            try:
                check()
                def report(msg):
                    notify(deepcopy(state),msg)
                if stage[0]=="validate":
                    pilots.verify_inputs(stages, state["rows"],layout,report)
                detail, review = _stage(stage,folder,info,state,layout,report)
                check()
                if stage[0] == "validate" and _snapshot(info)[0] != state["snapshot"]:
                    raise ValueError("Sources changed during processing. Refresh before continuing.")
                files = pilots.files(stage[0],folder,layout)
            except Exception as error:
                row.update(status="Stopped",detail=str(error) or type(error).__name__)
                state["status"] = "Stopped"
                commit("Resolve the failed check, then retry.")
                return state
            row.update(status="Review" if review else "Passed",detail=detail,files=files)
            state["done"] += 1
            complete = state["done"] == len(stages)
            checkpoint = stage[0]=="sparse" and state["pilots"]["photos"]=="dense"
            stop = complete or checkpoint or action=="next" or pause()
            state["status"] = "Complete" if complete else "Paused" if stop else "Running"
            commit(detail)
            if not stop and pause():
                state["status"] = "Paused"
                commit("Paused after the last verified stage.")
                return state
            if stop:
                return state
        return state


def describe(state):
    text = [f"{state['status']}   {state['done']} of {len(state['rows'])} stages"]
    if state.get("message"):
        text.append(state["message"])
    for row in state["rows"]:
        text.append(f"{row['status']:12}  {row['title']}")
        if row["status"] != "Waiting":
            text.append(row["detail"])
            if row.get("folder"):
                text.append(row["folder"])
    return "\n".join(text)
