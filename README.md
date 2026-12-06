# CppAppLab

> **当前主线：Linux 原生 25/25 学习者发行版优先。** Ubuntu 22.04 LTS 与 Ubuntu 24.04 LTS 均有预编译 CLI 学习包基础；本阶段补齐解压后 25 个正式任务逐课记录 starter 的初始 PASS/FAIL，再要求 reference 版本通过 617 项完整验收，并验证本地浏览器工作台。Windows 原生 25/25 已明确延期，保留独立 Draft PR #110，不作为 Linux 发行阻塞项。

**CppAppLab** is a hands-on C++ learning and engineering-practice platform. It takes a learner from the first C++ program to maintainable systems software, concurrent programs, TCP services, and an HTTP/1.1 server.

## Linux 25-task package (priority)

Supported targets are native Ubuntu 22.04 LTS x86_64 and Ubuntu 24.04 LTS x86_64. The learner archive includes a prebuilt CppAppLab executable, all 25 W1-W9 lessons, learner templates, fixed acceptance fixtures, reference baselines and the local browser workbench. GCC, CMake and GoogleTest are installed on the target Ubuntu machine to build and formally check each learner's code.

Build and verify the learner package from a matching Ubuntu host:

```bash
sudo apt update
sudo apt install -y build-essential cmake git gdb libgtest-dev python3
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCPPAPPLAB_FETCH_GTEST=OFF
cmake --build build-release --parallel 2
bash scripts/package_release.sh build-release/cppapplab dist
archive="$(find dist -name 'CppAppLab-learner-*.tar.gz' -print -quit)"
bash scripts/smoke_learner_package.sh "$archive"
python3 tests/test_linux_25_task_package.py "$archive" --output dist/linux-25-evidence
```

Extract the learner package, run `./cppapplab` for the CLI learning home or `./start-web-workbench` for the browser workbench. See [Linux 25/25 R1](docs/LINUX_25_TASK_RELEASE_R1.md) and [Ubuntu learner instructions](packaging/LEARNER-README.md).

## Course catalog

The authoritative catalog contains **25 formal tasks across W1-W9**. The frozen acceptance contract totals 617 checks. See [Chinese learning guide](course/LEARNING_GUIDE_ZH.md) and [course/task catalog](course/tasks.tsv).

## Windows native support (deferred)

The existing Windows-native RC supports W1-W4. The user's requested [Windows Native 25/25 R1](docs/WINDOWS_NATIVE_25_R1.md) is deferred until after the Linux release. Draft PR #110 is retained as work-in-progress; no Windows 25-task claim is made in this release.

## Existing Windows RC

The already published [Windows x64 Lean v0.1.0-rc.1](https://github.com/clonetimer/CppAppLab/releases/tag/v0.1.0-rc.1) remains unchanged. Linux release candidates will be published separately after both Ubuntu package matrices pass.

## Development

- C++17, CMake, GCC
- Ubuntu 22.04 / 24.04 native and WSL2
- GoogleTest / CTest, clang-format, clang-tidy, ASan and UBSan
- Local browser service uses Python standard library and loopback-only HTTP

The Linux package is the first complete 25-task executable delivery. Ordinary-user desktop validation and human-learning evaluation remain separate acceptance activities.
