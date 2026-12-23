"""Read-only discovery. Guesses are recorded separately from the operator's choices."""
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from . import __version__
from .doctor import probe
from .project import KINDS, now

PHOTOS = {".jpg",".jpeg",".png",".bmp",".webp",".dng",".tif",".tiff",".heic",".insp",".cr2",".nef",".arw"}
MOVIES = {".insv",".mp4",".mov",".avi",".mkv",".m4v",".360",".mts",".osv"}
IMAGING = {"photo","video","drone","x4","x5","360"}
SKIP = getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0) | getattr(stat,"FILE_ATTRIBUTE_OFFLINE",0)


def identify(path):
    ext = path.suffix.lower()
    name = path.stem.casefold()
    if ext in PHOTOS | MOVIES:
        if name.startswith("dji_") or "drone" in name:
            return "drone"
        m = re.search(r'(?<![a-z0-9])x([45])(?=[_\W]|$)', name)
        if m:
            return "x"+m[1]
        if ext in (".insv",".insp",".360",".osv"):
            return "360"
        return "photo" if ext in PHOTOS else "video"
    if ext == ".bag":
        return "raven"
    if ext == ".ply":
        return "ply"
    if ext in (".csv",".xml",".ssrf",".json",".txt",".tsv",".xlsx"):
        with path.open("rb") as f:
            prefix = f.read(16384).decode("utf-8-sig","replace").lower()
        header = prefix.splitlines()[0] if prefix else ""
        if ("mnemo" in name or "mnemo" in prefix or
                (re.search("azimuth|bearing|heading",header) and "depth" in header and
                 re.search("distance|length",header) and "length_m" not in header)):
            return "mnemo"
        if "subsurface" in name or "<divelog" in prefix or ext == ".ssrf":
            return "subsurface"
        if "tag_id" in header and "family" in header or "apriltag" in name:
            return "tags"
        if "calib" in name or '"camera_info"' in prefix:
            return "calibration"
        if ("survey" in name or "shots" in name or
                all(s in header for s in ("from","to","length_m","bearing_deg"))):
            return "survey"
    return "unknown"


def timestamp(text):
    m = re.search(r'(?<!\d)(20\d\d)[-:]?(\d\d)[-:]?(\d\d)[_ T-](\d\d):?(\d\d):?(\d\d)', text)
    if m:
        try:
            return datetime(*map(int,m.groups())).isoformat()
        except ValueError:
            pass


def metadata(path):
    if path.suffix.lower() in MOVIES:
        _, raw = probe("ffprobe","-v","error","-protocol_whitelist","file",
                       "-show_entries","format=duration:format_tags=creation_time,model",
                       "-of","json",str(path))
        data = json.loads(raw)["format"]
        tags = data.get("tags",{})
        return timestamp(tags.get("creation_time","")), None, str(tags.get("model",""))
    from PIL import Image
    with Image.open(path) as image:
        exif = image.getexif()
        date = exif.get_ifd(34665).get(36867) if 34665 in exif else None
        gps = exif.get_ifd(34853) if 34853 in exif else {}
        return timestamp(str(date or exif.get(306,""))), bool(gps.get(2) and gps.get(4)), str(exif.get(272,""))


def entries(root, problems):
    def issue(e):
        problems.append(str(e))
    if not root.is_dir():
        problems.append(f"Folder unavailable: {root}")
        return
    for here, dirs, files in os.walk(root,onerror=issue,followlinks=False):
        for name in sorted(dirs+files):
            p = Path(here)/name
            try:
                s = p.lstat()
                if stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0) & SKIP:
                    problems.append(f"Skipped link or offline entry {p.relative_to(root)}")
                    if name in dirs:
                        dirs.remove(name)
                elif stat.S_ISREG(s.st_mode):
                    yield p,s
            except OSError as e:
                if name in dirs:
                    dirs.remove(name)
                issue(e)
        dirs.sort()


