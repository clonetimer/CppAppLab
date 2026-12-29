# CppAppLab

## 软件开发教学体系 R1

在本分支的浏览器工作台打开「软件开发」，从 S1 个人任务管理软件开始。将用户诉求写成可以复现的验收场景，保存草稿，按检查反馈修改，最后导出需求规格。通过后进入 S2，补全 C++ 多文件工程，在新目录中构建并验证 Git 提交历史，下载可重建的项目。进入 S3 后，连接 UML 类图，推演正常新增、标题无效和存储失败三条路径，下载接口声明与设计说明。S4 将设计落实为可替换存储的服务，用 CTest 验证正常写入、拒绝空白输入和存储故障。S 系列与 W1–W9 分开记录，不改变原有课程解锁条件。S5–S14 按顺序开发，尚未开放。

- [学员路线和 S1 教程](course/software/ROADMAP.md)
- [S2 工程创建、CMake 与 Git](course/software/S2.md)
- [S3 UML、模块划分与接口设计](course/software/S3.md)
- [S4 常用设计模式与解耦](course/software/S4.md)
- [开发计划与双平台验收要求](docs/SOFTWARE_DEVELOPMENT_R1.md)

**CppAppLab** is a hands-on C++ learning and engineering-practice platform. It takes a learner from the first C++ program to maintainable systems software, concurrent programs, TCP services, and an HTTP/1.1 server.

## Linux 25-task package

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

## Native Windows and Ubuntu builds

The [Windows x64 RC.5](https://github.com/clonetimer/CppAppLab/releases/tag/v0.1.0-rc.5) and [Ubuntu x86_64 RC.4](https://github.com/clonetimer/CppAppLab/releases/tag/v0.1.0-rc.4) packages predate S1. Both support W1–W9. Windows RC.5 downloads private tools on first use.

For the R1 source preview, build the engine in `build` on Ubuntu or with native MinGW-w64 UCRT64 on Windows. From the checkout, run `python3 web/server/cppapplab_web.py --open-browser` on Ubuntu or `python web/server/cppapplab_web.py --open-browser` on Windows. Keep the compiler runtime on PATH. S1 uses only the local workbench and Python standard library. S2 uses CMake 3.18+, GCC, Git 2.28+ and the native build backend (Ninja on Windows, Make on Ubuntu). S3 adds no tools. S4 uses CTest from the same CMake installation and has no GoogleTest dependency.

## Development

- C++17, CMake, GCC
- Windows x64 native, Ubuntu 22.04 / 24.04 native and WSL2
- GoogleTest / CTest, clang-format, clang-tidy, ASan and UBSan
- Local browser service uses Python standard library and loopback-only HTTP

The Linux package is the first complete 25-task executable delivery. Ordinary-user desktop validation and human-learning evaluation remain separate acceptance activities.
