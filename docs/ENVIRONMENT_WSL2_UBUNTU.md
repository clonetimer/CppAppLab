# Ubuntu 22.04 / 24.04 Development Environment (Native or WSL2)

This is the supported Linux source-build and learner-package environment for CppAppLab: native Ubuntu 22.04 LTS or Ubuntu 24.04 LTS x86_64, and the same Ubuntu releases under WSL2 on Windows. The Linux learner package supports all 25 formal W1-W9 tasks in either Ubuntu environment.

For the shortest first-use path on native Ubuntu or WSL2 Ubuntu, clone the repository and run bash scripts/quickstart.sh. The script checks required packages, offers to install missing dependencies, builds the platform, runs its tests, and opens the interactive learning home. The detailed manual setup remains below.

## 1. Verify WSL2 from Windows

Open PowerShell:

~~~powershell
wsl --status
wsl -l -v
~~~

The Ubuntu distribution must show VERSION 2. If it shows version 1, convert the exact installed distribution name:

~~~powershell
wsl --set-version Ubuntu 2
~~~

Use the exact installed distribution name, for example `wsl --set-version Ubuntu-22.04 2` or `wsl --set-version Ubuntu-24.04 2`.

Start Ubuntu:

~~~powershell
wsl -d Ubuntu
~~~

Use the exact distribution name shown by `wsl -l -v`, for example `wsl -d Ubuntu-22.04` or `wsl -d Ubuntu-24.04`.

## Windows launcher

After cloning the repository inside WSL, run explorer.exe . from the repository root in Ubuntu. Windows Explorer opens the project folder; double-click Start-CppAppLab.cmd to launch the Windows entry point. A Windows-accessible checkout can also be used.

The launcher detects the installed Ubuntu distribution, verifies WSL2 and accepts Ubuntu 22.04 or 24.04 for source builds. It clones into ~/work/CppAppLab only when that checkout is missing, and opens the browser learning workbench in the Windows default browser. Use Start-CppAppLab.cmd -Setup after updating source code to rebuild and rerun CTest before opening the browser workbench. Add -Cli to open the interactive terminal learning home instead. The launcher does not update an existing Git checkout automatically.

To run the P8-E Windows 11 + WSL2 target-machine acceptance and generate a JSON evidence record plus transcript, run this from the Windows checkout in PowerShell:

~~~powershell
.\tests\windows-target-machine-acceptance.ps1
~~~

If multiple supported Ubuntu distributions are installed, the script asks you to select one. You can pass `-Distro Ubuntu-22.04` or `-Distro Ubuntu-24.04`, and `-RepoPath` for a non-default Linux checkout. It verifies Windows 11, WSL2, Ubuntu version, the actual Windows launcher/browser handoff, the CppAppLab health identity, the 25-task catalog count and the served page. Evidence is written under `artifacts/windows-target-machine/`. The script intentionally leaves the workbench running and does not stop or alter learner workspaces. A PASS is target-machine evidence; hosted CI syntax checks alone are not.

## 2. Verify Ubuntu

Inside Ubuntu:

~~~bash
cat /etc/os-release
uname -r
~~~

The target distribution may be Ubuntu 22.04 LTS or Ubuntu 24.04 LTS; the kernel should identify the WSL2 environment.

## 3. Install the toolchain

~~~bash
sudo apt update
sudo apt install -y \
  build-essential \
  cmake \
  git \
  gdb \
  clang-format \
  clang-tidy \
  libgtest-dev
~~~

The required compiler is GCC/g++. The course baseline is C++17. CMake must be at least 3.18.

## 4. Verify tool versions

~~~bash
g++ --version
cmake --version
git --version
gdb --version
clang-format --version
clang-tidy --version
~~~

## 5. Run the environment checker

From a CppAppLab checkout:

~~~bash
bash scripts/check_environment.sh
~~~

For a strict WSL2 check:

~~~bash
bash scripts/check_environment.sh --strict-wsl
~~~

The checker compiles and runs a small C++17 program and asks GDB to stop at main. It also checks the distribution and required tools.

## 6. Build CppAppLab

~~~bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug -DCPPAPPLAB_FETCH_GTEST=OFF
cmake --build build --parallel
ctest --test-dir build --output-on-failure
./build/cppapplab --version
./build/cppapplab --help
~~~

If the system GoogleTest package is unavailable, omit -DCPPAPPLAB_FETCH_GTEST=OFF and allow CMake to fetch the pinned dependency. The first fetch requires network access.

## 7. VS Code

Install VS Code on Windows and the WSL extension. From the Ubuntu project directory run:

~~~bash
code .
~~~

The VS Code status bar should indicate a WSL: Ubuntu remote session. Keep active C++ work in the Linux filesystem (for example, ~/work/CppAppLab) rather than under /mnt/c unless Windows-file interoperability is specifically needed.

## 8. Environment acceptance checklist

- [ ] PowerShell reports Ubuntu distribution version 2.
- [ ] Ubuntu reports version 22.04 or 24.04.
- [ ] g++, cmake, git, and gdb are available.
- [ ] The environment checker passes.
- [ ] CMake configure and build pass.
- [ ] CTest passes.
- [ ] GDB can break at main.
- [ ] VS Code opens the project in WSL: Ubuntu.
