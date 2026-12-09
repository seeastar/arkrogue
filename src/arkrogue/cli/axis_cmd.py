"""CLI for authored battle-axis preflight, attempts, and comparison."""

from pathlib import Path
import sys
import time

from arkrogue.core.files import atomic_json
from arkrogue.core.runtime_paths import resolve_runtime_paths
from arkrogue.player.axis import (
    ATTEMPT_SCHEMA,
    ATTEMPT_ID,
    MODES,
    compare_attempts,
    load_axis_json,
    new_attempt,
    read_receipts,
    validate_axis,
    validate_timeout,
    verdict,
)


from arkrogue.player.axis_profiles import (
    SPEEDS,
    apply_profile,
    check_profile,
    eligible_candidate,
    finite_elapsed,
    profile,
)


def add_axis_commands(commands):
    parser = commands.add_parser("axis", help="检查、回放与比较离线独立 Player 作战轴")
    operations = parser.add_subparsers(dest="axis_command", required=True)
    for name, label in (("validate", "战前检查"), ("replay", "发起并归档回放")):
        entry = operations.add_parser(name, help=label)
        entry.add_argument("plan", type=Path)
        entry.add_argument("--frozen", type=Path, required=True)
        entry.add_argument("--executor", choices=MODES, required=True)
        entry.add_argument("--json", action="store_true", help="以 JSON 输出")
        if name == "replay":
            entry.add_argument(
                "--headless", action="store_true", help="无图形候选，不作为验证通过"
            )
            entry.add_argument(
                "--speed",
                type=int,
                choices=SPEEDS,
                default=1,
                help="1，试验性原版 2；未校准的 4/8 拒绝",
            )
            group = entry.add_mutually_exclusive_group()
            group.add_argument(
                "--confirm", action="store_true", help="候选通过后自动有头 1× 从零终验"
            )
            group.add_argument(
                "--confirm-of", type=Path, help="引用本地候选报告，有头 1× 从零终验"
            )
            entry.add_argument(
                "--timeout", type=float, default=600, help="提交后超时秒数"
            )
    compare = operations.add_parser("compare", help="比较两次具备可比身份的尝试")
    compare.add_argument("left", type=Path)
    compare.add_argument("right", type=Path)
    compare.add_argument("--json", action="store_true", help="以 JSON 输出")


def axis_command(args, *, state, service_factory, publish):
    if args.axis_command == "compare":
        left, _ = load_axis_json(args.left)
        right, _ = load_axis_json(args.right)
        result = compare_attempts(left, right)
        publish(result)
        return int(not result["comparable"])

    from arkrogue.spec.resolution import ValidatedConfiguration

    plan, digest = load_axis_json(args.plan)
    frozen, input_digest = load_axis_json(args.frozen)
    ValidatedConfiguration.from_frozen(frozen)
    preflight = validate_axis(plan, frozen, args.executor)
    if args.axis_command == "validate":
        publish(
            {
                "executor": args.executor,
                "axis_sha256": digest,
                "frozen_file_sha256": input_digest,
                "preflight": "syntax_only",
                **{key: value for key, value in preflight.items() if key != "payload"},
            }
        )
        return int(not preflight["valid"])

    timeout = validate_timeout(args.timeout)
    paths = resolve_runtime_paths(state=state)
    requested = profile("headless" if args.headless else "visible", args.speed)
    if args.confirm and not args.headless:
        raise ValueError("--confirm 需要 --headless 先筛选候选")
    if args.confirm_of and (args.headless or args.speed != 1):
        raise ValueError("--confirm-of 只允许可见窗口、正常 1×")
    candidate = (
        _load_candidate(paths.state, args.confirm_of) if args.confirm_of else None
    )

    def run(settings, source=None):
        return _run_attempt(
            state=paths.state,
            service_factory=service_factory,
            frozen=frozen,
            plan=plan,
            digest=digest,
            input_digest=input_digest,
            executor=args.executor,
            preflight=preflight,
            timeout=timeout,
            settings=settings,
            candidate=source,
        )

    report, rc = run(requested, candidate)
    if args.confirm and eligible_candidate(report):
        # Both rounds use the exact in-memory axis/frozen input read above. No
        # intermediate game state, process, or rendered UI survives round one.
        source = _load_candidate(paths.state, report["report"])
        visible, rc = run(profile(), source)
        publish(
            {
                "screening": report,
                "verification": visible,
                "qualification": visible["qualification"],
            }
        )
    else:
        publish(report)
    return rc


def _load_candidate(state, path):
    data, digest = load_axis_json(path)
    if not eligible_candidate(data):
        raise ValueError(
            "需要有实测运行档位、动作和终局证据的无头候选报告；旧报告不能回填凭据"
        )
    attempt = data["attempt_id"]
    if ATTEMPT_ID.fullmatch(attempt) is None:
        raise ValueError("候选身份无效")
    canonical = Path(state) / "records/axis" / attempt / "report.json"
    # A copied report is accepted only if it matches this state's archived attempt byte-for-byte.
    _, stored = load_axis_json(canonical)
    if stored != digest:
        raise ValueError("提供的报告与当前状态目录中的候选记录不一致")
    return data, digest


