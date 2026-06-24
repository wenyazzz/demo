"""项目类型识别模块。

扫描任务工作区，识别编程语言、测试框架、依赖文件与入口文件，
并生成项目目录结构摘要文本（供 AI 阅读上下文使用）。
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

# 生成目录结构摘要时忽略的目录名
_IGNORED_DIRS = {
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".cache",
    "coverage",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


@dataclass
class ProjectInfo:
    """项目识别结果。"""

    language: str = "unknown"
    """编程语言：javascript / typescript / python / unknown"""

    test_framework: str = "unknown"
    """测试框架：jest / vitest / pytest / unknown"""

    has_dependencies: bool = False
    """是否存在依赖声明文件（package.json / requirements.txt / pyproject.toml）"""

    entry_files: list[str] = field(default_factory=list)
    """入口文件相对路径列表（相对工作区根）"""


def _load_package_json(workspace: Path) -> dict | None:
    """读取并解析 package.json，失败返回 None。"""
    pkg_path = workspace / "package.json"
    if not pkg_path.is_file():
        return None
    try:
        return json.loads(pkg_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _detect_node_project(workspace: Path, pkg: dict) -> ProjectInfo:
    """识别 Node 项目（javascript/typescript）。"""
    has_tsconfig = (workspace / "tsconfig.json").is_file()

    dependencies: dict = pkg.get("dependencies", {}) or {}
    dev_dependencies: dict = pkg.get("devDependencies", {}) or {}
    all_deps = {**dependencies, **dev_dependencies}

    # 判定 typescript：依赖中含 typescript 或存在 tsconfig.json
    is_typescript = "typescript" in all_deps or has_tsconfig
    language = "typescript" if is_typescript else "javascript"

    # 判定测试框架：优先 vitest，其次 jest，默认 jest
    if "vitest" in all_deps:
        test_framework = "vitest"
    elif "jest" in all_deps:
        test_framework = "jest"
    else:
        test_framework = "jest"

    # 收集入口文件
    entry_files: list[str] = []
    candidate_entries = []
    if is_typescript:
        candidate_entries = ["src/index.ts", "src/main.ts", "index.ts", "main.ts"]
    else:
        candidate_entries = ["src/index.js", "src/main.js", "index.js", "main.js"]
    for rel in candidate_entries:
        if (workspace / rel).is_file():
            entry_files.append(rel)

    return ProjectInfo(
        language=language,
        test_framework=test_framework,
        has_dependencies=True,
        entry_files=entry_files,
    )


def _detect_python_project(workspace: Path) -> ProjectInfo:
    """识别 Python 项目。"""
    has_requirements = (workspace / "requirements.txt").is_file()
    has_pyproject = (workspace / "pyproject.toml").is_file()
    has_setup = (workspace / "setup.py").is_file()
    has_dependencies = has_requirements or has_pyproject or has_setup

    # 收集入口文件
    entry_files: list[str] = []
    for rel in ["main.py", "app.py", "run.py", "src/main.py", "src/app.py"]:
        if (workspace / rel).is_file():
            entry_files.append(rel)

    return ProjectInfo(
        language="python",
        test_framework="pytest",
        has_dependencies=has_dependencies,
        entry_files=entry_files,
    )


def detect_project(workspace: Path) -> ProjectInfo:
    """扫描工作区识别项目类型。

    识别优先级：
    1. 存在 package.json -> Node 项目（javascript/typescript）
    2. 存在 requirements.txt / pyproject.toml / setup.py -> Python 项目
    3. 否则返回 language="unknown"
    """
    if not workspace.is_dir():
        return ProjectInfo()

    # 优先检测 Node 项目
    pkg = _load_package_json(workspace)
    if pkg is not None:
        return _detect_node_project(workspace, pkg)

    # 检测 Python 项目
    if (workspace / "requirements.txt").is_file() or (workspace / "pyproject.toml").is_file() or (workspace / "setup.py").is_file():
        return _detect_python_project(workspace)

    return ProjectInfo()


def summarize_structure(workspace: Path, max_depth: int = 3) -> str:
    """生成项目目录结构摘要文本（用于给 AI 看上下文）。

    以树形结构展示工作区目录，忽略 node_modules、.git、__pycache__、.venv 等。
    超过 max_depth 深度的目录会被截断并标注 "..."。
    """
    if not workspace.is_dir():
        return ""

    lines: list[str] = []
    # 根节点使用工作区目录名
    root_name = workspace.name or str(workspace)
    lines.append(f"{root_name}/")

    def _walk(directory: Path, prefix: str, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            children = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except (PermissionError, OSError):
            return

        # 过滤忽略目录与隐藏文件
        visible = [
            child for child in children
            if child.name not in _IGNORED_DIRS and not child.name.startswith(".")
        ]

        for idx, child in enumerate(visible):
            is_last = idx == len(visible) - 1
            connector = "└── " if is_last else "├── "
            child_prefix = "    " if is_last else "│   "

            if child.is_dir():
                lines.append(f"{prefix}{connector}{child.name}/")
                _walk(child, prefix + child_prefix, depth + 1)
            else:
                lines.append(f"{prefix}{connector}{child.name}")

    _walk(workspace, "", 1)
    return "\n".join(lines)
