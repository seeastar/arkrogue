"""Run-profile policy and evidence. Launch intent is never a certificate."""

from hashlib import sha256
import math
import re

from .axis import ATTEMPT_ID, ATTEMPT_SCHEMA, DIGEST, MAX_FRAME, compare_attempts

SPEEDS = (1, 2, 4, 8)
RUN_EVIDENCE = "arkrogue-axis-execution-v1"


def profile(render_mode="visible", speed=1):
    if render_mode not in ("visible", "headless") or type(speed) is not int:
        raise ValueError("无效的作战轴运行档位")
    if speed not in SPEEDS:
        raise ValueError("速度档位须为 1、2、4 或 8")
    return {"render_mode": render_mode, "speed": speed}


def check_profile(request, actions):
    if request["render_mode"] == "visible":
        if request["speed"] != 1:
            return "visible_requires_standard_speed"
    elif request["speed"] > 2:
        return "uncalibrated_high_speed"
    elif any(a["phase"] != "queue" for a in actions):
        return "headless_ui_phase_not_supported"
    return None


def unity_display_args(request):
    if request is None or request["render_mode"] == "visible":
        return [
            "-screen-width",
            "1600",
            "-screen-height",
            "900",
            "-screen-fullscreen",
            "0",
        ]
    return ["-batchmode", "-nographics"]


def proof_gap(request, evidence):
    if not isinstance(evidence, dict) or evidence.get("schema") != RUN_EVIDENCE:
        return "runtime_profile_evidence_missing"
    if "gap" not in evidence or evidence["gap"] is not None:
        return "runtime_observation_gap"
    mode, speed = request["render_mode"], request["speed"]
    if check_profile(request, []):
        return "unsupported_profile"
    if (
        evidence.get("render_mode") != mode
        or type(evidence.get("speed")) is not int
        or evidence["speed"] != speed
        or evidence.get("batch_mode") is not (mode == "headless")
        or evidence.get("null_graphics") is not (mode == "headless")
        or evidence.get("window_present_last") is not (mode == "visible")
        or evidence.get("visible_window_last") is not (mode == "visible")
        or evidence.get("speed_level_last") != ("standard" if speed == 1 else "fast")
        or evidence.get("display_verified") is not True
        or evidence.get("speed_verified") is not True
    ):
        return "runtime_profile_mismatch"
    measurements = [
        evidence.get(k)
        for k in (
            "unity_scale_min",
            "unity_scale_max",
            "unity_fixed_dt",
            "observed_logic_dt",
        )
    ]
    if not all(
        type(v) in (int, float) and 0 <= v <= 3.402823466e38 for v in measurements
    ):
        return "runtime_speed_measurement_missing"
    low, high, fixed, observed = measurements
    if low > high or min(fixed, observed) <= 0 or (speed == 1 and high != 1):
        return "runtime_speed_measurement_mismatch"
    first, last, count, terminal = (
        evidence.get(k)
        for k in ("first_frame", "last_frame", "logic_frames", "terminal_frame")
    )
    if (
        not all(type(v) is int for v in (first, last, count, terminal))
        or first != 0
        or not 0 < last <= MAX_FRAME
        or count != last
        or last != terminal
        or not isinstance(evidence.get("clock_trace"), str)
        or not re.fullmatch(r"[0-9a-f]{16}", evidence["clock_trace"])
    ):
        return "logic_clock_coverage_incomplete"
    wall_ms = evidence.get("battle_wall_ms")
    if type(wall_ms) is not int or wall_ms < 0:
        return "wall_measurement_missing"
    return None


def prepared_identity(record):
    """Compare prepared content, not per-run paths, timestamps or time spent preparing."""
    if (
        not isinstance(record, dict)
        or record.get("schema") != "arkrogue-prepared-battle-v1"
        or record.get("ready") is not True
    ):
        return None
    keys = (
        "snapshot_sha256",
        "source_manifest_sha256",
        "catalog_sha256",
        "config_sha256",
        "selected_paths_sha256",
        "store_id",
    )
    parts = [record.get(k) for k in keys]
    if not all(isinstance(v, str) and DIGEST.fullmatch(v) for v in parts):
        return None
    return sha256(
        ("arkrogue-prepared-identity-v1\n" + "\n".join(parts)).encode("ascii")
    ).hexdigest()


