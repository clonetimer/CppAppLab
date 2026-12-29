"""Exercise the S1 preview with real Chromium, HTTP and the native C++ engine."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/server"))
from cppapplab_web import CppAppLabWebServer

W_CATALOG = "4dd7b15e2ec0e80af93967bacfbfd150dd83433e30ac66060a0db2f66cb2e228"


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
