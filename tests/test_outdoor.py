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
