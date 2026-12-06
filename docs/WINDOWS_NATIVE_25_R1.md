# Windows 原生 25/25 教学覆盖计划 R1

## 目标与冻结基线

目标：让正式目录 `course/tasks.tsv` 中 W1–W9 的 25 个任务，均可在 Windows 10/11 x64 原生运行的 CppAppLab.exe 中学习、编译、检查和记录进度。不得将 WSL2、MSYS POSIX shell 或 Cygwin runtime 作为 Windows 原生执行替代。

冻结：25 个 task ID、前置关系、617 项正式合同、20 项现代 C++ 变体、15 项现代 C++ 工程合同。Windows 移植不得删除/降低 Linux 行为、测试数、超时、并发、资源边界或安全保证。Windows 特有行为用等价合同验证；POSIX 专属概念保留原 Linux 教学并明确映射关系。

## 当前真实进度（2026-12-06，PR #110）

Windows UCRT64 原生参考夹具探针 [run 47664880508](https://github.com/clonetimer/CppAppLab/actions/runs/47664880508) 已完成：**17/25 任务完整通过（471 项合同），另 Router 42/43，合计 513/617 项合同通过**。同时双 Ubuntu W5 回归均通过。该探针验证的是原生参考夹具和固定合同，不等于 EXE 产品覆盖。

### 已完整通过（17/25）

| 课程 | 任务 | 合同 |
|---|---|---:|
| W1–W4 | Hello、Calculator、Todo CLI、Task Manager、Quality Gate | 101/101 |
| W5 | System Lab（CreateProcessW、受限句柄继承、Job Object、超时回收） | 31/31 |
| W6 | Thread Pool | 34/34 |
| W7 | TCP Echo（Winsock 2.2、SOCKET RAII、WSAPoll-independent blocking stream API） | 32/32 |
| W7 | TCP Chat（Winsock、WSAPoll 多连接事件循环、UDP wake socket 停止唤醒） | 37/37 |
| W8 | HTTP Protocol | 33/33 |
| W8 | HTTP Parser | 39/39 |
| W8 | Static Files | 31/31 |
| W8 | Connection Policy | 14/14 |
| W9 | Chunked、Request Target、HTTP Hardening、HTTP Fuzzing | 119/119 |
| **合计** | **17 项** | **471/471** |

W5 的 `[[nodiscard]]` 与 `EXPECT_THROW` 严格编译问题已用显式 `(void)` 修复，没有降低 `-Wall -Wextra -Wpedantic -Werror`。W7 Echo/Chat 保持 Linux POSIX 实现不变，Windows 使用 Winsock；Chat 使用 WSAPoll 和 UDP wake socket，不依赖 epoll/eventfd。

### 尚未通过（8/25）

| 任务 | 现象 | 根因/处理方向 |
|---|---|---|
| W8 Router | 42/43；CLI smoke 的 hello route 子进程退出码 1 | 已增强 smoke 失败信息，下一轮收集 stdout/stderr，修复 Windows CLI/资源根路径问题 |
| W8 HTTP Server | 编译失败 | POSIX socket、epoll/eventfd/timerfd；改为 Winsock + WSAPoll、UDP wake socket、基于 steady_clock 的截止时间 |
| W8 Keep-Alive | 编译失败 | 共享 HTTP server POSIX 事件循环；随 W8 server 原生后端移植 |
| W8 Connection Guards | 编译失败 | 共享 HTTP server POSIX 事件循环；保留连接配额、背压和超时合同 |
| W8 Graceful Shutdown | 编译失败 | 用 UDP wake socket 和原生 socket 关闭流程实现可唤醒优雅停机 |
| W8 Observability | 编译失败 | 共享 HTTP server 后端；保留原子指标、访问/错误日志和日志 sink 失败合同 |
| W8 Operational Load | 编译失败 | 共享 HTTP server 后端；保留负载、队列边界和连接行为 |
| W9 Secure Static Root | 编译失败 | `openat/O_NOFOLLOW/O_DIRECTORY`；采用 Windows 句柄相对打开、reparse-point 检查和最终句柄路径/文件类型校验，保留目录逃逸防护 |

W8 HTTP Server 源码主要依赖 POSIX epoll/eventfd/timerfd 和 socket；不能只通过替换头文件解决。下一阶段将把事件注册/唤醒/定时器改成 Windows 原生 Winsock + WSAPoll + UDP wake socket + steady_clock deadline，并复用已有 parser/router/serializer/thread-pool。W9 静态根目录必须保留防重解析点/符号链接逃逸保证，不以普通 `std::filesystem::canonical` 路径前缀检查冒充安全等价。

## 阶段与门禁

| 阶段 | 范围 | 必须交付 |
|---|---|---|
| P0 | 全部25项原生探针 | 每课配置/编译/测试发现/执行日志；真实失败分类 |
| P1 | W5–W6 | 已通过 W5 31/31、W6 34/34；完成产品 CLI/Web 接入与解压 EXE 验收 |
| P2 | W7 | 已通过 Echo 32/32、Chat 37/37；完成 CLI/Web 课程解锁、进度记录和实际 EXE 验收 |
| P3 | W8 | Router 43/43；HTTP Server 34/34；Keep-Alive 8/8；Connection Guards 9/9；Graceful Shutdown 5/5；Observability 8/8；Operational Load 5/5 |
| P4 | W9 | Static Root 34/34；其他 W9 任务已通过；保留真实路径/重解析点安全合同 |
| P5 | 产品集成 | 按任务而非周次控制平台可执行性；CLI/Web/工作区/进度/前置解锁一致；解压后 EXE 完成 25/25、617/617 |

## 当前分支变更

PR #110 分支已基于 Linux RC.2 main 安全重放，当前仍为 Draft。包含：
- W5 Windows CreateProcessW 参考实现、学员 TODO、真实子进程夹具及 CMake 冒烟；
- W5/W6 双 Ubuntu 回归；
- W7 TCP Echo 的 Winsock 2.2 原生后端、SOCKET 宽度正确的公共类型、真实 loopback TCP 测试；
- W7 TCP Chat 的 Winsock/WSAPoll 原生事件循环、UDP wake socket、跨平台客户端测试；
- W8 Protocol 严格 `nodiscard` 拒绝测试修复；
- 全25课原生 UCRT64 诊断探针；
- W8 Router CLI smoke 错误时输出 stdout/stderr 的诊断增强。

## 验收规则

每项新开通任务必须有 Windows 原生 PE、固定合同数全通过、真实学员模板初始状态记录、参考实现修复通过、源码修改导致旧 PASS 失效、前置关系与进度记录、资源/进程退出清理、CLI 和浏览器操作证据。不得通过删除断言、弱化编译告警、跳过测试、mock 网络或改用 WSL2 获得 PASS。

当前 17/25 仅是参考夹具层面的原生通过数；CppAppLab.exe 的 Windows 原生产品可执行门禁仍保持 5/25，直到新增课程完成 CLI/Web/工作区/进度/前置解锁与解压后 EXE 的完整验收。所有阶段在 PR 中完成证据评审后再合并 main；25/25 产品验收后才发布新的 Windows RC。已发布的 Windows RC.1 与 Linux RC.2 均保持不变。

## 2026-12-07 复核：跨平台回归优先

- 冻结 main `3953de823f532b6571280fb6dcc4c54d602f83dc`；PR #110 Draft。复核 head `b74e27c6983efe204af6a3d05b1962a00dc40229`，与 main 无落后提交。
- [旧 head 探针 47662859887](https://github.com/clonetimer/CppAppLab/actions/runs/47662859887)：W5 31/31，双 Ubuntu W5 回归通过。[当前 head 探针 47665939382](https://github.com/clonetimer/CppAppLab/actions/runs/47665939382)：17/25 完整、513/617（含 Router 42/43），W7 Echo 32/32、Chat 37/37、W8 Protocol 33/33。Windows 探针 ZIP artifact 15995125961，SHA-256 `0b4d4a8f34964cf87a7bda289161b4dfe8fe6a6c108a58c05f15ea82e3fd47c2` 已核对。
- [主 CI 47665939381](https://github.com/clonetimer/CppAppLab/actions/runs/47665939381) 双 Ubuntu GCC/ASan/UBSan、格式与静态分析失败；Ubuntu 24.04 job 146133793123 中 6/106 集成测试失败。W7 Echo Linux 源码仍用 `listen_fd_`，跨平台 header 改为 `listen_socket_`；HTTP Server 在 `accept_clients/run_loop` 存在平台条件分支重复函数开头、Windows 缺闭合大括号，且 worker completion 将 SOCKET 窄化为 int。
- [Linux 解压包 47665939372](https://github.com/clonetimer/CppAppLab/actions/runs/47665939372) 双 Ubuntu 在 W7 Echo 0/32 阻断，不能视为通过。已修正上述字段/函数边界及 SOCKET 类型，并给 W8 五个共享服务夹具补 Windows ws2_32 链接。Router smoke 实际输出 HTTP 400、CRCRLF：Windows CRT 文本模式转换 CRLF，已对 learner/reference CLI 设置 stdin/stdout binary 模式，原字节断言不变。
- W8 Operational Load 还存在 `arpa/inet.h`；W9 Static Root 仍有 `openat/O_NOFOLLOW/O_DIRECTORY` 和 `mkfifo` 编译阻断。后续仍须补原生真实 socket fixtures、学习模板及安全根目录等价负测试。以上修复必须由新 head CI 验证，暂不提升任何覆盖数；产品门禁仍 5/25。Linux RC.2 与 main 不变。
