# D213 CarPlay 启动与进程架构

含 CarPlay 的固件默认通过 `S20carplay` 启动 `carplay-supervisor`，由它分别启动 `carplayd` 和 `carplay-launcher`。选定 Android Auto 自启后，`S20carplay` 跳过启动，蓝牙初始化后 `S95androidauto` 启动 `androidauto-supervisor`。它只监护 `androidautod` 和可选的 `androidauto-launcher`。见 [服务管理](LINUX.md#android-auto-服务)。

```mermaid
flowchart LR
    USB[USB / AOA] --> CM[Connection Manager]
    BT[BlueZ / WPP / AP / TCP] --> CM
    CM -->|rtaa_transport| Receiver[androidautod / Receiver]
    Receiver --> ALSA
    Receiver <-->|IPC v2| Client[libandroidauto-client]
    Client --> UI[androidauto-launcher / MPP / LVGL]
    Client --> CLI[androidautoctl / 第三方 HMI]
```

USB 和无线工作线程各自持有候选连接。主循环仲裁后取消另一候选，单独持有 Receiver，串行处理协议、控制命令和媒体回调。无线线程在会话期间监测 AP 子进程。结束时先释放输入、关闭协议和传输、清理音频，再归还连接管理器。连接和退出均改变 generation。慢视频订阅者断开后可重新订阅，服务保持运行。配对确认还需匹配未过期的一次性请求标识。

## 开机顺序

1. D213 从 SPI NAND 进入 U-Boot SPL 和 U-Boot，再启动 Linux 与 BusyBox init。init 将根文件系统重挂载为读写，随后执行 `rcS`。
2. `S20carplay start` 在后台启动 supervisor。默认配置下，supervisor 并行启动 AP 和 CarPlay 进程。AP 脚本等待无线接口，配置 `hostapd` 和 DHCP。后续的 `S39carplay-bt` 挂接蓝牙控制器，BlueZ 提供无线配对与 Classic iAP2 所需的 D-Bus 服务。配置 `/etc/carplay/arguments` 时，由集成方提供完整参数并负责准备无线 AP。
3. `carplayd` 锁定状态目录，建立本地 socket，读取接收端身份和配对记录，然后初始化选定的认证与音频后端。Receiver 随可用传输启停。USB 链路准备就绪时优先使用 USB，旧 Receiver 退出后再切换。启用无线时，服务等待 AP 和 BlueZ 就绪并管理配对窗口。
4. `carplay-launcher` 打开本地显示和触摸设备，重试连接 `control.sock`，注册主 HMI 并提交显示规格。投屏就绪后经 `video.sock` 获取 H.264，由本地 MPP 解码、显示。Launcher 退出时 supervisor 单独重启它，服务保留手机会话。

```mermaid
flowchart TD
    NAND["SPI NAND → U-Boot → Linux / BusyBox init"] --> RC["rcS → S20carplay"]
    NAND --> BT["S39carplay-bt → BlueZ"]
    RC --> SUP["carplay-supervisor"]
    SUP --> AP["carplay-ap → hostapd / DHCP"]
    SUP --> D["carplayd"]
    SUP --> L["carplay-launcher"]
    AP -->|"AP 就绪"| D
    BT -->|"Classic iAP2 / D-Bus"| D
    PHONE["iPhone"] <-->|"USB 或无线 CarPlay"| D
    L <-->|"control.sock"| D
    D -->|"video.sock / H.264"| L
    L <-->|"画面 / 触摸"| PANEL["D213 屏幕和触摸设备"]
```

## 依赖与构建选项

两个可执行文件在同一个 CMake 工程中独立构建与安装。它们共用状态和视频消息的编解码。第三方 HMI 可以从任意语言经 Unix socket 接入，也可以有自己独立的发布周期。 [IPC v1 与接入顺序](IPC.md)

```mermaid
flowchart LR
    D["carplayd"] --> R["rt-carplay Receiver / POSIX / Mbed TLS"]
    D --> U["libusb / USB 内核支持"]
    D --> B["GIO / BlueZ / AP"]
    D --> A["ALSA / 声卡驱动"]
    D --> M["MFi I²C 或软件身份"]
    D --> S["Unix socket IPC v1"]
    L["carplay-launcher"] --> S
    H["第三方 HMI"] --> S
    L --> V["LVGL / framebuffer / evdev"]
    L --> P["AIC MPP / 视频驱动"]
    H --> X["集成方的解码和显示实现"]
```

| CMake 选项 | 设为 `OFF` 的效果 |
| --- | --- |
| `CARPLAY_LVGL` | 跳过自带 Launcher 及其 LVGL 构建。 |
| `CARPLAY_AIC_MPP` | 跳过 AIC 硬件解码和投屏显示。若保留 Launcher，它仍可显示本地 LVGL 界面。 |
| `CARPLAY_ALSA` | 移除本地音频后端和 ALSA 依赖。也可以在运行时用 `carplayd --headless` 跳过音频设备初始化。 |
| `CARPLAY_USB` | 移除 libusb、有线 CarPlay 和 Android Auto AOA USB 入口。 |
| `CARPLAY_BLUEZ` | 移除 GIO/BlueZ 无线 iAP2 后端。 |
| `CARPLAY_MFI_HARDWARE` | 移除 Linux I²C 认证后端。使用软件认证时启用 `RTCP_MFI_SOFTWARE` 并提供已获授权的身份。 |
| `RTCP_MFI_SOFTWARE` | 移除软件认证后端。D213 硬件认证配置使用 I²C。 |
| `PROJECTION_ANDROIDAUTO` | 跳过 `rt-androidauto` 和 Android Auto 调试入口。对应 `BR2_PACKAGE_RT_ANDROIDAUTO`。 |
| `PROJECTION_CARPLAY` | 跳过 CarPlay 接收器、服务和独立 Launcher。Android Auto 前台程序仍可使用显示和音频。对应 `BR2_PACKAGE_RT_CARPLAY`。 |

板级固件启用 LVGL、MPP、ALSA、USB 和 BlueZ。Linux 原生包保留 ALSA、USB 和 BlueZ。第三方 HMI 在板端可创建 `/etc/carplay/no-launcher`，重启 `S20carplay` 后由自己的程序接管界面，保留 `carplayd` 的音频与传输配置。 [D213 产物与构建](LINUX.md) · [替换内置 Launcher](IPC.md#在-d213-实机替换内置-launcher)
