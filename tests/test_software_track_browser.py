"""Exercise the software development track with real Chromium, HTTP and the native C++ engine."""
from __future__ import annotations

import os
import subprocess
import zipfile
from pathlib import Path
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/server"))
from cppapplab_web import CppAppLabWebServer

W_CATALOG = "4dd7b15e2ec0e80af93967bacfbfd150dd83433e30ac66060a0db2f66cb2e228"


def exercise_s3(page, base, images, document):
    from playwright.sync_api import expect
    import s3_design

    lesson = page.locator("#s3-lesson")
    export = page.locator("#s3-export")

    def status(value):
        expect(lesson).to_have_attribute("data-status", value, timeout=15000)

    def choose(field, value):
        lesson.locator(f'select[name="{field}"]').select_option(value)

    page.locator("#s3-open").click()
    status("NEW")
    assert page.locator("#s3-requirements").text_content() == document
    assert "valid_title" in page.locator("#s3-source").text_content()
    expect(export).to_be_hidden()
    choose("view", "TaskService")
    choose("service", "MemoryStore")
    page.locator("#s3-save").click()
    status("DRAFT")
    page.locator("#s3-back").click()
    page.locator("#s3-open").click()
    status("DRAFT")
    expect(lesson.locator('select[name="service"]')).to_have_value("MemoryStore")
    for field in ("implementation", "contract", "invalid"):
        choose(field, s3_design.OPTIONS[field][0])
    page.locator("#s3-check").click()
    status("REVISE")
    expect(export).to_be_hidden()
    expect(page.locator("#s3-feedback")).to_contain_text("内存")
    choose("service", "ITaskStore")
    expect(page.locator("#s3-links path")).to_have_count(3)
    page.locator("#s3-diagram").scroll_into_view_if_needed()
    page.screenshot(path=images / "S3-diagram.png")
    page.locator("#s3-check").click()
    status("PASS")
    page.screenshot(path=images / "S3-checked.png")
    href = base + export.get_attribute("href")
    with page.expect_download() as result:
        export.click()
    with tempfile.TemporaryDirectory(prefix="S3 export ") as tmp:
        with zipfile.ZipFile(result.value.path()) as archive:
            assert archive.testzip() is None
            assert archive.read("todo/requirements.md").decode() == document
            assert archive.read("todo/include/task_design.hpp").decode() == s3_design.HEADER
            assert archive.read("todo/docs/design.md").decode() == s3_design.DOCUMENT
            archive.extractall(tmp)
        root = Path(tmp) / "todo"
        subprocess.run(["g++", "-std=c++17", "-Iinclude", "-include", "task_design.hpp",
                        "-fsyntax-only", "src/task.cpp", "src/main.cpp"], cwd=root, check=True, timeout=60)
        git = subprocess.check_output(["git", "status", "--porcelain", "-uall"], cwd=root, text=True, timeout=20)
        assert set(git.splitlines()) == {"?? docs/design.md", "?? include/task_design.hpp"}, git
        assert subprocess.check_output(["git", "rev-list", "--count", "--all"], cwd=root, timeout=20).strip() == b"4"
    page.set_viewport_size({"width": 375, "height": 740})
    page.locator("#s3-diagram").scroll_into_view_if_needed()
    assert lesson.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=images / "S3-mobile.png")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator("#s3-back").click()
    expect(page.locator("#s2-lesson")).to_have_attribute("data-status", "PASS")
    print("[PASS] S3 draft, corrected dependency, UML, Git history and C++17 declarations")
    return href


