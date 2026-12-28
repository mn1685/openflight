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


def compare(log, reference):
    """Score only explicitly matched IDs. Positive error means OpenFlight is higher."""
    shots = {}
    for event in records(log):
        if event.get("type") == "shot_detected":
            key = event.get("capture_id") or str(event["shot_number"])
            if key in shots:
                raise ValueError("Ambiguous session ID")
            shots[key] = (event["club"], observed(event))
    seen = set()
    groups = {}
    with reference.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["capture_id"]
            if key in seen or key not in shots:
                raise ValueError(f"Duplicate or unknown ID {key}")
            seen.add(key)
            club, values = shots[key]
            if row["club"] != club:
                raise ValueError(f"Club mismatch at {key}")
            for metric, value in values.items():
                if value is None or not row.get(metric):
                    continue
                error = value - float(row[metric])
                if not math.isfinite(error):
                    raise ValueError(f"Invalid value at {key}")
                groups.setdefault((club, metric), []).append(error)
    results = []
    for (club, metric), errors in sorted(groups.items()):
        results.append(
            dict(
                club=club,
                metric=metric,
                n=len(errors),
                bias=statistics.mean(errors),
                mae=statistics.mean(map(abs, errors)),
                median_abs=statistics.median(map(abs, errors)),
            )
        )
    return {"shots": len(shots), "paired": len(seen), "scores": results}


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