def inspect(project, samples=0, hash_photos=False):
    if not 0 <= samples <= 50:
        raise ValueError("Choose 0 to 50 metadata samples per folder")
    result = dict(task="inspect", version=__version__, created_utc=now(),
                  project=project["project"], project_sha256=project.get("sha256"),
                  sources=[], issues=[], samples=samples, hash_photos=hash_photos)
    if not project["sources"]:
        result["issues"].append("Add at least one source folder.")
    candidates = defaultdict(list)
    photos = defaultdict(list)
    for src in project["sources"]:
        root = Path(src["folder"])
        errors, warnings, dates = [], [], []
        conflicts = 0
        detected, effective = Counter(), Counter()
        total = n = sampled = gps = gps_checked = nphotos = movies = largest_bag = 0
        kind = src["kind"]
        for p,s in entries(root,errors):
            n += 1
            total += s.st_size
            ext = p.suffix.casefold()
            if not s.st_size:
                errors.append(f"Empty file {p.relative_to(root)}")
                continue
            try:
                guess = identify(p)
                if ext == ".bag":
                    largest_bag = max(largest_bag,s.st_size)
                    with p.open("rb") as stream:
                        if stream.read(13)!=b"#ROSBAG V2.0\n":
                            errors.append(f"Unrecognised ROS bag header in {p.name}")
                if ext in MOVIES | PHOTOS or ext==".bag":
                    candidates[p.name.casefold(),s.st_size].append(str(p))
                if ext in PHOTOS:
                    nphotos += 1
                    if hash_photos:
                        photos[s.st_size].append((p,s.st_mtime_ns))
                if ext in MOVIES:
                    movies += 1
                date = timestamp(p.stem)
                if ext in PHOTOS | MOVIES and sampled < samples:
                    sampled += 1
                    try:
                        stamp, gps_ok, model = metadata(p)
                        date = stamp or date
                        if gps_ok is not None:
                            gps_checked += 1
                            gps += int(gps_ok)
                        if "dji" in model.casefold():
                            guess = "drone"
                        elif "insta360" in model.casefold():
                            guess = next((v for v in ("x4","x5") if v in model.casefold()),"360")
                    except (OSError,ValueError,ImportError,KeyError,subprocess.SubprocessError,RuntimeError,
                            TypeError,AttributeError,SyntaxError) as e:
                        warnings.append(f"Metadata unavailable for {p.name}: {e}")
                if date and (ext in MOVIES | PHOTOS or ext==".bag"):
                    dates.append(date)
                detected[guess] += 1
                assigned = guess
                if ((kind in ("360","x4","x5","drone") and ext in MOVIES | PHOTOS) or
                        (kind=="video" and ext in MOVIES) or (kind=="photo" and ext in PHOTOS)):
                    assigned = kind
                elif kind in ("survey","mnemo","subsurface","tags","calibration") and ext in (
                        ".csv",".txt",".tsv",".xlsx",".ssrf",".xml",".json"):
                    assigned = kind
                effective[assigned] += 1
                if kind!="auto" and guess in ("x4","x5","drone") and assigned!=guess:
                    conflicts += 1
                    warnings.append(f"{p.name} suggests {KINDS[guess]}. Check the selected type.")
            except (OSError,ValueError) as e:
                errors.append(str(e))
        if not n and not errors:
            errors.append("No files in this folder")
        if kind!="auto" and not effective[kind]:
            errors.append(f"No matching {KINDS[kind]} files found")
        if not set(effective)-{"unknown"}:
            errors.append("No recognised inputs. Check the folder and its data type.")
        if effective["unknown"]:
            warnings.append(f"{effective['unknown']} unclassified files. Review before processing.")
        if effective["raven"] and not effective["calibration"]:
            warnings.append("Check the matching camera calibration and scanner trajectory for each restart.")
        if set(effective)&{"360","x4","x5","video","photo"} and src["medium"]=="unknown":
            warnings.append("Specify above water or underwater to select the geometry workflow.")
        if effective["360"]:
            warnings.append("Generic 360 files cannot distinguish X4 from X5. Confirm the recording device.")
        if (movies or effective["raven"]) and not dates:
            warnings.append("No capture times found. Confirm clock offsets before matching recordings.")
        if effective["drone"] and nphotos and not gps:
            warnings.append("No GPS tags confirmed. Check the original stills and ground control.")
        if len({d[:10] for d in dates})>1:
            warnings.append("Multiple capture dates. Check time zones and split sessions before alignment.")
        result["sources"].append(dict(src,files=n,bytes=total,photos=nphotos,videos=movies,
            largest_bag=largest_bag,observed=dict(detected),types=dict(effective),
            first=min(dates,default=None),last=max(dates,default=None),times=len(dates),
            samples=sampled,gps_photos=gps,gps_checked=gps_checked,
            conflicts=conflicts,errors=errors,warnings=warnings))
    confirmed = defaultdict(list)
    for size,group in photos.items():
        if len(group)<2:
            continue
        for p,mtime in group:
            try:
                with p.open("rb") as f:
                    digest=hashlib.file_digest(f,"sha256").hexdigest()
                s=p.stat()
                if (size,mtime)!=(s.st_size,s.st_mtime_ns):
                    raise ValueError(f"File changed during inspection: {p}")
                confirmed[digest].append(str(p))
            except (OSError,ValueError) as e:
                result["issues"].append(str(e))
    result["possible_duplicates"]=[v for v in candidates.values() if len(v)>1]
    result["duplicate_photos"]=[v for v in confirmed.values() if len(v)>1]
    scans=[r for r in result["sources"] if "raven" in r["types"] and r["first"]]
    for row in result["sources"]:
        if scans and row["first"] and set(row["types"])&{"x4","x5","360"} and row["medium"]!="wet":
            if not any(row["first"][:10]<=r["last"][:10] and row["last"][:10]>=r["first"][:10] for r in scans):
                row["warnings"].append("Camera and Raven capture dates differ. Check clock settings.")
    result["complete"]=not result["issues"] and not any(r["errors"] for r in result["sources"])
    return result