def exercise_s2(page, base, images, document):
    from playwright.sync_api import expect
    import s2_build
    import s2_git

    lesson = page.locator("#s2-lesson")
    export = page.locator("#s2-export")

    def status(value):
        expect(lesson).to_have_attribute("data-status", value, timeout=120000)

    def fill(field, line):
        page.locator(f'[data-s2-file="{field}"]').click()
        page.locator(f'#s2-files [name="{field}"]').fill(line)

    def check(expected):
        with page.expect_response(lambda r: r.url.endswith("/s2/check"), timeout=120000) as response:
            page.locator("#s2-check").click()
        data = response.value.json()
        assert data.get("status") == expected, str(data.get("feedback") or data)[:3000]
        status(expected)
        return data

    page.locator("#s2-open").click()
    status("NEW")
    assert "交报告" in page.locator("#s2-requirements").text_content()
    for field, options in s2_build.OPTIONS.items():
        fill(field, options[1 if field == "cmake" else 0])
    page.locator("#s2-save").click()
    status("DRAFT")
    page.locator("#software-close").click()
    page.reload()
    expect(page.locator("#progress-summary")).to_contain_text("0 / 25")
    page.locator("#software-open").click()
    page.locator("#s2-open").click()
    status("DRAFT")
    expect(page.locator('#s2-files [name="cmake"]')).to_have_value(s2_build.OPTIONS["cmake"][1])
    page.screenshot(path=images / "S2-build.png")
    failed = check("REVISE")
    assert not failed["feedback"][0]["ok"] and "链接" in failed["feedback"][0]["message"]
    expect(export).to_be_hidden()
    page.locator("#s2-build-open").click()
    fill("cmake", s2_build.OPTIONS["cmake"][0])
    built = check("REVISE")
    assert [item["ok"] for item in built["feedback"]] == [True, False]
    assert built["feedback"][0]["log"].count("[PASS]") == 3
    page.locator("#s2-git-open").click()
    expect(page.locator("#s2-commands button")).to_have_count(10)
    page.locator("#s2-git").fill(s2_git.SOLUTION)
    page.screenshot(path=images / "S2-git.png")
    checked = check("PASS")
    assert [item["ok"] for item in checked["feedback"]] == [True, True]
    href = base + export.get_attribute("href")
    page.screenshot(path=images / "S2-checked.png")
    with page.expect_download() as result:
        export.click()

    with tempfile.TemporaryDirectory(prefix="S2 export ") as temp:
        with zipfile.ZipFile(result.value.path()) as package:
            assert package.testzip() is None
            package.extractall(temp)
        project = Path(temp) / "todo"
        assert (project / "requirements.md").read_text(encoding="utf-8") == document
        assert not (project / "demo.txt").exists()
        assert not (project / "build").exists()

        def run(*args):
            return subprocess.check_output(args, cwd=project, timeout=90, text=True).strip()

        assert run("git", "rev-list", "--count", "--all") == "4"
        run("git", "fsck", "--full")
        run("cmake", "-S", ".", "-B", "build", "-DCMAKE_CXX_COMPILER=g++")
        run("cmake", "--build", "build", "--parallel", "2")
        executable = project / "build" / ("todo.exe" if os.name == "nt" else "todo")
        assert run(str(executable), "Read a book") == "Added: Read a book"
        assert not run("git", "status", "--porcelain")
    page.set_viewport_size({"width": 375, "height": 740})
    page.locator("#s2-build-open").click()
    assert lesson.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=images / "S2-mobile.png")
    page.set_viewport_size({"width": 1366, "height": 768})
    design_link = exercise_s3(page, base, images, document)
    page.locator("#s2-back").click()
    page.set_viewport_size({"width": 1366, "height": 768})
    print("[PASS] S2 real link error, CMake 3/3, Git 4 commits, extracted ZIP clean rebuild")
    return href, design_link


