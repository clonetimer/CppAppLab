# CppAppLab Windows Native Portable R2

## 交付目标

R2 的唯一面向普通用户交付物是一个 Windows x64 ZIP。用户下载、解压、双击根目录的 `CppAppLab.exe` 即可启动，不要求自行安装 Python、MSYS2、GCC、CMake、Ninja 或 GoogleTest。

Release 页面只上传：
- `CppAppLab-Windows-x64-Portable-R2.zip`
- `SHA256SUMS.txt`

JSON、Markdown、TXT 验收报告、日志、清单和证据包不作为 Release 独立附件。ZIP 内部可以保留运行所需的课程资源、运行时、工具链及机器可读校验元数据；这些文件是产品内容，不是额外 Release 附件。

## 工具链边界

- CI 构建阶段可以安装 CMake、Ninja、GoogleTest、MSYS2 和 Python。
- 产品运行阶段不得依赖宿主机预装上述开发环境。
- 课程需要真实 C++ 编译、链接和执行，因此随包提供必要的原生 GCC/UCRT 运行组件。
- Ninja、CMake、GoogleTest 是否进入最终 ZIP，必须依据真实运行时调用和课程合同依赖确定；不能仅因 CI 安装了它们就默认要求用户安装，也不能在未完成依赖追踪前盲目删除。
- 最终验收使用仅包含 Windows 系统目录的 PATH，从不同目录解压后启动；检查所有动态依赖均来自系统或产品目录。

## 必须通过的验收

1. Windows x64 ZIP 完整解压、CRC、文件清单和 SHA-256 校验。
2. 根目录 EXE 启动浏览器工作台，关闭后进程和监听端口确实退出。
3. 不依赖宿主机 Python、MSYS2、GCC、CMake、Ninja 或 GoogleTest。
4. 学员代码可以使用随包编译器完成编辑、保存、编译、运行和检查。
5. 正式课程目录 25/25，固定验收合同 617/617。
6. 工作区、学习进度、STALE 重验收、重启恢复及下一课解锁通过。
7. 在带空格的安装路径及中文用户目录下通过。
8. 第三方组件再分发义务逐项核查并获准后，方可公开发布。

## 发布规则

- 新版本使用独立 tag，不移动或覆盖历史 tag。
- Windows R2 暂定 tag：`v0.1.0-rc.4`。
- 发布资产白名单严格为 ZIP 和 SHA256SUMS.txt。
- 详细验收报告、许可证核查材料和开发记录保留在仓库，不作为 Release 附件。
- CI 未通过、实际下载回验失败或再分发审批未完成时，不发布 Release。
- 仅当 25/25、617/617、干净环境运行和公开再分发门禁均满足时，才允许标记为可公开下载的 prerelease。
