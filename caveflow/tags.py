"""OE-001 through OE-010. Local observations, no automatic alignment."""
from collections import Counter
import csv
from datetime import date
import hashlib
from pathlib import Path
import re

import numpy as np

from .survey import number, rows

FAMILY = "tag36h11"
IDS = range(1, 11)
FIELDS = ("label","family","tag_id","plate_mm","nominal_black_mm","measured_width_mm",
          "measured_height_mm","uncertainty_mm","measured_on","notes")
LOG = ("deployment","label","placed_at","landmark","placement_photo","stability",
       "recovered_at","recovery_photo","notes")
# IDs 1..10, reference orientation, 8x8 pixels per marker (0 or 255).
SIGNATURE = "8dabeabef50140a11575008ea5608b0710afc02fe70148b38a853ab305919ef1"
PHOTOS = {".png",".jpg",".jpeg",".bmp",".tif",".tiff"}
MOVIES = {".mov",".mp4",".mkv",".avi",".insv",".m4v",".lrv"}


def configure(sub):
    p = sub.add_parser("tags", help="Print and detect OpenExploration AprilTags")
    tools = p.add_subparsers(dest="action", required=True)
    tri = tools.add_parser("triangulate", help="Review fixed plates in one sparse component")
    tri.add_argument("source", type=Path, help="Original sparse component PLY")
    tri.add_argument("output", type=Path)
    for field in ("photos","registry","log"):
        tri.add_argument("--"+field, type=Path, required=True)
    tri.add_argument("--deployment", required=True)
    tri.add_argument("--metric", action="store_true", help="Component already in metres")
    tri.add_argument("--component",type=Path,help="Separate models/0 camera folder for component 0")
    tools.add_parser("practice", help="Synthetic plate check").add_argument("output",type=Path)
    make = tools.add_parser("print", help="A4 labels, individual SVGs and blank registry")
    make.add_argument("output", type=Path)
    make.add_argument("--mount", choices=["corner","plain"], default="corner",
                      help="64 mm corner clearance design or plain 72 mm design")
    scan = tools.add_parser("detect", help="Read photos, a photo directory or a video")
    scan.add_argument("source", type=Path)
    scan.add_argument("output", type=Path)
    scan.add_argument("--registry", type=Path, required=True)
    scan.add_argument("--deployment", required=True, help="Unique ID for this fixed placement")
    scan.add_argument("--log",type=Path,help="Optional completed placement and recovery log")
    scan.add_argument("--stream", type=int, help="Zero-based video stream, default all")
    scan.add_argument("--stride", type=int, default=1, help="Read every Nth video frame")
    scan.add_argument("--min-side", type=number, default=40, help="Review shorter edges in pixels")
    audit = tools.add_parser("audit",help="Account for this deployment's temporary plates")
    audit.add_argument("source",type=Path)
    audit.add_argument("output",type=Path)
    audit.add_argument("--deployment",required=True)


def account(path,deployment):
    records = {}
    for r in rows(path,LOG):
        key = r["label"]
        if key in records or key not in set(map(label,IDS)):
            raise ValueError("Check log IDs and duplicates")
        if r["deployment"] != deployment:
            raise ValueError("Each log row must match the supplied deployment")
        state = r["stability"]
        if state not in ("unused","unknown","fixed","moved"):
            raise ValueError("Use unused, unknown, fixed or moved for stability")
        if state=="unused" and any(r[k] for k in LOG[2:5]+LOG[6:8]):
            raise ValueError("Unused plate has placement or recovery information")
        if state!="unused" and not (r["placed_at"] and r["landmark"]):
            raise ValueError("Record placement time and location for every deployed plate")
        records[key] = r
    if set(records) != set(map(label,IDS)):
        raise ValueError("Account for all ten plates, including unused ones")
    return dict(unused=[k for k,r in records.items() if r["stability"]=="unused"],
                outstanding=[k for k,r in records.items() if r["stability"]!="unused" and not r["recovered_at"]],
                fixed=[k for k,r in records.items() if r["stability"]=="fixed" and r["placement_photo"]],
                moved=[k for k,r in records.items() if r["stability"]=="moved"])


def label(k):
    return f"OE-{k:03d}"


def reference(cv):
    d = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_APRILTAG_36h11)
    raw = np.stack([cv.aruco.generateImageMarker(d,k,8) for k in IDS])
    for turns in range(4):
        oriented = np.rot90(raw, turns, axes=(1,2))
        if hashlib.sha256(oriented.tobytes()).hexdigest() == SIGNATURE:
            return d, turns, dict(zip(map(label,IDS), oriented))
    raise ValueError("Installed tag dictionary does not reproduce the reference patterns")


