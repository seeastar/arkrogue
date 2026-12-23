"""CLI subcommands for portable cross-session research directories."""

from importlib.metadata import PackageNotFoundError, version as package_version
from pathlib import Path
import tomllib

from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA, RUNTIME_PROFILE
from arkrogue.player.research_store import (
    append_research_note,
    format_research_summary,
    init_research,
    select_baseline,
    source_fingerprint,
    summarize_research,
)
from .json_input import json_path


def _tool_version() -> str | None:
    try:
        return package_version("arkrogue")
    except PackageNotFoundError:
        pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            value = data.get("project", {}).get("version")
            return str(value) if value else None
        except (OSError, ValueError):
            return None


def _current_environment(service) -> dict:
    material_version = None
    manifest_sha256 = None
    catalog_sha256 = None
    try:
        version = service._version()
    except (FileNotFoundError, OSError, ValueError):
        version = None
    if version is not None:
        material_version = version.material_version
        manifest_sha256 = version.manifest_sha256
        catalog_sha256 = version.catalog_sha256
    return source_fingerprint(
        tool_version=_tool_version(),
        adapter_profile=RUNTIME_PROFILE["profile_id"],
        material_version=material_version,
        manifest_sha256=manifest_sha256,
        catalog_sha256=catalog_sha256,
    )


def add_research_commands(commands):
    research = commands.add_parser(
        "research", help="管理可迁移研究目录、基准选择与跨会话续研"
    )
    sub = research.add_subparsers(dest="research_action", required=True, metavar="动作")

    init = sub.add_parser("init", help="初始化研究目录 task.json 与 sources/ 环境摘要")
    init.add_argument("directory", type=Path, help="研究目录路径")
    source = init.add_mutually_exclusive_group(required=True)
    source.add_argument("--spec", type=json_path, help="arkrogue-spec-v1 规格 JSON")
    source.add_argument(
        "--frozen", type=json_path, help="已冻结的 arkrogue-battle-input-v1 JSON"
    )
    init.add_argument("--goal", default="zero_loss", help="研究目标（默认 zero_loss）")
    init.add_argument(
        "--allow-temp-loss", action="store_true", help="目标允许临时/护盾损失"
    )
    init.add_argument("--hypothesis", default="", help="初始研究假设")
    init.add_argument(
        "--allow-var",
        action="append",
        default=None,
        help="允许调整的变量名，可重复",
    )
    init.add_argument(
        "--overwrite", action="store_true", help="允许覆盖已有规格或冻结输入绑定"
    )
    init.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    for name, help_text in (
        ("status", "离线查看研究目录进度、缓存有效性与待办"),
        ("resume", "离线生成跨会话续研摘要与下一步建议"),
    ):
        parser = sub.add_parser(name, help=help_text)
        parser.add_argument("directory", type=Path, help="研究目录路径")
        parser.add_argument(
            "--recent-rounds",
            type=int,
            default=5,
            help="展示最近多少轮复盘摘要（默认 5）",
        )
        parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    note = sub.add_parser(
        "note",
        help="向研究日志追加轮次复盘、已核实事实、有效经验或特定前提下的已否决假设",
    )
    note.add_argument("directory", type=Path, help="研究目录路径")
    note.add_argument(
        "--kind",
        required=True,
        choices=("round", "fact", "lesson", "rejected"),
        help="记录类型：round（轮次复盘）/ fact（已核实事实）/ lesson（有效经验与打法规律）/ rejected（特定前提下已否决假设）",
    )
    note.add_argument(
        "--summary", default="", help="简明结论（fact/lesson/rejected 必填）"
    )
    note.add_argument(
        "--condition", default="", help="适用前提或失败前提（rejected 建议填写）"
    )
    note.add_argument("--problem", default="", help="本轮要解决的问题（round 使用）")
    note.add_argument(
        "--solution", default="", help="本轮采取的方案/改动（round 使用）"
    )
    note.add_argument("--result", default="", help="本轮实测结果（round 使用）")
    note.add_argument(
        "--verdict",
        default="",
        choices=("solved", "partial", "unsolved", "invalid"),
        help="本轮目标达成判定（独立于整局胜负，round 使用）",
    )
    note.add_argument(
        "--cause",
        default="",
        help="本轮实测根因：谁先倒、漏什么怪、技能空转还是缺费缺伤（round 建议填写）",
    )
    note.add_argument(
        "--takeaway",
        default="",
        help="本轮沉淀的可复用经验或下轮调整方向（round 使用）",
    )
    note.add_argument("--round", dest="round_number", type=int, help="可选轮次编号")
    note.add_argument(
        "--run",
        dest="run_ids",
        action="append",
        default=None,
        help="关联研究目录中的 run_id，可重复",
    )
    note.add_argument(
        "--evidence",
        action="append",
        default=None,
        help="离线证据来源（如 brief/scout/calc/range/catalog），可重复",
    )
    note.add_argument(
        "--supersede",
        dest="supersedes",
        action="append",
        default=None,
        help="凭新前提推翻或重开的旧记录编号（如 X1、F2），可重复",
    )
    note.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    select = sub.add_parser("select", help="将指定完整运行固化为当前基准")
    select.add_argument("directory", type=Path, help="研究目录路径")
    select.add_argument("--run", required=True, help="目标运行 run_id")
    select.add_argument("--reason", required=True, help="选择该运行作为基准的理由")
    select.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="显式允许选择数据不完整的运行记录（仅用于排查）",
    )
    select.add_argument("--json", action="store_true", help="以 JSON 格式输出")


