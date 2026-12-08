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

## 2026-12-07 第二次复核：18/25 参考夹具，Linux 恢复

- PR #110 仍为 Draft，head `86ad89e24b6663c4b84672b7fb94c82cfa273871`、base `3953de823f532b6571280fb6dcc4c54d602f83dc`。CI 检出合成 merge SHA `27abb72a9341d1a6ffac3942fcf7833ab30e31aa`，不代表实际合并主干。
- [原生探针 47667191887](https://github.com/clonetimer/CppAppLab/actions/runs/47667191887)：18/25，514/617，Router 43/43。ZIP artifact 15995525596，实际 SHA-256 `cf6d6290dcfab03170c93959b0ba1d0e5a1ed296a5d962c24dd713e4e13f9a8e`，native25-probe.json 与逐项构建日志一致。W5 两个 Ubuntu job 成功。
- [主 CI 47667191783](https://github.com/clonetimer/CppAppLab/actions/runs/47667191783) 双 Ubuntu GCC/ASan/UBSan/静态检查均成功；[Linux 解压 CLI 47667191766](https://github.com/clonetimer/CppAppLab/actions/runs/47667191766) Ubuntu 22.04 和 24.04 均为 25/25、617/617；[Windows foundation 47667191869](https://github.com/clonetimer/CppAppLab/actions/runs/47667191869) 成功；[Windows portable 47667191770](https://github.com/clonetimer/CppAppLab/actions/runs/47667191770) 实际解压 HTTP 101/101 和浏览器首课验收成功，产品门禁仍为 5/25。
- 7 项未通过：W8 Server/Keep-Alive/Guards/Shutdown/Observability 的共享服务核心已编译，但各 acceptance test 的 `arpa/inet.h` 缺失；Operational Load 的 reference `src/http_load_probe.cpp:3` 同样缺失 POSIX 头；W9 Static Root 的 `openat/O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK` 与 fixture `mkfifo` 仍阻断。没有将 diagnostic workflow success 视为课程通过。
- 本次候选：W8 五个固定 acceptance fixture 使用实际 Winsock loopback 客户端、SOCKET 全宽、4000ms 接收超时、WSAGetLastError、SD_SEND、SO_LINGER；Linux 仍使用原 POSIX socket 调用和原超时。保留全部 TEST 名称及业务断言。旧 worker completion 测试 Windows 分支用实际 socket reservation 代替 /dev/null，仍验证 RST 后替换连接收到正确响应；Windows 的服务端 SOCKET 数值是否恰好复用不由内核保证，须进一步核验 generation-ID 覆盖，不宣称已等价验收。新变更等待 CI，未提升统计。


## 2026-12-07 第三次复核：21/25 参考夹具，575/617

- PR #110 Draft；head `9a8deeb27bc12b27165123b5cfd7a1b81e890400`，main/base `3953de823f532b6571280fb6dcc4c54d602f83dc` 与冻结 SHA identical。
- [探针 47673101420](https://github.com/clonetimer/CppAppLab/actions/runs/47673101420) 实际下载 [artifact 15997782054](https://github.com/clonetimer/CppAppLab/actions/runs/47673101420/artifacts/15997782054)，SHA-256 `509fe8df0e07e3eccb3272c45e98d5707121e398289c2c6aa16a7327cf51a2ae` 与记录相符；JSON source_commit 为合成检出 `0bdb7259e0975e8bd616274b241a76891676be59`。21/25、575/617；Guards 9/9、Shutdown 5/5、Observability 8/8 新通过。
- [主 CI 47673101465](https://github.com/clonetimer/CppAppLab/actions/runs/47673101465) 双 Ubuntu GCC/ASan/UBSan、格式/clang-tidy 和浏览器成功；[Linux 解压 47673101416](https://github.com/clonetimer/CppAppLab/actions/runs/47673101416) 双平台各 25/25、617/617；[Windows foundation 47673101402](https://github.com/clonetimer/CppAppLab/actions/runs/47673101402) 和 [Windows portable 47673101447](https://github.com/clonetimer/CppAppLab/actions/runs/47673101447) 成功。产品门禁仍为 5/25。
- Server 32/34：Returns400ForIncompleteRequestAtEof (fixture line 319) 缺 HTTP 400；CompletesRequestWhenPeerHalfClosesWrite (327–328) 缺 HTTP 200、body 为空；Keep-Alive 7/8：HalfClosedClientDrainsCompleteBufferedPipelineThenCloses 抛 "connection closed before a complete HTTP response"。Windows run_loop 无条件 POLLHUP 关闭与半关闭语义冲突。候选修复保留硬错误关闭、EOF pipeline drain 与 close-after-write；快照捕获 generation token 防止 SOCKET 复用时误分派。已知 EOF 且无待发送数据时依靠 worker wake，避免重复 EOF。未改 Linux 实现及断言；待 CI，尚不能计 PASS。Windows socket 数值复用测试等价性仍未证明。
- Operational Load 0/5：http_load_probe.cpp:3:10 fatal error: arpa/inet.h: No such file or directory。W9 Static Root 0/34：static_file_handler.cpp:139:31 ::openat 未声明；140/144/197 O_CLOEXEC/O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK；fixture 262:17 ::mkfifo 未声明。保持正式合同，后续移植。
- Windows 仍仅 5/25 产品覆盖；禁止合并、发布或更改 Linux RC.2。

### W8 Operational Load 候选移植（尚未验收）

- Reference load probe 使用 Winsock 2.2 生命周期 RAII、SOCKET 全宽、WSASocketW 非继承句柄、ioctlsocket(FIONBIO)、WSAPoll、SO_ERROR、原生 send/recv 错误码，保持每客户并发/持久连接、原超时、指标汇总及请求失败计数。
- 原 Linux socket/poll 非阻塞机制保持；Windows fixture 的无监听端口负测试持有独立 Winsock runtime 与真实 loopback socket。CMake 仅 Windows 加 ws2_32；原 5 项测试名称和断言不改，不计入 PASS，需双平台 CI。

## 2026-12-07 第四次复核：24/25 参考夹具，583/617

- PR #110 Draft，head `d2184adc47134dedef38a52ef3389663a508b627`，main/base `3953de823f532b6571280fb6dcc4c54d602f83dc`（compare identical）。
- [探针 47675675158](https://github.com/clonetimer/CppAppLab/actions/runs/47675675158) 实际下载 [artifact 15998643977](https://github.com/clonetimer/CppAppLab/actions/runs/47675675158/artifacts/15998643977)，SHA-256 `f54224312fb201688ee0f3752c6d5daf84084e1a9a15493eb28e323943669736` 与 GitHub digest 一致；JSON source_commit `37763de652eab5023f1d29529690542d24fb568f` 为 PR 合成检出。24/25、583/617；Server 34/34、Keep-Alive 8/8、Operational Load 5/5 新通过。双 Ubuntu W5 job 成功。
- [主 CI 47675675185](https://github.com/clonetimer/CppAppLab/actions/runs/47675675185)、[Linux 解压 47675675159](https://github.com/clonetimer/CppAppLab/actions/runs/47675675159) 双平台 25/25、617/617、[Foundation 47675675143](https://github.com/clonetimer/CppAppLab/actions/runs/47675675143)、[Portable 47675675152](https://github.com/clonetimer/CppAppLab/actions/runs/47675675152) 均成功。Windows 产品门禁仍 5/25。
- 唯一剩余参考夹具 W9 Static Root 0/34，build.log 中 static_file_handler.cpp:139/143/197 的 openat/O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK/O_CLOEXEC 与 fixture:262 的 mkfifo 不可用。
- 候选实现：CreateFileW 持有原始根 HANDLE（FILE_SHARE_DELETE、OPEN_REPARSE_POINT），NtCreateFile RootDirectory 单组件相对打开，拒绝重解析点、ADS/分隔符、非磁盘/非普通文件；不采用路径重建或 canonical 前缀检查。UTF-8 转 UTF-16，ReadFile 按原始字节数及增长检查限额。Linux 原实现保留。
- Windows NPFS 命名管道无法像 POSIX FIFO 一样直接创建为 NTFS 子项；保留原 Linux mkfifo 测试，Windows 同一正式合同使用真实命名管道根拒绝、DOS 设备名和管道路径拒绝、非普通磁盘子项拒绝。重命名合同增加旧路径被替换目录的验证。此平台映射及 Windows symlink 创建权限须实际 CI 验证，不提前计 PASS。Windows stale worker SOCKET 数值复用合同等价性仍未完全证明。
- 候选尚未经 Windows 编译/运行验证；禁止合并 main、发布或更改 Linux RC.2。微软 API 参考：https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntcreatefile 和 https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew 。


## 2026-12-07 第五次复核：24/25，614/617

- PR #110 Draft，实际验收 head `084990a3114ee8462f997db3947c802e3479d998`，base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`；main 单独读取确认冻结。
- [探针 47684523087](https://github.com/clonetimer/CppAppLab/actions/runs/47684523087) 下载 [artifact 16002945767](https://github.com/clonetimer/CppAppLab/actions/runs/47684523087/artifacts/16002945767)，本地 ZIP SHA-256 `e2b8023f5f6d030310fe87c15ffcdc35a6d8d08531d4c3d2b6ada3b7dd12f5ce` 与 GitHub digest 一致。W9 Static Root 已编译并发现 34 项，执行 31/34；其余 24 项完整通过，614/617。重命名、根句柄共享、命名管道/设备及其他合同通过。
- 真实失败日志 w9.static-root/execute.log：21 RejectsFinalComponentSymlink、22 RejectsIntermediateDirectorySymlink、28 RejectsSymlinkAsDocumentRoot 均在创建测试符号链接时抛出 filesystem error: cannot create [directory] symlink: Function not implemented；未执行到安全响应断言。不是已证明的生产逻辑失败，也不是安全合同 PASS。
- [主 CI 47684523152](https://github.com/clonetimer/CppAppLab/actions/runs/47684523152) 所有实际执行 jobs 成功（Ubuntu 22.04 source-build compatibility 条件跳过）；[Linux 解压 47684523089](https://github.com/clonetimer/CppAppLab/actions/runs/47684523089) 两个真实 job 日志均为 25/25 reference PASS、1 starter PASS、24 starter FAIL、617/617；探针双 Ubuntu W5、[Foundation 47684523158](https://github.com/clonetimer/CppAppLab/actions/runs/47684523158) 成功；[Portable 47684523081](https://github.com/clonetimer/CppAppLab/actions/runs/47684523081) bundled/external GCC16 实际解压 HTTP 各 101/101，产品门禁仍 5/25。
- 候选修复 `c1768d466c98e5f497a1e160cda69fa26c8840b1` 仅修改 fixture：Windows 直接调用 CreateSymbolicLinkW，检查真实 IO_REPARSE_TAG_SYMLINK 与文件/目录类型；仅 ERROR_INVALID_PARAMETER 时去掉可选非特权标志重试，其他错误明确失败，不跳过、不用普通目录或 mock 替代。Linux 保留原 std::filesystem 两种创建方法。全部 34 个 TEST 与原响应/异常断言保留。待 Windows CI 验证原生 API 和 Runner 权限，暂不计 PASS。
- 下一门禁：W9 34/34，Windows 全 617/617 与双 Ubuntu 回归；仍需核查 W8 stale worker generation 等价性与 Windows FIFO 平台映射，再开展真实解压 EXE 全课程产品集成。禁止合并 main、发布或修改 RC.2。


## 2026-12-07 第六次复核：原生参考夹具 25/25、617/617

- PR #110 Draft；head `de3e9be6bc60040bb5089542464c86e1cc395199`；base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`；独立读取 main 未变更。
- [原生探针 47687232073](https://github.com/clonetimer/CppAppLab/actions/runs/47687232073) 实际下载 [artifact 16004025985](https://github.com/clonetimer/CppAppLab/actions/runs/47687232073/artifacts/16004025985)，ZIP SHA-256 `cf94e9b8d42fd22188bb8ac73501b5a180d328178412520d4c149823815fcc80` 与 GitHub digest 一致。JSON source_commit `754ae9989260825d7710280c1812d845d0a7d553` 为合成检出。JSON 与逐项日志均为 25/25、617/617；W9 Static Root 34/34，双 Ubuntu W5 jobs 成功。
- [主 CI 47687232023](https://github.com/clonetimer/CppAppLab/actions/runs/47687232023) 所有执行 jobs 成功（Ubuntu 22.04 source-build compatibility 条件跳过）；[Linux 解压 47687232016](https://github.com/clonetimer/CppAppLab/actions/runs/47687232016) 两平台实际日志各 25/25、617/617、1 starter PASS、24 starter FAIL；[Foundation 47687232120](https://github.com/clonetimer/CppAppLab/actions/runs/47687232120) 成功；[Portable 47687232025](https://github.com/clonetimer/CppAppLab/actions/runs/47687232025) bundled/external 各101/101，仍仅5/25产品覆盖。
- 进入 P5。候选采用明确的进程级诊断开关 `CPPAPPLAB_NATIVE_R1_W5_CANDIDATE=1`，只允许 W5 的 CLI 与 Web 候选执行；默认门禁、包 manifest、原5课测试、source exchange 和 Linux 路径保持不变。PR #110 bundled ZIP 验收额外执行 W5 初始失败、真实参考源码31/31、CLI/Web、工作区、前置解锁、重启恢复及 STALE 后重验；最后关闭诊断开关并检查默认5课门禁。外部工具链 W5 与浏览器专项验收尚未完成。候选未通过 CI 前不计产品 PASS。
- Windows stale worker SOCKET 数值复用测试的严格等价性及 W9 FIFO 平台映射仍须专项评审；原生夹具 617/617 不等于最终产品或语义等价性批准。禁止合并、发布或修改 Linux RC.2。

## 2026-12-07 第七次复核：P5 W5 bundled 候选通过，继续 W6 与双工具链

- PR #110 Draft，head `df9fe1c55b87e38327efb73cdeb935f3b571e593`，base 与独立读取 main 均为 `3953de823f532b6571280fb6dcc4c54d602f83dc`。未改 main/RC.2。
- [探针 47698284150](https://github.com/clonetimer/CppAppLab/actions/runs/47698284150) 实际下载 [artifact 16008052251](https://github.com/clonetimer/CppAppLab/actions/runs/47698284150/artifacts/16008052251)，ZIP SHA-256 `ecbcde5ec93d9ad33d08d48f6dd239404e959b9009d9dd7eb6c3ff5e1bd6a986` 与 GitHub digest 一致；JSON source_commit `2542f0247746790799b0a5499cd5699881ee4de3`（PR 合成检出），25/25、617/617。双 Ubuntu W5 jobs 成功。
- [Portable 47698284103](https://github.com/clonetimer/CppAppLab/actions/runs/47698284103) 实际 job 146236196351 日志：`[PASS] R1 opt-in W5 extracted EXE/Web/CLI candidate: 31/31; starter FAIL, restart/resume/stale, default gate restored.` 此证据仅 bundled ZIP；external ZIP 与原浏览器测试仍为默认 5 课，不能提升正式产品门禁。
- [Linux 47698284049](https://github.com/clonetimer/CppAppLab/actions/runs/47698284049) 两个 job 146236196322、146236196604 实际日志均为 25/25、617/617、1 starter PASS、24 starter FAIL。[主 CI 47698284100](https://github.com/clonetimer/CppAppLab/actions/runs/47698284100) 执行 jobs 成功（Ubuntu 22.04 source-build compatibility 条件跳过；全仓格式手工检查条件跳过）；[Foundation 47698284050](https://github.com/clonetimer/CppAppLab/actions/runs/47698284050) 成功。
- 本次候选修改：保留 W5 开关，新 W6 开关须与 W5 同时启用，默认仍 5/25；bundled/external 两种 ZIP CI 均在 PR #110 中执行 W5、W6 候选。W6 真实 Starter FAIL 与 TODO 日志、Reference 34/34、应用构建/运行、CLI/Web、工作区、解锁、重启恢复、STALE 重验，最后恢复默认门禁。未降低固定合同数量或编译要求。
- W5 既有应用运行入口固定使用 /bin/echo；Windows 候选改为 GetSystemDirectoryW 获取系统 cmd.exe 的绝对路径并执行固定 echo 文本（不使用用户命令、PATH 或 COMSPEC；Linux 分支未改）。增加真实 Web app-build/app-run 验收。该路径与 W6 候选尚待 CI 验证；浏览器 DOM W5/W6 专项、Windows 教学说明适配、W8 generation 及 W9 FIFO 等价性仍待完成。禁止提前开放默认门禁、合并、发布或改 RC.2。

## 2026-12-07 第八次复核：P5 W5 应用演示阻断，原生夹具保持 617/617

- PR #110 Draft；检查 head `5ad85d72635dc31b03d5ae0e25914f2fe60825ce`，base/main 均为 `3953de823f532b6571280fb6dcc4c54d602f83dc`。独立读取 main 确认冻结。
- [探针 47705494340](https://github.com/clonetimer/CppAppLab/actions/runs/47705494340) 下载 [artifact 16011048933](https://github.com/clonetimer/CppAppLab/actions/runs/47705494340/artifacts/16011048933)，本地 ZIP SHA-256 `29db43f570f65aa6c92c014dd8f9fe04a3585d0f27b9f8177813582c1fce7d48` 与 GitHub digest 一致；JSON source_commit `4797d9e4b31221ae5d7b992b835374c2511bd82d` 为 PR 合成检出，25/25、617/617。探针双 Ubuntu W5 jobs 成功。
- [Linux 47705494399](https://github.com/clonetimer/CppAppLab/actions/runs/47705494399) 两实际 job 146258973079、146258973318 日志均为 25/25 reference PASS、1 starter PASS、24 starter FAIL、617/617。[主 CI 47705494322](https://github.com/clonetimer/CppAppLab/actions/runs/47705494322) 执行 jobs 成功，Ubuntu 22.04 source-build compatibility 条件跳过；[Foundation 47705494330](https://github.com/clonetimer/CppAppLab/actions/runs/47705494330) 成功。
- [Portable 47705494341/job 146258972447](https://github.com/clonetimer/CppAppLab/actions/runs/47705494341/job/146258972447) 失败于 bundled 解压 W5 Web app-run，exit_code=1，日志为 `'"echo CppAppLab W5 fixed process demo' is not recognized as an internal or external command`；这是 cmd.exe /c 对 CRT 引号的二次解析，与参考 run_process 的合法逐参数引用策略不兼容。W5 初始 Starter FAIL 是预期结果；本轮未完成 W5 新版产品流程、W6 及 external ZIP，不计新 PASS。source exchange 后续 job 跳过。
- 修复提交 `9ac9669dcad90f9078cf80a7834e42f064da4db8`：Windows W5 固定演示改为 GetSystemDirectoryW 定位原生 sort.exe，传入相对路径 w5-demo.txt，由真实学员进程运行并捕获标准输出；在受控 runtime 目录创建单行 CRLF 输入，已有文件须为非符号链接普通文件且内容一致，否则拒绝，不覆盖修改过的文件。避免 cmd.exe、PATH、COMSPEC 与用户 shell 文本；不要求学员修改合法的 CRT 参数引用，不改 Linux /bin/echo 或 31 项正式合同。保留原 Web app-run 固定文本及非证据断言，待新 CI 实证。
- 正式产品门禁 5/25。上一版 W5 bundled 候选 31/31 证据仍有历史效力，但最新候选回归未通过。W6 与 W7 产品接入先等待 W5/W6 双工具链复验；浏览器专项、教学文档及 W8 generation/W9 FIFO 合同等价性仍待核查。禁止合并 main、发布或修改 RC.2。


## 2026-12-07 第九次复核：W5/W6 双工具链候选通过，W7 Echo 分阶段集成

- PR #110 Draft，验收 head `8139221a1c78e904a4e5cff7fbf101027d9bfef2`，base 与单独读取 main 均为冻结 SHA `3953de823f532b6571280fb6dcc4c54d602f83dc`。
- [探针 47710585754](https://github.com/clonetimer/CppAppLab/actions/runs/47710585754) 实际下载 [artifact 16013003028](https://github.com/clonetimer/CppAppLab/actions/runs/47710585754/artifacts/16013003028)，ZIP SHA-256 `3fbc1a121853e0d9cbc105c3c57772d0b80cf9d8748e3155b8b35c1cc99a8436` 与 GitHub digest 一致；JSON source_commit `8f3b1b5754a05e7312a13b222728a9acaf3c902a`（PR 合成检出），25/25、617/617。
- [Portable 47710585770/job 146275111095](https://github.com/clonetimer/CppAppLab/actions/runs/47710585770/job/146275111095) 实际日志：bundled/external GCC16 两种解压候选各 W5 31/31、W6 34/34，Starter FAIL、真实应用演示、CLI/Web API、restart/resume/stale、default gate restored。加原五课为候选 7/25、166/617；正式门禁仍 5/25。两项 Windows 源码交换至 Linux job 成功。浏览器实证仅 W1，不计 W5/W6 DOM 验收。
- 最新 head [Linux 双平台 47710585708](https://github.com/clonetimer/CppAppLab/actions/runs/47710585708)、[主 CI 47710585709](https://github.com/clonetimer/CppAppLab/actions/runs/47710585709)、[Foundation 47710585752](https://github.com/clonetimer/CppAppLab/actions/runs/47710585752) workflow success；早先修复提交的部分 jobs 被取消，不计 PASS。Linux 解压 job 146276184894 真实日志确认 W7 Echo 是唯一设计为 Starter PASS 的引导课（32/32），Chat Starter FAIL、Reference 37/37；保持该语义，不制造虚假失败。
- W7 Echo 候选：新增三级显式诊断开关，仅在 W5/W6 同时开启时允许该课 CLI/Web 检查。两种解压候选测试 Starter/Reference 各 32/32、前置解锁、工作区、CLI/Web check、app-build、真实 learner EXE loopback、重启恢复及 STALE 后重验。Windows app-build 加 ws2_32；参考 main 仅 Windows 刷新 readiness 行。测试 harness 持有固定真实 learner server 进程，有截止时间和清理，不使用 mock；不将此当作 Web persistent service 验收。
- 阻断：现有 Web start_service 使用 POSIX start_new_session、killpg 及无 .exe 文件名，尚未移植 Windows 进程树生命周期；候选暂隐藏 service_profile，Windows service/start 明确 409，禁止启动未监管的 learner 服务。后续须使用原生 Job Object 生命周期、真实 Web echo/chat 服务交互和退出清理，另行验证浏览器。W7 Chat 尚未开启候选，W8/W9 等价性仍待核查。新候选未经 CI，不增加计数；不修改 Linux 包发布流程或 RC.2，不合并。

### P5 R1 — 2026-12-07 W7 Echo 原生服务监管候选

- PR #110 head `61f5e96a1ba31892b44730031f6a266fb4e13500`，base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`，Draft/open。原生探针 [47717519134](https://github.com/clonetimer/CppAppLab/actions/runs/47717519134) job 146297192572 与下载 artifact 16015627612：SHA-256 `d3087ca572ad94443b27d907c5b97b23de575247a43d163305b9ca8d48c808ff`；JSON source_commit 为 PR 合成 merge commit `22a18b2411c970e99f032d24e755b034b29f6295`，reference_fixture_only，25/25、617/617。Linux W5 回归双平台通过。
- [Portable 47717519093](https://github.com/clonetimer/CppAppLab/actions/runs/47717519093/job/146297192787) 实际日志分别记录 bundled/external GCC16 W5 31/31、W6 34/34、W7 Echo starter/reference 32/32，真实 CLI loopback、restart/resume/stale；明确 `persistent Web service excluded`。两种候选均为 8/25、198/617（有限范围），不是全产品验收；默认门禁 5/25。原浏览器仅 W1；Linux [47717519116](https://github.com/clonetimer/CppAppLab/actions/runs/47717519116) 双平台解压 617/617；[47717519144](https://github.com/clonetimer/CppAppLab/actions/runs/47717519144) 实际执行全部成功，Ubuntu 22.04 source-build compatibility 条件跳过；Foundation [47717519158](https://github.com/clonetimer/CppAppLab/actions/runs/47717519158) 成功。
- 新候选：Windows Echo service/start 仅在已存在的诊断课程门禁下开放。真实 learner_app.exe 由隔离的打包 CPython bootstrap 等待单字节启动许可；用原始 Popen CreateProcess handle 加入非继承 KILL_ON_JOB_CLOSE Job Object 后方可启动 learner，失败无非监管回退。Job 查询 ActiveProcesses 及真实 wrapper 退出后才确认停止。保留 Echo 一次连接语义与原 CLI loopback；新增真实 Web API 启动、重复启动、Echo、停止等待服务及杀死根 EXE 后端口退出检查。Linux 原 POSIX 启动/停止保留。
- 新实现未在 Windows runner 验证；嵌套 Job 分配、打包 CPython `Popen._handle` 兼容性、Unicode 路径、关闭时序须由新 CI 验证。未启动 Chat 产品接入；W5–W7 专项浏览器、W8 generation-ID、W9 FIFO 等价性仍未完成。不变更 main、Linux 包发布或 RC.2，不解除默认门禁，不合并或发布。

### P5 R1 — 2026-12-07 W7 Echo 生命周期证据阻断与强化

- PR #110 Draft/open，验收 head `555a920f2e9fda3b9c7ed971f20a7a82690dc510`，base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`，独立读取 main 一致。历史指定 47662859887 双 Ubuntu W5 与 native probe job 成功；47662859889 foundation 成功；47662859881 两个格式 job cancelled、source-build compatibility skipped，不计 PASS。
- [原生探针 47721264638](https://github.com/clonetimer/CppAppLab/actions/runs/47721264638) 下载 [artifact 16017069694](https://github.com/clonetimer/CppAppLab/actions/runs/47721264638/artifacts/16017069694)，ZIP SHA-256 `d476fbafca0accb533ea3054c91a03afc825418d55673957181c93ca339b740f` 与登记一致，ZIP 校验通过；JSON source_commit `f0c6e15f5d659b4e2a40daaf0642c2b513f52aac`（PR 合成检出），reference_fixture_only 25/25、617/617；native probe job 146309222075 全 25 项 PASS。双 Ubuntu W5 实际日志各31/31。
- [Linux 解压 47721264648](https://github.com/clonetimer/CppAppLab/actions/runs/47721264648) jobs 146309221851/146309222094 实际日志各25/25、617/617、1 starter PASS、24 starter FAIL；[Foundation 47721264604](https://github.com/clonetimer/CppAppLab/actions/runs/47721264604)、[主 CI 47721264623](https://github.com/clonetimer/CppAppLab/actions/runs/47721264623) 执行 jobs 成功；Ubuntu 22.04 source-build compatibility 条件跳过。
- [Portable 47721264694/job 146309222225](https://github.com/clonetimer/CppAppLab/actions/runs/47721264694/job/146309222225) 失败：W7 Echo service/start 两次、echo、stop HTTP 200，STOPPED 断言通过；test_windows_native_package.py:715 调用 :697 socket.create_connection(timeout=0.5) 抛出 TimeoutError: timed out（2026-12-07T00:22:49Z）。这是端口清理证据不足，不证明 learner 存活或已退出；后续等待服务停止、根 EXE 退出、完整候选流程及源码交换未完成。保持历史有限候选 8/25、198/617，不计新覆盖；默认门禁 5/25。
- 候选修改 `a595e5185de2334cb81f9fa6903761d286d54d97` 仅强化 Windows 解压测试：使用真实 GetExtendedTcpTable IPv4 LISTEN owner PID，启动时验证实际 learner_app.exe 路径并持有原始进程 HANDLE；三个清理场景分别要求原进程退出、实际 LISTEN 表无该端口、真实连接不能成功、探测后再次核查内核表与进程退出状态。拒绝连接仍有效；若 connect timeout，只有额外的独立内核/进程证据都成立才允许，不把 timeout 本身视作清理成功；成功连接立即失败，不重试。保留前置、Starter/Reference、Echo、重复启动、停止、根 EXE kill、重启/STALE 原断言，未改任何正式合同或 -Werror。Windows API 参考：https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable 。
- 目前没有证据足以修改 Job 生产逻辑；先验证更强的清理证据，若进程仍存活或端口仍监听则继续修复生产逻辑。新测试尚未经 Windows CI 验证；未开启 Chat，不修改 Linux 包/RC.2、不合并、不发布。浏览器专项、W8 generation-ID 与 W9 FIFO 映射仍未核查完毕。


### P5 R1 — 2026-12-07 W7 Echo 生命周期双工具链通过，Chat 候选集成

- PR #110 Draft/open，验收 head `729d032d9224e57d48a4b1822ffd2bd043f86ab5`，base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`；合成检出 `0292f8c64b246b4258ce549d210d465873163dea`。
- [原生探针 47725245935](https://github.com/clonetimer/CppAppLab/actions/runs/47725245935) 下载 [artifact 16019268892](https://github.com/clonetimer/CppAppLab/actions/runs/47725245935/artifacts/16019268892)，ZIP 完整性通过，SHA-256 `dfbfbf464c6f2ba717f5bdb2090c05c12ff35192457768c4ca6d248646d3897c` 与登记一致；JSON 25/25、617/617 reference_fixture_only。Ubuntu W5 双平台回归 job success。
- [Portable 47725246039/job 146321927086](https://github.com/clonetimer/CppAppLab/actions/runs/47725246039/job/146321927086) 日志分别记录 bundled/external GCC16 W7 Echo starter/reference 32/32；real learner CLI loopback; Web Job start/echo/stop/root exit; restart/resume/stale，W5 31/31、W6 34/34 同时通过；两项 source exchange jobs success。候选 8/25、198/617，新增生命周期证据通过，正式门禁仍 5/25，实际浏览器仅 W1。 [Linux 47725245988](https://github.com/clonetimer/CppAppLab/actions/runs/47725245988) 双平台解压 jobs success；[Foundation 47725245978](https://github.com/clonetimer/CppAppLab/actions/runs/47725245978)、[主 CI 47725246004](https://github.com/clonetimer/CppAppLab/actions/runs/47725246004) 成功，source-build compatibility 条件跳过。CI 中 RC.1 名称的资产准备仅为 artifact，不是发布；不修改 RC.2。
- Chat 新增第四级显式诊断开关，必须同时开启 W5/W6/Echo；仅两种 PR #110 解压候选开启。复用原生 Job supervisor、真实 learner EXE，Windows app-build 链接 ws2_32、参考 main 刷新 readiness 行，补充 learner WSAPoll/wake socket TODO 提示，不替换正式 37 项合同。测试要求 Starter FAIL、Reference 37/37、CLI/Web check、前置解锁、真实工作区、两客户端双向消息与断开、重复服务启动、连接存活时 stop/root exit、原进程 HANDLE 与内核监听表清理、重启恢复及 STALE 重验。尚未经 Windows CI，不增加计数。专项浏览器、W8 generation-ID、W9 FIFO 等价性仍待核查。禁止合并、发布或变更 Linux 包/RC.2。


### P5 R1 — 2026-12-07 W8 基础四课 bundled 初步通过，重启门禁测试修复

- PR #110 Draft/open，核验 head `c54448aba4e3e0a2a0679787bfee312aa903df85`，base 与独立读取 main 均为冻结 SHA `3953de823f532b6571280fb6dcc4c54d602f83dc`。
- [原生探针 47740468072](https://github.com/clonetimer/CppAppLab/actions/runs/47740468072) 实际下载 [artifact 16024944966](https://github.com/clonetimer/CppAppLab/actions/runs/47740468072/artifacts/16024944966)，ZIP 完整性检查通过，SHA-256 `87adb91463286b15e6bf7c4dc51247ea5d19ee60999e222a525541717ae4edb3` 与 GitHub digest 一致；JSON source_commit `321ca622c2cdc27e774181a5f2631e6f691a545f`（PR 合成检出）、reference_fixture_only 25/25、617/617；native job 146370246892 全25项 PASS，双 Ubuntu W5 jobs success。
- [Linux 47740467884](https://github.com/clonetimer/CppAppLab/actions/runs/47740467884) jobs 146371517894/146371517993 实际日志均为25/25、617/617、1 starter PASS、24 starter FAIL；[Foundation 47740468046](https://github.com/clonetimer/CppAppLab/actions/runs/47740468046)、[主 CI 47740467911](https://github.com/clonetimer/CppAppLab/actions/runs/47740467911) 完成成功，Ubuntu 22.04 source-build compatibility 条件跳过。
- [Portable 47740468002/job 146370280605](https://github.com/clonetimer/CppAppLab/actions/runs/47740468002/job/146370280605) bundled 实际日志 W8 protocol 33/33、parser 39/39、static-files 31/31、router 43/43，各 Starter FAIL、Reference PASS、CLI/Web check、app-build、evidence、prerequisite progression；合计146项部分证据。03:22:59Z 失败于 test_windows_native_package.py:963 调用 start(log)，:350 native_course_count 断言失败：W8 与四个先决候选开关仍启用，此次重启应要求13而非默认5。此失败不证明产品持久化错误，也不证明重启通过；external ZIP 与后续 source exchange 未执行。不把 bundled 部分146项计为完整候选通过，保留历史双工具链9/25、235/617，正式默认5/25。
- 修复提交 `e49b8287315cc67eaeca837c2f20b37066e45a58` 仅改解压测试：候选重启显式期望13，health 失败包含实际值；四项合同数硬编码冻结33/39/31/43并核对 catalog；新增四课 resume/workspace、Router 修改源码 STALE 与43/43重验、后续 HTTP server/W9 仍锁定，以及全部开关删除后原生5课门禁和四项 W8 锁定断言。未修改生产门禁、617项正式合同或 Linux 包。新代码待真实 Windows CI 验证。
- 当前 W8 bundled 有阶段证据，完整双工具链复验、专项浏览器、W8 generation-ID 与 W9 FIFO 等价性仍未完成；禁止合并、发布或修改 RC.2。下一步先收口 W8 foundation，再接入 HTTP server/扩展，避免并行覆盖远端进展。


### P5 R1 — 2026-12-07 W8 全11课双工具链候选通过，W9 候选接入

- Head `7e44bc3535bcb0d278227f4f80f2a2790ba98e3a`，[Portable 47773837216/job 146476374314](https://github.com/clonetimer/CppAppLab/actions/runs/47773837216/job/146476374314) 实际日志确认 bundled 与 external 各 W8 229/229、Operational Load 5/5，全部11项重启/恢复、Router STALE 重验、默认门禁恢复；累计候选20/25、464/617。Windows HTTP Server 仅有服务 start/stop 与固定夹具证据，仍需真实 HTTP 请求及独立生命周期、W5–W9 专项浏览器、generation-ID/FIFO 等价性核查。浏览器原有测试成功不代表全部新课程专项验收。
- [Probe 47773837130 artifact 16038404495](https://github.com/clonetimer/CppAppLab/actions/runs/47773837130/artifacts/16038404495) 实际下载 ZIP，完整性通过，SHA-256 `5289635a2033eae7953d680b592865e28666a9189b120684484688b4015b892f` 与 GitHub digest 一致；JSON 合成检出 `1187bbdf8b19e796b75be8638d02481ac4e23114`，25/25、617/617 reference_fixture_only。双 Ubuntu W5 各31/31；[Linux 47773837136](https://github.com/clonetimer/CppAppLab/actions/runs/47773837136) 实际解压日志各617/617；[Foundation](https://github.com/clonetimer/CppAppLab/actions/runs/47773837123) 与 [CI](https://github.com/clonetimer/CppAppLab/actions/runs/47773837148) 成功，条件跳过的 source-build compatibility/全仓格式检查不计为 PASS。
- W9 独立显式候选开关依赖全部前序开关；双解压 CI 测试新增五课固定35/39/34/24/21合同、Starter FAIL、Reference PASS、CLI/Web、真实工作区、前置解锁、重启/恢复及最后一课 STALE 重验，关闭开关后逐项验证 W8/W9 默认锁定。A4/A5 fixture 按原 CMake 相对路径部署可信 A1 parser、A4 实现和 A4 fixture include，不替代当前 learner 源码。此候选尚待 Windows CI，不能提前计为25/25产品覆盖。正式默认5/25，main/RC.2 不变，不合并或发布。


### P5 R1 — 2026-12-07 双工具链全25课候选通过，HTTP 真实服务补验

- PR #110 Draft/open，核验 head `3da369acd1eb4047e0a776792423a706c7023726`，独立读取 main `3953de823f532b6571280fb6dcc4c54d602f83dc`；PR 合成检出 `de116f99906d174f1faba4cf7f5854921773f092`。
- [Portable 47781606229/job 146501701480](https://github.com/clonetimer/CppAppLab/actions/runs/47781606229/job/146501701480) completed success，实际逐课日志确认 bundled/external 各25/25、617/617：W9 A1–A5 35/39/34/24/21，均 Starter FAIL、Reference PASS、真实 EXE/CLI/Web、evidence/prerequisite progression；五课 restart/resume、fuzzing STALE 重验、默认门禁恢复。W8/W7/W6/W5 及 W1–W4 回归均通过。原浏览器步骤成功仅代表基线浏览器覆盖，不代表 W5–W9 DOM 专项。两项实际 Windows 源码导出至 Linux jobs success。候选 [bundled 16043682491](https://github.com/clonetimer/CppAppLab/actions/runs/47781606229/artifacts/16043682491)、[lean 16043583869](https://github.com/clonetimer/CppAppLab/actions/runs/47781606229/artifacts/16043583869)，非公开发布。
- [Probe 47781606210](https://github.com/clonetimer/CppAppLab/actions/runs/47781606210) 实际下载 artifact 16042154244，ZIP testzip 无坏项、SHA-256 `011df7b89f88d998206f7a4d5b1b4a67532d1618e13b7cb37e15afb528dad7ab` 与 GitHub 登记一致，JSON reference_fixture_only 25/25、617/617；双 Ubuntu W5 日志各31/31。 [Linux 47781606293](https://github.com/clonetimer/CppAppLab/actions/runs/47781606293) jobs 146502785095/146502785425 实际日志各25/25、617/617；Foundation 47781606207 成功，主 CI 47781606254 实际 jobs 成功，source-build compatibility 条件跳过不计 PASS。
- 新提交 `cdbadc99a3f2fd56c339d3ae7c0c8371c246ed16` 只增强 Windows 解压测试：使用实际 learner HTTP 服务 GET /hello、GET /health、POST /echo、HEAD /hello（现有路由只支持 GET，期望405 Allow: GET）、GET /echo 405、缺失文件404；重复启动、原始进程 HANDLE/内核 LISTEN 表清理、服务 stop、根 EXE 退出、重启及 workspace resume。保留原有34项合同和全部617项合同，不修改生产代码。新测试尚未实测，需双工具链 CI。尚待 W5–W9 专项浏览器和 generation-ID/FIFO 等价性收口；不提前解除正式5/25门禁，不合并、不发布、不改 Linux RC.2。


### P5 R1 — 2026-12-07 HTTP 真实服务双工具链补验通过，独立全课程 DOM 候选

- PR #110 Draft/open，核验 head `ed7d3824f1b0f7c41210acc52c12690b4f3f1607`、base 与独立 main `3953de823f532b6571280fb6dcc4c54d602f83dc`。PR 合成检出 `60fb9a34ad74c4201a97c6ba3566c0e663cfbe2e`。
- [Portable 47799402843/job 146561352554](https://github.com/clonetimer/CppAppLab/actions/runs/47799402843/job/146561352554) 实际日志：10:35:38Z bundled、10:49:27Z external 各记录 `W8 actual HTTP GET/POST/HEAD method rejection, 404/405, Job stop/root exit and resume.` 两种工具链全25课候选继续通过；Windows source exchange 两 Ubuntu jobs 成功。原浏览器仅有 W1、calculator unlock、环境区分及源码导出，不代表全课浏览器验收。
- [Probe 47799403057/artifact 16050882558](https://github.com/clonetimer/CppAppLab/actions/runs/47799403057/artifacts/16050882558) 本轮实际下载 ZIP，testzip 无坏项、SHA-256 `93b80188d5b0811efd099d96538e96c3439dd5436e7825713d78fb6480afd29e` 与登记一致；JSON reference_fixture_only、25/25、617/617。双 Ubuntu W5 实际日志各31/31。 [Linux 47799402921](https://github.com/clonetimer/CppAppLab/actions/runs/47799402921) 两 job 146562798453/146562799004 实际日志各25/25、617/617，1 starter PASS、24 starter FAIL；[Foundation 47799403026](https://github.com/clonetimer/CppAppLab/actions/runs/47799403026) 与 [CI 47799402946](https://github.com/clonetimer/CppAppLab/actions/runs/47799402946) 成功，条件跳过全仓格式及 source-build compatibility 不计通过。
- 新提交 `69a2decaf65da1b1aa846c6d52d52024c42b304d`、`441d81845a14243238c1a5609f23f1e51bd6a6bb`：保留原默认5课 DOM 验收，新增 PR #110 专属隔离的第二个全25课候选会话，使用真实解压 lean 根 EXE、新状态目录、六级候选开关；逐课 DOM 打开工作区、真实固定 Check、验证固定合同数、下一课解锁、截图、最终25课 reload 恢复。测试参考输入由真实 save API 提供（不是逐课 DOM 编辑测试，也不注入成绩或 evidence）；原 W1 DOM 编辑验收保持。新候选尚未经 Windows Runner 实测，不能计通过。
- 剩余阻断：全课 DOM 候选实测、W8 generation-ID 与 W9 FIFO 平台等价性、最终默认产品综合验收与用户审批。保持正式5/25，不修改 main、Linux 包或 RC.2，不合并、不发布。


### P5 R1 — 2026-12-07 全课 DOM 首次实测阻断：W1 元数据口径

- PR #110 Draft/open；原 head `51daa0e69832e543812872b8226c06b914d6ca00`，独立 main/base 均为 `3953de823f532b6571280fb6dcc4c54d602f83dc`。PR CI 合成检出 `91f45499ff6b83fe85b569a60e2a1b73bc091d18`。
- [Portable 47812902643/job 146607689169](https://github.com/clonetimer/CppAppLab/actions/runs/47812902643/job/146607689169)：bundled、external 解压候选测试步骤均 success；实际日志确认 W9 五课及 restart/resume、HTTP 真实网络和 Job 清理、默认门禁恢复；原默认5课 DOM 通过。12:11:27Z 独立25课 DOM 在 test_native_web_workbench_browser.cjs:93 首课失败：`AssertionError [ERR_ASSERTION]: w1.hello-world; 0 !== 1`；尚未进入候选实际 Check。lean diagnostics artifact 16059216476；lean 上传、release dry-run、Windows source exchange jobs 因失败跳过，不计 PASS。
- 根因：冻结 tasks.tsv 中 W1 acceptance_kind 为 exact_stdout、expected_test_count 为0（无 gtest fixture），实际输出合同为1/1。提交 `1ae73f22892049535d7df449110cbced27fd4c43` 仅修测试断言：W1 严格校验 exact_stdout、0个 fixture、1项正式合同；其他24课严格校验 cmake_gtest 和冻结数量。保留实际 DOM Check、Acceptance: 1/1、617总数及解锁、截图断言。未修改产品、合同或 Linux 路径。新测试待 CI。
- [Probe 47812902631/artifact 16057310787](https://github.com/clonetimer/CppAppLab/actions/runs/47812902631/artifacts/16057310787) 实际下载 ZIP，完整性通过，SHA-256 `509ead71add271710e6eeb0dfbe7c1dc24cfc0812b93266ab79874cc85c2539c` 与登记一致；JSON reference_fixture_only 25/25、617/617。双 Ubuntu W5 job 146607634553/146607634786 日志各31/31。[Linux 47812902613](https://github.com/clonetimer/CppAppLab/actions/runs/47812902613) 解压 jobs 146609103925/146609104529 各25/25、617/617。Foundation 47812902746 与主 CI 47812902615 success。
- 双工具链 CLI/Web/EXE 25/25 候选证据保留；全课 DOM、W8 generation-ID 与 W9 FIFO 等价性仍未收口。正式默认5/25、Draft，不合并、不发布、不改 Linux RC.2。


### P5 R1 — 2026-12-07 全25课浏览器 DOM 实测通过，恢复工作区修复有效

- PR #110 当前核验 Draft/open，head `3291d694ffa0399a4ea9f286f9854584be3333b4`，base SHA `3953de823f532b6571280fb6dcc4c54d602f83dc`；main 冻结基准未变。
- [Portable 47830073110/job 146666342280](https://github.com/clonetimer/CppAppLab/actions/runs/47830073110/job/146666342280) 实际日志确认 bundled 与 external 两种解压候选均完成25课 CLI/Web/EXE 验收：W5 31/31、W6 34/34、W7 Echo 32/32、Chat 37/37、W8 229/229、W9 153/153；Starter/Reference、课程解锁、工作区、进度恢复、STALE/recheck、HTTP 请求及 Job Object 服务停止/根 EXE 退出清理均有逐课 PASS 记录。浏览器步骤最终明确输出：`PASS: R1 extracted root EXE browser 25/25, 617/617; actual DOM checks, reload and progression. Reference inputs seeded by real save API.` 浏览器执行真实 DOM Check、刷新恢复和课程递进；参考输入通过真实 save API 写入，不注入成绩或 evidence。
- 同一 job 的首次 W8 Starter 负向构建日志出现 `arpa/inet.h` 缺失是 Starter 预期失败；Reference 仍按固定合同通过，不将 Starter 失败误判为产品故障。
- [原生探针 47830073170 artifact 16063149732](https://github.com/clonetimer/CppAppLab/actions/runs/47830073170/artifacts/16063149732) 本轮实际下载 ZIP，`ZipFile.testzip()` 无损坏项；SHA-256 `aa4e98fde95933b58fb9c0ef4da9191ee9968e3eb3b986e28eb8c8ab34082bc2` 与 GitHub artifact digest 一致。JSON source_commit 为 PR 合成检出 `7368b07634729819083775375458bb87a1674751`，scope=`reference_fixture_only`，25/25、617/617，逐项合同数与冻结目录一致。该探针只证明原生参考夹具，不替代产品验收。
- [Windows Portable 47830073110](https://github.com/clonetimer/CppAppLab/actions/runs/47830073110)、[Windows Foundation 47830073046](https://github.com/clonetimer/CppAppLab/actions/runs/47830073046)、[主 CI 47830073196](https://github.com/clonetimer/CppAppLab/actions/runs/47830073196) 与 [Linux learner package 47830073300](https://github.com/clonetimer/CppAppLab/actions/runs/47830073300) 均 completed/success；Portable 两个实际源码导出 jobs（Ubuntu 22.04/24.04）均 success。双 Ubuntu W5 回归 artifacts 16064602940、16063413406 已生成。
- 浏览器失败根因是重载已有工作区后 `#start-button` 隐藏，脚本仍无条件点击。修复提交 `3291d694ffa0399a4ea9f286f9854584be3333b4` 先等待“工作区已就绪”与离线编辑器状态，只有按钮可见时才点击；真实 DOM Check 和后续状态断言仍执行。修复后全25课浏览器验收实测通过。
- 文档已同步记录上述证据。剩余专项：W8 generation-ID 的真实 SOCKET 数值复用/代际隔离等价性、W9 FIFO Windows 有界时间拒绝与 POSIX 语义映射；还需核查全仓格式及 Ubuntu 22.04 source-build compatibility 条件跳过项，跳过不计 PASS。正式产品门禁仍为5/25，PR 维持 Draft；不合并、不发布、不改 main 或 Linux RC.2。


### P5 R1 — 2026-12-07 全25课浏览器通过；generation-ID/FIFO 等价性审计仍有明确缺口

- PR #110 已重新核验 Draft/open，head `74b5ada225ed2b51a948bd556354678cfb4f8693`，base SHA `3953de823f532b6571280fb6dcc4c54d602f83dc`；main 未改变。
- 前一提交 `3291d694ffa0399a4ea9f286f9854584be3333b4` 的 [Windows Portable 47830073110/job 146666342280](https://github.com/clonetimer/CppAppLab/actions/runs/47830073110/job/146666342280) 已实测完成 bundled 与 external 全25课解压 CLI/Web/EXE、617/617合同、课程进度恢复及全25课真实 DOM Check。日志明确：`PASS: R1 extracted root EXE browser 25/25, 617/617; actual DOM checks, reload and progression. Reference inputs seeded by real save API.` 两种工具链 W5 31/31、W6 34/34、W7 Echo 32/32、Chat 37/37、W8 229/229、W9 153/153；HTTP 请求与 Job Object 清理专项均有 PASS。首次浏览器失败为重启后工作区已就绪而 start-button 隐藏，修复后实际浏览器测试通过。
- [Native probe 47830073170/artifact 16063149732](https://github.com/clonetimer/CppAppLab/actions/runs/47830073170/artifacts/16063149732) 实际下载，ZIP 完整性通过，SHA-256 `aa4e98fde95933b58fb9c0ef4da9191ee9968e3eb3b986e28eb8c8ab34082bc2` 与 GitHub digest 一致；JSON source_commit 为 PR 合成检出 `7368b07634729819083775375458bb87a1674751`，scope `reference_fixture_only`，25/25、617/617。Portable 47830073110、Foundation 47830073046、主 CI 47830073196、Linux package 47830073300 completed/success；Ubuntu 22.04/24.04 source exchange jobs success。
- 当前 head `74b5ada225ed2b51a948bd556354678cfb4f8693` 的 CI 已启动：Portable 47839044845、native probe 47839044791、Foundation 47839044955、Linux package 47839044964、主 CI 47839044823，查询时均 in_progress。不得将尚未完成的这轮 CI 计为通过。
- 对 `course/fixtures/w8/http-server/tests/http_server_acceptance_test.cpp` 的源码审计发现，Windows stale-worker 测试在旧连接 RST 后只创建一个 `http_test_socket::Reservation`，随后建立 replacement client；它没有断言新 SOCKET 数值等于已关闭的旧 SOCKET。因此真实 TCP 交互虽通过，但不能据此声称已实测 OS SOCKET 数值复用条件下的 generation-ID 防护。Linux 分支仍以 `open("/dev/null")` 保留旧 fd 的复用测试。该 Windows 测试目前只能证明真实断连、并发 worker completion 与 replacement 连接场景，不是严格的数值复用等价证明。
- 对 `course/fixtures/w9/static-root/tests/secure_static_root_acceptance_test.cpp` 审计发现，Windows 分支用真实 `CreateNamedPipeW` 验证命名管道作为 document root 被拒绝，并用 `NUL/CON`、路径访问及目录项拒绝测试补充；Linux 分支则在根目录中真实 `mkfifo("events")` 并检查请求不阻塞。Windows 分支的 `events` 是普通目录，不是 FIFO；命名管道也不是 NTFS 根目录内的 FIFO 项。因此两平台测试覆盖相近的拒绝目标，但不能声称机制完全等价。需明确记录平台能力差异，并补充 Windows 真实 pipe 的有界连接/读取拒绝断言；不得伪造 FIFO 或放宽 Linux 合同。
- 当前两个技术专项均未达到严格等价证明。建议保持所有正式合同和平台原生测试，不通过“预约一个 SOCKET”宣称数值复用已证明，也不把 NTFS 目录替代物称为 FIFO。可增加确定性内部 generation-token stale-event 单测与真实 Winsock 生命周期测试，但应与 OS 数值复用证据分开报告；若无法可靠构造真实数值复用，应保留为明确平台差异和风险，不伪造通过。
- 正式产品默认门禁仍为5/25，原因是课程候选开关仅用于隔离验收；25/25候选产品与浏览器测试通过不自动变更普通用户默认课程开放策略。是否将正式门禁切换为25/25属于产品发布决策，应在所有专项审计、全仓格式/source-build compatibility 非跳过验证、最终产品包复验后，作为独立发布准备步骤审查。不得在未经审批时修改正式默认门禁。
- 本轮未修改生产代码；同步审计证据和限制。main、Linux 包及 RC.2 未修改，PR 维持 Draft，不合并、不发布。


### P5 R1 — 2026-12-07 最终技术专项推进：FIFO 有界拒绝测试

- PR #110 当前 head a71ef8c628cf76e9103c074df338a718a475a0e8，base SHA 3953de823f532b6571280fb6dcc4c54d602f83dc，仍 Draft/open。
- 前一 head 3291d694ffa0399a4ea9f286f9854584be3333b4 的 [Windows Portable 47830073110/job 146666342280](https://github.com/clonetimer/CppAppLab/actions/runs/47830073110/job/146666342280) 实际日志明确记录双工具链全25课 CLI/Web/EXE 与全课浏览器 DOM：PASS: R1 extracted root EXE browser 25/25, 617/617; actual DOM checks, reload and progression. Reference inputs seeded by real save API. W5 31/31、W6 34/34、W7 Echo 32/32、Chat 37/37、W8 229/229、W9 153/153；HTTP 真实请求及 Job Object stop/root-exit 清理通过。原生探针 artifact 16063149732 的 SHA-256 aa4e98fde95933b58fb9c0ef4da9191ee9968e3eb3b986e28eb8c8ab34082bc2 与 GitHub digest 一致，JSON reference_fixture_only 25/25、617/617。该证据支持前一快照的候选产品通过，不自动代表后续提交。
- 当前 generation-ID 测试源码审计：Windows 使用真实 TCP RST、后台 worker 延迟完成、替换连接以及一个真实 SOCKET reservation；替换连接必须返回自身 Hello 响应而不能收到旧 worker 的 stale 响应。该行为测试支持 token/connection 代际隔离，但 Reservation 没有保证其 SOCKET 数值等于刚关闭的旧 SOCKET，故不宣称已证明 OS 数值复用。服务端 Windows WSAPoll 路径用每轮快照对应的连接 token，并按 live connections 重建 poll registrations；仍应将确定性 stale-token 语义与 OS handle 数值复用两种证据分别报告。
- 当前 W9 FIFO Windows 分支使用真实 CreateNamedPipeW、拒绝 pipe 作为 document root、拒绝 DOS device/pipe 路径，并以普通目录项替代 NTFS 目录内不存在的 POSIX FIFO；Linux 保留真实 mkfifo。提交 a71ef8c628cf76e9103c074df338a718a475a0e8 仅增强 W9 测试：对 pipe document-root 拒绝、NUL/CON/pipe 路径请求及非普通目录项请求增加各自小于2秒的有界耗时断言；保留原 404/拒绝断言和 Linux mkfifo 分支。此项是平台能力映射及有界拒绝证据，不声称 Windows NPFS 与 POSIX FIFO 机制相同。新测试尚待 Windows Runner。
- head 7da8f2607f23fcd19f616bb17074e383e3e063e6 对应 Portable run 47839698117 查询时仍 in_progress；原生探针 47839698057、Foundation 47839697948、Linux package 47839697980、主 CI 47839697999 已 completed/success。此次 W9 有界时间测试提交后产生新 head，必须等待新 head 对应 CI，不能把旧 run 结果算作新测试通过。
- 浏览器恢复修复后的全25课真实 DOM 证据仍为前一快照 47830073110/job 146666342280，明确25/25、617/617。generation-ID 的 OS SOCKET 数值复用严格等价性仍未证明；应保留为已知平台差异，不能伪造数值复用或放宽 Linux 测试。FIFO 新增 Windows 有界拒绝测试待运行。正式门禁仍为5/25；本轮不自动切换默认课程开放范围，需等新 HEAD 的完整回归及最终产品评审。
- main 3953de823f532b6571280fb6dcc4c54d602f83dc、Linux RC.2 与 Linux 包保持不变；PR 继续 Draft，不合并、不发布。


### P5 R1 — 2026-12-07 FIFO 有界时间测试首轮失败及跨平台编译修复

- PR #110 head 在修复前为 e754fc6656312d8b507ddb0ac004112bd089a273，base/main 冻结 SHA 3953de823f532b6571280fb6dcc4c54d602f83dc，Draft/open。
- 实际失败日志：Windows Portable run 47843568551/job 146713364507；Linux package run 47843568655/jobs 146715002070、146715002798；主 CI run 47843568526 jobs 146713507828、146713508748、146713508795、146713508529、146713509507。失败共同根因是新测试使用 2s chrono literal，却未引入 std::chrono_literals，导致 GCC/MinGW 报 `unable to find numeric literal operator 'operator""s'`，W9 Secure Static Root 编译失败，进而使 Linux package 的 W9 0/34、静态文件工作流集成测试失败。不是生产代码或 Linux RC 回归。
- 修复提交 3f062b3644fe5a614396675f344d88ac65c00a52 将三处 2s 改为显式 `std::chrono::seconds(2)`，不依赖字面量命名空间，保留三项独立有界耗时断言及原拒绝行为。新提交待 CI 实测。
- 同轮原生探针 47843568618 与 Windows Foundation 47843569006 success，但不能覆盖 W9 编译失败；Linux 两版本包均因 W9 测试源码编译失败而失败，必须在修复后重新验证双 Ubuntu 22.04/24.04。
- generation-ID 源码审计仍未证明 OS SOCKET 数值真实复用；保留真实 RST/延迟 worker/replacement response 的代际行为合同，并将数值复用等价性列为已知平台差异，不伪造复用。W9 Windows 以真实 NPFS pipe 与 DOS device 拒绝映射 POSIX FIFO 安全目标，三处拒绝路径均增加2秒有界断言；不声称 NPFS 等同 NTFS 内部 FIFO，Linux mkfifo 不变。
- 当前不得切换正式门禁：先等新 HEAD 双工具链全25课、浏览器、native probe、Ubuntu 22.04/24.04、主 CI 及格式/静态分析全部实际通过；再单独提交正式默认课程开放25/25的产品配置变更，并对干净解压包执行切换后完整回归。条件跳过的检查不计 PASS。main、Linux RC.2/包保持冻结；PR 仍 Draft，不合并、不发布。


### P5-F R1 — 2026-12-08 Windows 正式默认课程开放25/25（待切换后 CI 验证）

- 用户已明确同意最后技术专项、完整回归和正式开放门禁切换。本提交组开始执行独立正式门禁切换；不是仅展示层变更。
- Windows CLI `src/learning.cpp::task_executable_here`：默认无诊断环境时返回全部原生课程可执行；旧的逐阶段 W5/W6/W7/W8/W9 环境变量门禁仅在显式 `CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE=1` 时启用，供隔离迁移回归测试使用。
- Windows Web `web/server/cppapplab_web.py::task_executable`：同样默认25课可执行；仅诊断会话启用旧分阶段门禁。Linux 分支保持原有行为。更新 CLI/Web 错误文案，避免向普通 Windows 用户错误提示“仅支持 W1-W4/需要 WSL2”。
- Windows Portable 测试在隔离迁移阶段显式设置 diagnostic gate，继续验证5→6→7→9→20→25逐阶段候选流程；完成后删除所有候选变量及 diagnostic gate，重启真实解压 EXE，断言 health.native_course_count=25、任务目录25项 execution_available 全为 true、无 LINUX/WSL2 REQUIRED 状态，并用默认 CLI 对 W9 Fuzzing 已通过工作区重验21/21及 Web resume。
- 默认 Windows 浏览器验收改为断言进度0/25、无 Linux/WSL2 required 课程、W5 可直接打开真实工作区且 Build/Run/Check 控件可用；保留 WSL handoff 保护和独立全25课真实 DOM Check/解锁/刷新恢复验收。
- 此为正式默认门禁代码切换的候选提交，必须由新 HEAD 的 Windows Portable（bundled + external）、浏览器、Windows 原生探针、双 Ubuntu 22.04/24.04、主 CI、格式/clang-tidy、ASan/UBSan 及完整 EXE 产品测试全部通过后，才可认定正式切换完成。任何条件跳过均不计 PASS。失败则修复后再验，不撤销或降低617项合同。
- 技术专项说明：W8 已有真实 RST/worker/replacement stale-response 代际隔离行为测试，但 OS SOCKET 数值复用不保证，保留为明确平台实现差异；W9 Windows 使用真实 NPFS 命名管道/DOS device 拒绝与2秒有界测试，Linux 保留真实 mkfifo，不能称为底层机制完全相同。相关新增测试仍须由新 HEAD CI 实测。
- main `3953de823f532b6571280fb6dcc4c54d602f83dc`、Linux RC.2 和 Linux 包保持不变；PR #110 保持 Draft，不合并、不发布。默认门禁25/25只有在本提交组全部 CI 成功后才可标记正式切换完成。


### P5-F — 2026-12-08 正式25/25默认门禁复验：诊断测试与普通产品环境隔离修复

- PR #110 在本次修复前 HEAD 37bb22422c52850ffbf68f8e2b446ce9c48d868d，base/main 3953de823f532b6571280fb6dcc4c54d602f83dc。此前 workflow 47996827493 Foundation 失败：旧 NativeLearningWorkflow.LinuxTasksRemainVisibleButCannotRunNatively 仍断言 W5/W9 必须提示 Linux/WSL2；workflow 47996827525 的 Windows launcher syntax job 同样执行了该旧断言。该测试与 Windows 默认25课开放的新产品合同冲突，不代表原生25课实现失败。
- Portable 47996827406 浏览器日志明确：GET /api/v1/tasks/w5.system-lab 返回200，但 POST /api/v1/tasks/w5.system-lab/start 返回409（预期200）。实际原因是测试没有明确隔离 staged diagnostic gate，普通浏览器进程与候选诊断进程边界不够明确。
- 提交 6343c5a4d2cbcc40d95a7b44f15f890c99508a38 将 Foundation 旧测试替换为 NativeWindowsCoursesAreAvailableByDefault：Windows CLI list 必须列出 W5/W9 且不显示 Linux/WSL2 required；真实 start W5 必须成功创建 workspace；不预置 evidence/progress。
- 提交 bdeed93e3da542a64b64664b861b3c96fb35f84f 在 Windows Portable 独立 Chromium 步骤显式删除所有 CPPAPPLAB_NATIVE_R1_* 环境变量，并在启动浏览器前断言没有诊断变量泄漏。候选迁移测试自身仍在隔离 Python 子进程环境中设置 CPPAPPLAB_NATIVE_R1_DIAGNOSTIC_GATE=1，阶段性5→25测试结束后删除该变量并启动默认25课 EXE 验证 health/native_course_count、任务目录 execution_available、W9 21/21与 resume。
- 正式产品逻辑：src/learning.cpp 与 web/server/cppapplab_web.py 默认开放 Windows 25课；只有显式诊断门禁才启用旧 staged gate。Linux 分支未改。普通启动不需要任何候选变量。
- 上一轮 HEAD 37bb224 的原生探针与双 Ubuntu W5 回归通过；Windows Foundation/Portable/主 CI 因旧门禁断言和浏览器 409 失败。修复后 HEAD bdeed93f 尚未返回新 CI 运行记录，不将旧绿色结果冒充新提交通过。
- 下一步必须以 bdeed93f 新 HEAD 验证 Windows Foundation、Windows Portable 两工具链与浏览器、原生探针、Linux 22.04/24.04、主 CI、format/clang-tidy、ASan/UBSan及 dry-run 资产。全部通过后，才准备发布审批；PR 仍 Draft，不合并、不发布。
- W8 generation-ID OS SOCKET 数值复用仍属明确平台差异；W9 Windows NPFS 拒绝及2秒有界断言与 Linux mkfifo 语义映射而非机制相同。两项风险保持披露，不伪造等价性。Linux RC.2 与 main 保持冻结。


### P5 Release preparation — 2026-12-08 修复候选包证据清单与默认门禁浏览器截图不一致

- PR #110 head `9dc36abc01ab31956b89c4a64d0a4f157395e33b`，base/main `3953de823f532b6571280fb6dcc4c54d602f83dc`，仍 Draft/open。
- 前一 HEAD `4e3a9ca5fa5b024393a4b60b978f345bc1b57988` 的 Windows Portable `48025421882`, job `147336733608` 已完成内置/外部课程候选与全25课 DOM 检查；浏览器日志逐课记录25课 PASS、617/617、刷新恢复和 progression。随后 Release dry-run `scripts/prepare_lean_release.py:127` 因仍要求旧截图 `windows-linux-required.png` 而失败；正式默认门禁已改为25课，浏览器现在正确生成 `windows-native-25-default.png`。这是证据清单命名过期，不是产品验收失败。
- 修复提交 `9dc36abc01ab31956b89c4a64d0a4f157395e33b` 将 release manifest 必需截图从 `windows-linux-required.png` 更新为 `windows-native-25-default.png`，保留 `windows-native-w1-pass.png`。未跳过截图检查、未修改产品代码及课程合同。
- 该旧 Portable run 的最终阻断为 `RuntimeError: Missing browser evidence screenshot: windows-linux-required.png`；此项现已修复，必须由新 HEAD 完成 Portable + release dry-run 才能标记通过。
- 最新 HEAD CI：Windows Portable `48043973277`、Windows Foundation `48043973203`、原生探针 `48043973215`、Linux learner package `48043973375`、主 CI `48043973286` 均已触发；查询时前三/四项 in progress，主 CI queued。新 HEAD 尚无最终结论。
- 上一 HEAD 的主 CI/ Foundation/原生探针/双 Ubuntu learner package 已成功；上一 Portable 的产品检查主体成功但 dry-run 被截图文件名阻断。不能把上一 HEAD 结果直接算作新 HEAD 的最终发布通过。
- W8 generation-ID 数值复用平台差异、W9 NPFS 与 POSIX FIFO 机制差异按既有审计披露，不伪造等价性。W9 有界时间断言必须随新 HEAD Windows/Linux 回归通过。
- main、Linux RC.2/包未修改；PR 仍 Draft；不合并、不发布。正式 Windows 默认25/25已在分支实现，切换后干净解压产品与最终资产校验仍以新 HEAD Portable/dry-run 结果为准。
