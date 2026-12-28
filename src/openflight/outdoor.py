"""Standalone outdoor estimates. All reported distances use the target line."""

from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, replace

from .ballistics import MPH_TO_MPS, LaunchConditions, Trajectory, simulate
from .launch_monitor import Shot


@dataclass(frozen=True)
class Site:
    """Manual conditions, with station pressure (not sea-level corrected)."""

    tail_mph: float = 0
    right_mph: float = 0
    grade_pct: float = 0
    temperature_c: float = 15
    pressure_hpa: float = 1013.25
    humidity_pct: float = 0

    def __post_init__(self):
        for value, lo, hi in (
            (self.tail_mph, -100, 100),
            (self.right_mph, -100, 100),
            (self.grade_pct, -30, 30),
            (self.temperature_c, -40, 55),
            (self.pressure_hpa, 450, 1100),
            (self.humidity_pct, 0, 100),
        ):
            if type(value) not in (int, float) or not lo <= value <= hi:
                raise ValueError("Invalid outdoor weather or grade")

    def parameters(self):
        """Convert local weather and surface grade into SI solver arguments."""
        # Magnus saturation pressure in Pa, then ideal gas partial densities.
        temp = self.temperature_c
        vapor = 6.112 * self.humidity_pct * math.exp(17.62 * temp / (243.12 + temp))
        rho = ((100 * self.pressure_hpa - vapor) / 287.05 + vapor / 461.5) / (273.15 + temp)
        return {
            "air_density": rho,
            "wind": (self.tail_mph * MPH_TO_MPS, self.right_mph * MPH_TO_MPS),
            "grade": self.grade_pct / 100,
        }


def read_site():
    """Read the process configuration without requiring extra equipment."""
    values = json.loads(os.environ.get("OPENFLIGHT_SITE", "{}"))
    if not isinstance(values, dict):
        raise ValueError("OPENFLIGHT_SITE must be an object")
    return Site(**values) if values else None


def impact_axis(shot: Shot) -> float | None:
    """Centered strike hypothesis. Club velocity cross ball velocity sets the spin plane."""
    if shot.experimental_club_path_status != "accepted" or not shot.club_trace:
        return None
    if (
        shot.experimental_fused_attack_angle_confidence != "high"
        or shot.experimental_fused_club_path_confidence != "high"
        or shot.launch_angle_horizontal_source not in ("radar", "camera_assisted_experimental")
        or shot.launch_angle_vertical_source not in ("radar", "camera")
        or (shot.launch_angle_horizontal_confidence or 0) < 0.7
        or (shot.launch_angle_vertical_confidence or 0) < 0.7
    ):
        return None
    angles = (
        shot.launch_angle_horizontal,
        shot.launch_angle_vertical,
        shot.experimental_fused_club_path_deg,
        shot.experimental_fused_attack_angle_deg,
    )
    if any(a is None or not math.isfinite(a) for a in angles):
        return None
    heading, launch, path, attack = map(math.radians, angles)
    delta = heading - path
    # In the launch heading frame, -y is backspin and +z curves right.
    back = math.cos(attack) * math.cos(delta) * math.sin(launch) - math.sin(attack) * math.cos(
        launch
    )
    side = math.cos(attack) * math.sin(delta) * math.cos(launch)
    # Near parallel vectors make the inferred tilt ill-conditioned.
    if back < 0.08:
        return None
    axis = math.degrees(math.atan2(side, back))
    return axis if abs(axis) <= 45 else None


def flight_report(
    shot: Shot,
    launch: LaunchConditions,
    trajectory: Trajectory,
    site: Site | None,
    axis_source: str,
) -> dict:
    """Vary one launch parameter at a time, without claiming probability bounds."""
    params = site.parameters() if site else {}

    def range_test(**changes):
        test = simulate(replace(launch, **changes), dt=0.01, **params)
        return [round(test.carry_yards, 2), round(test.lateral_yards, 2)] if test.landed else None

    changes = [range_test(spin_axis_deg=launch.spin_axis_deg + d) for d in (-5, 5)]
    scenarios = {
        "Spin ±1,000 rpm (floor 0)": [
            range_test(spin_rpm=max(0, launch.spin_rpm + d)) for d in (-1000, 1000)
        ],
        "Speed ±2 mph": [
            range_test(ball_speed_mph=max(0, launch.ball_speed_mph + d)) for d in (-2, 2)
        ],
        "Elevation ±1°": [range_test(launch_angle_v=launch.launch_angle_v + d) for d in (-1, 1)],
        "Direction ±1°": [range_test(launch_angle_h=launch.launch_angle_h + d) for d in (-1, 1)],
    }
    return {
        "model": "outdoor-1",
        "sensitivity_yd": scenarios,
        "time_xyz_s": [round(p.t, 5) for p in trajectory.points],
        "launch": asdict(launch),
        "site": asdict(site) if site else None,
        "axis_source": axis_source,
        "horizontal_source": shot.launch_angle_horizontal_source
        or ("assumed zero" if shot.launch_angle_horizontal is None else "unknown"),
        "vertical_source": shot.launch_angle_vertical_source or "unknown",
        "axis_minus_plus_5_yards": changes,
        "time_s": round(trajectory.flight_time_s, 3),
        "landing_mph": round(trajectory.landing_speed_mph, 2),
        "descent_deg": round(trajectory.landing_angle_deg, 2),
        "apex_yd": round(trajectory.apex_yards, 2),
        "xyz_yd": [[round(p.x, 3), round(p.y, 3), round(p.z, 3)] for p in trajectory.points],
    }


def radar_approach(result, evidence):
    """Fit only the observed pre-contact interval, with no follow-through extrapolation."""
    if (
        not result.accepted
        or result.range_rate_ms is None
        or result.range_rate_ms <= 0
        or result.attack_angle_status != "candidate_available"
        or result.candidate_attack_angle_deg is None
        or evidence is None
    ):
        return None
    path = math.radians(result.path_deg)
    attack = math.radians(result.candidate_attack_angle_deg)
    contact = evidence.impact_t_s
    track = evidence.track
    start = max(
        track.t_first, contact - evidence.geometry.frame_period_s * result.attack_pre_frames
    )
    end = min(track.t_last, contact)
    if start >= end or result.attack_fit_rms_m is None:
        return None
    score = (result.confidence or 0) * max(0, 1 - result.attack_fit_rms_m / 0.08)
    times = [start, (start + end) / 2, end]
    samples = []
    for time_s in times:
        offset = (time_s - contact) * 1000
        # The radial range slope is a forward speed approximation near the tee.
        forward = result.range_rate_ms * offset
        samples.append(
            [
                round(offset, 3),
                round(forward, 2),
                round(forward * math.tan(path), 2),
                round(forward * math.tan(attack) / math.cos(path), 2),
                round(score, 2),
            ]
        )
    return {
        "source": "IWR approach fit",
        "samples": samples,
        "path_deg": result.path_deg,
        "attack_deg": result.candidate_attack_angle_deg,
    }
