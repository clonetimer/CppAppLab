"""Exercise packaged first use with a private OS fixture and fake apt commands."""
from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "linux", "Ubuntu launcher uses Bash and a terminal")
class UbuntuSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Ubuntu setup ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.os_release = self.root / "os-release"
        self.os_release.write_text("ID=ubuntu\nVERSION_ID=22.04\n")
        self.log = self.root / "apt.log"
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.env = dict(os.environ, PATH=str(self.tools) + ":/usr/bin:/bin",
                        MISSING="qt6-base-dev libqt6sql6-sqlite fonts-noto-cjk", ARCH="x86_64")
        self.mock("uname", 'echo "$ARCH"')
        self.mock("sudo", 'exec "$@"')
        self.mock("dpkg-query", """
            if [[ ! -f installed && " $MISSING " == *" ${!#} "* ]]; then exit 1; fi
            printf installed
        """)
        self.mock("apt-get", """
            echo "$*" >> apt.log
            if [[ "$*" == *"install -y"* ]]; then
                case "${RESULT:-ok}" in
                    fail) exit 100 ;;
                    incomplete) exit 0 ;;
                    ok) touch installed ;;
                esac
            fi
        """)
        for name in ("python3", "cmake", "ctest", "make", "g++", "git", "gdb", "ldd"):
            self.mock(name, 'echo "$@"')
        self.prepare = self.root / "prepare-ubuntu"
        self.configure("22.04")

    def mock(self, name, body):
        path = self.tools / name
        path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
        path.chmod(0o755)

    def configure(self, target):
        # Only the private test copy has alternate OS metadata and mock apt paths.
        text = (ROOT / "packaging/prepare-ubuntu.sh").read_text()
        text = text.replace("@TARGET_UBUNTU_VERSION@", target)
        text = text.replace("/etc/os-release", shlex.quote(str(self.os_release)))
        for name in ("apt-get", "sudo"):
            path = "/usr/bin/" + name
            self.assertIn(path, text)
            text = text.replace(path, shlex.quote(str(self.tools / name)))
        self.prepare.write_text(text)
        self.prepare.chmod(0o755)

    def invoke(self, *args, code=0, command=None, reply=None):
        if reply is None:
            master = slave = None
        else:
            master, slave = os.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            os.write(master, (reply + "\n").encode())
        result = subprocess.run([str(command or self.prepare), *args], env=self.env, cwd=self.root,
                                text=True, timeout=10, stdout=subprocess.PIPE,
                                stdin=subprocess.DEVNULL if slave is None else slave,
                                stderr=subprocess.PIPE if slave is None else slave)
        self.assertEqual(result.returncode, code, result)
        return result.stdout + (result.stderr or "")

    def test_check_and_noninteractive_start_do_not_install(self):
        output = self.invoke("--check", code=1)
        self.assertIn(self.env["MISSING"], output)
        self.invoke("--startup")
        self.invoke("--platform")
        self.invoke("--unknown", code=2)
        self.assertFalse(self.log.exists())

    def test_first_launch_allows_skip_then_opt_in(self):
        startup = self.root / "start-web-workbench"
        startup.write_bytes((ROOT / "packaging/start-web-workbench.sh").read_bytes())
        startup.chmod(0o755)
        (self.root / "cppapplab").symlink_to(self.prepare)
        for path in ("web/server/cppapplab_web.py", "web/ui/index.html"):
            file = self.root / path
            file.parent.mkdir(parents=True)
            file.touch()
        self.env["CPPAPPLAB_WEB_PORT"] = "8881"
        self.assertIn("--host 127.0.0.1 --port 8881", self.invoke(command=startup, reply=""))
        self.assertFalse(self.log.exists())
        self.assertIn("cppapplab_web.py", self.invoke(command=startup, reply="y"))
        self.assertTrue(self.log.exists())

    def test_install_only_missing_packages_then_offline_reuse(self):
        self.invoke("--install")
        log = self.log.read_text()
        refresh, install = log.splitlines()
        self.assertTrue(refresh.endswith(" update"))
        self.assertTrue(install.endswith("--no-remove install -y " + self.env["MISSING"]))
        self.invoke("--check")
        self.invoke("--install")
        self.assertEqual(self.log.read_text(), log)

    def test_failed_install_and_missing_package_are_reported(self):
        for result in ("fail", "incomplete"):
            with self.subTest(result=result):
                self.env["RESULT"] = result
                self.assertIn("[FAIL]", self.invoke("--install", code=1))

    def test_workshop_and_course_requirements(self):
        self.env["MISSING"] = "python3 build-essential cmake git gdb libgtest-dev libgl-dev libgl1-mesa-dev"
        self.assertIn(self.env["MISSING"], self.invoke("--check", code=1))

    def test_cross_version_release_and_wrong_package(self):
        self.env["MISSING"] = ""
        self.os_release.write_text('ID=ubuntu\nVERSION_ID="24.04"\n')
        self.invoke("--check")
        self.configure("24.04")
        self.invoke("--check")
        self.os_release.write_text("ID=ubuntu\nVERSION_ID=22.04\n")
        for mode in ("--check", "--startup", "--install", "--platform"):
            self.assertIn("22.04", self.invoke(mode, code=2))
        self.assertFalse(self.log.exists())

    def test_unsupported_os_or_architecture_never_runs_apt(self):
        self.os_release.write_text("ID=debian\nVERSION_ID=13\n")
        self.invoke("--install", code=2)
        self.env["ARCH"] = "aarch64"
        self.invoke("--platform", code=2)
        self.invoke("--install", code=2)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