def _run_attempt(
    *,
    state,
    service_factory,
    frozen,
    plan,
    digest,
    input_digest,
    executor,
    preflight,
    timeout,
    settings,
    candidate,
):
    started = time.monotonic()
    profile_issue = check_profile(settings, plan["actions"])
    if candidate:
        source = candidate[0]
        if (
            source.get("executor") != executor
            or source.get("axis_sha256") != digest
            or source.get("frozen_file_sha256") != input_digest
        ):
            profile_issue = "candidate_input_or_executor_mismatch"
    directory, identity, request = new_attempt(
        state,
        frozen,
        digest,
        input_digest,
        preflight.get("payload")
        or {
            "executor": executor,
            "actions": plan["actions"],
            "native_auto": plan.get("native_auto"),
        },
        settings=settings,
        reference={
            "attempt_id": candidate[0]["attempt_id"],
            "report_sha256": candidate[1],
        }
        if candidate
        else None,
    )

    def persist(report):
        report["elapsed_wall_seconds"] = finite_elapsed(started, time.monotonic())
        atomic_json(directory / "report.json", report)
        return {**report, "report": str(directory / "report.json")}

    if not preflight["valid"] or profile_issue:
        issue = profile_issue or preflight["reason"]
        report = {
            "schema": ATTEMPT_SCHEMA,
            **identity,
            **verdict(request["actions"], [], "unknown", issue=issue),
            "action_verdict": "unknown",
            "qualification": "unsupported",
            "attempt_status": "preflight_rejected",
            "detail": profile_issue or preflight["detail"],
            "receipt_count": 0,
            "certificate": None,
        }
        return persist(report), 1
    outcome = "unknown"
    issue = None
    record = None
    attempt_status = "finished"
    return_code = None

    ready_at = finished_at = None

    def capture(value):
        nonlocal record, ready_at, finished_at
        if (
            value.get("event") == "ready"
            and value.get("session") == identity.get("session")
            and ready_at is None
        ):
            ready_at = time.monotonic()
        if value.get("event") == "finished" and value.get("session") == identity.get(
            "session"
        ):
            record = value["record"]
            finished_at = time.monotonic()

    try:
        if sys.platform != "win32":
            raise RuntimeError("真实轴回放需要 Windows 独立 Player 和兼容材料")
        service = service_factory()
        try:
            service.replay_axis(
                frozen,
                {
                    "identity": identity,
                    "request": request,
                    "execution_profile": settings,
                },
                publish=capture,
                timeout=timeout,
            )
        finally:
            service.close()
    except KeyboardInterrupt:
        issue, attempt_status, return_code = "interrupted", "interrupted", 130
    except TimeoutError as error:
        issue, attempt_status = str(error), "timeout"
    except (OSError, RuntimeError, ValueError) as error:
        issue, attempt_status = str(error), "runtime_error"

    read_started = time.monotonic()
    archive = None
    evidence = presentation = None
    if record:
        try:
            result, _ = load_axis_json(record, 4 * 1024 * 1024)
            if (
                isinstance(result, dict)
                and result.get("schema") == "arkrogue-session-result-v1"
                and type(identity.get("pid")) is int
                and identity["pid"] > 0
                and type(identity.get("session")) is int
                and identity["session"] > 0
                and type(result.get("pid")) is int
                and type(result.get("session")) is int
                and result.get("pid") == identity.get("pid")
                and result.get("session") == identity.get("session")
                and result.get("snapshot_sha256")
                == identity.get("prepared_input_sha256")
                and result.get("outcome") in ("win", "lose", "user_ended")
                and (
                    result.get("presentation_complete") is True
                    or result.get("outcome") == "user_ended"
                    or (
                        settings["render_mode"] == "headless"
                        and isinstance(result.get("axis_execution"), dict)
                    )
                )
            ):
                evidence = result.get("axis_execution")
                presentation = result.get("presentation_complete")
                outcome = result["outcome"]
                archive = record
            else:
                issue = issue or "session_result_identity_or_presentation"
        except (OSError, ValueError):
            issue = issue or "session_result_unreadable"
    elif issue is None:
        issue = "session_result_missing"

    events, stream_issue = read_receipts(
        directory / "native.jsonl",
        attempt_id=identity["attempt_id"],
        executor=executor,
    )
    confirmed = []
    for event in events:
        if (
            event.get("axis_sha256") != identity["axis_sha256"]
            or not identity.get("prepared_input_sha256")
            or event.get("input_sha256") != identity["prepared_input_sha256"]
            or event.get("pid") != identity.get("pid")
            or event.get("session") != identity.get("session")
        ):
            stream_issue = "native_receipt_identity_mismatch"
            break
        confirmed.append(event)
    check = verdict(
        request["actions"],
        confirmed,
        outcome,
        issue=issue or stream_issue,
        expected_seed=identity["requested_seed"],
    )
    if attempt_status in {"finished", "runtime_error"} and check["native_status"] in {
        "unsupported",
        "interrupted",
    }:
        attempt_status = check["native_status"]
    report = {
        "schema": ATTEMPT_SCHEMA,
        **identity,
        **check,
        "attempt_status": attempt_status,
        "receipt_count": len(confirmed),
        "session_result": archive,
        "session_timing": {
            "start_to_ready_seconds": finite_elapsed(started, ready_at)
            if ready_at is not None
            else None,
            "ready_to_record_seconds": finite_elapsed(ready_at, finished_at)
            if ready_at is not None and finished_at is not None
            else None,
            "readback_seconds": finite_elapsed(read_started, time.monotonic()),
        },
    }
    report.update(
        apply_profile(report, settings, evidence, presentation, candidate=candidate)
    )
    # Existing automation treats zero as a strict visible pass. A headless win gets
    # a distinct nonzero code and can never pass that existing release gate.
    rc = {
        "candidate_pass": 3,
        "visible_reference_pass": 0,
        "verified_visible_1x": 0,
    }.get(report["qualification"], 1)
    return persist(report), (return_code if return_code is not None else rc)
