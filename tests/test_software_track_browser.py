"""Exercise the software development track with real Chromium, HTTP and the native C++ engine."""
from __future__ import annotations

import os
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/server"))
from cppapplab_web import CppAppLabWebServer

W_CATALOG = "4dd7b15e2ec0e80af93967bacfbfd150dd83433e30ac66060a0db2f66cb2e228"


def exercise_s4(page, base, images, document):
    from playwright.sync_api import expect
    import s3_design
    import s4_build

    lesson = page.locator("#s4-lesson")
    export = page.locator("#s4-export")

    def status(value):
        expect(lesson).to_have_attribute("data-status", value, timeout=120000)

    def field(name):
        return lesson.locator(f'input[name="{name}"]')

    def check(expected):
        with page.expect_response(lambda r: r.url.endswith("/s4/check"), timeout=120000) as response:
            page.locator("#s4-check").click()
        data = response.value.json()
        assert data.get("status") == expected, str(data.get("feedback") or data)[:3000]
        status(expected)
        return data["feedback"][0]

    page.locator("#s4-open").click()
    status("NEW")
    assert page.locator("#s4-header").text_content() == s3_design.HEADER
    for key, options in s4_build.OPTIONS.items():
        field(key).fill(options[1 if key == "dispatch" else 0])
    page.locator("#s4-save").click()
    status("DRAFT")
    page.locator("#s4-back").click()
    page.locator("#s4-open").click()
    status("DRAFT")
    expect(field("dispatch")).to_have_value(s4_build.OPTIONS["dispatch"][1])
    field("dispatch").scroll_into_view_if_needed()
    page.screenshot(path=images / "S4-edit.png")
    failed = check("REVISE")
    assert "[FAIL] dispatch:" in failed["log"] and "注入" in failed["message"], failed
    expect(export).to_be_hidden()
    page.screenshot(path=images / "S4-feedback.png")
    field("dispatch").fill(s4_build.OPTIONS["dispatch"][0])
    checked = check("PASS")
    assert "service.contracts" in checked["log"] and checked["log"].count("[PASS]") == 5, checked
    href = base + export.get_attribute("href")
    page.screenshot(path=images / "S4-checked.png")
    with page.expect_download() as result:
        export.click()
    with tempfile.TemporaryDirectory(prefix="S4 export ") as tmp:
        with zipfile.ZipFile(result.value.path()) as archive:
            assert len(archive.namelist()) == len(set(archive.namelist()))
            assert archive.testzip() is None
            assert archive.read("todo/requirements.md").decode() == document
            assert archive.read("todo/include/task_design.hpp").decode() == s3_design.HEADER
            assert archive.read("todo/docs/design.md").decode() == s3_design.DOCUMENT
            archive.extractall(tmp)
        project = Path(tmp) / "todo"
        assert subprocess.check_output(["git", "rev-list", "--count", "--all"], cwd=project, timeout=15).strip() == b"4"
        subprocess.run(["git", "fsck", "--full"], cwd=project, check=True, timeout=30)
        subprocess.run(["cmake", "-S", ".", "-B", "build", "-DBUILD_TESTING=ON", "-DCMAKE_CXX_COMPILER=g++"],
                       cwd=project, check=True, timeout=90)
        subprocess.run(["cmake", "--build", "build", "--parallel", "2"], cwd=project, check=True, timeout=90)
        build = project / "build"
        ctest = subprocess.check_output(["ctest", "--output-on-failure"], cwd=build, timeout=45, text=True)
        assert "service.contracts" in ctest and "cli.add" in ctest, ctest
        print(ctest)
        executable = build / ("todo.exe" if os.name == "nt" else "todo")
        for args, expected in [(["Read"], (0, "Added: Read\n", "")),
                               (["--fail-save", "Read"], (3, "", "Storage error\n")),
                               (["--fail-save", "   "], (2, "", "Invalid title\n"))]:
            run = subprocess.run([str(executable), *args], cwd=build, text=True, capture_output=True, timeout=10)
            assert (run.returncode, run.stdout, run.stderr) == expected, run

    page.set_viewport_size({"width": 375, "height": 740})
    field("dispatch").scroll_into_view_if_needed()
    assert lesson.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=images / "S4-mobile.png")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator("#s4-back").click()
    expect(page.locator("#s3-lesson")).to_have_attribute("data-status", "PASS")
    print("[PASS] S4 caught bypassed injection, verified CLI 5/5 and rebuilt extracted CTest project")
    return href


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
        # Direct compiler invocations do not use CMAKE_TOOLCHAIN_FILE.
        prefix = os.environ.get("CPPAPPLAB_NATIVE_SYSROOT") if os.name == "nt" else None
        flags = ["--sysroot=" + Path(prefix).as_posix()] if prefix else []
        subprocess.run(["g++", *flags, "-std=c++17", "-Iinclude", "-include", "task_design.hpp",
                        "-fsyntax-only", "src/task.cpp", "src/main.cpp"], cwd=root, check=True, timeout=60)
        git = subprocess.check_output(["git", "status", "--porcelain", "-uall"], cwd=root, text=True, timeout=20)
        assert set(git.splitlines()) == {"?? docs/design.md", "?? include/task_design.hpp"}, git
        assert subprocess.check_output(["git", "rev-list", "--count", "--all"], cwd=root, timeout=20).strip() == b"4"
    page.set_viewport_size({"width": 375, "height": 740})
    page.locator("#s3-diagram").scroll_into_view_if_needed()
    assert lesson.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=images / "S3-mobile.png")
    page.set_viewport_size({"width": 1366, "height": 768})
    service_link = exercise_s4(page, base, images, document)
    page.locator("#s3-back").click()
    expect(page.locator("#s2-lesson")).to_have_attribute("data-status", "PASS")
    print("[PASS] S3 draft, corrected dependency, UML, Git history and C++17 declarations")
    return href, service_link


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
    design_link, service_link = exercise_s3(page, base, images, document)
    page.locator("#s2-back").click()
    print("[PASS] S2 real link error, CMake 3/3, Git 4 commits, extracted ZIP clean rebuild")
    return href, design_link, service_link


