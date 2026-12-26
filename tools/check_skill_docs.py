"""Validate CLI examples, focus names, and report fields in SKILL and CLI docs."""

from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from arkrogue.cli.app import _parser  # noqa: E402
from arkrogue.player.report_analysis import inspect_report  # noqa: E402
from arkrogue.player.tactical_facts import query  # noqa: E402

GLOBAL_VALUE_OPTIONS = {"--state"}
_COMMAND_HEAD = re.compile(r"^(?:\./|\.\\)?(?:arkrogue|arkr)(?:\.cmd)?(?:\s+(.+))?$")
_SHELL_FENCES = frozenset({"", "powershell", "pwsh", "ps1", "sh", "bash", "shell"})
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)(.*?)(?<!`)\1(?!`)")
_FLAG_TOKEN = re.compile(r"--[a-z][a-z0-9-]*")
_SYNTAX_MARKERS = re.compile(r"[\[\]|()]|\.\.\.")
_SLASH_SUBCOMMANDS = re.compile(r"^[a-z][a-z0-9_-]*(?:/[a-z][a-z0-9_-]*)+$")
_PLACEHOLDER_RE = re.compile(r"<[^>]*>|\$[A-Za-z_]")
_FOCUS_PATTERN = re.compile(
    r"^(?:summary|death|leak|life|timeline|unit:.+|(?:window|seconds):(?:\d+-\d+|<[^>]+>))$"
)
_BOLD_FIELD_RE = re.compile(
    r"\*\*`([a-z][a-z0-9_]*(?:\[\])?(?:\.[a-z][a-z0-9_]*(?:\[\])?)*)`\*\*"
)
_DOTTED_FIELD_RE = re.compile(r"`([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*)(?:\[\])?`")
_BULLET_FIELD_RE = re.compile(r"^\s*-\s+`([a-z][a-z0-9_]*)`")
_MINIMAL_REPORT = {
    "outcome": "win",
    "duration_frames": 0,
    "events": [],
    "executed_axis": [],
    "snapshots": [],
    "combat_stats": [],
}


@dataclass
class OptionSpec:
    flags: tuple[str, ...]
    takes_value: bool
    choices: tuple[str, ...] = ()


@dataclass
class CommandSpec:
    path: tuple[str, ...]
    options: dict[str, OptionSpec] = field(default_factory=dict)
    subcommands: dict[str, CommandSpec] = field(default_factory=dict)
    accepts_positional: bool = False


def _build_spec(
    parser: argparse.ArgumentParser, path: tuple[str, ...] = ()
) -> CommandSpec:
    spec = CommandSpec(path=path)
    # Validate argument structure without opening files or converting placeholders.
    for action in parser._actions:
        action.type = None
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                spec.subcommands[name] = _build_spec(child, (*path, name))
        elif action.option_strings:
            takes_value = (
                action.__class__.__name__.lstrip("_")
                not in (
                    "StoreTrueAction",
                    "StoreFalseAction",
                    "StoreConstAction",
                    "AppendConstAction",
                    "CountAction",
                    "HelpAction",
                    "VersionAction",
                )
                and action.nargs != 0
            )
            choices = tuple(str(c) for c in action.choices) if action.choices else ()
            opt = OptionSpec(
                flags=tuple(action.option_strings),
                takes_value=takes_value,
                choices=choices,
            )
            for flag in action.option_strings:
                spec.options[flag] = opt
        elif action.dest != "help":
            spec.accepts_positional = True
    return spec


def _collect_option_owners(
    node: CommandSpec, owners: dict[str, set[tuple[str, ...]]]
) -> None:
    for flag in node.options:
        owners.setdefault(flag, set()).add(node.path)
    for child in node.subcommands.values():
        _collect_option_owners(child, owners)


def _format_path(path: tuple[str, ...]) -> str:
    return " ".join(path) if path else "arkrogue"


def _tokenize(text: str) -> list[str]:
    """Split a CLI command without stripping Windows backslashes."""
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        # Stop at shell pipeline / redirection outside quotes.
        if text[i] == "|":
            break
        buf: list[str] = []
        quote: str | None = None
        angle = 0
        while i < n:
            ch = text[i]
            if quote is not None:
                if ch == quote:
                    quote = None
                else:
                    buf.append(ch)
                i += 1
                continue
            if angle > 0:
                buf.append(ch)
                if ch == "<":
                    angle += 1
                elif ch == ">":
                    angle -= 1
                i += 1
                continue
            if ch.isspace() or ch == "|":
                break
            if ch in ("'", '"'):
                quote = ch
                i += 1
                continue
            if ch == "<":
                angle += 1
                buf.append(ch)
                i += 1
                continue
            buf.append(ch)
            i += 1
        if buf:
            tokens.append("".join(buf))
    return tokens


