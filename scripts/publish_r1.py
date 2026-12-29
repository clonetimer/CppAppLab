"""Publish exactly the two products that passed the installed R1 tests on this SHA."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time
import zipfile

TAG = "v0.2.0"
BRANCH = "feat/software-development-r1"
TITLE = "CppAppLab v0.2.0 · 软件开发教学体系 R1"
FILES = {"windows": "CppAppLab-Windows-x64-Native-Online-v0.2.0.zip",
         "ubuntu": "CppAppLab-Ubuntu-22.04-24.04-x86_64-v0.2.0.tar.gz"}
REQUIRED = {"CppAppLab CI", "CP7 Windows native foundation", "Software development track"}


def ensure(value, message):
    if not value:
        raise RuntimeError(message)


def inspect(root, sha):
    assets = {}
    for platform, name in FILES.items():
        folder = root / platform
        ensure({f.name for f in folder.iterdir()} == {name, "SHA256SUMS"}, "Unexpected candidate inventory")
        path = folder / name
        ensure(path.is_file() and not path.is_symlink(), "Expected a regular candidate archive")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        ensure((folder / "SHA256SUMS").read_text().strip() == digest + "  " + name, "Archive digest mismatch")
        if platform == "windows":
            with zipfile.ZipFile(path) as z:
                info = json.loads(z.read("package-manifest.json"))
                ensure(z.testzip() is None and info["source_commit"] == sha and info["version"] == TAG[1:]
                       and info["profile"] == "native-online", "Wrong Windows candidate")
                ensure({"CppAppLab.exe", "bin/cppapplab.exe", "course/software/S14.md", "prepare-runtime.py",
                        "provenance/software-tools.json", "Dev-PowerShell.cmd",
                        "private-toolchain.cmake"} <= set(z.namelist()), "Incomplete Windows candidate")
        else:
            with tarfile.open(path) as t:
                metas = [m for m in t if m.name.endswith("/BUILD-INFO.txt")]
                ensure(len(metas) == 1, "Ambiguous Linux provenance")
                meta = t.extractfile(metas[0]).read().decode().splitlines()
                ensure({f"Source commit: {sha}", "Version: " + TAG[1:], "Build target: Ubuntu 22.04 LTS x86_64"}
                       <= set(meta), "Wrong Ubuntu candidate")
        assets[name] = (path, digest)
    return assets


def gh(*args, body=None):
    return subprocess.check_output(["gh", *args], timeout=120,
                                   input=None if body is None else json.dumps(body).encode())


def api(endpoint, **kwargs):
    return json.loads(gh("api", "repos/{owner}/{repo}/" + endpoint, **kwargs))


def exact_head(sha):
    ensure(api(f"git/ref/heads/{BRANCH}")["object"]["sha"] == sha, "Refusing a stale release")


def wait_for_checks(sha):
    for _ in range(120):
        runs = api(f"actions/runs?head_sha={sha}&event=push&per_page=100")["workflow_runs"]
        states = {name: [r["conclusion"] or r["status"] for r in runs if r["name"] == name
                         and r["head_sha"] == sha and r["head_branch"] == BRANCH and r["event"] == "push"]
                  for name in REQUIRED}
        print(states, flush=True)
        if all("success" in values for values in states.values()):
            return
        ensure(not any(v and all(s in {"failure", "cancelled", "timed_out"} for s in v)
                       for v in states.values()), "A required workflow failed")
        time.sleep(25)
    raise RuntimeError("Timed out waiting for the matching push workflows")


def notes(assets):
    return """W1–W9 保留 25 门课程和 617 项验收检查。进入工作台的「软件开发」，按顺序完成 S1–S14，从需求分析、Git 和 Qt 桌面开发，到回归测试、升级和独立应用交付。

### Windows x64 原生版

完整解压到可写的短英文目录，双击 `CppAppLab.exe`。首次联网从 python.org、repo.msys2.org 和 GitHub 的 Git for Windows 下载并校验私有工具。无需 WSL 或手动安装 Python、Git、Qt、Ninja、GoogleTest。首次准备完成后可离线使用。独立编译导出项目时，双击 `Dev-PowerShell.cmd` 打开开发终端。需要真实符号链接的练习可能要求开启 Windows 开发人员模式。

### Ubuntu 22.04 / 24.04 x86_64

使用同一个 tar.gz，完整解压后在终端中运行 `./start-web-workbench`。按提示确认安装缺少的开发依赖，或先用 `./prepare-ubuntu --check` 检查。CLI 可直接运行 `./cppapplab --help`。无需自行更换系统 glibc。

升级请解压到新目录，保留原有学习工作区。详细教程在包内的 `course/software`。

### SHA-256

""" + "\n".join(f"- `{name}`  \n  `{digest}`" for name, (_, digest) in assets.items())


def publish(sha, assets):
    exact_head(sha)
    releases = api("releases?per_page=100")
    matches = [r for r in releases if r["tag_name"] == TAG]
    if matches:
        release, = matches
        ensure(release["target_commitish"] == sha and release["name"] == TITLE and not release["prerelease"],
               "Refusing to change an unrelated release")
    else:
        tags = api("git/matching-refs/tags/" + TAG)
        ensure(not any(t["ref"] == "refs/tags/" + TAG for t in tags), "Refusing to reuse an existing tag")
        release = json.loads(gh("api", "repos/{owner}/{repo}/releases", "--method", "POST", "--input", "-",
                                body=dict(tag_name=TAG, name=TITLE, target_commitish=sha, draft=True,
                                          prerelease=False, body=notes(assets))))
    endpoint = "releases/" + str(release["id"])
    present = {f["name"] for f in release["assets"]}
    ensure(present <= assets.keys(), "Unexpected draft attachments")
    for name in assets.keys() - present:
        ensure(release["draft"], "Published release is missing an asset")
        gh("release", "upload", TAG, str(assets[name][0]))
    current = api(endpoint)
    ensure(sorted(f["name"] for f in current["assets"]) == sorted(assets), "Wrong release inventory")
    for asset in current["assets"]:
        blob = gh("api", "repos/{owner}/{repo}/releases/assets/" + str(asset["id"]), "-H",
                  "Accept: application/octet-stream")
        ensure(hashlib.sha256(blob).hexdigest() == assets[asset["name"]][1], "Uploaded bytes changed")
        print("Verified GitHub attachment", asset["name"], len(blob))
    exact_head(sha)
    if current["draft"]:
        gh("api", "repos/{owner}/{repo}/" + endpoint, "--method", "PATCH", "--input", "-",
           body={"draft": False, "make_latest": "true"})
    public = api("releases/tags/" + TAG)
    ensure(not public["draft"] and not public["prerelease"] and public["id"] == current["id"]
           and sorted(a["name"] for a in public["assets"]) == sorted(assets), "Public release did not match")
    ensure(api("git/ref/tags/" + TAG)["object"]["sha"] == sha, "Tag did not match accepted commit")
    print(public["html_url"], flush=True)


if __name__ == "__main__":
    sha = os.environ["GITHUB_SHA"]
    ensure(os.environ["GITHUB_EVENT_NAME"] == "push" and os.environ["GITHUB_REF"] == "refs/heads/" + BRANCH
           and os.environ["GITHUB_REPOSITORY"].lower() == "clonetimer/cppapplab" and re.fullmatch("[0-9a-f]{40}", sha),
           "This publisher requires the R1 release push")
    assets = inspect(Path(sys.argv[1]), sha)
    wait_for_checks(sha)
    publish(sha, assets)
