"""Turn a read-only inspection into a reviewable plan. Never execute a stage."""
from .doctor import CORE
from .project import KINDS, MEDIA

GIB = 2**30


def plan(project, inspection, system):
    rows = inspection["sources"]
    kinds = set().union(*(r["types"] for r in rows))
    images = [r for r in rows if set(r["types"]) & {"x4","x5","360","photo","video"}]
    wet = any(r["medium"]=="wet" for r in images)
    dry = any(r["medium"]=="dry" for r in images)
    has_scan = "raven" in kinds
    minimum = project["min_improvement_pct"]
    required = set(CORE)
    steps = ["Verify a separate backup and hash inventory. Group inputs by visit, device, lens and medium."]
    holds = list(system["issues"])
    if any(r["conflicts"] for r in rows):
        holds.append("Confirm the camera selections that conflict with file or metadata clues.")
    if not inspection["complete"]:
        holds.append("Resolve input errors before processing. See the folder inspection.")
    if inspection["duplicate_photos"] or inspection["possible_duplicates"]:
        steps.append("Resolve repeated image identities before selecting camera views. Retain the originals.")
    if any(r["medium"]=="unknown" for r in images):
        holds.append("Choose above water or underwater for each unassigned photo or video folder.")
    if any(r["medium"]=="wet" and set(r["types"]) & {"raven","drone"} for r in rows):
        holds.append("Separate dry Raven or drone inputs from underwater captures.")
    if kinds & {"survey","mnemo","subsurface","tags"}:
        if kinds & {"survey","mnemo"}:
            steps.append("Check station identities, metres, north and depth datum. Convert to shot CSV, adjust loops and withhold independent spans.")
        if "tags" in kinds:
            steps.append("Check tag family, measured dimensions, placement and recovery. Use only stable targets for scale.")
            if images or "drone" in kinds:
                required.add("OpenCV")
        if "subsurface" in kinds:
            steps.append("Review dive times, time zones and depth corrections. Align the dive profile separately to each recording.")
    if has_scan:
        required.update(("LZ4","SciPy"))
        steps.append("Audit Raven tracking per restart in both directions. Establish dry geometry from laser returns and trajectory. Preserve unmeasured openings.")
        if "calibration" in kinds:
            required.add("OpenCV")
            steps.append("Validate onboard camera timestamps and calibration against each scan before colour projection.")
        else:
            steps.append("Locate matching camera calibration before colouring the Raven surfaces.")
    if "drone" in kinds:
        required.add("COLMAP")
        steps.append("Separate drone stills from panoramas. Check GPS and lens metadata, then verify exterior registration with withheld landmarks.")
    if any(r["videos"] for r in rows):
        required.update(("FFmpeg","FFprobe"))
        steps.append("Inspect streams and frame times. Calibrate each lens or use reviewed perspective exports. Check all frames of confirmed time-lapses.")
    if dry:
        if has_scan:
            steps.append("Synchronise each camera start independently with Raven. Check shared rocks and use dry photos for detail and colour against the fixed scan.")
        else:
            steps.append("Keep dry imagery for reference and detail. Obtain a controlled laser or surveyed reference before accepting dry geometry.")
    if wet:
        # The guided sparse path uses COLMAP's executable and our binary reader.
        required.add("COLMAP")
        steps.append("Use a small calibrated underwater photo pilot. Check fixed rocks from both passes, scale, held-out depth and loop closure before dense processing.")
        steps.append("Check GPU support and measure pilot storage. Reconstruct overlapping sections and compare seams against withheld views.")
        if not kinds & {"mnemo","survey","tags"}:
            steps.append("Provide measured scale and independent control. Keep the camera model unscaled until verified.")
        if dry or has_scan or "drone" in kinds:
            steps.append("Keep dry and underwater models separate until an independent waterline tie and heading check agree.")
    if "ply" in kinds:
        steps.append("Check PLY units, axes and independent controls. Keep measured gaps visible.")
    missing = [n for n in sorted(required) if not system["checks"][n]["ok"]]
    if missing:
        holds.append("Resolve missing or incompatible tools for the proposed stages: "+", ".join(missing))
    if images or has_scan or "drone" in kinds:
        steps.append(f"Reject failed fits. Stop after no gain, complete coverage or less than {minimum:g}% relative improvement on fixed checks.")
    steps.append("Export a review model and plan with supported cross-sections. Check scale bars, openings and sensitive information before sharing.")
    bag = max((r["largest_bag"] for r in rows), default=0)
    pilot = min(100, sum(r["photos"] for r in images if r["medium"]=="wet"))
    estimates = {}
    if bag:
        estimates["One Raven review (largest bag × 5 plus 1 GiB)"] = 5*bag+GIB
    if wet:
        count = pilot if pilot >= 5 else 24
        estimates[f"Underwater dense trial ({count} views at 960 px, 32 bytes/pixel plus 512 MiB)"] = count*960**2*32+GIB//2
        if 0<pilot<5 and not any(r["videos"] for r in images if r["medium"]=="wet"):
            holds.append("Select at least five overlapping underwater photos for the pilot.")
    for role,drive in system["storage"].items():
        if estimates and drive["free_bytes"] < max(estimates.values()):
            holds.append(f"Check {role} space before attempting the largest pilot.")
    return dict(inspection, task="plan", software=system, required=sorted(required), blockers=holds,
                steps=steps, min_improvement_pct=minimum, pilot_bytes=estimates)


def describe(report):
    lines=[]
    if report["task"]=="plan":
        lines.append("Review before processing" if report["blockers"] else "Plan ready for review")
        lines.extend(f"• {v}" for v in report["blockers"])
        lines.extend(["","Recommended sequence",""])
        lines.extend(f"{n}. {step}" for n,step in enumerate(report["steps"],1))
        lines.extend(["","Software for these stages",", ".join(report["required"]), "", "Storage"])
        for label, size in report["pilot_bytes"].items():
            lines.append(f"{size/GIB:.2f} GiB   {label}")
        for key, info in report["software"]["storage"].items():
            lines.append(f"{key}   {info['free_bytes']/GIB:.1f} GiB free")
        lines.extend(["Estimates cover single pilots only. Allow separately for retained outputs,",
                      "extracted frames, other jobs and the free space reserve. Shared drives count once.",""])
    lines += ["Folder inspection", *report["issues"]]
    for n,r in enumerate(report["sources"],1):
        lines += ["", f"{n}. {KINDS[r['kind']]}   /   {MEDIA[r['medium']]}   /   {r['files']:,} files   /   {r['bytes']/2**20:,.2f} MiB",
                  r["folder"], "Detected    "+", ".join(f"{KINDS.get(k,'Other')} ({v})" for k,v in r["observed"].items())]
        if r["times"]:
            lines.append(f"Capture time clues    {r['first']}  to  {r['last']}    ({r['times']} files)")
        if r["samples"]:
            lines.append(f"Sampled {r['samples']} files. GPS tags in {r['gps_photos']} of {r['gps_checked']} checked photos.")
        for title in ("errors","warnings"):
            items = r[title]
            lines += [f"{title.upper()}   {v}" for v in items[:8]]
            if len(items)>8:
                lines.append(f"See JSON for {len(items)-8} more.")
    for key,label in [("possible_duplicates","Same filename and size"),("duplicate_photos","SHA-256 identical photos")]:
        groups=report[key]
        if groups:
            lines.extend(["",f"{label}   {len(groups)} groups"])
            lines.extend("  /  ".join(g) for g in groups[:6])
    return "\n".join(lines)
