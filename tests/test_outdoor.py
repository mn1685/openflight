"""Reference cases evaluated independently in Wolfram Language."""

import json
import math
from dataclasses import replace
from datetime import datetime

import pytest

from openflight.ballistics import LaunchConditions, resolve_launch, simulate
from openflight.camera.club_delivery import ApproachPairEstimate, impact_trace
from openflight.launch_monitor import Shot
from openflight.outdoor import Site, flight_report, impact_axis, read_site
from openflight.session_logger import SessionLogger


@pytest.mark.parametrize(
    "inputs,rho,wind,grade,truth",
    [
        ((134, 18.2, 7894, 0), 1.225, (0, 0), 0, (6.8869504, 180.03135, 0)),
        ((165, 11, 2700, 10), 1.15, (-3, 4), 0.02, (6.5897073, 264.32046, 33.25946)),
        ((125, 15, 0, 0), 0, (0, 0), 0, (2.9485848, 174.05090, 0)),
    ],
)
def test_reference_and_convergence(inputs, rho, wind, grade, truth):
    speed, loft, rpm, tilt = inputs
    launch = LaunchConditions(speed, loft, 0, rpm, tilt, "measured")
    for dt in (0.002, 0.001):
        result = simulate(launch, rho, dt, wind=wind, grade=grade)
        assert (result.flight_time_s, result.carry_yards, result.lateral_yards) == pytest.approx(
            truth, abs=0.0001
        )
        assert result.points[-1].z == pytest.approx(grade * result.carry_yards, abs=1e-8)


def test_rotation_mirror_and_grade():
    launch = LaunchConditions(145, 14, 0, 3200, 8, "measured")
    right = simulate(launch, wind=(0, 4))
    left = simulate(replace(launch, spin_axis_deg=-8), wind=(0, -4))
    assert left.lateral_yards == pytest.approx(-right.lateral_yards)
    straight = simulate(replace(launch, launch_angle_h=9, spin_axis_deg=0))
    assert straight.lateral_yards / straight.carry_yards == pytest.approx(math.tan(math.radians(9)))
    assert simulate(launch, grade=-0.03).points[-1].z < 0
    with pytest.raises(ValueError):
        simulate(launch, dt=0)


def test_weather(monkeypatch):
    monkeypatch.setenv("OPENFLIGHT_SITE", '{"humidity_pct":90,"tail_mph":5}')
    assert read_site().parameters()["air_density"] < Site().parameters()["air_density"]
    assert read_site().parameters()["wind"] == pytest.approx((2.2352, 0))
    with pytest.raises(ValueError):
        Site(temperature_c=float("nan"))


def test_camera_iwr_trace_and_dropout():
    pair = ApproachPairEstimate(-2.862405, -4.283822, 1, 1, 7)
    times = {-3: -10, -2: -7, -1: -4, 0: -1, 1: 2}
    pairs = {key: pair for key in [(-3, -1), (-2, 1), (-1, 0), (-2, 0)]}
    trace = impact_trace(pairs, times, math.sqrt(1613) / 0.44704)
    assert trace["samples"][0][:4] == pytest.approx([-10, -400, 20, 30], abs=0.01)
    assert trace["samples"][-1][4] <= 0.4
    assert trace["frame_checks"] >= 2
    assert trace["path_deg"] == -2.86
    assert trace["attack_deg"] == -4.28
    pairs[(-2, 1)] = replace(pair, speed_ratio_ops=1.9)
    assert impact_trace(pairs, times, 90) is None


def test_axis_requires_reliable_geometry():
    shot = Shot(
        125,
        datetime.now(),
        launch_angle_horizontal=2,
        launch_angle_vertical=18,
        launch_angle_horizontal_source="camera_assisted_experimental",
        launch_angle_vertical_source="radar",
        launch_angle_horizontal_confidence=0.8,
        launch_angle_vertical_confidence=0.8,
        experimental_club_path_status="accepted",
        club_trace={"source": "OV9281 + IWR + OPS fit"},
        experimental_fused_club_path_deg=-1,
        experimental_fused_attack_angle_deg=-4,
        experimental_fused_attack_angle_confidence="high",
        experimental_fused_club_path_confidence="high",
    )
    assert impact_axis(shot) == pytest.approx(7.55883199745)
    assert impact_axis(replace(shot, experimental_fused_club_path_confidence="low")) is None


def test_shot_round_trip(tmp_path):
    shot = Shot(
        134,
        datetime.now(),
        shot_number=7,
        launch_angle_vertical=18.2,
        spin_rpm=7894,
        spin_source="calculated",
        spin_confidence=0.8,
    )
    launch = resolve_launch(shot)
    assert launch.spin_source == "calculated"
    shot.outdoor = flight_report(shot, launch, simulate(launch), None, "assumed zero")
    shot.carry_spin_adjusted = simulate(launch).carry_yards
    assert shot.estimated_carry_yards == shot.carry_spin_adjusted
    log = SessionLogger(log_dir=tmp_path, enabled=True)
    log.start_session(mode="rolling-buffer", trigger_type="sound")
    log.log_shot(shot)
    entry = json.loads(log.session_path.read_text().splitlines()[-1])
    log.end_session()
    assert entry["capture_id"].endswith("/7")
    assert entry["outdoor"] == shot.to_dict()["outdoor"]
    replay = simulate(LaunchConditions(**entry["outdoor"]["launch"]))
    assert replay.carry_yards == pytest.approx(entry["outdoor"]["xyz_yd"][-1][0], abs=0.001)


