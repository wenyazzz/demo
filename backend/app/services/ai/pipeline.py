"""分阶段编排 pipeline。

定义 Bug 修复流程各阶段的结构化结果与调用函数，
每个函数构造 prompt、调用 AI 服务、解析结构化输出。
"""
import json
import re
from dataclasses import dataclass
from typing import Optional

from app.services.ai.base import ChatMessage
from app.services.ai.prompts import (
    build_analysis_messages,
    build_failing_test_messages,
    build_patch_messages,
    build_report_messages,
    build_reproduce_messages,
)
from app.services.ai.service import AIService


# ---------------- 结构化结果 ----------------


@dataclass
class AnalysisResult:
    """问题分析阶段结果。"""

    problem_summary: str
    suspicious_files: list[str]
    problem_type: str


@dataclass
class ReproduceResult:
    """复现步骤阶段结果。"""

    steps: list[str]
    trigger_condition: str
    expected: str
    actual: str


@dataclass
class FailingTestResult:
    """失败测试阶段结果。"""

    test_file: str
    test_code: str
    test_command: str


@dataclass
class PatchResult:
    """修复补丁阶段结果。"""

    patch_diff: str
    changed_files: list[str]
    explanation: str


# ---------------- 工具函数 ----------------


def extract_json(text: str) -> dict:
    """从文本中提取 JSON 字典。

    解析顺序：
    1. 去掉 ```json ... ``` 代码块包裹后 json.loads
    2. 直接 json.loads
    3. 用正则找第一个 { 到最后一个 } 的子串再解析

    Raises:
        RuntimeError: 所有方式都解析失败。
    """
    # 1. 尝试提取 ```json ... ``` 代码块
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    if fence_match:
        candidate = fence_match.group(1).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 2. 直接 json.loads
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass

    # 3. 取第一个 { 到最后一个 } 的子串
    first = text.find("{")
    last = text.rfind("}")
    if first != -1 and last != -1 and last > first:
        candidate = text[first : last + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    raise RuntimeError(f"无法从 AI 输出中解析 JSON: {text[:200]}")


def _to_str(value, default: str = "") -> str:
    """安全转字符串。"""
    if value is None:
        return default
    return str(value)


def _to_str_list(value, default: Optional[list] = None) -> list[str]:
    """安全转字符串列表。"""
    if default is None:
        default = []
    if value is None:
        return default
    if isinstance(value, list):
        return [str(item) for item in value]
    # 单个值也包装成列表
    return [str(value)]


# ---------------- 阶段函数 ----------------


def analyze(
    ai_service: AIService,
    task_id: int,
    description: str,
    log_snippet: str,
    structure_summary: str,
    relevant_code: str,
    provider: Optional[str] = None,
    model: str = "",
    db_session=None,
) -> AnalysisResult:
    """问题分析阶段。"""
    messages = build_analysis_messages(
        description, log_snippet, structure_summary, relevant_code
    )
    result = ai_service.chat(
        task_id=task_id,
        stage="analyze",
        messages=messages,
        provider=provider,
        model=model,
        db_session=db_session,
    )
    data = extract_json(result.content)
    return AnalysisResult(
        problem_summary=_to_str(data.get("problem_summary")),
        suspicious_files=_to_str_list(data.get("suspicious_files")),
        problem_type=_to_str(data.get("problem_type")),
    )


def generate_reproduce(
    ai_service: AIService,
    task_id: int,
    problem_summary: str,
    relevant_code: str,
    provider: Optional[str] = None,
    model: str = "",
    db_session=None,
) -> ReproduceResult:
    """复现步骤生成阶段。"""
    messages = build_reproduce_messages(problem_summary, relevant_code)
    result = ai_service.chat(
        task_id=task_id,
        stage="reproduce",
        messages=messages,
        provider=provider,
        model=model,
        db_session=db_session,
    )
    data = extract_json(result.content)
    return ReproduceResult(
        steps=_to_str_list(data.get("steps")),
        trigger_condition=_to_str(data.get("trigger_condition")),
        expected=_to_str(data.get("expected")),
        actual=_to_str(data.get("actual")),
    )


def generate_failing_test(
    ai_service: AIService,
    task_id: int,
    problem_summary: str,
    reproduce_steps: str,
    relevant_code: str,
    language: str,
    test_framework: str,
    provider: Optional[str] = None,
    model: str = "",
    db_session=None,
) -> FailingTestResult:
    """失败测试生成阶段。"""
    messages = build_failing_test_messages(
        problem_summary, reproduce_steps, relevant_code, language, test_framework
    )
    result = ai_service.chat(
        task_id=task_id,
        stage="failing_test",
        messages=messages,
        provider=provider,
        model=model,
        db_session=db_session,
    )
    data = extract_json(result.content)
    return FailingTestResult(
        test_file=_to_str(data.get("test_file")),
        test_code=_to_str(data.get("test_code")),
        test_command=_to_str(data.get("test_command")),
    )


def generate_patch(
    ai_service: AIService,
    task_id: int,
    problem_summary: str,
    reproduce_steps: str,
    failing_test: str,
    relevant_code: str,
    provider: Optional[str] = None,
    model: str = "",
    db_session=None,
) -> PatchResult:
    """修复补丁生成阶段。"""
    messages = build_patch_messages(
        problem_summary, reproduce_steps, failing_test, relevant_code
    )
    result = ai_service.chat(
        task_id=task_id,
        stage="patch",
        messages=messages,
        provider=provider,
        model=model,
        db_session=db_session,
    )
    data = extract_json(result.content)
    return PatchResult(
        patch_diff=_to_str(data.get("patch_diff")),
        changed_files=_to_str_list(data.get("changed_files")),
        explanation=_to_str(data.get("explanation")),
    )


def generate_report_text(
    ai_service: AIService,
    task_id: int,
    problem_summary: str,
    reproduce_steps: str,
    failing_test: str,
    patch_diff: str,
    validation_result: str,
    provider: Optional[str] = None,
    model: str = "",
    db_session=None,
) -> str:
    """修复报告生成阶段，返回纯文本报告。"""
    messages = build_report_messages(
        problem_summary, reproduce_steps, failing_test, patch_diff, validation_result
    )
    result = ai_service.chat(
        task_id=task_id,
        stage="report",
        messages=messages,
        provider=provider,
        model=model,
        db_session=db_session,
    )
    return result.content