def registry(file):
    result = {}
    for r in rows(file, FIELDS):
        k = int(r["tag_id"])
        if (k not in IDS or k in result or r["label"] != label(k) or r["family"] != FAMILY
                or number(r["plate_mm"]) != 100 or number(r["nominal_black_mm"]) not in (64,72)):
            raise ValueError("Unexpected or duplicate plate, ID, family or design size")
        measurements = [r[f] for f in FIELDS[5:9]]
        if any(measurements):
            if not all(measurements):
                raise ValueError(f"Complete both dimensions, uncertainty and date for {label(k)}")
            w,h,u = map(number, measurements[:3])
            date.fromisoformat(measurements[3])
            if not (0 < u < min(w,h) and max(w,h) < 100):
                raise ValueError("Check black-square dimensions and uncertainty in mm")
            # Flag likely unit, plate-size or print errors. This is a review screen.
            side = number(r["nominal_black_mm"])
            state = "measured" if max(abs(w-side),abs(h-side),abs(w-h)) <= 1 else "check_print"
            result[k] = (state,w,h,u,side)
        else:
            result[k] = ("nominal_only","","","",number(r["nominal_black_mm"]))
    if set(result) != set(IDS):
        raise ValueError("Keep all ten registry rows, including unused plates")
    return result


def observations(detector, turns, gray, reg, min_side):
    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None:
        return []
    counts = Counter(ids.ravel().tolist())
    result = []
    for k, points in zip(ids.ravel().tolist(), corners):
        # Number corners clockwise from upper left with the printed label upright.
        p = np.roll(points.reshape(4,2).astype(float), -turns, axis=0)
        sides = np.linalg.norm(p-np.roll(p,1,axis=0), axis=1)
        status,w,h,u,nominal = reg.get(k, ("unregistered","","","",""))
        issues = []
        if k not in reg:
            issues.append("unknown_id")
        if counts[k] > 1:
            issues.append("duplicate_id")
        if sides.min() < min_side:
            issues.append("small")
        if status == "check_print":
            issues.append(status)
        if (np.min(p)<3 or max(p[:,0])>=gray.shape[1]-3 or max(p[:,1])>=gray.shape[0]-3):
            issues.append("edge")
        # Intersection of diagonals in the projected image.
        diag = np.cross(np.cross([*p[0],1.], [*p[2],1.]),
                        np.cross([*p[1],1.], [*p[3],1.]))
        if abs(diag[2]) < 1e-9:
            issues.append("degenerate")
            centre = ["",""]
        else:
            centre = (diag[:2]/diag[2]).tolist()
        result.append(dict(tag_id=k,label=label(k) if k in reg else "",calibration=status,
                           nominal_black_mm=nominal,
                           measured_width_mm=w,measured_height_mm=h,uncertainty_mm=u,
                           min_side_px=round(float(min(sides)),3),review="|".join(issues),
                           center_x=centre[0],center_y=centre[1],
                           **{f"c{i}_{ax}":p[i,j] for i in range(4) for j,ax in enumerate("xy")}))
    return result


def photo(cv, path):
    # Decode original stored pixels. EXIF orientation is deliberately ignored.
    data = np.fromfile(path, dtype=np.uint8)
    gray = cv.imdecode(data, cv.IMREAD_GRAYSCALE | cv.IMREAD_IGNORE_ORIENTATION)
    if gray is None:
        raise ValueError(f"Cannot decode {path.name}")
    return gray


