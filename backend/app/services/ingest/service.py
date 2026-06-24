"""代码接入服务（Ingest Service）。

提供三种代码接入方式：
- zip：上传 zip 压缩包，解压到任务工作区
- git：克隆 git 仓库到任务工作区
- snippet：根据代码片段创建最小项目骨架

接入完成后调用 detector 识别项目类型，并返回 IngestResult。
"""
import json
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.services.ingest.detector import ProjectInfo, detect_project, summarize_structure
from app.services.ingest.workspace import create_workspace


@dataclass
class IngestResult:
    """接入结果。"""

    workspace: Path
    """任务工作区路径"""

    language: str
    """识别出的编程语言"""

    test_framework: str
    """识别出的测试框架"""

    structure_summary: str
    """项目目录结构摘要文本"""

    entry_files: list[str] = field(default_factory=list)
    """入口文件相对路径列表"""


class IngestService:
    """代码接入服务：统一处理 zip / git / snippet 三种接入方式。"""

    # ---------------- 统一入口 ----------------

    def ingest(
        self,
        task_id: int,
        ingest_type: str,
        *,
        file_bytes: bytes | None = None,
        filename: str | None = None,
        git_url: str | None = None,
        git_branch: str | None = None,
        snippet: str | None = None,
        language: str | None = None,
    ) -> IngestResult:
        """统一接入入口，按 ingest_type 分发到具体实现。

        参数根据 ingest_type 选择性提供：
        - "zip"：file_bytes + filename
        - "git"：git_url + git_branch
        - "snippet"：snippet + language
        """
        if ingest_type == "zip":
            if file_bytes is None or filename is None:
                raise BadRequestError("zip 接入需要提供 file_bytes 与 filename")
            return self.ingest_zip(task_id, file_bytes, filename)
        elif ingest_type == "git":
            if git_url is None:
                raise BadRequestError("git 接入需要提供 git_url")
            return self.ingest_git(task_id, git_url, git_branch)
        elif ingest_type == "snippet":
            if snippet is None or language is None:
                raise BadRequestError("snippet 接入需要提供 snippet 与 language")
            return self.ingest_snippet(task_id, snippet, language)
        else:
            raise BadRequestError(f"不支持的接入类型: {ingest_type}")

    # ---------------- zip 接入 ----------------

    def ingest_zip(self, task_id: int, file_bytes: bytes, filename: str) -> IngestResult:
        """zip 压缩包接入。

        - 校验文件大小（不超过 MAX_UPLOAD_SIZE_MB）
        - 校验文件名后缀为 .zip
        - 解压到任务工作区，防御 zip slip 攻击
        - 调用 detect_project 识别项目类型
        """
        # 校验文件大小
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise BadRequestError(
                f"文件大小 {len(file_bytes)} 字节超过上限 {settings.MAX_UPLOAD_SIZE_MB}MB"
            )

        # 校验文件名后缀
        if not filename.lower().endswith(".zip"):
            raise BadRequestError("仅支持 .zip 后缀的压缩包")

        # 创建任务工作区
        workspace = create_workspace(task_id)

        # 写入临时文件后用 zipfile 解压（zipfile 需要文件路径或类文件对象）
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = Path(tmp.name)

        try:
            with zipfile.ZipFile(tmp_path, "r") as zf:
                # 解压前校验每个成员路径，防止 zip slip 攻击
                for member in zf.infolist():
                    self._validate_zip_member(member, workspace)
                # 安全解压
                zf.extractall(workspace)
        except zipfile.BadZipFile as exc:
            raise BadRequestError(f"无效的 zip 文件: {exc}")
        finally:
            # 清理临时文件
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

        return self._build_result(workspace)

    @staticmethod
    def _validate_zip_member(member: zipfile.ZipInfo, workspace: Path) -> None:
        """校验 zip 成员路径安全性，防止 zip slip 攻击。

        规则：
        - 路径不包含 ".."
        - 解析后仍位于 workspace 之下
        """
        member_name = member.filename
        # 拒绝包含 .. 的路径
        if ".." in Path(member_name).parts:
            raise BadRequestError(f"zip 成员路径包含非法字符 '..': {member_name}")
        # 解析绝对路径并校验仍在 workspace 之下
        target = (workspace / member_name).resolve()
        try:
            target.relative_to(workspace.resolve())
        except ValueError:
            raise BadRequestError(f"zip 成员路径逃逸出工作区: {member_name}")

    # ---------------- git 接入 ----------------

    def ingest_git(
        self, task_id: int, git_url: str, git_branch: str | None = None
    ) -> IngestResult:
        """git 仓库接入。

        - 校验 git_url 格式（必须是 http/https 开头）
        - 用 subprocess 执行 git clone --depth 1，指定分支用 -b
        - 超时 GIT_CLONE_TIMEOUT_SEC
        - 调用 detect_project 识别项目类型
        """
        # 校验 git_url 格式
        if not self._is_safe_git_url(git_url):
            raise BadRequestError(f"非法的 git_url: {git_url}")

        # 创建任务工作区
        workspace = create_workspace(task_id)

        # 组装 git clone 命令
        cmd: list[str] = ["git", "clone", "--depth", "1"]
        if git_branch:
            cmd.extend(["-b", git_branch])
        cmd.extend([git_url, str(workspace)])

        try:
            subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                timeout=settings.GIT_CLONE_TIMEOUT_SEC,
            )
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise BadRequestError(f"git clone 失败: {stderr or exc}")
        except subprocess.TimeoutExpired:
            raise BadRequestError(
                f"git clone 超时（{settings.GIT_CLONE_TIMEOUT_SEC}s）"
            )

        return self._build_result(workspace)

    @staticmethod
    def _is_safe_git_url(git_url: str) -> bool:
        """校验 git_url 安全性：必须是 http/https 协议，且主机名非空。"""
        if not git_url:
            return False
        try:
            parsed = urlparse(git_url)
        except ValueError:
            return False
        # 仅允许 http/https 协议，禁止 file://、ssh://、git@ 等可能引发本地文件访问或命令注入的形式
        if parsed.scheme not in ("http", "https"):
            return False
        if not parsed.hostname:
            return False
        return True

    # ---------------- snippet 接入 ----------------

    def ingest_snippet(self, task_id: int, snippet: str, language: str) -> IngestResult:
        """代码片段接入：根据 language 创建最小项目骨架并写入 snippet。

        - javascript/typescript：创建 package.json + 写入 snippet 到 src/snippet.{js,ts}
        - python：创建空 requirements.txt + 写入 snippet 到 snippet.py
        """
        lang = (language or "").lower().strip()
        if lang not in ("javascript", "typescript", "python"):
            raise BadRequestError(f"不支持的 snippet 语言: {language}")

        # 创建任务工作区
        workspace = create_workspace(task_id)

        if lang in ("javascript", "typescript"):
            self._create_node_skeleton(workspace, lang, snippet)
        elif lang == "python":
            self._create_python_skeleton(workspace, snippet)

        return self._build_result(workspace)

    @staticmethod
    def _create_node_skeleton(workspace: Path, language: str, snippet: str) -> None:
        """创建 Node 项目最小骨架。"""
        is_ts = language == "typescript"
        # 创建 src 目录
        src_dir = workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)

        # 写入 package.json
        pkg = {
            "name": "repropilot-snippet",
            "version": "1.0.0",
            "private": True,
            "scripts": {
                "start": "node src/snippet.js" if not is_ts else "ts-node src/snippet.ts",
                "test": "jest" if not is_ts else "jest",
            },
            "devDependencies": {},
        }
        if is_ts:
            pkg["devDependencies"]["typescript"] = "^5.0.0"
            pkg["devDependencies"]["jest"] = "^29.0.0"
            pkg["devDependencies"]["ts-jest"] = "^29.0.0"
        else:
            pkg["devDependencies"]["jest"] = "^29.0.0"

        (workspace / "package.json").write_text(
            json.dumps(pkg, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        # 写入 snippet 文件
        ext = "ts" if is_ts else "js"
        snippet_path = src_dir / f"snippet.{ext}"
        snippet_path.write_text(snippet, encoding="utf-8")

    @staticmethod
    def _create_python_skeleton(workspace: Path, snippet: str) -> None:
        """创建 Python 项目最小骨架。"""
        # 创建空 requirements.txt
        (workspace / "requirements.txt").write_text("", encoding="utf-8")
        # 写入 snippet 到 snippet.py
        (workspace / "snippet.py").write_text(snippet, encoding="utf-8")

    # ---------------- 结果构建 ----------------

    @staticmethod
    def _build_result(workspace: Path) -> IngestResult:
        """识别项目类型并构建 IngestResult。"""
        info: ProjectInfo = detect_project(workspace)
        structure = summarize_structure(workspace, max_depth=3)
        return IngestResult(
            workspace=workspace,
            language=info.language,
            test_framework=info.test_framework,
            structure_summary=structure,
            entry_files=info.entry_files,
        )