def exercise(page, base, images):
    from playwright.sync_api import expect
    route = base + "/api/v1/software-track"
    health = page.request.get(base + "/api/v1/health").json()
    assert health["status"] == "ok" and health["native_course_count"] == 25, health
    assert health["execution_environment"] == ("native-windows" if os.name == "nt" else "linux")
    assert health["catalog_sha256"] == W_CATALOG
    rows = [line.split("\t") for line in (ROOT / "course/tasks.tsv").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]
    assert sum(1 if row[8] == "exact_stdout" else int(row[11]) for row in rows) == 617
    rejected = page.request.post(route + "/save", data={}, headers={"Origin": base})
    assert rejected.status == 403 and rejected.headers.get("connection") == "close"
    assert page.request.get(route + "/specification.md").status == 409
    assert page.request.get(route + "/s2").status == 409
    assert page.request.get(route + "/s3").status == 409
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Exercise the offline editor fallback on each platform.
    page.route("https://**/*", lambda request: request.abort())
    page.goto(base)
    expect(page.locator("#progress-summary")).to_contain_text("0 / 25")
    page.locator("#continue-button").click()
    page.locator("#start-button").click()
    editor = page.locator("#source-editor")
    expect(editor).to_be_visible(timeout=20000)
    expect(editor).to_be_editable(timeout=20000)
    expect(page.locator("#workspace-state")).to_have_text("工作区已就绪")
    source = editor.input_value() + "\n// Keep this W1 edit across S1\n"
    editor.fill(source)
    here = page.url
    tasks = base + "/api/v1/tasks"
    before = page.request.get(tasks).json()
    assert len(before["tasks"]) == 25
    dialog = page.locator("#software-dialog")
    export = page.locator("#software-export")

    def status(value):
        expect(dialog).to_have_attribute("data-status", value, timeout=10000)

    page.locator("#software-open").click()
    status("NEW")
    assert page.locator("#software-route li b").all_text_contents() == [f"S{i}" for i in range(1, 15)]
    page.screenshot(path=images / "S1-start.png")
    example = page.locator("#software-lesson > details").first
    example.locator("summary").click()
    expect(example.locator("li")).to_have_count(3)
    expect(page.locator("#software-hints details")).to_have_count(3)
    example.locator("summary").click()
    page.locator('input[value="fast"]').check()
    requirement = page.locator('[name="requirement"]')
    requirement.fill("作为个人用户，我想离线新增一条有标题的任务。")
    page.locator("#software-save").click()
    status("DRAFT")
    page.locator("#software-close").click()
    assert editor.input_value() == source and page.url == here
    expect(page.locator("#save-state")).to_have_text("已保存到本地工作区")
    page.reload()
    expect(page.locator("#progress-summary")).to_contain_text("0 / 25")
    page.locator("#software-open").click()
    status("DRAFT")
    expect(requirement).to_have_value("作为个人用户，我想离线新增一条有标题的任务。")
    check = page.locator("#software-check")
    check.click()
    status("REVISE")
    expect(page.locator("#software-feedback")).to_be_visible()
    expect(export).to_be_hidden()
    page.locator('input[value="persist"]').check()
    for key, text in {
        "acceptance": "新增“交报告”，重启后列表仍显示“交报告”。",
        "boundary": "标题全为空格时拒绝添加。",
        "excluded": "首版不做云同步。",
    }.items():
        page.locator(f'[name="{key}"]').fill(text)
    check.click()
    status("PASS")
    page.screenshot(path=images / "S1-checked.png")
    href = base + export.get_attribute("href")
    with page.expect_download() as result:
        export.click()
    document = result.value.path().read_text(encoding="utf-8")
    assert "交报告" in document and "云同步" in document and "空格" in document
    project_link, design_link = exercise_s2(page, base, images, document)
    assert page.request.get(project_link).status == 200
    assert page.request.get(design_link).status == 200
    page.set_viewport_size({"width": 375, "height": 740})
    page.locator("#software-close").click()
    page.locator("#software-open").click()
    status("PASS")
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=images / "S1-mobile.png")
    requirement.fill("我需要新增一条任务。")
    expect(export).to_be_hidden()
    page.locator("#software-save").click()
    status("STALE")
    assert page.request.get(href).status == 409
    assert page.request.get(project_link).status == 409
    assert page.request.get(design_link).status == 409
    expect(page.locator("#s2-open")).to_be_hidden()
    assert page.request.get(tasks).json() == before
    assert not errors, errors
    print("[PASS]", health["execution_environment"], "S1 draft, restore, feedback, export, stale; W1-W9 unchanged")


def main():
    from playwright.sync_api import sync_playwright
    binary = ROOT / "build" / ("cppapplab.exe" if os.name == "nt" else "cppapplab")
    images = ROOT / "build/screenshots"
    images.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve() / "学员 Home"
        workspace = home / "cppapplab-work"
        workspace.mkdir(parents=True)
        with CppAppLabWebServer(("127.0.0.1", 0), ROOT, binary, workspace, ROOT / "web/ui") as server:
            server.child_env.update(HOME=str(home), USERPROFILE=str(home), CPPAPPLAB_STATE_DIR=str(home / "state"),
                                    CPPAPPLAB_NATIVE_BUILD_ROOT=str(Path(tmp) / "cache"))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"))
                    page = browser.new_page(viewport={"width": 1366, "height": 768})
                    try:
                        exercise(page, f"http://127.0.0.1:{server.server_port}", images)
                    except Exception:
                        page.screenshot(path=images / "S1-failure.png")
                        raise
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
