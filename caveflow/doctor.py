"""Read-only installation checks. Keep this module usable with just Python."""
from importlib import import_module
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from . import __version__

CORE = ("Python", "NumPy", "Pillow", "ReportLab")
PACKAGES = {
    "NumPy": ("numpy", (1,26), (3,), "core"),
    "Pillow": ("PIL.Image", (10,), (14,), "core"),
    "ReportLab": ("reportlab.pdfgen.canvas", (4,), (5,), "core"),
    "SciPy": ("scipy.spatial", (1,13), (2,), "surfaces or raven"),
    "LZ4": ("lz4.frame", (4,3), (5,), "raven"),
    "OpenCV": ("cv2", (4,10), (5,), "tags or features"),
    "PyCOLMAP": ("pycolmap", (4,2,1), (4,3), "features or surfaces"),
}
PROGRAMS = {
    "FFmpeg": ("ffmpeg", "-version"),
    "FFprobe": ("ffprobe", "-version"),
    "COLMAP": ("colmap", "-h"),
    "Blender": ("blender", "--version"),
    "NVIDIA GPU": ("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"),
}


def executable(name):
    """Search absolute PATH entries and common local Windows install paths."""
    filename = name + (".exe" if os.name == "nt" else "")
    folders = [Path(p.strip('"')) for p in os.get_exec_path() if p]
    if os.name == "nt":
        program = Path(os.environ.get("ProgramFiles", ""))
        if name == "blender" and program.is_absolute():
            folders.extend(sorted((program/"Blender Foundation").glob("Blender *"), reverse=True))
        if name == "colmap" and program.is_absolute():
            folders.extend([program/"COLMAP"/"bin", Path(program.anchor)/"Tools"/"COLMAP"/"bin"])
    elif sys.platform=="darwin":
        folders.extend(map(Path,("/opt/homebrew/bin","/usr/local/bin")))
        if name=="blender":
            folders.append(Path("/Applications/Blender.app/Contents/MacOS"))
    for folder in folders:
        if not folder.is_absolute() or folder == Path.cwd() or str(folder).startswith(("\\\\", "//")):
            continue
        candidate = folder / filename
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def probe(name, *args, timeout=6):
    path = executable(name)
    if not path:
        raise FileNotFoundError(f"Install {name} or add its directory to PATH")
    r = subprocess.run([path,*args],stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout, text=True, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or not r.stdout.strip():
        raise ValueError(f"{name} check failed (exit {r.returncode})")
    return path, r.stdout.strip()


def package(name):
    if getattr(sys,"frozen",False) and name=="PyCOLMAP":
        return False, "Available in the separate Python installation with the features extra."
    module, low, high, extra = PACKAGES[name]
    try:
        import_module(module)
        lib = import_module(module.split(".")[0])
        version = lib.__version__
        nums = tuple(int(x) for x in re.match(r"\d+(?:\.\d+)*", version)[0].split("."))
        if not low <= nums < high:
            raise ValueError(f"unsupported version {version}")
        if name == "OpenCV" and not hasattr(lib, "aruco"):
            raise ValueError("missing ArUco support")
        return True, version
    except Exception as error:
        return False, f"Install {extra} dependencies. {str(error)[:140]}"


def storage_info(path):
    parent = next(p for p in (path, *path.parents) if p.exists())
    if not parent.is_dir():
        raise ValueError(f"Expected a directory at {parent}")
    return dict(path=str(path), exists=path.is_dir(), free_bytes=shutil.disk_usage(parent).free,
                writable_hint=os.access(parent, os.W_OK))


def diagnose(folder=None, layout=None):
    checks = {}
    def add(name, ok, detail, **other):
        checks[name] = dict(ok=ok, detail=detail, core=name in CORE, **other)

    add("Python", sys.version_info >= (3,11), platform.python_version(), path=sys.executable)
    for name in PACKAGES:
        add(name, *package(name))
    try:
        tk = import_module("tkinter")
        add("Tk", True, str(tk.TkVersion))
    except (ImportError,OSError):
        add("Tk", False, "Install Python with Tcl/Tk for the graphical launcher")
    for label, command in PROGRAMS.items():
        try:
            path, detail = probe(*command)
            line = next((v for v in detail.splitlines() if label.casefold() in v.casefold()),
                        detail.splitlines()[0])
            if label == "COLMAP" and not re.search(r"COLMAP\s+v?4\.2(?:[.\s]|$)",detail,re.I):
                add(label,False,"Check COLMAP 4.2 compatibility. "+line.strip()[:100],path=path)
                continue
            if label == "NVIDIA GPU":
                line = detail.replace("\n"," / ")
            add(label, True, line.strip()[:160], path=path)
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            add(label, False, str(e)[:180])
    result = dict(version=__version__, checks=checks, storage={}, issues=[])
    try:
        if layout:
            layout = layout.checked()
            result["source"] = str(layout.source)
            targets = {role: getattr(layout,role) for role in ("working","cache","output")}
        else:
            targets = {"working": Path(folder or Path.cwd()).resolve()}
        for role, path in targets.items():
            info = storage_info(path)
            result["storage"][role] = info
            if not info["writable_hint"]:
                result["issues"].append(f"Check {role} write permissions before processing")
    except (OSError, ValueError, RuntimeError) as e:
        result["issues"].append(str(e))
    result["ready"] = all(checks[name]["ok"] for name in CORE) and not result["issues"]
    return result


def describe(report):
    lines = [f"CaveFlow {report['version']}   •   Core checks " +
             ("passed" if report["ready"] else "need attention")]
    for name, item in report["checks"].items():
        status = "OK" if item["ok"] else "Required" if item["core"] else "Optional"
        lines.append(f"{status:9}  {name:13}  {item['detail']}")
        if item.get("path"):
            lines.append(f"                        {item['path']}")
    for role, info in report["storage"].items():
        lines.append(f"{role}   {info['free_bytes']/2**30:.1f} GiB free   {info['path']}")
    if getattr(sys,"frozen",False):
        return "\n".join(lines + report["issues"] + ["",
            "This application includes its own Python and scientific libraries.",
            "External programs are optional for the demo. Install them separately for advanced tasks.",
            "GPU checks cover NVIDIA hardware only."])
    if not all(report["checks"][k]["ok"] for k in CORE):
        lines += ["", "From the source folder, use the same Python environment to install the core:",
                  "python -m pip install ."]
    return "\n".join(lines + report["issues"] + ["",
        "Optional Python tools from the source folder:",
        'python -m pip install ".[features,raven-camera]"',
        "External programs need separate installation. Check the executable paths above.",
        "Optional tools depend on the workflow. GPU checks report NVIDIA hardware only.",
        "Free space can refer to the same drive. No write tests were run."])
