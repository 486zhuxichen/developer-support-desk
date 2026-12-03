import unittest

from helpdesk.triage import suggest_next_step


class TerminalRecommendationTests(unittest.TestCase):
    def test_public_example_uses_trace_logging_after_shell_switch(self):
        advice = suggest_next_step(
            "VS Code 更新后终端无法启动",
            "终端无法启动 ConPTY，PowerShell、CMD 和 Git Bash 都失败。",
            "切换 PowerShell 和 CMD、分别启用和关闭 ConPTY 库，均未恢复。",
        )
        self.assertEqual([action["id"] for action in advice["attempted"]], ["switch_shell"])
        self.assertEqual(advice["next_step"]["id"], "collect_trace_logs")
        self.assertTrue(advice["next_step"]["source_url"].endswith("#_enable-trace-logging"))

    def test_attempt_mentions_alone_do_not_exclude_actions(self):
        for attempts in ("没有切换 CMD", "打算切换到 CMD", "I haven’t tried switching to CMD",
                         "Changed colors in PowerShell", "启动过 PowerShell"):
            with self.subTest(attempts=attempts):
                advice = suggest_next_step("VS Code terminal won't start", "PowerShell reports an error", attempts)
                self.assertEqual(advice["attempted"], [])
                self.assertEqual(advice["next_step"]["id"], "switch_shell")

    def test_does_not_repeat_recorded_checks(self):
        title = "VS Code terminal failing to launch"
        attempts = "Changed the default profile to CMD. Tested CMD outside VS Code."
        self.assertEqual(suggest_next_step(title, "", attempts)["next_step"]["id"], "collect_trace_logs")
        result = suggest_next_step(title, "", f"{attempts} Captured the Pty Host trace logs.")
        self.assertEqual(len(result["attempted"]), 3)
        self.assertIsNone(result["next_step"])

    def test_out_of_scope_ticket_asks_for_context(self):
        advice = suggest_next_step("VPN 无法连接", "Windows 提示网络超时", "")
        self.assertIsNone(advice["next_step"])
        self.assertTrue(advice["message"])