def _extract_commands(text: str) -> list[tuple[int, str]]:
    commands: list[tuple[int, str]] = []
    lines = text.splitlines()
    fence_marker: str | None = None
    fence_lang = ""
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line_no = index + 1
        match = _FENCE.fullmatch(raw_line)
        if match:
            marker, info = match.groups()
            if fence_marker is None and (marker.startswith("~") or "`" not in info):
                fence_marker = marker
                fence_lang = info.strip().split()[0].lower() if info.strip() else ""
                index += 1
                continue
            if fence_marker and marker.startswith(fence_marker) and not info.strip():
                fence_marker = None
                fence_lang = ""
                index += 1
                continue
        if fence_marker is not None:
            if fence_lang in _SHELL_FENCES:
                combined = raw_line.strip()
                while combined.endswith(("`", "\\")) and index + 1 < len(lines):
                    index += 1
                    combined = combined[:-1].rstrip() + " " + lines[index].strip()
                if combined and not combined.startswith("#"):
                    if _COMMAND_HEAD.match(combined):
                        commands.append((line_no, combined))
            index += 1
            continue
        for inline in _INLINE_CODE.finditer(raw_line):
            snippet = inline.group(2).strip()
            head = _COMMAND_HEAD.match(snippet)
            if head and head.group(1):
                commands.append((line_no, snippet))
        index += 1
    return commands


def _is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER_RE.search(value)) or value.startswith("@")


def _validate_focus(value: str, where: str, problems: list[str]) -> None:
    if not _FOCUS_PATTERN.fullmatch(value):
        problems.append(f"{where}：--focus 值无效：{value}")
        return
    if _is_placeholder(value):
        return
    sample = value
    if value.startswith("unit:"):
        sample = "unit:char_demo"
    try:
        inspect_report(_MINIMAL_REPORT, sample)
    except ValueError as error:
        problems.append(f"{where}：--focus 未通过报告解析器校验（{value}）：{error}")


def _validate_syntax_line(
    root: CommandSpec,
    owners: dict[str, set[tuple[str, ...]]],
    command: str,
    where: str,
    problems: list[str],
) -> None:
    tokens = command.split()[1:]
    node = root
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in GLOBAL_VALUE_OPTIONS:
            idx += 2
            continue
        if tok in node.subcommands:
            node = node.subcommands[tok]
            idx += 1
            continue
        break
    # Collect candidate subcommand nodes when syntax uses `<a | b | c>`.
    candidate_nodes = [node]
    group_match = re.search(r"<([a-z0-9_ -]+(?:\s*\|\s*[a-z0-9_ -]+)+)>", command)
    if node.subcommands and group_match:
        parts = [p.strip() for p in group_match.group(1).split("|")]
        if all(re.fullmatch(r"[a-z][a-z0-9_-]*", p) for p in parts):
            for name in parts:
                if name in node.subcommands:
                    candidate_nodes.append(node.subcommands[name])
                else:
                    problems.append(
                        f"{where}：未知子命令 {name!r}（可选：{', '.join(sorted(node.subcommands))}）"
                    )
    allowed_flags = set(GLOBAL_VALUE_OPTIONS)
    for item in candidate_nodes:
        allowed_flags.update(item.options)
    if node.path == () and not candidate_nodes[1:]:
        if not tokens or _is_placeholder(tokens[0]):
            return
    for flag in _FLAG_TOKEN.findall(command):
        if flag not in allowed_flags:
            where_owned = owners.get(flag)
            if where_owned:
                locs = ", ".join(sorted(_format_path(p) for p in where_owned))
                problems.append(
                    f"{where}：选项 {flag} 不属于 {_format_path(node.path)}（可用位置：{locs}）"
                )
            else:
                problems.append(
                    f"{where}：未知选项 {flag}（命令 {_format_path(node.path)}）"
                )


