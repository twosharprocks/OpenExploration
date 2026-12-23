"""Private, versioned project descriptions and source-folder selection."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from . import __version__
from .storage import _local
from .coverage_stop import DEFAULT_MIN_IMPROVEMENT_PCT, threshold

KINDS = {"auto":"Auto-detect", "raven":"Raven LiDAR", "x4":"Insta360 X4",
         "x5":"Insta360 X5", "360":"Other 360 imagery", "drone":"Drone imagery",
         "photo":"Camera photos", "video":"Video", "survey":"Survey shots",
         "mnemo":"MNemo survey", "subsurface":"Subsurface dive log",
         "tags":"AprilTag registry", "calibration":"Calibration", "ply":"PLY model"}
MEDIA = {"unknown":"Unspecified", "dry":"Above water", "wet":"Underwater"}


def project_path(folder, layout=None):
    if not str(folder).strip():
        raise ValueError("Choose a project folder")
    path = layout.write(folder, "working") if layout else Path(folder).expanduser().resolve()
    _local(path)
    if path == path.parent:
        raise ValueError("Use a new project folder below the drive root")
    return path


def source(kind, folder, medium="unknown", layout=None):
    if kind not in KINDS or medium not in MEDIA or not str(folder).strip():
        raise ValueError("Check source type, medium and folder")
    path = layout.read(folder) if layout else Path(folder).expanduser()
    return {"kind":kind, "medium":medium, "folder":str(path.resolve())}


def make(folder, sources, minimum=DEFAULT_MIN_IMPROVEMENT_PCT, layout=None):
    root = project_path(folder, layout)
    protected = [root]
    if layout:
        protected.extend((layout.working, layout.cache, layout.output))
    seen = []
    clean = []
    for row in sources:
        if not isinstance(row,dict) or not isinstance(row.get("folder"),str) or not Path(row["folder"]).is_absolute():
            raise ValueError("Expected an absolute source directory in the project")
        entry = source(row["kind"],row["folder"],row["medium"])
        p = Path(entry["folder"])
        if any(p.is_relative_to(q) or q.is_relative_to(p) for q in protected+seen):
            raise ValueError(f"Choose separate, non-overlapping input and project folders. Check {p}")
        seen.append(p)
        clean.append(entry)
    return {"schema":1, "project":str(root), "sources":clean,
            "min_improvement_pct":threshold(minimum)}


def _path(root, revision):
    return root/("project.json" if revision == 1 else f"project-{revision:06d}.json")


def load(folder, layout=None):
    root = project_path(folder, layout)
    revision = 1
    while _path(root, revision+1).exists():
        revision += 1
    p = _path(root, revision)
    if p.resolve() != p or not p.is_file() or p.stat().st_size > 2**22:
        raise ValueError(f"Cannot open project manifest {p}")
    raw = p.read_bytes()
    data = json.loads(raw)
    if (not isinstance(data,dict) or data.get("schema") != 1 or data.get("revision") != revision
            or not isinstance(data.get("sources"),list) or not _path(root,1).is_file()):
        raise ValueError("Unrecognised project or incomplete revision")
    value = make(root,data["sources"],data["min_improvement_pct"],layout)
    return dict(value,revision=revision,sha256=hashlib.sha256(raw).hexdigest())


def save(project, previous=None, layout=None):
    data = make(project["project"],project["sources"],project["min_improvement_pct"],layout)
    root = Path(data["project"])
    if previous is None:
        root.mkdir(parents=True, exist_ok=False)
        revision = 1
    else:
        current = load(root,layout)
        if previous["sha256"] != current["sha256"] or previous["project"] != str(root):
            raise ValueError("The project changed. Reopen the current revision first.")
        if all(current[k]==v for k,v in data.items()):
            return current
        revision = current["revision"]+1
        data["previous_sha256"] = current["sha256"]
    data.update(revision=revision, created_utc=now(), caveflow=__version__)
    with _path(root,revision).open("x",encoding="utf8") as stream:
        json.dump(data,stream,indent=2,allow_nan=False)
    return load(root,layout)


def now():
    return datetime.now(timezone.utc).isoformat()


def save_report(project, report, layout=None):
    if report.get("task") not in ("inspect","plan"):
        raise ValueError("Unknown project report")
    current = load(project["project"],layout)
    if current["sha256"] != report.get("project_sha256"):
        raise ValueError("Project changed since inspection. Save and inspect again.")
    path = Path(current["project"])/(report["task"]+"-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with path.open("x",encoding="utf8") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
    return path