def verify_application_archive(download, stage):
    """Inspect the platform archive served to the learner, separate from the source ZIP."""
    app, program = ("TaskBook", "todo_desktop") if stage == 13 else ("ReadLog", "readlog")
    if os.name == "nt":
        assert download.suggested_filename.endswith(".zip"), download.suggested_filename
        with zipfile.ZipFile(download.path()) as archive:
            names = archive.namelist()
            assert archive.testzip() is None
            assert archive.getinfo(f"{app}/{program}.exe").file_size > 0
            if stage == 13:
                assert f"{app}/task_plugins/task_duplicates.dll" in names
    else:
        assert download.suggested_filename.endswith(".tar.gz"), download.suggested_filename
        with tarfile.open(download.path(), "r:gz") as archive:
            names = archive.getnames()
            for name in (f"{app}/{program}", f"{app}/bin/{program}"):
                entry = archive.getmember(name)
                assert entry.isfile() and entry.size > 0 and entry.mode & 0o111, name
            if stage == 13:
                assert f"{app}/bin/task_plugins/task_duplicates.so" in names
    assert len(names) == len(set(names))
    for name in names:
        path = PurePosixPath(name)
        assert path.parts[0] == app and ".." not in path.parts and ".git" not in path.parts, name
        assert not path.name.lower().endswith((".ini", ".log", ".db", ".sqlite", ".sqlite3",
                                               "-wal", "-shm", "-journal", ".png")), name
    print(f"[PASS] S{stage} downloaded {download.suggested_filename}, checked launcher and clean data", flush=True)