def _validate_command(
    parser: argparse.ArgumentParser,
    root: CommandSpec,
    owners: dict[str, set[tuple[str, ...]]],
    command: str,
    where: str,
    problems: list[str],
) -> None:
    raw_tokens = _tokenize(command)
    # Only syntax templates need special handling. A pipeline ends the example.
    if _SYNTAX_MARKERS.search(" ".join(raw_tokens)):
        _validate_syntax_line(root, owners, command, where, problems)
        if re.search(r"\s\(|\.\.\.|<[^>]*\|", command):
            return
        # Check that the command still works with optional groups omitted.
        required = re.sub(r"(?<!\S)\[(?:[^\[\]]|\[[^\]]*\])*\](?=\s|$)", "", command)
        raw_tokens = _tokenize(required)
    if not raw_tokens:
        return
    tokens = raw_tokens[1:]
    if not tokens:
        return
    node = root
    ancestors: list[CommandSpec] = []
    arguments = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.partition("=")[0] not in GLOBAL_VALUE_OPTIONS:
            arguments.append(tok)
        if tok == "--":
            arguments.extend(tokens[idx + 1 :])
            break
        if tok.startswith("--") or (
            tok.startswith("-") and len(tok) == 2 and tok[1].isalpha()
        ):
            flag, has_eq, eq_val = tok.partition("=")
            if flag in GLOBAL_VALUE_OPTIONS:
                if not has_eq:
                    if idx + 1 >= len(tokens):
                        problems.append(f"{where}：全局选项 {flag} 缺少参数值")
                        return
                    idx += 2
                else:
                    idx += 1
                continue
            opt = node.options.get(flag)
            if opt is None:
                ancestor_hit = next(
                    (anc.path for anc in reversed(ancestors) if flag in anc.options),
                    None,
                )
                if ancestor_hit is not None:
                    problems.append(
                        f"{where}：选项 {flag} 放错层级，不属于 {_format_path(node.path)!r}，"
                        f"应放在父命令 {_format_path(ancestor_hit)!r} 下"
                    )
                elif flag in owners:
                    locs = ", ".join(sorted(_format_path(p) for p in owners[flag]))
                    problems.append(
                        f"{where}：选项 {flag} 不属于 {_format_path(node.path)!r}"
                        f"（所属命令：{locs}）"
                    )
                else:
                    problems.append(
                        f"{where}：未知选项 {flag}（命令 {_format_path(node.path)!r}）"
                    )
                return
            if opt.takes_value:
                if has_eq:
                    value = eq_val
                    idx += 1
                else:
                    if idx + 1 >= len(tokens):
                        problems.append(
                            f"{where}：选项 {flag} 缺少参数值（命令 {_format_path(node.path)!r}）"
                        )
                        return
                    value = tokens[idx + 1]
                    arguments.append(value)
                    if value.startswith("--") and (
                        value in node.options
                        or value in GLOBAL_VALUE_OPTIONS
                        or any(value in anc.options for anc in ancestors)
                    ):
                        problems.append(
                            f"{where}：选项 {flag} 缺少参数值（后接选项 {value}）"
                        )
                        return
                    idx += 2
                if (
                    opt.choices
                    and not _is_placeholder(value)
                    and value not in opt.choices
                ):
                    problems.append(
                        f"{where}：选项 {flag} 的值 {value!r} 无效（可选：{', '.join(opt.choices)}）"
                    )
                if flag == "--focus":
                    _validate_focus(value, where, problems)
            else:
                idx += 1
            continue
        if node.subcommands:
            if _SLASH_SUBCOMMANDS.fullmatch(tok):
                for part in tok.split("/"):
                    if part not in node.subcommands:
                        problems.append(
                            f"{where}：未知子命令 {part!r}"
                            f"（可选：{', '.join(sorted(node.subcommands))}）"
                        )
                return
            if tok in node.subcommands:
                ancestors.append(node)
                node = node.subcommands[tok]
                idx += 1
                continue
            if not node.accepts_positional:
                problems.append(
                    f"{where}：未知子命令 {tok!r}"
                    f"（命令 {_format_path(node.path)!r} 可选：{', '.join(sorted(node.subcommands))}）"
                )
                return
        idx += 1

    errors = io.StringIO()
    with redirect_stderr(errors), redirect_stdout(io.StringIO()):
        try:
            parsed = parser.parse_args(arguments)
        except SystemExit as error:
            if error.code:
                problems.append(
                    f"{where}：{errors.getvalue().strip().splitlines()[-1]}"
                )
            return
    if node.path == ("show",) and parsed.event and not _is_placeholder(parsed.event):
        try:
            query(_MINIMAL_REPORT, event=parsed.event)
        except ValueError as error:
            problems.append(f"{where}：--event {parsed.event} 无效，{error}")
    if (
        node.path == ("lua", "inspect")
        and parsed.fields
        and not _is_placeholder(parsed.fields)
    ):
        if not _is_placeholder(parsed.focus):
            try:
                inspect_report(_MINIMAL_REPORT, parsed.focus, fields=parsed.fields)
            except ValueError as error:
                problems.append(f"{where}：--fields {parsed.fields} 无效：{error}")


