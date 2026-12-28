"""Local-only export and paired launch comparison for completed sessions."""

import argparse
import csv
import json
import math
import statistics
import zipfile
from pathlib import Path


def records(log):
    """Stream the JSONL without keeping all raw IQ arrays in memory."""
    with log.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def bundle(log, output, limit_mib):
    """Preserve original log and associated files below its directory only."""
    root = log.resolve().parent
    files = {log.resolve()}
    missing = []
    for event in records(log):
        kind = event.get("type")
        if kind not in ("camera_capture", "iwr6843_capture"):
            continue
        ref = event.get("capture_path")
        if not ref:
            missing.append([event.get("shot_number"), kind])
            continue
        path = (root / ref).resolve()
        if kind == "camera_capture":
            targets = [path / "frames.npz", path / "metadata.json"]
        elif path.suffix == ".l3dump":
            targets = [path]
        else:
            raise ValueError("Unexpected IWR filename")
        for target in targets:
            target = target.resolve()
            if not target.is_relative_to(root):
                raise ValueError("Capture outside session root")
            if target.is_file():
                files.add(target)
            else:
                missing.append([event.get("shot_number"), target.name])
    size = sum(p.stat().st_size for p in files)
    if size > limit_mib * 1024**2:
        raise ValueError(f"Export needs {size} uncompressed bytes, above budget")
    info = {"source_bytes": size, "files": len(files), "missing": missing}
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
        for path in sorted(files):
            archive.write(path, path.relative_to(root))
        archive.writestr("manifest.json", json.dumps(info))
    return info


def observed(event):
    """Keep solver assumptions separate from instrument comparisons."""
    report = event.get("outdoor") or {}
    launch = report.get("launch", {})
    trace = event.get("club_trace") or {}
    values = {
        "ball_speed_mph": event.get("ball_speed_mph"),
        "club_speed_mph": event.get("club_speed_mph"),
        "path_deg": trace.get("path_deg"),
        "attack_deg": trace.get("attack_deg"),
    }
    for direction in ("horizontal", "vertical"):
        key = f"launch_angle_{direction}"
        if event.get(key + "_source") not in (None, "estimated", "unknown"):
            values[key] = event.get(key)
    if launch.get("spin_source") in ("measured", "calculated"):
        values["spin_rpm"] = launch["spin_rpm"]
        if report.get("axis_source") in ("experimental impact plane", "path estimate"):
            values["axis_deg"] = launch["spin_axis_deg"]
            values["backspin_rpm"] = launch["spin_rpm"] * math.cos(math.radians(values["axis_deg"]))
    return values


def landing_difference(event, row):
    """Replay both launches with identical air and ground to isolate launch errors."""
    from openflight.ballistics import LaunchConditions, simulate
    from openflight.outdoor import Site

    report = event.get("outdoor")
    fields = (
        "ball_speed_mph",
        "launch_angle_vertical",
        "launch_angle_horizontal",
        "spin_rpm",
        "axis_deg",
    )
    if not report or not all(row.get(k) for k in fields):
        return {}
    params = Site(**report["site"]).parameters() if report.get("site") else {}
    baseline = simulate(LaunchConditions(*(float(row[k]) for k in fields), "measured"), **params)
    local = simulate(LaunchConditions(**report["launch"]), **params)
    if not baseline.landed or not local.landed:
        return {}
    dx = local.carry_yards - baseline.carry_yards
    dy = local.lateral_yards - baseline.lateral_yards
    return {"forward_yd": dx, "right_yd": dy, "separation_yd": math.hypot(dx, dy)}


def compare(log, reference):
    """Score only explicitly matched IDs. Positive error means OpenFlight is higher."""
    shots = {}
    for event in records(log):
        if event.get("type") == "shot_detected":
            key = event.get("capture_id") or str(event["shot_number"])
            if key in shots:
                raise ValueError("Ambiguous session ID")
            shots[key] = event
    seen = set()
    groups = {}
    totals = {}
    with reference.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["capture_id"]
            club = row["club"]
            counts = totals.setdefault(club, {"reference": 0, "paired": 0, "speed_and_angles": 0})
            counts["reference"] += 1
            if not key:
                continue
            if key in seen or key not in shots:
                raise ValueError(f"Duplicate or unknown ID {key}")
            seen.add(key)
            event = shots[key]
            values = observed(event)
            if event["club"] != club:
                raise ValueError(f"Club mismatch at {key}")
            counts["paired"] += 1
            if all(
                values.get(k) is not None
                for k in ("ball_speed_mph", "launch_angle_horizontal", "launch_angle_vertical")
            ):
                counts["speed_and_angles"] += 1
            report = event.get("outdoor") or {}
            spin = report.get("launch", {}).get("spin_source", "unknown")
            trace = (event.get("club_trace") or {}).get("source", "unknown")
            for metric, error in landing_difference(event, row).items():
                groups.setdefault((club, metric, "modeled"), []).append(error)
            for metric, value in values.items():
                if value is None or not row.get(metric):
                    continue
                error = value - float(row[metric])
                if not math.isfinite(error):
                    raise ValueError(f"Invalid value at {key}")
                source = {
                    "spin_rpm": spin,
                    "backspin_rpm": spin,
                    "axis_deg": report.get("axis_source"),
                    "path_deg": trace,
                    "attack_deg": trace,
                }.get(metric, event.get(metric + "_source")) or "OPS"
                groups.setdefault((club, metric, source), []).append(error)
    results = []
    for (club, metric, source), errors in sorted(groups.items()):
        results.append(
            dict(
                club=club,
                metric=metric,
                source=source,
                worst_abs=max(map(abs, errors)),
                n=len(errors),
                bias=statistics.mean(errors),
                mae=statistics.mean(map(abs, errors)),
                median_abs=statistics.median(map(abs, errors)),
            )
        )
    return {"shots": len(shots), "paired": len(seen), "coverage": totals, "scores": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--archive", type=Path)
    action.add_argument("--reference", type=Path)
    parser.add_argument("--limit-mib", type=int, default=2048)
    args = parser.parse_args()
    if args.archive:
        result = bundle(args.session, args.archive, args.limit_mib)
    else:
        result = compare(args.session, args.reference)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
