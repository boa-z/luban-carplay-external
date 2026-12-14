# Linux CarPlay

构建配置、协议接口、IPC、板端验收和架构说明集中在 [docs/](docs/README.md)。

- 在 External Tree 根目录使用 `./build host-test` 跑本机测试，使用 `./build package-linux` 生成独立 Linux 应用包。固件使用 `./build firmware`，SDK 内嵌检出会自动识别 SDK，独立检出使用 `CARPLAY_SDK_ROOT` 指定 SDK。SDK 默认固件输出 `output/d211-carplay`。
- 本地交付固件使用 `./carplay/build firmware` 的默认路径。保留 `output/d211-carplay/images/` 中 SDK 生成的文件名，直接在该目录校验并交付镜像。
- `components/` 下的 gitlink 固定到公开提交。协议改动分别在 `rt-carplay` 和 `rt-androidauto` 维护，Linux 应用与共享 HMI 在 `rt-carplay-demo` 维护。组件变更提交并推送到各自的默认开发分支 `main` 后，更新本仓库的 gitlink。默认构建使用 `git archive` 导出固定版本。开发时可使用 `./build app --dev --protocol dual` 读取工作区。
- `board/d211/` 保存板级设备树补充和 RootFS Overlay，`target/configs/` 保存 CarPlay 专用 defconfig。共享 SDK 改动应独立处理并在工程指南中写明原因。
- 保持 Receiver、LVGL、BlueZ D-Bus 和无线 iAP2 的所有权在应用主线程。USBMUX、ALSA 和视频 VSync 在各自的工作线程。跨线程共享有界缓冲和状态快照。
- `/mnt/data/luban-lite-carplay` 是 RT-Thread 参考。验证结果分别记录源码实现、交叉编译、服务器测试和上板实测。