def _extract_schema_fields(root: Path = ROOT) -> tuple[set[str], dict[str, set[str]]]:
    top_fields: set[str] = set()
    nested: dict[str, set[str]] = {}
    for rel in (
        "schemas/cli/lua-report.schema.json",
        "schemas/cli/lua-report-v2.schema.json",
    ):
        schema = json.loads((root / rel).read_bytes())
        props = schema.get("properties") or {}
        for key, defn in props.items():
            top_fields.add(key)
            fields = nested.setdefault(key, set())
            if isinstance(defn, dict):
                if isinstance(defn.get("properties"), dict):
                    fields.update(defn["properties"])
                items = defn.get("items")
                if isinstance(items, dict):
                    if isinstance(items.get("properties"), dict):
                        fields.update(items["properties"])
                    for sub in items.get("allOf") or ():
                        if isinstance(sub, dict) and isinstance(
                            sub.get("properties"), dict
                        ):
                            fields.update(sub["properties"])
    return top_fields, nested


def _validate_report_fields(
    doc_path: Path,
    text: str,
    top_fields: set[str],
    nested_fields: dict[str, set[str]],
    problems: list[str],
) -> None:
    rel = doc_path.as_posix()
    lines = text.splitlines()
    report_heading = None
    fence_marker: str | None = None
    for number, line in enumerate(lines, 1):
        match = _FENCE.fullmatch(line)
        if match:
            marker, info = match.groups()
            if fence_marker is None and (marker.startswith("~") or "`" not in info):
                fence_marker = marker
                continue
            if fence_marker and marker.startswith(fence_marker) and not info.strip():
                fence_marker = None
                continue
        if fence_marker is not None:
            continue
        if heading := re.match(r"^(#{1,6})\s", line):
            level = len(heading.group(1))
            if report_heading is None or level <= report_heading:
                report_heading = (
                    level if "战报" in line and "简报" not in line else None
                )
            continue
        if report_heading or "顶层字段" in line or "战报字段" in line:
            for match in _BOLD_FIELD_RE.finditer(line):
                expr = match.group(1)
                parts = [p.removesuffix("[]") for p in expr.split(".")]
                root_key = parts[0]
                if root_key not in top_fields:
                    problems.append(f"{rel}:{number}：未知的 Lua 战报顶层字段 `{expr}`")
                elif len(parts) >= 2 and nested_fields.get(root_key):
                    if parts[1] not in nested_fields[root_key]:
                        problems.append(f"{rel}:{number}：未知的战报字段 `{expr}`")
            bullet = _BULLET_FIELD_RE.match(line)
            if bullet:
                key = bullet.group(1)
                if key not in top_fields:
                    problems.append(f"{rel}:{number}：未知的 Lua 战报顶层字段 `{key}`")
            for key in re.findall(
                r"(?:战报(?:顶层)?|顶层)字段[：: ]*`([a-z][a-z0-9_]*)`", line
            ):
                if key not in top_fields:
                    problems.append(f"{rel}:{number}：未知的 Lua 战报顶层字段 `{key}`")
        # Check dotted report-field references across all docs.
        for match in _DOTTED_FIELD_RE.finditer(line):
            root_key, sub_key = match.group(1), match.group(2)
            if root_key in nested_fields and nested_fields[root_key]:
                if sub_key not in nested_fields[root_key]:
                    problems.append(
                        f"{rel}:{number}：未知的战报字段 `{root_key}.{sub_key}`"
                    )


def default_doc_paths(root: Path = ROOT) -> list[Path]:
    paths = [
        root / "README.md",
        root / "README.en.md",
        root / "skills" / "arkrogue" / "SKILL.md",
        *sorted((root / "skills" / "arkrogue" / "references").glob("*.md")),
        root / "docs" / "guide" / "cli.md",
    ]
    return [path for path in paths if path.is_file()]


def check_docs(paths: list[Path] | None = None, *, root: Path = ROOT) -> list[str]:
    parser = _parser()
    cli_spec = _build_spec(parser)
    owners: dict[str, set[tuple[str, ...]]] = {}
    _collect_option_owners(cli_spec, owners)
    top_fields, nested_fields = _extract_schema_fields(root)
    targets = default_doc_paths(root) if paths is None else paths
    problems: list[str] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        try:
            display = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            display = path.as_posix()
        for line_no, command in _extract_commands(text):
            _validate_command(
                parser, cli_spec, owners, command, f"{display}:{line_no}", problems
            )
        _validate_report_fields(
            Path(display),
            text,
            top_fields,
            nested_fields,
            problems,
        )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="仅校验指定 Markdown 文件")
    args = parser.parse_args()
    problems = check_docs(args.files or None)
    if problems:
        raise ValueError("\n".join(problems))
    print("SKILL and CLI doc command check: OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
