# Windows 原生 25/25 教学覆盖计划 R1

## 目标与冻结基线

目标：让正式目录 `course/tasks.tsv` 中 W1–W9 的 25 个任务，均可在 Windows 10/11 x64 原生运行的 CppAppLab.exe 中学习、编译、检查和记录进度。不得将 WSL2、MSYS POSIX shell 或 Cygwin runtime 作为 Windows 原生执行替代。

冻结：25 个 task ID、前置关系、617 项正式合同、20 项现代 C++ 变体、15 项现代 C++ 工程合同。Windows 移植不得删除/降低 Linux 行为、测试数、超时、并发、资源边界或安全保证。Windows 特有行为用等价合同验证；POSIX 专属概念保留原 Linux 教学并明确映射关系。

## 真实基线（2026-12-06）

原生 UCRT64 参考夹具探针（PR #110 旧 head）实测：13/25 任务完整通过，共 380 项合同；W8 Router 为 42/43；其余 11 项未达到完整合同。该探针只验证参考夹具，不能计作 EXE 产品覆盖。

已完整通过：W1 Hello、W1 Calculator、W2 Todo CLI、W3 Task Manager、W4 Quality Gate、W6 Thread Pool、W8 HTTP Parser、W8 Static Files、W8 Connection Policy、W9 Chunked、W9 Request Target、W9 HTTP Hardening、W9 HTTP Fuzzing。

已定位失败：
- W5 System Lab：Windows ProcessRunner 及子进程已能编译；固定测试源中 `[[nodiscard]]` 与 `EXPECT_THROW` 触发 `-Werror=unused-result`，本轮通过显式 `(void)` 修复，不降低警告级别。
- W7 TCP Echo/Chat：POSIX socket 头文件与 fd 假设；Chat 还依赖 epoll/eventfd。需移植 Winsock 2.2、SOCKET RAII、WSAPoll 与可唤醒停止机制。
- W8 HTTP Protocol：固定测试对 `[[nodiscard]]` 返回值的处理不符合 GCC UCRT64 严格告警。
- W8 Router：42/43；CLI smoke 子进程返回码 1，需查明真实路径/资源根目录及 Windows 启动语义。
- W8 HTTP Server 及 Keep-Alive、Connection Guards、Graceful Shutdown、Observability、Operational Load：依赖 POSIX socket/epoll/eventfd/timerfd。需采用 Winsock + WSAPoll/原生线程同步与定时器，保留连接配额、截止时间、关闭、日志、背压和并发合同。
- W9 Secure Static Root：依赖 `openat/O_NOFOLLOW/O_DIRECTORY`；需用 Windows 原生句柄、`CreateFileW`、reparse-point 检查及句柄相对路径验证实现等价的防符号链接/目录逃逸边界；FIFO 测试改为 Windows 对应的 reparse-point/设备路径负例，不降低合同含义。

## 阶段与门禁

| 阶段 | 范围 | 必须交付 |
|---|---|---|
| P0 | 25 项原生探针 | 每课配置/编译/测试发现/执行日志；真实失败分类 |
| P1 | W5–W6 | CreateProcessW、受限句柄继承、Job Object、超时回收；W5 31/31、W6 34/34 |
| P2 | W7 | Winsock、SOCKET RAII、部分读写/半关闭/错误处理；WSAPoll + wake socket；32/32、37/37 |
| P3 | W8 | 纯协议/解析/路由、文件资源根、HTTP reactor、连接生命周期、定时器、关闭、背压；11 课逐项达到冻结合同 |
| P4 | W9 | 原生文件句柄与 reparse-point 防护、请求准入/分块解析/模糊测试；5 课逐项达到冻结合同 |
| P5 | 产品集成 | 按任务而非周次控制平台可执行性；CLI/Web/工作区/进度/前置解锁一致；解压后 EXE 完成 25/25、617/617 |

## 当前提交范围

本轮先恢复 W5 的 Windows 子进程参考实现、学员 TODO、真实测试子程序和 CMake 冒烟；修复 `EXPECT_THROW` 中的 nodiscard 编译问题。W6 已有 34/34 原生探针证据。全量探针持续报告 25 课真实结果，不得把参考夹具通过等同于产品覆盖。

## 验收规则

每项新开通任务必须有 Windows 原生 PE、固定合同数全通过、真实学员模板初始状态记录、参考实现修复通过、源码修改导致旧 PASS 失效、前置关系与进度记录、资源/进程退出清理、CLI 和浏览器操作证据。不得通过删除断言、弱化编译告警、跳过测试、mock 网络或改用 WSL2 获得 PASS。

所有阶段在 PR 中完成证据评审后再合并 main；25/25 产品验收后才发布新的 Windows RC。已发布的 Windows RC.1 与 Linux RC.2 均保持不变。
