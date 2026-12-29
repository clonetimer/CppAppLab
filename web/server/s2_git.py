"""Run the S2 Git exercise in a throwaway repository and export its real history."""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import subprocess
import tempfile
import time
import zipfile


_STEPS = (
    ("git init -b main", "在空目录中建立仓库，指定 main 为初始分支。"),
    ("git add .", "把工程文件加入暂存区。"),
    ("git commit -m base", "先在 main 上提交可构建的基线。"),
    ("git switch -c feature/demo", "从基线创建并切换到演练分支。"),
    ("git add demo.txt", "把刚创建的演练文件加入暂存区。"),
    ("git commit -m demo", "在演练分支提交新增文件。"),
    ("git switch main", "合并前切回接收变更的主分支。"),
    ("git merge --no-ff feature/demo -m merge", "显式生成合并提交，保留两条分支的历史。"),
    ("git revert --no-edit -m 1 HEAD", "保留合并提交的第一父节点 main，用新提交撤销演练变更。"),
    ("git log --oneline --graph --all", "查看全部分支的提交图，核对回退后历史仍在。"),
)
SOLUTION = "\n".join(command for command, _ in _STEPS)
_FILES = {"CMakeLists.txt", ".gitignore", "requirements.md",
          "include/task.hpp", "src/main.cpp", "src/task.cpp"}
_HOST_GIT: Path | None = None
_PRIVATE_GIT: Path | None = None


def _find_git(directories: list[Path], name: str) -> Path | None:
    try:
        cwd = Path.cwd()
    except OSError:
        return None
    for directory in directories:
        # Windows executable lookup can implicitly include the current directory.
        # Only inspect explicit absolute directories, skipping UNC shares as well.
        if not directory.is_absolute() or directory.drive.startswith("\\\\") or directory == cwd:
            continue
        tool = directory / name
        try:
            if not directory.samefile(cwd) and tool.is_file() and os.access(tool, os.X_OK):
                return tool
        except OSError:
            continue
    return None


def _windows_path() -> list[Path]:
    return [Path(entry.strip('"')) for entry in os.environ.get("PATH", "").split(os.pathsep)]


def remember_windows_git(private: Path | None = None) -> None:
    """Called once before the launcher restricts PATH. Do not run anything here."""
    global _HOST_GIT, _PRIVATE_GIT
    _PRIVATE_GIT = private
    _HOST_GIT = None if private else _find_git(_windows_path(), "git.exe")


def _windows_git() -> Path | None:
    if _PRIVATE_GIT is not None:
        # A damaged private installation must never silently switch to host Git.
        return _find_git([_PRIVATE_GIT.parent], "git.exe")
    directories = _windows_path()
    # The selected private tools take precedence. Recheck the saved file at use.
    if _HOST_GIT is not None:
        directories.append(_HOST_GIT.parent)
    for key, suffix in (("ProgramFiles", "Git/cmd"), ("ProgramW6432", "Git/cmd"),
                        ("LOCALAPPDATA", "Programs/Git/cmd")):
        root = Path(os.environ.get(key, ""))
        if root.is_absolute():
            directories.append(root / suffix)
    return _find_git(directories, "git.exe")


def _git() -> Path | None:
    if os.name == "nt":
        return _windows_git()
    return _find_git([Path(p) for p in os.get_exec_path()], "git")


def _environment(tool: Path, home: Path) -> dict[str, str]:
    # Do not inherit any repository, config overrides, credentials or hooks.
    empty = home / "empty"
    empty.mkdir()
    env = {name: os.environ[name] for name in ("SystemRoot", "WINDIR", "SystemDrive", "COMSPEC")
           if name in os.environ}
    system = Path(env.get("SystemRoot", r"C:\Windows"))
    path = str(system / "System32") if os.name == "nt" else os.defpath
    env.update(PATH=str(tool.parent) + os.pathsep + path, LC_ALL="C",
               HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home),
               TMPDIR=str(home), TEMP=str(home), TMP=str(home), GIT_TEMPLATE_DIR=str(empty),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home), GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="",
               GIT_AUTHOR_NAME="CppAppLab", GIT_COMMITTER_NAME="CppAppLab",
               GIT_AUTHOR_EMAIL="s2@example.invalid", GIT_COMMITTER_EMAIL="s2@example.invalid")
    return env