def research_command(args, service, load, publish):
    current_env = _current_environment(service)
    if args.research_action == "init":
        spec = load(args.spec) if args.spec is not None else None
        frozen = load(args.frozen) if args.frozen is not None else None
        if isinstance(spec, dict) and spec.get("schema") == BATTLE_INPUT_SCHEMA:
            frozen, spec = spec, None
        result = init_research(
            args.directory,
            spec=spec,
            frozen=frozen,
            goal=args.goal,
            allow_temp_loss=args.allow_temp_loss,
            hypothesis=args.hypothesis,
            allowed_variables=args.allow_var,
            source_info=current_env,
            overwrite=args.overwrite,
        )
        if args.json:
            publish(result)
        else:
            task = result["task"]
            print(
                f"已初始化研究目录：{result['research_dir']}（目标：{task['goal']}，"
                f"规格：{task.get('spec_ref') or task.get('frozen_ref') or '无'}）"
            )
        return 0
    if args.research_action == "select":
        result = select_baseline(
            args.directory,
            args.run,
            reason=args.reason,
            current_environment=current_env,
            allow_incomplete=args.allow_incomplete,
        )
        if args.json:
            publish(result)
        else:
            print(
                f"已固化基准：{result['run_id']}（{result['capability_note']}，"
                f"理由：{result['reason']}）"
            )
        return 0
    if args.research_action == "note":
        result = append_research_note(
            args.directory,
            kind=args.kind,
            summary=args.summary,
            condition=args.condition,
            problem=args.problem,
            solution=args.solution,
            result=args.result,
            verdict=args.verdict,
            cause=args.cause,
            takeaway=args.takeaway,
            round_number=args.round_number,
            run_ids=args.run_ids,
            evidence=args.evidence,
            supersedes=args.supersedes,
            current_environment=current_env,
        )
        if args.json:
            publish(result)
        else:
            entry = result["entry"]
            print(
                f"已记录 {entry['note_id']}（{entry['kind']}）：{entry['summary']}，"
                f"并刷新 {result['journal_ref']}"
            )
            for warning in result["warnings"]:
                print(f"提示：{warning}")
        return 0
    resume = args.research_action == "resume"
    result = summarize_research(
        args.directory,
        current_environment=current_env,
        recent_rounds=args.recent_rounds,
    )
    if args.json:
        publish(result)
    else:
        print(format_research_summary(result, resume=resume))
    return 0