def eligible_candidate(report):
    if not isinstance(report, dict) or report.get("schema") != ATTEMPT_SCHEMA:
        return False
    p = report.get("execution_profile")
    if (
        not isinstance(p, dict)
        or p.get("render_mode") != "headless"
        or type(p.get("speed")) is not int
        or p["speed"] not in (1, 2)
    ):
        return False
    return (
        isinstance(report.get("attempt_id"), str)
        and ATTEMPT_ID.fullmatch(report["attempt_id"]) is not None
        and report.get("attempt_status") == "finished"
        and report.get("qualification") == "candidate_pass"
        and report.get("battle_outcome") == "win"
        and report.get("evidence_gap") is None
        and report.get("action_verdict") == "pass"
        and proof_gap(p, report.get("axis_execution")) is None
    )


def apply_profile(report, request, evidence, presentation_complete, *, candidate=None):
    """Separate strict play, a screening win and a linked visible certificate."""
    result = {
        "execution_profile": request,
        "axis_execution": evidence,
        "presentation_complete": presentation_complete,
        "action_verdict": report["axis_verdict"],
        "certificate": None,
    }
    gap = proof_gap(request, evidence)
    if isinstance(evidence, dict) and not gap:
        elapsed = evidence["battle_wall_ms"]
        result["measured_logic_fps"] = (
            round(evidence["logic_frames"] * 1000 / elapsed, 2) if elapsed else None
        )
    if not gap and report.get("axis_verdict") == "fail":
        return {**result, "qualification": "failed"}
    if (
        gap
        or report.get("axis_verdict") != "pass"
        or report.get("attempt_status") != "finished"
    ):
        return {
            **result,
            "axis_verdict": "unknown",
            "qualification": "unknown",
            "evidence_gap": report.get("evidence_gap") or gap or "attempt_not_complete",
        }
    for key in (
        "axis_sha256",
        "frozen_file_sha256",
        "prepared_input_sha256",
        "prepared_identity_sha256",
        "source_manifest_sha256",
        "player_build_sha256",
    ):
        if not isinstance(report.get(key), str) or not DIGEST.fullmatch(report[key]):
            return {
                **result,
                "qualification": "unknown",
                "axis_verdict": "unknown",
                "evidence_gap": key,
            }
    if request["render_mode"] == "headless":
        return {
            **result,
            "qualification": "candidate_pass",
            "axis_verdict": "candidate",
        }
    if presentation_complete is not True:
        return {
            **result,
            "qualification": "unknown",
            "axis_verdict": "unknown",
            "evidence_gap": "presentation_incomplete",
        }
    if candidate is None:
        return {**result, "qualification": "visible_reference_pass"}
    source, digest = candidate
    if not eligible_candidate(source):
        gap = "screening_evidence_ineligible"
    elif source.get("prepared_identity_sha256") != report["prepared_identity_sha256"]:
        gap = "prepared_identity_sha256"
    elif report.get("executor") != source.get("executor"):
        gap = "executor_mismatch"
    else:
        comp = compare_attempts(source, report)
        if not comp["comparable"]:
            gap = comp["reason"]
        elif (
            comp["action_evidence_incomplete"] or comp["first_known_action_difference"]
        ):
            gap = "candidate_action_evidence_mismatch"
        elif any(
            source["axis_execution"].get(k) != evidence.get(k)
            for k in ("clock_trace", "terminal_frame")
        ):
            gap = "candidate_logic_timeline_mismatch"
    if gap:
        return {
            **result,
            "qualification": "not_confirmed",
            "axis_verdict": "unknown",
            "evidence_gap": gap,
        }
    visible_ms = evidence["battle_wall_ms"]
    headless_ms = source["axis_execution"]["battle_wall_ms"]
    return {
        **result,
        "battle_speedup_vs_visible_1x": round(visible_ms / headless_ms, 3)
        if headless_ms
        else None,
        "qualification": "verified_visible_1x",
        "certificate": {
            "candidate_attempt_id": source["attempt_id"],
            "candidate_report_sha256": digest,
            "verification_attempt_id": report["attempt_id"],
            "method": "fresh_visible_replay",
        },
    }


def finite_elapsed(start, end):
    value = end - start
    return round(value, 4) if math.isfinite(value) and value >= 0 else None
