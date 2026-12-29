"""Offline tests of the online Windows package, its cache and its first-run installer."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import runpy
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import package_windows_online as build
from package_windows_native import Archive, REQUIRED_TOOLS, digest

setup = runpy.run_path(str(build.PREPARE))
prefix = setup["PREFIX"]
core = prefix + "gcc"
qt = prefix + "qt6-base"


def entry(name, data=b"archive"):
    if name == "git":
        filename = "MinGit-2.49.0-64-bit.zip"
        url = setup["MINGIT"] + "v2.49.0.windows.1/" + filename
    else:
        filename = name + "-1.0-1-any.pkg.tar.zst"
        url = setup["MIRROR"] + filename
    return dict(filename=filename, url=url, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def make_tar(files, alias=None):
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, raw in files.items():
            item = tarfile.TarInfo("ucrt64/" + name)
            item.size = len(raw)
            tar.addfile(item, BytesIO(raw))
        if alias:
            item = tarfile.TarInfo("ucrt64/bin/test-alias.exe")
            item.type = tarfile.SYMTYPE
            item.linkname = alias
            tar.addfile(item)
    return data.getvalue()


class OnlineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        self.lock = dict(packages={core: entry(core)})
        self.extra = dict(packages={qt: entry(qt)}, mingit=entry("git"))

    def test_frozen_lock_and_incremental_packages(self):
        lock = json.loads((ROOT / "packaging/windows/ucrt64-archives.json").read_bytes())
        entries = setup["sources"](lock, self.extra)
        self.assertEqual(len(entries), len(lock["packages"]) + 1)
        self.assertNotIn(lock["packages"][setup["EXCLUDED"]], entries)
        self.assertIn(self.extra["mingit"], entries)

    def test_conflicting_or_untrusted_lock(self):
        with self.assertRaises(ValueError):
            setup["sources"](self.lock, dict(self.extra, packages={qt: entry(qt), core: entry(core)}))
        for change in [dict(filename="../git.zip"), dict(url="https://example.org/download.zip"),
                       dict(sha256=""), dict(bytes=0)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                setup["sources"](self.lock, dict(self.extra, mingit=dict(entry("git"), **change)))
        self.extra["packages"][qt]["url"] = "https://example.org/" + entry(qt)["filename"]
        with self.assertRaises(ValueError):
            setup["sources"](self.lock, self.extra)

    def test_failed_download_does_not_publish_partial_bytes(self):
        item = entry(core)
        archive = self.root / item["filename"]
        with patch("time.sleep"), patch("urllib.request.urlopen") as fetch:
            def response(content):
                obj = BytesIO(content)
                obj.geturl = lambda: item["url"]
                return obj
            fetch.side_effect = lambda *a, **kw: response(b"damaged")
            with self.assertRaises(RuntimeError):
                setup["download"](self.root, item)
            self.assertEqual(fetch.call_count, 4)
            self.assertFalse(archive.exists())
            archive.write_bytes(b"invalid")
            fetch.side_effect = lambda *a, **kw: response(b"archive")
            self.assertEqual(setup["download"](self.root, item), archive)
            self.assertEqual(archive.read_bytes(), b"archive")
            setup["download"](self.root, item)
            self.assertEqual(fetch.call_count, 5)

    def package(self):
        full = self.root / "full.zip"
        base = self.root / "lean.zip"
        extra = self.root / "extra.json"
        tools = {"bin/" + name: name.encode() for name in REQUIRED_TOOLS}
        archive = Archive(full)
        for name, data in tools.items():
            archive.bytes("toolchain/" + name, data)
        archive.bytes("runtime/python.exe", b"not distributed")
        archive.bytes("provenance/msys2/" + setup["EXCLUDED"] + "/files", b"")
        payload = make_tar(tools, "g++.exe")
        git = BytesIO()
        with zipfile.ZipFile(git, "w") as z:
            z.writestr("cmd/git.exe", b"git")
        qt_files = make_tar({"bin/Qt6" + name + ".dll": b"qt" for name in ("Core", "Widgets", "Sql")})
        self.lock["packages"][core] = entry(core, payload)
        self.extra["packages"][qt] = entry(qt, qt_files)
        self.extra["mingit"] = entry("git", git.getvalue())
        self.cache = [(entry(core, payload), payload), (entry(qt, qt_files), qt_files),
                      (self.extra["mingit"], git.getvalue())]
        extra.write_text(json.dumps(self.extra))
        raw_lock = json.dumps(self.lock).encode()
        archive.finish(dict(source_commit="a"*40, limits=[], frozen_archive_lock_sha256=hashlib.sha256(raw_lock).hexdigest()))
        base_zip = Archive(base)
        for name in ("CppAppLab.exe", "bin/cppapplab.exe", "start-native.py", "web/server/qt_project.py",
                     "course/software/S14.md", "THIRD_PARTY_NOTICES.md", "EXTERNAL_TOOLCHAIN"):
            base_zip.bytes(name, b"placeholder")
        base_zip.bytes("provenance/ucrt64-archives.json", raw_lock)
        base_zip.finish(dict(source_commit="a"*40, full_candidate_sha256=digest(full)))
        with redirect_stdout(StringIO()):
            path = build.package(full, base, self.root / "out", extra)
        with zipfile.ZipFile(path) as z:
            self.assertFalse(any(p.startswith(("toolchain/", "runtime/", "EXTERNAL_TOOLCHAIN")) for p in z.namelist()))
            self.assertEqual(z.read("provenance/software-tools.json"), extra.read_bytes())
            self.assertEqual(z.read("prepare-runtime.py"), build.PREPARE.read_bytes())
            shell = z.read("Dev-PowerShell.cmd")
            self.assertIn(b"--sysroot=", shell)
            self.assertNotIn(b"\n", shell.replace(b"\r\n", b""))
            self.assertIn(b"CMAKE_SYSROOT", z.read("private-toolchain.cmake"))
            z.extractall(self.root)
        self.assertEqual((path.parent / "SHA256SUMS").read_text(), f"{digest(path)}  {path.name}\n")

    def test_offline_reuse_and_staged_install(self):
        self.package()
        cache = self.root / ".downloads"
        cache.mkdir()
        for item, raw in self.cache:
            (cache / item["filename"]).write_bytes(raw)
        # Miniature fixtures are uncompressed on hosts running Python < 3.14.
        original = tarfile.open
        with patch("urllib.request.urlopen", side_effect=AssertionError("network access")), \
                patch("tarfile.open", side_effect=lambda path, mode: original(path, "r|")), \
                redirect_stdout(StringIO()):
            setup["install"](self.root)
            setup["install"](self.root)
        tools = self.root / "toolchain"
        self.assertEqual((tools / ".ready").read_text().strip(), "a"*40)
        self.assertEqual((tools / "bin/test-alias.exe").read_bytes(), b"g++.exe")
        self.assertFalse((tools / "bin/test-alias.exe").is_symlink())
        self.assertEqual((tools / "mingit/cmd/git.exe").read_bytes(), b"git")
        self.assertEqual((tools / "bin/Qt6Widgets.dll").read_bytes(), b"qt")

    def test_lock_tampering_fails_before_network(self):
        self.package()
        (self.root / "provenance/software-tools.json").write_text("{}")
        with patch("urllib.request.urlopen", side_effect=AssertionError("network access")), self.assertRaises(ValueError):
            setup["install"](self.root)
        self.assertFalse((self.root / "toolchain").exists())

    def test_reject_out_of_tree_links(self):
        archive = self.root / "sample.tar"
        archive.write_bytes(make_tar({}, "../../outside"))
        original = tarfile.open
        with patch("tarfile.open", side_effect=lambda path, mode: original(path, "r|")), self.assertRaises(ValueError):
            setup["extract_ucrt"](archive, self.root / "ucrt64", {})


if __name__ == "__main__":
    unittest.main()
