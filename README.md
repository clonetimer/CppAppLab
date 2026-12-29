# CppAppLab

在本地浏览器工作台学习 C++。W1–W9 从第一个程序讲到并发、TCP 和 HTTP 服务。S1–S14 从用户需求出发，完成 Qt 桌面软件的设计、开发、测试、打包和升级。两条路线分别保存进度，学习 S1 无需先完成 W 系列。

## v0.2.0 正式版 · 下载与启动

在 [GitHub Release v0.2.0](https://github.com/clonetimer/CppAppLab/releases/tag/v0.2.0) 选择与系统匹配的学员压缩包。发布附件仅含以下两个压缩包，教材和使用说明随包提供。升级时解压到新的空目录，保留原来的学员工作区和学习记录。

| 系统 | 学员压缩包 | 解压后的入口 |
| --- | --- | --- |
| Windows x64 原生 | `CppAppLab-Windows-x64-Native-Online-v0.2.0.zip` | 双击 `CppAppLab.exe` |
| Ubuntu 22.04 / 24.04 LTS x86_64 | `CppAppLab-Ubuntu-22.04-24.04-x86_64-v0.2.0.tar.gz` | 在终端运行 `./start-web-workbench` |

### Windows 原生

1. 将整个 ZIP 解压到可写的短英文路径，例如 `D:\CppLab`。双击 `CppAppLab.exe`，保持启动窗口开启。
2. 首次启动需要联网。启动器从 Python、MSYS2 和 Git for Windows 的发布源下载并校验文件，在程序目录配置私有 Python、UCRT64 GCC、CMake、Git、Qt 6 及 SQLite 驱动。无需 WSL，也无需手动安装 Ninja 或 GoogleTest。下载中断后可重新启动。
3. 准备完成后在浏览器中学习。要在工作台外编译导出的源码，请双击 `Dev-PowerShell.cmd`，再用 `cd` 进入源码目录。后续可复用已配置的工具。需要排查时，在解压目录的 PowerShell 中运行 `.\CppAppLab.exe --verify-tools`。命令行帮助可通过 `.\cppapplab.cmd --help` 查看。

部分课程需要创建符号链接。系统拒绝创建时，请检查 Windows 开发人员模式。若 Qt 窗口的中文显示为方框，请检查简体中文字体。

### Ubuntu

两版 Ubuntu 共用基于 22.04 构建的学员包。解压后进入含 `cppapplab` 的目录，以普通用户身份启动。

```bash
./cppapplab --help
./start-web-workbench
```

首次启动会检查本机依赖。终端列出缺项时，输入 `y` 确认通过 apt 安装，系统可能提示输入 sudo 密码。按回车可跳过，已有 Python 3 时仍可打开工作台。打开终端显示的本机地址，默认是 http://127.0.0.1:8765/ 。按 Ctrl+C 停止服务。

单独运行 `./prepare-ubuntu --check` 可查看缺项，运行 `./prepare-ubuntu --install` 可授权安装并复查。完整开发环境包括编译工具、调试器、GoogleTest、Git、Qt 6、SQLite 驱动和中文字体。旧版若遇到 GLIBC 或 GLIBCXX 版本错误，优先换用通用包，无需替换系统运行库。

## 软件开发教学体系 R1

打开工作台中的「软件开发」，按 S1–S14 顺序练习。S1–S4 完成需求分析、Git 工程、接口设计和业务测试。S5–S8 接入 Qt 窗口、新增交互、SQLite、设置和日志。S9–S11 增加可取消的后台标题检查、实时长度图和可选的重复检查插件。S12 补齐自动化测试和持续集成，S13 将任务管理器 TaskBook 打包并验证升级。S14 独立开发实验读数簿 ReadLog，自选阈值并写出验收场景。

**开发与交付。** 工作台在本机编译和验收练习，S2 起使用 Git，S5 起使用 Qt 开发工具。通过 S13、S14 后可分别下载源码 ZIP 和当前平台的应用压缩包。练习应用解压运行无需编译器、Ninja、GoogleTest 或 Qt 开发包。Windows 启动 `todo_desktop.exe` 或 `readlog.exe`，Ubuntu 启动 `./todo_desktop` 或 `./readlog`。学员自己生成的 Ubuntu 练习应用包应在相同 Ubuntu 版本上运行。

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

## Learner setup and course catalog

Choose a learner archive from [v0.2.0](https://github.com/clonetimer/CppAppLab/releases/tag/v0.2.0). Extract it into a new writable directory. Windows x64 users can launch `CppAppLab.exe` directly. First use requires internet access to prepare private Python, native UCRT64 tools, Git and Qt 6. Ubuntu 22.04 and 24.04 x86_64 share one archive. Run `./start-web-workbench` and confirm the installation of missing packages when prompted. Use `./prepare-ubuntu --check` for a read-only check or `./prepare-ubuntu --install` for explicit installation.

The [W1–W9 catalog](course/tasks.tsv) contains 25 formal tasks with 617 fixed checks. See the [Chinese learning guide](course/LEARNING_GUIDE_ZH.md). The [S1–S14 software development track](course/software/ROADMAP.md) has separate progress. S13 and S14 produce source projects and runnable applications for the current platform. Running the extracted applications needs a graphical session and no development tools.

The earlier [Windows RC.5](https://github.com/clonetimer/CppAppLab/releases/tag/v0.1.0-rc.5) and [Ubuntu RC.4](https://github.com/clonetimer/CppAppLab/releases/tag/v0.1.0-rc.4) archives contain W1–W9 only.

## Building from a source checkout

The following commands are for contributors with a Git checkout and a local development toolchain. The release launchers above prepare the learner environment separately.

Use GCC, CMake 3.18+, Git 2.28+ and Python 3.10+. On Windows, use 64-bit Python and a single MSYS2 UCRT64 environment with GCC, CMake, Ninja, Qt 6 Base and objdump. Ensure a Simplified Chinese font is available. On Ubuntu, install the course dependencies before building.

```bash
sudo apt update
sudo apt install -y build-essential cmake git gdb libgtest-dev python3 fonts-noto-cjk libgl-dev libgl1-mesa-dev qt6-base-dev libqt6sql6-sqlite
```

Build the engine in `build` using the same compiler environment as the [Qt projects](course/software/S5.md). On Windows append `-G Ninja` to the first command.

```bash
cmake -S . -B build -DCMAKE_CXX_COMPILER=g++ -DBUILD_TESTING=OFF -DCPPAPPLAB_FETCH_GTEST=OFF
cmake --build build --target cppapplab --parallel 2
```

Start the workbench with `python3 web/server/cppapplab_web.py --open-browser` on Ubuntu or `python web/server/cppapplab_web.py --open-browser` on Windows. Keep the compiler runtime on PATH. S5–S14 require Qt 6.2+ Widgets, and S7–S14 also require Qt SQL with the QSQLITE driver. The workbench checks the desktop projects offscreen and keeps learner code local.

### Build and test an Ubuntu learner package

For the shared Ubuntu release, build on 22.04 with the GCC and C++ runtimes linked statically. Test the same archive on both Ubuntu versions. A local build on 24.04 targets that series.

```bash
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCPPAPPLAB_FETCH_GTEST=OFF -DCMAKE_EXE_LINKER_FLAGS="-static-libstdc++ -static-libgcc"
cmake --build build-release --parallel 2
bash scripts/package_release.sh build-release/cppapplab dist
archive="$(find dist -name 'CppAppLab-learner-*.tar.gz' -print -quit)"
bash scripts/smoke_learner_package.sh "$archive"
python3 tests/test_linux_25_task_package.py "$archive" --output dist/linux-25-evidence
```

## Development

- C++17, CMake, GCC
- Windows x64 native, Ubuntu 22.04 / 24.04 native and WSL2
- GoogleTest / CTest, clang-format, clang-tidy, ASan and UBSan
- Local browser service uses Python standard library and loopback-only HTTP

The Linux package is the first complete 25-task executable delivery. Ordinary-user desktop validation and human-learning evaluation remain separate acceptance activities.