def detect(cv, d, turns, args, out, meta):
    from .__main__ import sha, inventory
    src = args.source.resolve()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}",args.deployment):
        raise ValueError("Use a short deployment ID with letters, digits, dash, dot or underscore")
    if args.min_side <= 0 or args.stride < 1:
        raise ValueError("Require positive stride and minimum side")
    digest = sha(args.registry)
    reg = registry(args.registry)
    log = dict(fixed=[],unused=[],outstanding=[])
    if args.log:
        meta["log_sha256"] = sha(args.log)
        log = meta["account"] = account(args.log,args.deployment)
    movie = src.is_file() and src.suffix.lower() in MOVIES
    if not movie and (args.stream is not None or args.stride != 1):
        raise ValueError("Stream and stride apply only to video")
    if not src.is_dir() and not src.is_file():
        raise ValueError("Missing source")
    def hashes():
        return inventory(src) if src.is_dir() else {src.name:sha(src)}
    files = hashes()
    if not movie and any(Path(n).suffix.lower() not in PHOTOS for n in files):
        raise ValueError("Provide a photos-only directory, a single still or a supported video")
    params = cv.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
    detector = cv.aruco.ArucoDetector(d,params)
    out.mkdir(parents=True)
    fields = ["deployment","source","stream","frame","pts_s","width_px","height_px",
              "tag_id","label","use","calibration","nominal_black_mm","measured_width_mm","measured_height_mm",
              "uncertainty_mm","min_side_px","review","center_x","center_y",
              *(f"c{i}_{axis}" for i in range(4) for axis in "xy")]
    counts, clean, best = Counter(),Counter(),{}
    scanned = flagged = 0
    with (out/"detections.csv").open("x",encoding="utf8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        def accept(name,stream,frame,pts,gray):
            nonlocal scanned,flagged
            scanned += 1
            for r in observations(detector,turns,gray,reg,args.min_side):
                k = r["tag_id"]
                counts[k] += 1
                r["use"] = "identity_only"
                if r["label"] in log["unused"]:
                    r["review"] = (r["review"]+"|logged_unused").strip("|")
                if not r["review"] and r["label"] in log["fixed"]:
                    r["use"] = "scale_candidate" if r["calibration"]=="measured" else "tie_candidate"
                if r["review"]:
                    r["use"] = "review"
                entry = dict(deployment=args.deployment,source=name,stream=stream,frame=frame,
                             pts_s=pts,width_px=gray.shape[1],height_px=gray.shape[0],**r)
                writer.writerow(entry)
                if r["review"]:
                    flagged += 1
                else:
                    clean[k] += 1
                    if k not in best or entry["min_side_px"] > best[k]["min_side_px"]:
                        best[k] = entry
        if movie:
            from .tag_video import decode
            meta["video"] = decode(src,args.stream,args.stride,accept)
        else:
            for name in files:
                accept(name,"","","",photo(cv,src/name if src.is_dir() else src))
    if (hashes() != files or sha(args.registry) != digest
            or args.log and sha(args.log) != meta["log_sha256"]):
        raise ValueError("Input changed during detection. Discard this attempt.")
    with (out/"summary.csv").open("x",encoding="utf8",newline="") as f:
        fields = ["source","stream","frame","pts_s","min_side_px"]
        w = csv.writer(f)
        w.writerow(["label","calibration","detections","unflagged",*("largest_"+x for x in fields)])
        for k in IDS:
            w.writerow([label(k),reg[k][0],counts[k],clean[k],*(best.get(k,{}).get(x,"") for x in fields)])
    status = "OBSERVATIONS" if clean and not flagged and not log["outstanding"] else "REVIEW"
    meta.update(status=status,frames_scanned=scanned,detections=sum(counts.values()),
                flagged=flagged,images_or_video=files,registry_sha256=digest,
                scope="Image observations only. Check physical identity before fitting.")
    return 0 if status=="OBSERVATIONS" else 2


def run(args,out,meta):
    if args.action in ("triangulate","practice"):
        from .tag_tri import command
        return command(args,out,meta)
    if args.action=="audit":
        from .__main__ import sha
        digest = sha(args.source)
        log = account(args.source,args.deployment)
        if not args.deployment.strip() or sha(args.source)!=digest:
            raise ValueError("Check deployment and log file")
        out.mkdir(parents=True)
        outstanding = log["outstanding"]
        with (out/"recovery.csv").open("x",encoding="utf8",newline="") as f:
            w = csv.writer(f)
            w.writerow(["deployment","label","recovery_status"])
            for name in map(label,IDS):
                status = ("unused" if name in log["unused"] else
                          "outstanding" if name in outstanding else "logged_recovered")
                w.writerow([args.deployment,name,status])
        meta.update(account=log,log_sha256=digest,
                    status="OUTSTANDING "+", ".join(outstanding) if outstanding else "ACCOUNTED FOR IN LOG")
        return 2 if outstanding else 0
    try:
        import cv2 as cv
        if not hasattr(getattr(cv,"aruco",None),"ArucoDetector"):
            raise ImportError
    except ImportError as exc:
        raise ValueError('Install marker support with python -m pip install ".[tags]"') from exc
    try:
        d, turns, codes = reference(cv)
        meta.update(opencv=cv.__version__, family=FAMILY, signature=SIGNATURE,
                    reference_turns_ccw=turns, corner_order="TL TR BR BL, printed label below")
        if args.action == "print":
            from .tag_sheet import make
            out.mkdir(parents=True)
            corner = args.mount == "corner"
            side = 64 if corner else 72
            make(out, codes, corner)
            with (out/"deployment.csv").open("x",encoding="utf8",newline="") as f:
                w = csv.writer(f)
                w.writerow(LOG)
                for k in IDS:
                    w.writerow(["",label(k),"","","","unknown","","",""])
            with (out/"registry.csv").open("x",encoding="utf8",newline="") as f:
                w = csv.writer(f)
                w.writerow(FIELDS)
                for k in IDS:
                    w.writerow([label(k),FAMILY,k,100,side,"","","","",""])
            meta.update(status="PRINT MASTER",page="A4",label_mm=[80,90] if corner else [90,96],black_mm=side)
            return 0
        return detect(cv,d,turns,args,out,meta)
    except cv.error as exc:
        raise ValueError(str(exc)) from exc
