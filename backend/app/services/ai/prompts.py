"""各阶段 prompt 模板。

为 Bug 修复 pipeline 的每个阶段构造消息列表，
统一要求 AI 输出严格 JSON（用 ```json 代码块包裹或纯 JSON）。
"""
from app.services.ai.base import ChatMessage


def build_analysis_messages(
    description: str,
    log_snippet: str,
    structure_summary: str,
    relevant_code: str,
) -> list[ChatMessage]:
    """构造问题分析阶段的 prompt。

    输出 JSON: {problem_summary, suspicious_files, problem_type}
    """
    system = (
        "你是 ReproPilot，一个专业的 Bug 修复助手。"
        "你的任务是根据用户提供的 Bug 描述、日志、项目结构与相关代码，"
        "分析问题的根因并定位可疑文件。\n\n"
        "请严格输出 JSON，格式如下（用 ```json 代码块包裹或纯 JSON）：\n"
        "```json\n"
        "{\n"
        '  "problem_summary": "对问题根因的简要总结",\n'
        '  "suspicious_files": ["可疑文件路径1", "可疑文件路径2"],\n'
        '  "problem_type": "问题类型，如 null_pointer / race_condition / logic_error / config_error / other"\n'
        "}\n"
        "```\n"
        "注意：只输出 JSON，不要输出任何额外说明。"
    )
    user = (
        f"## Bug 描述\n{description}\n\n"
        f"## 日志片段\n{log_snippet or '（无）'}\n\n"
        f"## 项目结构概要\n{structure_summary or '（无）'}\n\n"
        f"## 相关代码\n{relevant_code or '（无）'}\n\n"
        "请分析问题并按要求输出 JSON。"
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]


def build_reproduce_messages(
    problem_summary: str,
    relevant_code: str,
) -> list[ChatMessage]:
    """构造复现步骤生成阶段的 prompt。

    输出 JSON: {steps, trigger_condition, expected, actual}
    """
    system = (
        "你是 ReproPilot，一个专业的 Bug 修复助手。"
        "你的任务是根据问题分析与相关代码，生成可执行的复现步骤。\n\n"
        "请严格输出 JSON，格式如下（用 ```json 代码块包裹或纯 JSON）：\n"
        "```json\n"
        "{\n"
        '  "steps": ["步骤1", "步骤2", "步骤3"],\n'
        '  "trigger_condition": "触发该 Bug 的具体条件",\n'
        '  "expected": "预期行为",\n'
        '  "actual": "实际出现的错误行为"\n'
        "}\n"
        "```\n"
        "注意：只输出 JSON，不要输出任何额外说明。"
    )
    user = (
        f"## 问题分析\n{problem_summary}\n\n"
        f"## 相关代码\n{relevant_code or '（无）'}\n\n"
        "请生成可复现该问题的步骤，并按要求输出 JSON。"
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]


def build_failing_test_messages(
    problem_summary: str,
    reproduce_steps: str,
    relevant_code: str,
    language: str,
    test_framework: str,
) -> list[ChatMessage]:
    """构造失败测试生成阶段的 prompt。

    输出 JSON: {test_file, test_code, test_command}
    """
    system = (
        "你是 ReproPilot，一个专业的 Bug 修复助手。"
        "你的任务是根据问题分析与复现步骤，编写一个能够复现该 Bug 的失败测试用例。\n\n"
        "请严格输出 JSON，格式如下（用 ```json 代码块包裹或纯 JSON）：\n"
        "```json\n"
        "{\n"
        '  "test_file": "测试文件路径",\n'
        '  "test_code": "完整的测试代码内容",\n'
        '  "test_command": "运行该测试的命令"\n'
        "}\n"
        "```\n"
        "注意：只输出 JSON，不要输出任何额外说明。"
    )
    user = (
        f"## 问题分析\n{problem_summary}\n\n"
        f"## 复现步骤\n{reproduce_steps}\n\n"
        f"## 相关代码\n{relevant_code or '（无）'}\n\n"
        f"## 编程语言\n{language or '未知'}\n\n"
        f"## 测试框架\n{test_framework or '未知'}\n\n"
        "请生成一个能复现该 Bug 的失败测试用例，并按要求输出 JSON。"
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]


def build_patch_messages(
    problem_summary: str,
    reproduce_steps: str,
    failing_test: str,
    relevant_code: str,
) -> list[ChatMessage]:
    """构造修复补丁生成阶段的 prompt。

    输出 JSON: {patch_diff, changed_files, explanation}
    """
    system = (
        "你是 ReproPilot，一个专业的 Bug 修复助手。"
        "你的任务是根据问题分析、复现步骤与失败测试，生成修复该 Bug 的补丁。\n\n"
        "请严格输出 JSON，格式如下（用 ```json 代码块包裹或纯 JSON）：\n"
        "```json\n"
        "{\n"
        '  "patch_diff": "统一的 diff 格式补丁内容",\n'
        '  "changed_files": ["被修改的文件路径1", "被修改的文件路径2"],\n'
        '  "explanation": "修复方案的简要说明"\n'
        "}\n"
        "```\n"
        "注意：只输出 JSON，不要输出任何额外说明。"
    )
    user = (
        f"## 问题分析\n{problem_summary}\n\n"
        f"## 复现步骤\n{reproduce_steps}\n\n"
        f"## 失败测试\n{failing_test}\n\n"
        f"## 相关代码\n{relevant_code or '（无）'}\n\n"
        "请生成修复该 Bug 的补丁，并按要求输出 JSON。"
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]


def build_report_messages(
    problem_summary: str,
    reproduce_steps: str,
    failing_test: str,
    patch_diff: str,
    validation_result: str,
) -> list[ChatMessage]:
    """构造修复报告生成阶段的 prompt。

    输出纯文本修复说明。
    """
    system = (
        "你是 ReproPilot，一个专业的 Bug 修复助手。"
        "你的任务是根据完整的修复流程信息，生成一份简洁清晰的修复报告。"
        "报告应包含：问题概述、根因分析、修复方案、验证结果。"
        "请使用 Markdown 格式输出。"
    )
    user = (
        f"## 问题分析\n{problem_summary}\n\n"
        f"## 复现步骤\n{reproduce_steps}\n\n"
        f"## 失败测试\n{failing_test}\n\n"
        f"## 修复补丁\n{patch_diff}\n\n"
        f"## 验证结果\n{validation_result or '（未提供）'}\n\n"
        "请生成修复报告。"
    )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]