def _export(repo: Path) -> bytes:
    # Keep just the working tree, local refs, index and objects. In particular
    # do not carry machine-specific init settings, reflogs or sample hooks.
    git = repo / ".git"
    names = _FILES | {".git/HEAD", ".git/index", ".git/refs/heads/main", ".git/refs/heads/feature/demo"}
    names.update(p.relative_to(repo).as_posix() for p in (git / "objects").glob("*/*") if p.is_file())
    data = BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in sorted(names):
            archive.writestr(zipfile.ZipInfo("todo/" + name), (repo / name).read_bytes(),
                             compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(zipfile.ZipInfo("todo/.git/config"),
                         b"[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tfilemode = false\n\tautocrlf = false\n")
    return data.getvalue()


def verify(answers: dict, files: dict[str, str]) -> dict:
    transcript: list[str] = []

    def failure(message: str) -> dict:
        return dict(ok=False, message=message, log="\n".join(transcript), archive=b"")

    value = answers.get("git") if isinstance(answers, dict) else None
    if not isinstance(value, str) or len(value) > 2048:
        return failure("请选择本课提供的 Git 命令。")
    lines = [" ".join(line.split()) for line in value.splitlines() if line.strip()]
    for i, (command, hint) in enumerate(_STEPS):
        if i >= len(lines) or lines[i] != command:
            return failure(f"第 {i + 1} 步需要调整。{hint}")
    if len(lines) != len(_STEPS):
        return failure("提交图已是最后一步，请移除多余的命令。")
    if not isinstance(files, dict) or files.keys() != _FILES or any(
            not isinstance(text, str) or len(text) > 65536 for text in files.values()):
        return failure("S2 工程文件不完整，请重新检查代码和需求规格。")
    tool = _git()
    if not tool:
        return failure("未找到 Git。请安装 Git 2.28 或更新版并重新启动工作台。Windows 可安装 Git for Windows。")

    try:
        with tempfile.TemporaryDirectory(prefix="cppapplab-s2-") as scratch:
            home = Path(scratch).resolve()
            env = _environment(tool, home)
            repo = home / "todo"
            repo.mkdir()
            deadline = time.monotonic() + 45

            def run(*args: str) -> str:
                # Only literals from the lesson are passed here, never a line from the browser.
                output = subprocess.run(
                    [str(tool), "-c", "core.autocrlf=false", "-c", "core.filemode=false",
                     "-c", "core.hooksPath=" + (home / "empty").as_posix(), *args],
                    cwd=repo, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, timeout=min(10, deadline - time.monotonic()), check=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                ).stdout.decode("utf-8", "replace").strip()
                return output.replace(home.as_posix(), ".").replace(str(home), ".")

            for i, (command, _) in enumerate(_STEPS):
                # Fixed synthetic exercise times keep the same project reproducible on re-export.
                env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"2000-01-01T00:00:{i:02d}+00:00"
                transcript.append("$ " + command)
                result = run(*command.split()[1:])
                if result:
                    transcript.append(result[:1200])
                if command == "git init -b main":
                    for name, text in files.items():
                        target = repo / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(text.encode("utf-8"))
                    transcript.append("已放入工程文件和 S1 需求规格。")
                elif command == "git switch -c feature/demo":
                    (repo / "demo.txt").write_bytes(b"S2 feature branch exercise\n")
                    transcript.append("已在演练分支创建 demo.txt。")
                elif command.startswith("git merge ") and not (repo / "demo.txt").is_file():
                    return failure("合并后缺少演练文件。")

            if (run("rev-list", "--count", "--all") != "4" or run("status", "--porcelain") or
                    run("rev-parse", "HEAD^{tree}") != run("rev-parse", "HEAD~2^{tree}") or
                    set(run("ls-files").splitlines()) != _FILES or (repo / "demo.txt").exists()):
                return failure("回退后工程与首次提交不一致，请核对提交图。")
            # Rebuild the index without exporting host file timestamps or inode numbers.
            (repo / ".git/index").unlink()
            run("read-tree", "HEAD")
            archive = _export(repo)
    except subprocess.TimeoutExpired:
        return failure("Git 操作超时，请检查本机 Git 后重试。")
    except subprocess.CalledProcessError as exc:
        return failure(f"Git 返回 {exc.returncode}，请检查本机 Git 版本（需 2.28 或更新版）和临时目录权限。")
    except (OSError, UnicodeError):
        return failure("无法完成本地 Git 演练，请检查 Git 和临时目录的读写权限。")
    return dict(ok=True, message="已验证 4 次提交。main 恢复到基线，演练分支和合并历史仍可查看。",
                log="\n".join(transcript), archive=archive)
