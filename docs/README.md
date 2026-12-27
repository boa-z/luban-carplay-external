# Linux 投屏开发文档

先选集成方式。只替换 CarPlay 界面的项目可以直接使用本地套接字。自行处理传输和媒体的项目应链接对应的 C SDK。需要交付整机镜像时，再使用 Luban 的板级配置。

| 工作 | 文档 | 完成后应得到 |
| --- | --- | --- |
| 准备工具链、选择板型和无线模组 | [构建指南](build.md) | 可刷写的镜像、校验和与清单 |
| 查默认值、环境变量和增量编译 | [配置参考](configuration.md) | 可复现的构建命令和独立输出目录 |
| 维护第三方 C 或 CMake 应用 | [SDK 接入](sdk.md) | 仅用安装目录链接的应用 |
| 处理会话、音频、视频和触摸 | [接收器 API](receivers.md) | 明确的资源归属、回调时序和错误处理 |
| 操作板端界面、联网校时、模拟定位、USB 文件交换 | [Linux HMI 使用与验收](HMI.md) | 能复现的设置和板端检查步骤 |
| 使用原生 Linux 包、USB、TCP 或无线模式 | [Linux 应用](LINUX.md) | 服务进程或前台接收器 |
| 编写 Qt、LVGL 或其他 HMI | [IPC v2](IPC.md) | 持久控制连接和 H.264 视频流 |
| 在手机中心切换投屏协议 | [双协议固件切换](projection-switch.md) | 互斥启动、设置保存、失败回退和上板验收 |
| 排查启动和资源占用 | [进程架构](ARCHITECTURE.md) | 服务、线程和硬件分工 |
| 在 D213 上验收 | [验证记录](VALIDATION.md) | 可对照的日志与实机现象 |

## 目录和命令约定

`luban-carplay/` 是 SDK 根目录，`luban-carplay/carplay/` 是本仓库根目录。本文档中 `./carplay/build` 从 SDK 根目录运行，`./build` 从本仓库根目录运行。板端命令使用 `/etc/init.d/` 或 `/usr/bin/` 下的目标程序。

从独立仓库开始时先运行 `git submodule update --init --recursive`。源码链接指向当前 gitlink 版本，浏览源码时如果遇到子模块链接无法展开，请在递归检出后的本地目录打开对应文件。Debian 包中的文档以 `/usr/share/doc/rt-carplay-demo/` 为根目录，组件源码和板级文件在随版本发布的源码归档中。
