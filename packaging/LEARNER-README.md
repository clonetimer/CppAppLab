# CppAppLab · Ubuntu 学习包

本包基于 Ubuntu @TARGET_UBUNTU_VERSION@ LTS x86_64 构建。基于 22.04 构建的 R1 通用包可用于 Ubuntu 22.04 和 24.04。若拿到的是 24.04 专用构建，请在 24.04 上使用。在旧系统上遇到 GLIBC 或 GLIBCXX 版本错误，请换用通用包，无需替换系统运行库。

## 首次启动

完整解压，在含 `cppapplab` 的目录中打开终端，使用普通用户账户运行以下命令。

```bash
./start-web-workbench
```

若缺少开发工具，终端会列出待装软件包。输入 `y` 后按回车，允许使用 Ubuntu 软件源安装缺项。系统可能提示输入 sudo 密码。安装完成后会复查依赖并启动工作台。直接按回车可跳过安装，已安装 Python 3 的电脑仍可打开工作台，未配置的课程可能无法编译和验收。无交互终端时默认跳过安装。

在浏览器打开终端显示的本机地址，默认是 http://127.0.0.1:8765/ 。保持终端开启，按 Ctrl+C 停止服务。若端口被占用，可运行 `CPPAPPLAB_WEB_PORT=8766 ./start-web-workbench`。服务只监听 127.0.0.1。

## 检查和补齐开发环境

- `./prepare-ubuntu --check` 仅检查环境，缺少依赖时退出码为 1。
- `./prepare-ubuntu --install` 明确同意更新软件索引并通过 apt 安装缺项。已就绪时直接退出，不会再次下载。安装失败时请检查网络、软件源和 sudo 权限，再执行同一命令。
- `bash scripts/check_environment.sh` 可进一步编译 C++17 示例并测试 GDB。原生 Ubuntu 可忽略未检测到 WSL2 的提示。

W1–W9 本地验收使用 GCC、Make、CMake 和 GoogleTest，调试练习用到 GDB。S2 起需要 Git，S5 起需要 Qt 6 Widgets、OpenGL 开发文件和中文字体，S7 起还需要 SQLite 驱动。打包练习使用系统 Python 3。以上依赖由配置脚本统一检查。启动命令行、查看课程和打开帮助无需先安装编译工具。

## 两条课程路线

- **W1–W9** 保留 25 项正式任务和 617 项固定验收。选择课程，修改工作区内的源文件后，依次构建、运行和验收。验收通过后解锁下一项任务。
- **S1–S14** 在工作台打开“软件开发”，依次完成需求分析、工程创建、桌面开发、自动化测试、打包和独立项目。学习路线见 `course/software/ROADMAP.md`。S13 和 S14 生成的练习应用包需匹配打包时的 Ubuntu 版本。

也可以用命令行查看帮助、继续学习或打开第一项任务。

```bash
./cppapplab --help
./cppapplab learn
./cppapplab learn w1.hello-world
```

## 更换版本

解压新版本到独立目录。保留 `~/cppapplab-work/` 下的工作区和主目录中的学习记录，若手动设置过 `CPPAPPLAB_STATE_DIR`，请沿用相同位置。包内的参考实现供固定验收使用，`learn` 不会将这些文件复制到学员工作区。

构建版本和源提交见 `BUILD-INFO.txt`。可在解压前运行 `sha256sum 文件名.tar.gz`，核对发布说明中的校验值。
