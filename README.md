# CppAppLab

## 软件开发教学体系 R1

打开本分支浏览器工作台中的「软件开发」，从一句用户需求出发，逐步做出能在本机保存任务的 Qt 桌面软件。S1–S14 依次解锁。软件开发练习单独保存，不改变 W1–W9 的进度和解锁条件。

S1–S4 完成需求分析、Git 工程、接口设计和业务测试。S5–S8 接入 Qt 窗口、新增交互、SQLite、设置和日志。S9–S11 增加可取消的后台标题检查、实时长度图和可选的重复检查插件。S12 补齐自动化测试和持续集成，S13 将 TaskBook 打包并验证升级。

最后的 S14 改做一套独立的实验读数簿 ReadLog。选定阈值、写下验收场景后，补全解析、超限判断和保存逻辑。通过 S13、S14 后，分别可以下载本机应用压缩包和可重新构建的源码 ZIP。应用包解压到新目录即可运行，Windows 用 `todo_desktop.exe` 或 `readlog.exe`，Ubuntu 用对应系统版本的 `./todo_desktop` 或 `./readlog`。

- [学员路线和 S1 教程](course/software/ROADMAP.md)
- [S2 工程创建、CMake 与 Git](course/software/S2.md)
- [S3 UML、模块划分与接口设计](course/software/S3.md)
- [S4 常用设计模式与解耦](course/software/S4.md)
- [S5 Qt 基础与窗口开发](course/software/S5.md)
- [S6 信号槽、事件与界面交互](course/software/S6.md)
- [S7 SQLite 与数据管理](course/software/S7.md)
- [S8 配置、日志与异常处理](course/software/S8.md)
- [S9 多线程与界面响应](course/software/S9.md)
- [S10 图表与实时数据可视化](course/software/S10.md)
- [S11 插件化与模块扩展](course/software/S11.md)
- [S12 自动化测试与持续集成](course/software/S12.md)
- [S13 软件打包、安装与升级](course/software/S13.md)
- [S14 独立交付实验读数簿](course/software/S14.md)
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

S5–S14 require Qt 6.2+ development tools. Run the workbench from the same compiler environment as the [Qt build](course/software/S5.md). On Windows use an MSYS2 UCRT64 toolchain with Qt 6 Base and a Simplified Chinese font such as Microsoft YaHei. On Ubuntu install `fonts-noto-cjk libgl-dev libgl1-mesa-dev qt6-base-dev`. S7–S14 also need the Qt SQLite driver (`libqt6sql6-sqlite` on Ubuntu). S9–S11 use the same Qt modules. The chart uses QPainter and the optional plugin is built from included C++ sources. The workbench checks widgets offscreen. Launching the exported program interactively needs a graphical session.

For S13 and S14 packaging, use Python 3.10+ and the same build environment (including UCRT64 objdump on Windows). The extracted TaskBook and ReadLog applications run without the compiler, CMake, Ninja, GoogleTest or a Qt SDK. Match the Ubuntu archive to the host series. The course runs locally and never uploads the project to GitHub.

## Development

- C++17, CMake, GCC
- Windows x64 native, Ubuntu 22.04 / 24.04 native and WSL2
- GoogleTest / CTest, clang-format, clang-tidy, ASan and UBSan
- Local browser service uses Python standard library and loopback-only HTTP

The Linux package is the first complete 25-task executable delivery. Ordinary-user desktop validation and human-learning evaluation remain separate acceptance activities.
