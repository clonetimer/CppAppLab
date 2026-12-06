# CppAppLab 产品化工程计划 R1 — 精简版

## 交付策略

采用双版本交付：优先发布 Windows x64 精简版（原生 EXE + 外部 Python/UCRT64 工具链），完整免安装版保留为独立候选，不把完整工具链混入精简版。

## 最终工程验收 — 2026-12-06

PR #106 当前 head `939a735a1af76ca761146f1e21b58f1533ae9547`，base/main `de704809385d4984debf4cc28332f95f28e951ce`。三条适用 CI 全部通过：
- Windows portable candidate [47640704006](https://github.com/clonetimer/CppAppLab/actions/runs/47640704006)
- Windows native foundation [47640704002](https://github.com/clonetimer/CppAppLab/actions/runs/47640704002)
- Primary CppAppLab CI [47640704044](https://github.com/clonetimer/CppAppLab/actions/runs/47640704044)

Windows portable workflow also passed source exchange to Ubuntu 22.04 and 24.04.

实际下载并独立核验精简 ZIP：1,272,578 bytes，SHA-256 `22f1329919f3fcfeab8035624ec857b8f8136d1c9922266492ff6c9bd05fbbdd`；477 个 payload 文件和 manifest 全部哈希一致；ZIP CRC 通过；仅包含根 EXE 与教学引擎两个 PE，无随包 DLL、Python runtime 或 UCRT64 工具链目录。

解压后 EXE 教学验收：
- 五门原生 Windows 课程 101/101；
- C++20/23 知识实验 20/20；
- 两个现代 C++ 项目 15/15；
- Native HTTP 合同 101/101；
- Chromium 实际编辑、保存、构建、运行、检查和下一课解锁 PASS；
- Ubuntu 22.04/24.04 源码交换均通过。

完整证据见 [LEAN_REVIEW_R1.md](LEAN_REVIEW_R1.md)。

## 依赖与版权声明

- 项目自有代码和文档采用仓库 MIT LICENSE。
- 《快速C++》来源文件由项目所有者确认系其委托 AI 生成；两份 Library 副本字节一致，原文件不随包分发。课程内容扫描未发现嵌入图片/视频或长篇逐字引用段落；详细范围见 [COURSE_CONTENT_PROVENANCE.md](COURSE_CONTENT_PROVENANCE.md)。
- 精简包包含六组 hash-pinned GCC Runtime Exception/GPL、MinGW-w64 CRT/runtime/header 和 winpthreads notice。根启动器静态链接 GCC runtime；教学引擎依赖的 `libgcc_s_seh-1.dll` 与 `libstdc++-6.dll` 由用户安装的外部 UCRT64 提供，不在精简包内。
- 依赖 PE 导入、运行时声明及文件哈希已核验。以上是工程依赖/来源审查，不构成法律意见。

## 用户安装要求

64 位 Python 3.12+、MSYS2 UCRT64，以及冻结验收版本 GCC 16.2.0、CMake 4.5.1、Ninja 1.13.2、GDB 18.1、GoogleTest。设置 `CPPAPPLAB_PYTHON` 和 `CPPAPPLAB_UCRT64_ROOT` 为绝对路径，先运行 `CppAppLab.exe --verify-tools`，再双击启动。

## 发布顺序

1. 将已通过验收的 PR #106 标记 Ready 并合并 main。
2. 在合并后的 main 提交上重新运行适用 push CI 和精简包构建。
3. 从合并后的 main 构建不可变 `v0.1.0-rc.1` prerelease，下载并核对 ZIP、manifest、SHA-256、版权声明和证据资产。
4. 用户 Windows 10/11 真机与真人学习评估另行完成；RC 不标记为 Stable。