def rebuild_readlog(project):
    """Configure, build and run the independent S14 export in the new directory."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    subprocess.run(["cmake", "-S", ".", "-B", "build", "-DBUILD_TESTING=ON", "-DCMAKE_CXX_COMPILER=g++"],
                   cwd=project, env=env, check=True, timeout=100)
    subprocess.run(["cmake", "--build", "build", "--parallel", "2"],
                   cwd=project, env=env, check=True, timeout=210)
    build = project / "build"
    tests = subprocess.check_output(["ctest", "--output-on-failure", "--no-tests=error"],
                                    cwd=build, env=env, text=True, timeout=90)
    print(tests, flush=True)
    assert "readings.contracts" in tests and "desktop.s14" in tests, tests
    executable = build / ("readlog.exe" if os.name == "nt" else "readlog")
    output = subprocess.check_output([str(executable), "--self-test"], cwd=build, env=env, timeout=30)
    assert output.strip() == b"READLOG_OK", output


def exercise_desktop(page, base, images, document):
    """Walk from the completed CLI project into each desktop lesson and back."""
    from playwright.sync_api import expect
    import qt_build

    links = []
    for n in range(2, 5):
        page.locator(f"#s{n}-open").click()
        expect(page.locator(f"#s{n}-lesson")).to_have_attribute("data-status", "PASS")
    for n in range(5, 15):
        tag = f"s{n}"
        lesson = page.locator(f"#{tag}-lesson")
        preview = page.locator(f"#{tag}-preview")
        export = page.locator(f"#{tag}-export")
        options = qt_build.OPTIONS[n]
        answers = qt_build.solution(n)
        if n == 14:
            answers.update(threshold="90", scenario="录入 90 和 96，重启后保留两条，超限 1 条。")
        package = page.locator(f"#{tag}-package")
        api = base + "/api/v1/software-track/" + tag

        def status(value):
            expect(lesson).to_have_attribute("data-status", value, timeout=15000)

        def field(key):
            return lesson.locator(f'fieldset [name="{key}"]')

        def check(expected):
            timeout = 600000 if n >= 12 else 340000
            with page.expect_response(lambda r: r.url == api + "/check" and r.request.method == "POST",
                                      timeout=timeout) as response:
                page.locator(f"#{tag}-check").click()
            data = response.value.json()
            assert data.get("status") == expected, (n, str(data.get("feedback") or data)[-4500:])
            status(expected)
            return data["feedback"][0]

        page.locator(f"#{tag}-open").click()
        status("NEW")
        expect(lesson.locator(f"#{tag}-files input")).to_have_count(3)
        expect(lesson.locator("fieldset [name]")).to_have_count(len(answers))
        assert page.request.get(api + "/preview.png").status == 409
        if n >= 13:
            expect(package).to_be_hidden()
        if n < 14:
            expect(page.locator(f"#s{n+1}-open")).to_be_hidden()
        if n == 10:
            example = lesson.locator("details").first
            example.locator("summary").click()
            for length, y in ((0, 90), (4, 50), (8, 10), (2, 70)):
                example.get_by_role("button", name=str(length), exact=True).click()
                expect(page.locator("#s10-point")).to_have_attribute("cy", str(y))
                expect(example.locator("figcaption")).to_contain_text(f"= {y}")
            page.screenshot(path=images / "S10-example.png")
            example.locator("summary").click()
        for key, line in answers.items():
            if key == "threshold":
                field(key).select_option(line)
            else:
                field(key).fill(line)
        if n == 14:
            expect(page.locator("#s14-boundary")).to_contain_text("91")
            page.screenshot(path=images / "S14-scenario.png")
        page.locator(f"#{tag}-save").click()
        status("DRAFT")
        page.locator("#software-close").click()
        with page.expect_response(lambda r: r.url == api and r.request.method == "GET") as restored:
            page.locator("#software-open").click()
        assert restored.value.ok
        expect(lesson).to_be_visible()
        status("DRAFT")
        for key, line in answers.items():
            expect(field(key)).to_have_value(line)
        page.locator(f"#{tag}-back").click()
        expect(page.locator(f"#s{n-1}-lesson")).to_have_attribute("data-status", "PASS")
        page.locator(f"#{tag}-open").click()
        status("DRAFT")
        for key, line in answers.items():
            expect(field(key)).to_have_value(line)
        if n in (6, 9, 12):
            key = {6: "commit", 9: "launch", 12: "test"}[n]
            field(key).fill(options[key][1])
            failed = check("REVISE")
            assert f"[FAIL] {key}:" in failed["log"], failed
            expect(preview).to_be_hidden()
            expect(export).to_be_hidden()
            page.locator(f"#{tag}-feedback button").click()
            expect(field(key)).to_be_focused()
            field(key).fill(answers[key])
        if n == 14:
            field("scenario").fill("录入 90 和 96，重启后保留两条，超限 2 条。")
            failed = check("REVISE")
            assert "超限" in failed["message"], failed
            expect(page.locator("#s14-feedback")).to_contain_text("超限")
            expect(preview).to_be_hidden()
            expect(export).to_be_hidden()
            expect(package).to_be_hidden()
            page.screenshot(path=images / "S14-feedback.png")
            field("scenario").fill(answers["scenario"])
        checked = check("PASS")
        assert f"desktop.{tag}" in checked["log"], checked
        if n in (12, 13):
            assert "cli.blank" in checked["log"], checked
        if n == 14:
            assert "readings.contracts" in checked["log"], checked
        if n in (8, 11, 13, 14):
            page.locator("#software-close").click()
            with page.expect_response(lambda r: r.url == api and r.request.method == "GET") as restored:
                page.locator("#software-open").click()
            assert restored.value.ok
            status("PASS")
            for key, line in answers.items():
                expect(field(key)).to_have_value(line)
        expect(preview).to_be_visible()
        page.wait_for_function("id => document.getElementById(id).naturalWidth >= 380", arg=tag + "-preview")
        preview.scroll_into_view_if_needed()
        page.screenshot(path=images / f"S{n}-window.png")
        url = base + preview.get_attribute("src")
        assert page.request.get(url).body().startswith(qt_build.PNG)
        source_url = base + export.get_attribute("href")
        links.extend([url, source_url])
        if n >= 13:
            expect(package).to_be_visible()
            package_url = base + package.get_attribute("href")
            assert package_url.startswith(api + "/package?revision=")
            assert package_url.partition("?")[2] == source_url.partition("?")[2]
            links.append(package_url)
            with page.expect_download(timeout=120000) as application:
                package.click()
            verify_application_archive(application.value, n)
        with page.expect_download() as result:
            export.click()
        with tempfile.TemporaryDirectory(prefix=f"S{n} export ") as tmp:
            with zipfile.ZipFile(result.value.path()) as archive:
                names = archive.namelist()
                assert len(names) == len(set(names)) and archive.testzip() is None
                prefix = "readlog" if n == 14 else "todo"
                assert all(name.startswith(prefix + "/") for name in names)
                if n == 14:
                    assert all(".git" not in PurePosixPath(name).parts for name in names)
                    requirements = archive.read("readlog/requirements.md").decode()
                    assert answers["scenario"] in requirements and document not in requirements
                    thresholds = archive.read("readlog/src/threshold.hpp").decode()
                    assert "kThreshold = 90" in thresholds and "kHigh = 96" in thresholds
                else:
                    assert archive.read("todo/requirements.md").decode() == document
                    assert "todo/docs/design.md" in names
                    assert "todo/.git/HEAD" in names
                assert not any(name.endswith((".sqlite", ".ini", ".log", ".png")) for name in names)
                for path, content in qt_build.sources(n, answers).items():
                    assert archive.read(prefix + "/" + path).decode() == content, path
                archive.extractall(tmp)
            project = Path(tmp) / prefix
            if n == 14:
                rebuild_readlog(project)
            else:
                subprocess.run(["git", "fsck", "--full"], cwd=project, check=True, timeout=20)
                assert subprocess.check_output(["git", "rev-list", "--count", "--all"], cwd=project, timeout=20).strip() == b"4"
            if n in (8, 11):
                subprocess.run(["cmake", "-S", ".", "-B", "build", "-DBUILD_TESTING=ON",
                                "-DCMAKE_CXX_COMPILER=g++"], cwd=project, check=True, timeout=100)
                subprocess.run(["cmake", "--build", "build", "--parallel", "2"], cwd=project, check=True, timeout=210)
                build = project / "build"
                assert (build / ("todo_desktop.exe" if os.name == "nt" else "todo_desktop")).is_file()
                ctest = subprocess.check_output(["ctest", "--output-on-failure"], cwd=build, timeout=65, text=True)
                print(ctest)
                assert all(name in ctest for name in ("service.contracts", "cli.add", f"desktop.s{n}"))
                assert (build / "preview.png").read_bytes().startswith(qt_build.PNG)
                # Repeat the exported widget, database and restart checks on the
                # native window system. Keep the offscreen CTest as a separate run.
                platform = "windows" if os.name == "nt" else "xcb"
                runner = [str(build / "desktop_test.exe")] if os.name == "nt" else [
                    "xvfb-run", "-a", str(build / "desktop_test")]
                (build / "preview.png").unlink()
                subprocess.run(runner, cwd=build, env=dict(os.environ, QT_QPA_PLATFORM=platform),
                               check=True, timeout=60)
                image = (build / "preview.png").read_bytes()
                assert image.startswith(qt_build.PNG)
                (images / f"S{n}-{platform}.png").write_bytes(image)
                print(f"[PASS] S{n} exported desktop widget and SQLite restart on {platform}", flush=True)
                if n == 11:
                    module = build / "task_plugins" / ("task_duplicates.dll" if os.name == "nt" else "task_duplicates.so")
                    assert module.is_file() and not list(module.parent.glob("test_*"))
                    assert (build / "test_plugins").is_dir()
                    parked = module.with_suffix(".disabled")
                    module.rename(parked)
                    try:
                        (build / "preview.png").unlink()
                        subprocess.run([*runner, "--without-plugin"], cwd=build,
                                       env=dict(os.environ, QT_QPA_PLATFORM=platform), check=True, timeout=60)
                        fallback = (build / "preview.png").read_bytes()
                        assert fallback.startswith(qt_build.PNG) and fallback != image
                        (images / f"S11-no-plugin-{platform}.png").write_bytes(fallback)
                    finally:
                        parked.rename(module)
                    subprocess.run(["ctest", "-R", "desktop.s11", "--output-on-failure"],
                                   cwd=build, timeout=65, check=True)
                    print("[PASS] S11 removed and restored bundled plugin", flush=True)
        page.set_viewport_size({"width": 375, "height": 740})
        preview.scroll_into_view_if_needed()
        assert lesson.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if n >= 13:
            expect(package).to_be_visible()
            assert page.locator(f"#{tag}-footer").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        page.screenshot(path=images / f"S{n}-mobile.png")
        page.set_viewport_size({"width": 1366, "height": 768})
        print(f"[PASS] S{n} draft, native Qt screenshot, CTest and exported project", flush=True)
    # The media-query change event reopens the route after the desktop resize.
    expect(page.locator("#software-path")).to_have_js_property("open", True)
    page.locator("#s1-route").click()
    expect(page.locator("#software-lesson")).to_be_visible()
    return links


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
    assert page.request.get(route + "/s4").status == 409
    for n in range(5, 15):
        assert page.request.get(route + f"/s{n}").status == 409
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
    project_link, design_link, service_link = exercise_s2(page, base, images, document)
    assert page.request.get(project_link).status == 200
    assert page.request.get(design_link).status == 200
    assert page.request.get(service_link).status == 200
    desktop_links = exercise_desktop(page, base, images, document)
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
    assert page.request.get(service_link).status == 409
    for link in desktop_links:
        assert page.request.get(link).status == 409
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
