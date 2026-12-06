# CppAppLab Windows x64 精简版（CI 候选）

本包不包含 Python、MSYS2、GCC、CMake、Ninja、GoogleTest、GDB 或其独立 DLL。请先安装 64 位 Python 3.12+ 与 MSYS2 UCRT64 工具链。当前完整教学验收使用 GCC 16.2.0 和 provenance/ucrt64-versions.json 中的冻结版本；不承诺其他版本兼容。MSYS2 官方安装入口：https://www.msys2.org/ 。Python 官方安装入口：https://www.python.org/downloads/windows/ 。

在 UCRT64 环境安装对应 gcc、cmake、ninja、gtest、gdb 软件包（前缀 mingw-w64-ucrt-x86_64-）。请核对实际版本；若当前仓库版本与冻结版本不同，不能据此宣称已通过全部教学验收。

1. 完整解压到可写英文目录（可含空格），保留原学员工程。
2. 设置当前用户环境变量 CPPAPPLAB_PYTHON 为已安装的真实 python.exe 绝对路径，CPPAPPLAB_UCRT64_ROOT 为 UCRT64 安装前缀绝对路径（例如 C:\msys64\ucrt64）。重新打开终端/Explorer 使环境变量生效。
3. 在 PowerShell 中运行 .\CppAppLab.exe --verify-tools，确认真实编译、链接和运行探针通过。
4. 双击 CppAppLab.exe，保持窗口打开。关闭窗口前保存代码。也可用 Start-CppAppLab.cmd；cppapplab.cmd --version 检查 CLI。
5. W1–W4 为五门原生课程，W2–W4 需真实符号链接权限。W5–W9 的 20 门课程仍需 Linux/WSL2。软件不会安装依赖、改变系统设置或自动授予权限。

这是 CI 工程候选，不是公开 Release。项目 MIT 许可证不覆盖第三方材料。根启动器采用静态链接，必须核查并随包提供适用的 MinGW-w64/GCC runtime notices；教学引擎使用外部 UCRT64 提供的 libgcc_s_seh-1.dll 和 libstdc++-6.dll（不随包分发）。W1–W8 课程依据用户上传的《快速C++》，其改编及公开再分发权利尚待确认。未完成上述审查前不得公开发布。普通用户 Windows 10/11 复验仍待完成。
