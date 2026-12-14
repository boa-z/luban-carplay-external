# D213 Linux 投屏

这里维护 ArtInChip Luban 的 External Tree。CarPlay 和 Android Auto 可以单独构建，也可以安装到同一套 D213ECV-DEMO-V4-0 固件。两套协议 SDK 均支持独立 CMake 工程。

## 从这里开始

| 目标 | 入口 |
| --- | --- |
| 只需要 C 库和头文件 | [安装 SDK 并编译第一个程序](docs/sdk.md) |
| 为 D213 编译应用或 NAND 固件 | [构建步骤](docs/build.md) · [配置参考](docs/configuration.md) |
| 接入自己的音视频、输入和会话管理 | [接收器 API](docs/receivers.md) |
| 在 Linux 上替换 CarPlay 界面 | [HMI 与 IPC](docs/IPC.md) |
| 运行 Android Auto 前台接收器 | [Linux 应用](docs/LINUX.md#android-auto-video-receiver) |
| 了解启动链或实机验收 | [全部文档](docs/README.md) |

## 独立构建主机 SDK

在本仓库根目录运行。无需下载 Luban 或 RISC-V 工具链。

```sh
git submodule update --init --recursive
./build sdk --protocol dual
```

输出目录为 `output/sdk-dual-pin/prefix`。将 `dual` 改为 `carplay` 或 `androidauto` 可以只安装一种协议。

## 从 Luban SDK 构建固件

```sh
git clone --recurse-submodules https://github.com/boa-z/luban-carplay.git
cd luban-carplay
git lfs pull --include=toolchain/riscv64-linux-glibc-x86_64-V2.10.1.tar.gz --exclude= origin
./carplay/build firmware --protocol dual
```

默认双协议固件启动 `carplayd` 和 `carplay-launcher`。Android Auto 由前台命令启动，使用前先停止 CarPlay 服务释放设备。单协议 Android Auto 固件只安装前台接收器。当前没有自动跨协议切换。

板级集成许可见 [LICENSE](LICENSE)，各协议与应用的许可见[组件说明](docs/build.md)。
