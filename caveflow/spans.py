"""Check measured spans against a frozen frame and identify shared endpoints."""
import csv
import math
from collections import defaultdict

from .survey import number, rows


def bearing(delta):
    """Clockwise from +Y in degrees, undefined for vertical lines."""
    x, y, _ = delta
    if math.hypot(x, y) < 1e-9:
        return None
    return math.degrees(math.atan2(x, y)) % 360


def evaluate(positions, observations, limit, angle_limit=None):
    """Compare without fitting. Input positions are (xyz, physical group) pairs."""
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError("Supply a positive distance limit in metres")
    if angle_limit is not None and not 0 < angle_limit <= 180:
        raise ValueError("Bearing limit must be in (0,180]")
    output = []
    seen = set()
    for obs in observations:
        start, end = obs["from"], obs["to"]
        if start not in positions or end not in positions or start == end:
            raise ValueError(f"Missing or identical endpoints {start!r}, {end!r}")
        key = frozenset([start, end])
        if key in seen:
            raise ValueError(f"Repeated span {start} to {end}. Compare repeats in separate runs.")
        seen.add(key)
        a, group_a = positions[start]
        b, group_b = positions[end]
        d = tuple(number(y) - number(x) for x, y in zip(a, b, strict=True))
        length = math.hypot(*d)
        target = number(obs["length_m"])
        if len(d) != 3 or not math.isfinite(length) or target <= 0 or not group_a or not group_b:
            raise ValueError("Check coordinates, positive reference length and group IDs")
        diff = length - target
        problems = []
        if abs(diff) > limit or length == 0:
            problems.append("length")
        measured = obs.get("bearing_deg", "")
        az = bearing(d)
        error = None
        if measured != "":
            measured = number(measured)
            if not 0 <= measured < 360 or angle_limit is None:
                raise ValueError("Bearings require values in [0,360) and --angle-limit")
            if az is None:
                problems.append("undefined bearing")
            else:
                error = (az - measured + 180) % 360 - 180
                if abs(error) > angle_limit:
                    problems.append("bearing")
        output.append(dict(start=start, end=end, start_group=group_a, end_group=group_b,
                           measured_m=target, model_m=length, delta_m=diff,
                           measured_deg=measured, model_deg=az, delta_deg=error,
                           review=", ".join(problems)))
    if not output:
        raise ValueError("No spans to check")
    return output


def influence(results):
    """Drop all comparisons touching a group, without changing any positions."""
    by_group = defaultdict(list)
    for i, row in enumerate(results):
        for key in {row["start_group"], row["end_group"]}:
            by_group[key].append(i)
    ranked = sorted(range(len(results)), key=lambda i: -abs(results[i]["delta_m"]))
    reviews = sum(bool(row["review"]) for row in results)
    records = []
    for group, indices in sorted(by_group.items()):
        removed = set(indices)
        worst = next((abs(results[i]["delta_m"]) for i in ranked if i not in removed), None)
        flags = sum(bool(results[i]["review"]) for i in indices)
        records.append(dict(group=group, spans_removed=len(indices), flagged_removed=flags,
                            spans_left=len(results)-len(indices), flagged_left=reviews-flags,
                            max_abs_m_left=worst))
    return sorted(records, key=lambda r: -r["flagged_removed"])


def save_table(path, table):
    with path.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)


def check(stations, checks, limit, angle_limit, north):
    positions = {}
    for row in rows(stations, ["station", "x_m", "y_m", "z_m"], ["group"]):
        name = row["station"]
        group = row.get("group", name)
        if not name or name in positions or not group:
            raise ValueError("Station IDs must be distinct. Station and group IDs must be non-empty.")
        positions[name] = ([number(row[k]) for k in ("x_m", "y_m", "z_m")], group)
    obs = list(rows(checks, ["from", "to", "length_m"], ["bearing_deg"]))
    if any(r.get("bearing_deg") for r in obs) and north is None:
        raise ValueError("Declare the common --north for measured bearings")
    result = evaluate(positions, obs, limit, angle_limit)
    groups = influence(result)
    flagged = sum(bool(r["review"]) for r in result)
    info = dict(status="REVIEW" if flagged else "WITHIN LIMITS", spans=len(result),
                groups=len(groups), flagged=flagged,
                bearings_supplied=sum(r["measured_deg"] != "" for r in result),
                bearings_compared=sum(r["delta_deg"] is not None for r in result),
                worst_abs_m=max(abs(r["delta_m"]) for r in result),
                scope="Fixed coordinates. Omitting groups is diagnostic only. No fit or survey grade.")
    return result, groups, info
