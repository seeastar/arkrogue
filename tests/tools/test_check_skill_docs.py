"""Tests for automated SKILL and CLI documentation command validation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools import check_skill_docs as checker


class CheckSkillDocsTests(unittest.TestCase):
    def test_repo_docs_pass(self):
        self.assertEqual(checker.check_docs(), [])

    def test_detects_option_order_subcommand_focus_and_field_errors(self):
        with TemporaryDirectory() as folder:
            doc = Path(folder) / "briefing-and-report.md"
            doc.write_text(
                "\n".join(
                    [
                        "```powershell",
                        "arkrogue session quit --pid 123",
                        "arkrogue lua nonexistent",
                        "arkrogue range badsub work",
                        "arkrogue research resume work",
                        "arkr show pot6 37 --event bad-event",
                        "arkrogue lua inspect .local/report.json --bad-flag",
                        "arkrogue lua inspect .local/report.json --focus bogus",
                        "arkrogue session [--pid <PID>] <status | end | restart | quit> [--unknown-opt]",
                        "```",
                        "",
                        "## 3. Lua 战报（兼容 `arkrogue-lua-report-v1` / `arkrogue-lua-report-v2`）",
                        "- `nonexistent_top_field`：错误顶层字段",
                        "- **`integrity.bad_subfield`**：错误子字段",
                        "",
                        "## 其他",
                        "检查 `goal_losses.nonexistent_prop`。",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            problems = checker.check_docs([doc])
            joined = "\n".join(problems)
            self.assertIn("选项 --pid 放错层级", joined)
            self.assertIn("未知子命令 'nonexistent'", joined)
            self.assertIn("未知子命令 'badsub'", joined)
            self.assertIn("未知子命令 'research'", joined)
            self.assertIn("--event bad-event", joined)
            self.assertIn("未知选项 --bad-flag", joined)
            self.assertIn("--focus 值无效：bogus", joined)
            self.assertIn("未知选项 --unknown-opt", joined)
            self.assertIn("nonexistent_top_field", joined)
            self.assertIn("integrity.bad_subfield", joined)
            self.assertIn("goal_losses.nonexistent_prop", joined)

    def test_argument_counts_required_inputs_and_report_fields(self):
        with TemporaryDirectory() as folder:
            doc = Path(folder) / "cli.md"
            doc.write_text(
                "~~~powershell\n"
                "arkr resume\n"
                "arkr resume work extra\n"
                "arkr new work\n"
                "arkrogue lua inspect report.json --fields combat_statss\n"
                "~~~\n"
                "战报顶层字段 **`duration_framess`**\n",
                encoding="utf-8",
            )
            problems = checker.check_docs([doc])
            for line in (2, 3, 4, 5, 7):
                self.assertTrue(
                    any(f"cli.md:{line}：" in error for error in problems), problems
                )
            self.assertIn("combat_statss", str(problems))
            self.assertIn("duration_framess", str(problems))

    def test_accepts_valid_syntax_lines_and_focus_variants(self):
        with TemporaryDirectory() as folder:
            doc = Path(folder) / "SKILL.md"
            doc.write_text(
                "\n".join(
                    [
                        "```powershell",
                        "arkrogue session [--pid <PID>] <status | end | restart | quit> [--json]",
                        "arkrogue lua inspect .local/report.json --focus seconds:96-125 --json",
                        "arkrogue lua inspect .local/report.json --focus window:0-30",
                        "arkrogue lua inspect .local/report.json --focus unit:char_demo",
                        "arkrogue lua inspect .local/report.json --focus life",
                        "arkr new pot6 --spec battle.json --goal zero-loss --allow delay --json",
                        "arkr search pot6 --vary delay=30..40 --seeds 12345,101,202",
                        "arkr show pot6 37.2 --event first-loss --frames 4800..5000",
                        "```",
                        "",
                        "检查 `integrity.status` 和 `recorder_diagnostics.first_error`。",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(checker.check_docs([doc]), [])


if __name__ == "__main__":
    unittest.main()