def test_local_archive_and_pair_scores(tmp_path):
    import runpy
    import zipfile
    from pathlib import Path

    tool = runpy.run_path(str(Path(__file__).parents[1] / "scripts/analysis/outdoor_session.py"))
    log = tmp_path / "session.jsonl"
    dump = tmp_path / "iwr.l3dump"
    dump.write_bytes(b"raw")
    entries = [
        dict(
            type="shot_detected",
            shot_number=1,
            club="8i",
            ball_speed_mph=130,
            launch_angle_horizontal_source="estimated",
            launch_angle_horizontal=0,
        ),
        dict(type="iwr6843_capture", shot_number=1, capture_path=str(dump)),
        dict(type="camera_capture", shot_number=1, capture_path=None),
    ]
    log.write_text("".join(json.dumps(row) + "\n" for row in entries))
    output = tmp_path / "archive.zip"
    with pytest.raises(ValueError, match="budget"):
        tool["bundle"](log, output, 0)
    assert tool["bundle"](log, output, 1)["missing"] == [[1, "camera_capture"]]
    with zipfile.ZipFile(output) as zipped:
        assert zipped.read("iwr.l3dump") == dump.read_bytes()
        assert zipped.read(log.name) == log.read_bytes()
    ref = tmp_path / "reference.csv"
    ref.write_text("capture_id,club,ball_speed_mph,launch_angle_horizontal\n1,8i,128,2\n")
    scores = tool["compare"](log, ref)["scores"]
    assert len(scores) == 1 and scores[0]["bias"] == 2
    ref.write_text(ref.read_text() + "1,8i,120,2\n")
    with pytest.raises(ValueError, match="Duplicate"):
        tool["compare"](log, ref)
    log.write_text(json.dumps(dict(type="iwr6843_capture", capture_path="../other.l3dump")))
    with pytest.raises(ValueError, match="outside"):
        tool["bundle"](log, tmp_path / "other.zip", 1)


def test_radar_approach_stops_at_last_sample():
    from types import SimpleNamespace

    from openflight.outdoor import radar_approach

    evidence = SimpleNamespace(
        impact_t_s=0.04,
        track=SimpleNamespace(t_first=0.02, t_last=0.037),
        geometry=SimpleNamespace(frame_period_s=0.003),
    )
    result = SimpleNamespace(
        accepted=True,
        path_deg=-2,
        range_rate_ms=40,
        attack_angle_status="candidate_available",
        candidate_attack_angle_deg=-4,
        attack_pre_frames=6,
        attack_fit_rms_m=0.01,
        confidence=0.8,
    )
    trace = radar_approach(result, evidence)
    t, x, y, z, q = trace["samples"][-1]
    assert (t, x) == (-3, -120) and y > 0 and z > 0 and 0 < q < 1
    result.attack_angle_status = "candidate_noisy_fit"
    assert radar_approach(result, evidence) is None


def test_unreliable_angle_cannot_promote_calculated_spin():
    from openflight.server import _apply_calculated_spin

    shot = Shot(
        130,
        datetime.now(),
        launch_angle_vertical=20,
        launch_angle_vertical_source="radar",
        launch_angle_vertical_confidence=0.55,
        spin_rpm=4000,
    )
    assert _apply_calculated_spin(shot)
    assert shot.spin_rpm_measured == 4000
    assert shot.spin_confidence == 0.55
    assert resolve_launch(shot).spin_source == "club_typical"
    assert resolve_launch(replace(shot, launch_angle_horizontal=float("nan"))) is None


def test_incomplete_flight_is_not_a_landing(monkeypatch):
    from openflight import ballistics

    monkeypatch.setattr(ballistics, "MAX_FLIGHT_SECONDS", 0.1)
    launch = LaunchConditions(135, 17, 0, 6400, 0, "measured")
    result = simulate(launch)
    assert not result.landed


def test_pair_comparison_holds_weather_constant(tmp_path):
    import runpy
    from pathlib import Path

    compare = runpy.run_path(
        str(Path(__file__).parents[1] / "scripts/analysis/outdoor_session.py")
    )["compare"]
    log = tmp_path / "session.jsonl"
    shot = Shot(
        135,
        datetime.now(),
        launch_angle_vertical=17,
        launch_angle_horizontal=0.4,
        spin_rpm=6400,
        spin_axis_deg=8,
        spin_confidence=0.8,
    )
    launch = resolve_launch(shot)
    site = Site(right_mph=12, grade_pct=-2)
    shot.outdoor = flight_report(
        shot, launch, simulate(launch, **site.parameters()), site, "path estimate"
    )
    log.write_text(
        json.dumps({**shot.to_dict(), "type": "shot_detected", "club": "8i", "capture_id": "x/1"})
    )
    ref = tmp_path / "ref.csv"
    ref.write_text(
        "capture_id,club,ball_speed_mph,launch_angle_vertical,launch_angle_horizontal,spin_rpm,axis_deg\nx/1,8i,135,17,0.4,6400,8\n,8i,121,16,0.1,6500,1\n"
    )
    result = compare(log, ref)
    assert result["coverage"]["8i"]["reference"] == 2 and result["paired"] == 1
    assert next(row for row in result["scores"] if row["metric"] == "separation_yd")["mae"] == 0


def test_contact_frame_gap(monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from openflight.camera import club_delivery as club

    frames = np.full((30, 32, 32), 160, dtype=np.uint8)
    times = np.arange(30) * 3333333
    times[21:] += 3333333
    monkeypatch.setattr(club, "_detect_impact_index", lambda *a, **k: 20)
    result = club.estimate_chained_delivery(
        frames,
        times,
        trigger_index=20,
        range_evidence=None,
        geometry=None,
        ops_club_speed_mph=80,
        reference_ball=SimpleNamespace(x=16, y=16),
    )
    assert result.status == "rejected_impact_frame_gap"
