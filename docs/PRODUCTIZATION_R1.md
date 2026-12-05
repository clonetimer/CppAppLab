# CppAppLab 产品化工程计划 R1

## 目标和冻结范围

将 CP7 已验证的 Windows 原生免安装学习者包收敛为双击 EXE 产品。不新增课程、不重写前端、不改变固定验收合同；Windows W1–W4 与既有现代实验/工程保持原生，W5–W9 保留真实 Ubuntu 22.04/24.04（含 WSL2）路径，旧学员数据不迁移 PASS、不覆盖源码。

基线 main: `2cc296aab188ea69c1b356114444f09b31b8233c`。已核查 main 的 [primary 46096343251](https://github.com/clonetimer/CppAppLab/actions/runs/46096343251)、[portable 46096343250](https://github.com/clonetimer/CppAppLab/actions/runs/46096343250)、[foundation 46096343261](https://github.com/clonetimer/CppAppLab/actions/runs/46096343261) 均成功。新源码必须重新验收，不继承旧包通过记录。

## 执行与验收安排

| 阶段 | 实施与通过条件 |
|---|---|
| P0 | 识别原生工具链、课程边界、许可和历史候选；不覆盖历史证据 |
| P1 | CMake 构建原生 x64 Win32 `CppAppLab.exe`；包内 Python 绝对路径启动，无 shell/WSL/外部工具查找，原有 CMD/CLI 仍可用 |
| P2 | 使用既有 63 个锁定签名 UCRT64 包和嵌入式 Python；根 EXE 与全部包文件纳入 manifest 与 SHA-256；保留原始许可/来源记录 |
| P3 | 同一 PR head 的 primary 全部适用 jobs、native foundation、portable/cross-OS 全绿；在系统 PATH、其他 cwd、含空格安装路径下启动根 EXE；缺失文件拒绝、真实编译/链接探针、101 个正式 Windows 合同、20 个现代变体、15 个现代工程检查、退出释放回环端口、重启/续学/冲突/跨 OS 双 101 重验收；不降低固定测试 |
| P4 | 只在 P3 通过后合并 main，确认实际合并 commit/tree，并独立验收该提交的 main push CI |
| P5 | 精确提交的 Windows ZIP、双 Ubuntu learner/source 包、校验和与证据，公开发布前明确项目许可证与第三方逐项再分发审查。没有审批不得创建公开 Release；不以内部 artifact 或绿色 CI 代替发布许可 |

## 产品使用

完整解压 Windows ZIP 到普通用户可写的英文路径（可含空格）。双击根目录 `CppAppLab.exe`，使用现有网页教学工作台；运行时与编译工具链随候选包提供，不需要另装 WSL、Python、GCC 或 CMake。程序不改变系统配置。W2–W4 真实文件符号链接权限不足时明确提示，不跳过验收。学员目录和记录仍支持中文；MinGW 安装路径必须为 ASCII 或有经验证的 ASCII 短别名。正常保存后 Ctrl+C 停止工作台；关闭/终止启动器时其 Win32 job 清理自身子进程。

原生 launcher 可用 `--verify-tools`、`--no-browser`、`--port 8766`；沿用原有 Python 服务逻辑。真实普通账户、实际断网、Windows 11 / WSL2 交接与真人学习仍按 [CP7 反馈表](CP7_WINDOWS_HANDOVER.md) 单独记录，CI 不代填。

## 公开 Release 门禁（未审批）

现有 [再分发证据与边界](CP7_WINDOWS_REDISTRIBUTION.md) 已记录 59 个源码组对应 63 个二进制包以及需要复核的 14 个 notice 项。不得自动指定 MIT、GPL 或其他项目许可证；不得将 upstream 声明或审计采集通过视为批准。要求项目所有者确认项目许可，复核每个第三方组件/对应源码、版权文本、例外、嵌入依赖和长期供源义务，并保留与实际待发布包的版本/清单身份绑定的审批证据。审查不通过或记录缺失时，仅交付仓库既有内部 CI 候选。

批准后的目标：首个不可变 GitHub prerelease（建议 `v0.1.0-rc.1`，需核对标签），发布同一已验收 main 的实际候选资产，核对真实 Release/tag、资产清单、下载 URL 和 SHA-256，不覆盖已有标签或资产。发布审批与用户实际验收分开；不标 Stable。当前文件只定义门禁，**不构成发布许可或 CI PASS**。
