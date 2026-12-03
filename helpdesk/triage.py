import re
import unicodedata
from dataclasses import dataclass


GUIDE = "https://code.visualstudio.com/docs/supporting/troubleshoot-terminal-launch"
EDITOR = re.compile(r"(?<![a-z0-9])(?:vs\s*code|visual studio code)(?![a-z0-9])")
TERMINAL = re.compile(r"终端|terminal|\bconpty\b")
STARTUP_FAILURE = re.compile(
    r"(?:无法|不能|没法)(?:启动|打开)|打不开|开不了|启动.{0,6}(?:失败|报错|退出|闪退)"
    r"|(?:打开|新建).{0,8}(?:报错|就退出|就关闭|闪退)"
    r"|\b(?:fail(?:ed|s|ing)?|unable) to (?:launch|start|open)\b"
    r"|\b(?:cannot|can't|won't|could not|does not|doesn't) (?:launch|start|open)\b"
    r"|\b(?:launch|startup) (?:fail(?:ed|ure)|error)\b"
    r"|\b(?:crashes|closes|exits) (?:immediately|on startup|on launch)\b"
)
ATTEMPT_SEPARATOR = re.compile(r"[\n。；;、，,！!？?]|\.(?:\s|$)")
# Check the words right before an action to distinguish completed work from plans.
NOT_DONE = re.compile(
    r"(?:从未|尚未|还未|并未|从没|还没|没有|没|未|准备|打算|计划|建议|能否|是否|想要)"
    r"(?:\s|`|实际|尝试(?:过)?|试过|试着|进行|重新|去)*$"
    r"|\b(?:not|never|didn't|haven't|hasn't|should|could|might|will|plan to|going to|want to)"
    r"(?:\s+(?:yet|actually|try|tried|attempted|to))*[\s`]*$"
)


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    reason: str
    instruction: str
    source_section: str
    attempt_pattern: re.Pattern[str]


SWITCH_SHELL = Check(
    id="switch_shell",
    title="切换终端 Shell",
    reason="另一种 Shell 的启动结果可以帮助判断故障是否只影响当前配置。",
    instruction="在 VS Code 的终端面板中打开新建终端旁的下拉菜单，选择另一种已安装的 Shell，记录能否启动和出现的报错。",
    source_section="try-an-installed-shell",
    attempt_pattern=re.compile(
        r"(?:切换(?:了|过)?(?:到|为)?|改用|换(?:成|到|过))\s*(?:vs\s*code\s*)?(?:默认\s*)?"
        r"(?:shell|powershell|cmd|bash|命令提示符|终端|配置文件)"
        r"|(?:试过|试了)(?:另一个|另一种|其他).{0,12}(?:shell|终端)"
        r"|\b(?:switch(?:ed|ing)?|chang(?:e[sd]?|ing))\s+(?:(?:to|from|between)\s+)?"
        r"(?:(?:the|my|another|a different)\s+)?(?:(?:default|terminal)\s+)*"
        r"(?:shell|profiles?|powershell|cmd|bash|command prompt)\b"
        r"|\b(?:tried|try) (?:a different|another) shell\b"
    ),
)
OUTSIDE_EDITOR = Check(
    id="test_outside_editor",
    title="在 VS Code 外测试同一个 Shell",
    reason="对比编辑器内外的结果，可以缩小故障范围。",
    instruction="在同一台机器的外部终端，用相同参数启动出问题的 Shell，记录它能否启动和完整报错。",
    source_section="test-the-shell-outside-the-editor",
    attempt_pattern=re.compile(
        r"(?:在\s*)?(?:(?:vs\s*code|编辑器)\s*(?:之外|以外|外部?|外面)|外部终端)(?:中|里)?\s*"
        r"(?:测试|运行|打开|启动|试过|验证).{0,24}(?:shell|powershell|cmd|bash|命令提示符)"
        r"|\b(?:ran|run|tested|started|opened|launched).{0,40}outside (?:of )?(?:vs\s*code|the editor)\b"
    ),
)
TRACE_LOGS = Check(
    id="collect_trace_logs",
    title="收集 Terminal 和 Pty Host 日志",
    reason="Pty Host 的跟踪日志可以保留 Shell 进程启动失败时的细节。",
    instruction=(
        "在 VS Code 命令面板运行 Developer: Set Log Level...，选择 Trace，然后新建终端复现故障。"
        "通过 Developer: Open Log... 分别打开 Terminal 和 Pty Host，保存报错附近的记录后恢复原日志级别。"
    ),
    source_section="enable-trace-logging",
    attempt_pattern=re.compile(
        r"(?:采集|收集|抓取|导出|查看|保存|附上).{0,24}(?:pty\s*host|trace\s*日志|跟踪日志|追踪日志)"
        r"|(?:pty\s*host.{0,9}日志|跟踪日志|追踪日志).{0,6}(?:已采集|已收集|已保存|已导出)"
        r"|\b(?:collect(?:ed|ing)?|captur(?:e|ed|ing)|sav(?:e|ed|ing)|read|view(?:ed|ing)?)"
        r".{0,35}(?:pty host|trace logs?)\b"
    ),
)
CHECKS = (SWITCH_SHELL, OUTSIDE_EDITOR, TRACE_LOGS)


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'")


def is_terminal_startup(symptoms):
    return all(pattern.search(symptoms) for pattern in (EDITOR, TERMINAL, STARTUP_FAILURE))


def suggest_next_step(title, description, attempts):
    symptoms = normalize(f"{title} {description}")
    if not is_terminal_startup(symptoms):
        return {
            "attempted": [],
            "next_step": None,
            "message": "当前规则适用于 VS Code 集成终端启动失败。排查这类问题时，请提供操作系统、Shell 名称和完整报错。",
        }

    clauses = ATTEMPT_SEPARATOR.split(normalize(attempts))
    completed = [
        check for check in CHECKS
        if any(
            not NOT_DONE.search(clause[:match.start()])
            for clause in clauses
            for match in check.attempt_pattern.finditer(clause)
        )
    ]
    priority = (TRACE_LOGS, OUTSIDE_EDITOR, SWITCH_SHELL) if "conpty" in symptoms else CHECKS
    next_check = next((check for check in priority if check not in completed), None)
    result = {
        "attempted": [{"id": check.id, "title": check.title} for check in completed],
        "next_step": None,
        "message": "",
    }
    if next_check is None:
        result["message"] = "工单已记录当前规则覆盖的检查。请整理完整报错、VS Code 和操作系统版本，以及本次故障的 Terminal 和 Pty Host 日志。"
        return result

    result["next_step"] = {
        "id": next_check.id,
        "title": next_check.title,
        "reason": next_check.reason,
        "instruction": next_check.instruction,
        "source_url": f"{GUIDE}#_{next_check.source_section}",
    }
    return result
