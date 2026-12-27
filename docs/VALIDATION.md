# D213 Linux CarPlay 验证

以下 CarPlay 服务验收适用于 `dual` 和 `carplay`。Android Auto 的 USB、TCP、无线和视频验收见 [Linux 应用指南](LINUX.md#android-auto-video-receiver)。

## Linux Fusion 视频恢复（本版待上板）

从 RFCOMM 连接开始，记录 iAP2 各阶段的 +N ms、RFCOMM to RTSP TCP 和 RFCOMM to event。相邻读数之差分别用来定位认证、无线交接和 RTSP 建链耗时。用 `iw dev wlan0 station dump` 检查 2.4 GHz 热点实际协商的 MCS 和重试数。热点启用 802.11n HT20，允许兼容模式接入。

在连续滚动期间，按 `1000 × presented / window_ms` 计算每秒通过垂直同步确认的帧数。对照 received（进入后端的压缩帧数）、coalesced（解码后合并的帧数）、peak_depth（压缩队列峰值）和 max_vsync_ms（提交到同步完成的最大耗时）。窗口随出帧更新，静止画面可能延长窗口。首次显示后检查 HMI status failed、hmi-released 和意外会话切换。返回本地时核对仪表和手机互联页的多语言曲名、歌手和专辑。

- [ ] 有线、无线各以 `--fps 30` 和 `--fps 60` 运行动态地图至少 30 分钟，共四轮。核对 RTSP 显示参数，记录 `carplayctl status`、串口 `reason`、`session`、`stream`、`decoder` 和实际画面。请求帧率不代表实测帧率。正常运行中不应出现非预期 Dashboard。
- [ ] 在台架上单独测试慢读：动态画面中执行 `pid=$(cat /var/run/carplay/carplay-launcher.pid); kill -STOP "$pid" && { sleep 1; kill -CONT "$pid"; }`。只暂停 Launcher，不暂停 carplayd。必须看到 `queue-full` 或 `queue-overflow` 才算注入成功；恢复后确认画面更新、无意外 Dashboard、会话未更换，触摸和声音正常。
- [ ] OEM 图标应返回本地，主动恢复应回到投屏。拔线或断开手机必须回到本地并释放触点；重连后无旧帧。切换至 Android Auto，再切回 CarPlay，核对互斥、音频和触摸。

配对阶段对照 `MFi hardware sign_ms` 和 `receiver loop gap_ms`。在详情刷新期间切换前后台，检查 `HMI control disconnect`、`HMI details failed` 和 `queue-overflow`。先显示封面，再连续播放、拖动进度、暂停恢复和切歌，确认两页封面同步，断开后清空。

## 无线音乐卡顿排查

先用同一部手机、同一首已下载的歌做 USB 和 Wi-Fi 对照。拔掉 USB 后确认串口出现 `RTSP ready on wlan0` 和无线会话，再开始记录。启用无线功能时 USB 仍有优先权。蓝牙用于发现和建立连接，音乐从手机经 Wi-Fi 和 AirPlay RTP 进入 `carplayd`，由 ALSA 线程播放。Launcher 不转发音频。

```mermaid
flowchart LR
    Phone[iPhone] -->|Wi-Fi RTP| Receiver[carplayd Receiver]
    Phone -->|USB NCM RTP| Receiver
    Receiver -->|无线 102 media 或 100 media| Jitter[按 RTP 时间戳排序]
    Receiver -->|USB 或其他音轨| FIFO[普通队列]
    Jitter --> Decoder[ALSA 线程解码]
    FIFO --> Decoder
    Decoder --> Mixer[48 kHz 混音] --> ALSA[声卡]
    Receiver -->|视频与状态 IPC| Launcher[carplay-launcher]
```

### 如何看日志

`S20carplay` 启动 `carplay-supervisor`，服务和界面的标准输出、错误输出都发往 `/dev/console`。在电脑上用 115200 8N1 串口终端开启保存，再重启服务并复现。`dmesg` 用于看内核和驱动。板上另用这些命令在卡顿前后各取一次快照，接口名按实际日志替换。

```sh
/etc/init.d/S20carplay restart
ls /run/carplay-boot
iw dev wlan0 station dump
ip -s link show dev wlan0
grep '^Udp:' /proc/net/snmp
cat /proc/asound/card0/pcm0p/sub0/status
```

`carplay: audio if=wlan0` 是约一秒内的统计，`carplay: wireless RTP` 是当前活动流的累计值。流开始、异常或计数变化时输出，正常连续播放时可以没有新日志。流关闭或重建后累计值可能下降。记录卡顿时间和前后两组日志。

| 观察结果 | 下一步 |
| --- | --- |
| `gap_us` 升高 | 无线媒体两包交到播放器的最大间隔，单位微秒，含主循环调度时间。切歌、暂停也会产生大间隔。连续播放中达到 40000 会触发日志。 |
| `poll_max_us` 同时刷新高值 | 活动流的最大轮询间隔。检查主线程负载和视频处理，旧峰值不代表本秒再次阻塞。 |
| `missing`、`reordered` 增加 | 分别表示序号向前跳空和非递增，迟到包可能填回缺口。结合 `late_or_dup`、无线信号、接口丢包和系统 UDP `RcvbufErrors` 增量判断。系统 UDP 计数覆盖全部应用。 |
| `rx` 增加但 `delivered` 跟不上 | 检查 `auth_fail`、`replay`、`malformed` 和 `sink_rejected`。后者包括队列满和排序窗口外的包。 |
| `queue_full`、`decode_errors`、`alsa_xruns` 增加 | 分别检查消费速度、解码与混音、ALSA 断流。对照 `write_gap_ms`（连续两次成功写入之间的最大毫秒数）和 `gap_us`（媒体包到达间隔）。检测到无线 AAC 突发时首次打开声卡请求 80 ms 缓冲，失败时回退到 40 ms。单次暂停后的欠载需和持续播放中的反复欠载分开看。 |
| `if=usb0` 且 `queue_full` 持续增加 | `written` 是采样周期内 ALSA 实际接收的输出帧数。若为零，查看 `pcm_error` 的 ALSA 负错误码和声卡状态。`PREPARED` 时 `avail` 长期小于 480 且 `hw_ptr` 不动，提示缓冲未填到启动门槛。 |

### 有线无声和空闲底噪

断开手机，等待一秒后执行 `cat /proc/asound/card0/pcm0p/sub0/status`。没有其他播放器占用时应显示 `closed`。`carplayd` 启动时只探测播放设备，首批可播放数据到达后才配置声卡，最后一次写入后空闲 250 ms 释放设备，让 D213 驱动关闭功放。首次播放需要等待功放上电。如果 `closed` 时仍有底噪，记录断开手机和停止服务后的差别，继续检查板端功放和模拟输出。

插入 USB 播放音乐，连续两次读取同一个状态文件，应看到 `RUNNING` 且 `hw_ptr` 和 `appl_ptr` 都前进。暂停再恢复，确认声音恢复。最后拔掉 USB，复测无线播放。`written` 只表示声卡接收帧数，实际出声仍需听测。

如需隔离显示负载，确认原来没有 `/etc/carplay/no-launcher` 后，执行 `touch /etc/carplay/no-launcher` 并重启服务。用已配对手机复测，完成后只删除本次创建的标记并重启服务。`--headless` 会关闭 ALSA，不能用于这个对照。不要为了采集日志创建 `/etc/carplay/arguments`，它会覆盖默认启动参数和自动 AP 管理。

### 验证范围

无线音乐每路最多缓存 32 包，首次启动或空队列停顿超过 150 ms 后等待 60 ms，连续播放时每包至少等待 20 ms 供排序。两个等待条件并行生效。USB、导航和通话不经过该队列。窗口外的迟到包无法恢复，真丢包仍需排查链路。

Linux 打包测试和 D213 `scripts/test-d213-carplay` 覆盖 PCM 短写、无线乱序与时间戳回绕、切换 USB、Opus 和真实 AAC-LC 样本阻塞恢复。QEMU C906 使用 ALSA null 和模拟写入，无法验证射频、真实声卡中断或主观听感。板测请分别覆盖连续播放、切歌、导航插播、暂停恢复和 USB 抢占。

## 支持矩阵

### D213 Linux Android Auto 后台服务待验收

先核对 `date -u` 和 `hwclock -r`，准备授权证书及可用的播放、采集设备。此前的 USB 和无线投屏记录仅覆盖旧接收程序。下列项目需在新镜像上重测。

```sh
/etc/init.d/S95androidauto enable auto standard auto auto auto
/etc/init.d/S95androidauto status
cat /var/run/androidauto/androidautod.pid
androidautoctl discover
androidautoctl pair
androidautoctl status
```

- [ ] 无手机等待超过 120 秒，守护进程 PID 保持不变。手机选择 `Luban-AA`，配对码、HFP 和 Android Auto 授权逐项核对，按实际提示执行 `pair`。测试拒绝、超时、重新发现。
- [ ] 分别验证无线 WPP、TCP 和关闭 ADB 的 USB MTP、AOA 重枚举。两条路径都应看到 TLS 验证成功、视频通道打开、`phase_name` 为 `projecting`、画面可见且触摸准确。检查真实麦克风、音乐、导航、电话状态和静音。
- [ ] 无线投屏时插入 USB，原会话保持。执行 `androidautoctl disconnect`，等到 `paused` 后执行 `androidautoctl connect usb`。再次断开并用 `androidautoctl connect auto` 恢复竞争。检查新 generation、旧触点和旧媒体清理。
- [ ] 播放中执行 `kill -TERM "$(cat /var/run/androidauto/androidauto-launcher.pid)"`，确认只重启界面，守护进程 PID 与会话 generation 不变，画面可重新解码，触摸恢复。执行 `androidautoctl keyframe` 后检查实际 IDR 和画面。
- [ ] 反复拔插、关闭手机 Wi-Fi、结束投屏、重启服务，检查 AP、DHCP、BlueALSA 无残留实例，声卡可重新打开。重启板卡确认策略和 PCM 保存。双协议系统最后可执行 `/etc/init.d/S95androidauto disable` 回到 CarPlay。

### SDK Host 回归与覆盖率

在 External Tree 根目录使用独立构建目录和 Clang 19。此处统计已有确定性 CTest，未运行 libFuzzer。PR 运行 `protocol` 标签子集，定时任务运行全套，工作流文件为各仓 `.github/workflows/coverage.yml`。归档限于测试日志和文本报告，保留七天。交叉构建不启用插桩。

```sh
export CC=clang-19 CXX=clang++-19 UBSAN_OPTIONS=halt_on_error=1 ASAN_OPTIONS=detect_leaks=1
cmake -S components/rt-carplay -B output/cov-cp -DCMAKE_BUILD_TYPE=Debug -DRTCP_BUILD_SIMULATOR=OFF -DRTCP_COVERAGE=ON -DRTCP_SANITIZE=ON -DRTCP_MBEDTLS_DIR="$PWD/components/mbedtls"
cmake -S components/rt-androidauto -B output/cov-aa -DCMAKE_BUILD_TYPE=Debug -DRTAA_COVERAGE=ON -DRTAA_SANITIZERS=ON -DRTAA_MBEDTLS_SOURCE="$PWD/components/mbedtls"
for build in output/cov-cp output/cov-aa; do
    cmake --build "$build" -j4 || exit 1
    LLVM_PROFILE_FILE="$PWD/$build/%m-%p.profraw" ctest --test-dir "$build" --timeout 120 --output-on-failure || exit 1
done
```

单跑协议子集时加 `-L '^protocol$'`，分别为 11 和 4 项。使用工作流中的 `llvm-profdata` 与 `llvm-cov report` 命令，Debian 可使用 `-19` 工具后缀。统计 `rtcp_core` 和 `rtaa` 目标的手写实现，排除第三方、生成代码和 mbedTLS 头文件；不同构建目录和子集不要混合原始计数。若 Host 已有 mDNS 服务占用 UDP 5353，使用独立网络命名空间，启用回环和组播，并在该空间执行 `ip route add 224.0.0.0/4 dev lo`。只有回环地址时本次 `IP_ADD_MEMBERSHIP` 返回 `ENODEV`，补齐测试环境后全量通过。

| 核心 | 全量 CTest | 行覆盖率 | 分支覆盖率 | 选定文件行覆盖率 |
|---|---|---|---|---|
| CarPlay `97f0173` | 76/76 | 84.64% | 67.05% | OPACK 93.16%，二进制 Plist 85.80%，USB Plist 79.60%，iAP2 stream 85.19%，RTSP codec 85.60%，TLV8 89.52% |
| Android Auto `9dc005a` | 7/7 | 89.07% | 66.98% | framing（含重组）92.62%，receiver 90.05%。Protobuf 测试通过，生成代码及 nanopb 不计入统计 |

### D213 既有实机记录

Redmi Note 8，PixelOS Android 17，Android Auto 18.1.664444-release。板端使用 [compat 配置](LINUX.md#首次-channelopen-对照)。USB 和无线均协商 AAP 1.7、TLS 1.2，证书验证结果为零。发现响应正文 375 B，加消息 ID 后 377 B，TLS 记录 406 B，含 AAP 头共 410 B。下表时间为各一次串口记录中从记录响应到收到视频 ChannelOpen 请求的 `epoch_ms` 差值。

| 环境 | 结果 | 证据边界 |
| --- | --- | --- |
| Linux Host | PASS 20/20 | 双协议扩展测试，包括模拟 AP 启停、DHCP 失败回收、隔离 D-Bus 注册与未加密连接拒绝，以及伪终端上的配对确认、拒绝、Ctrl+C 和 UUID 缺失恢复 |
| Clang ASan/UBSan | PASS 6/6 | Android Auto 日志、TCP、AP、传输对照、模拟 BlueZ 和 `androidauto_pair` 测试 |
| D213 Linux 独立应用 | PASS | RISC-V 交叉编译，QEMU 加载板端运行库，验证 `--help` 及 `--pair` 拒绝无终端输入。未重新构建固件。 |
| `androidauto_transports` | PASS | 虚拟 USB 和 RFCOMM 流、真实回环 TCP、合成身份双向 TLS。比较三条路径的 Discovery 字节，验证版本拒绝、中途断线、重新启动及同端口复用、ChannelOpen、H.264 和 FFmpeg 单帧解码。不是自动重连或 MPP 显示测试。 |
| USB AOA 连接 | PASS | 用户确认连接正常。路由 `1-1`，重枚举 1118 ms，接口 0，端点 IN `0x81`、OUT `0x01`。117 ms 后收到视频通道请求，视频 1 和媒体 5 已打开。所附日志止于媒体通道。 |
| 无线接入 | PASS | 配对、HFP CVSD 参数协商、RFCOMM 9、WPP 6.0 消息 5/7 状态 0、TCP 接入成功。未单独核对 DHCP 租约。 |
| 无线显示及触摸 | PASS | 170 ms 后收到视频通道请求，九个通道均打开。H.264 首包 25 B，Fusion 显示 800×480 视频。用户确认界面可见且触摸操作正常。 |
| `mic default` 对照 | PASS | 用户确认 USB 和无线均可显示并触摸。以下新代码未重测。 |
| 后续验收 | NOT_RUN | `standard` 探测、配置持久化、USB 异常退出恢复、扬声器、麦克风采集、长稳、Google DHU 和 RT-Thread 实机。HFP 尚未接入 SCO 通话路由。 |

`baseline` 两条路径和 `identity` USB 均停在首次 ChannelOpen 前。`mic` 只增加通道 8，即可在这台手机上工作，无需扩展身份字段。不能据此断言所有手机都要求麦克风。独立解码器覆盖八组发现响应，四组对照正文为 250、358、267、375 B（baseline、identity、mic、compat）。

`andreknieriem/open-headunit` `cc94fb39` 的 `control.proto` 要求字段 3、4、5、9、11；`mrmees/open-android-auto` `61eab61c` 将其定义为可选。以上是测试配置的编码差异，不能替代手机日志。

复测无线专项时，在 External Tree 根目录执行以下命令。需要已初始化的子模块、GIO、ALSA、libusb 开发文件和 OpenSSL。`androidauto_bluez` 还需 `dbus-run-session` 和 CMake 所选 Python 的 `dbus`、`gi` 模块；缺少时该测试不会注册。FFmpeg 需带 `libx264`，未安装时解码结果为 `NOT_RUN`。检查 `ctest -N` 和详细输出，不要以普通 `host-test` 代替无线专项。

```sh
cmake -S components/rt-carplay-demo -B /tmp/aa-wireless-host \
  -DRTCP_MBEDTLS_DIR="$PWD/components/mbedtls" -DPROJECTION_ANDROIDAUTO=ON \
  -DANDROID_AUTO_WIRELESS=ON -DCARPLAY_BUILD_TESTS=ON -DCARPLAY_ALSA=ON -DCARPLAY_USB=ON
cmake --build /tmp/aa-wireless-host -j4
ctest --test-dir /tmp/aa-wireless-host -N
ctest --test-dir /tmp/aa-wireless-host -V -R '^androidauto_'
```

**Android Auto 服务。** 在 External Tree 运行 `python3 scripts/test-androidauto-service.py`，通过临时根目录和模拟接收器验证缺失配置、CarPlay 互斥、自启、退出重试、停止、临时切换 USB 和恢复 CarPlay。板端按 [服务管理](LINUX.md#android-auto-服务) 启用无线，重启后查看 `status`，核对屏幕配对、主动拒绝、超时拒绝、授权后 RFCOMM 和 TCP、TLS、首帧与触摸。断开后确认能再次连接，最后 `disable` 检查 CarPlay 恢复。Host 测试不覆盖实机触摸、无线模组或投屏。

**无线监听与 HFP 对照。** Host 模拟 BlueZ 通过推进单调时钟验证 120 秒后不重启热点、拒绝新配对、允许人工确认 HFP 请求、重新开放窗口及退出清理。真实手机上请先观察两个 UUID，再等待超过 120 秒，检查 `bluetoothctl show` 中 `Powered: yes`、`Discoverable: no`、`Pairable: no`。确认未重新启动热点，再从已配对手机尝试 Android Auto，必要时执行 `/etc/init.d/S95androidauto discover`。分别记录开启和关闭 HFP 后的服务授权、PCM 更新、RFCOMM、WPP、TCP 和首帧。

协议方向参考 [open-android-auto 的无线流程](https://github.com/mrmees/open-android-auto/blob/61eab61c5f9968154ff1a80faa8c0a427b208479/docs/channels/wifi-projection.md)。本地核对 BlueZ 5.62 `src/profile.c` 的通用 SDP 记录和 HF 默认参数，车机继续发布 Android Auto 专用 UUID 并监听 RFCOMM 9，手机按 SDP 记录发起连接。BlueALSA 3.1.0 `src/bluez.c` 与 `src/ba-rfcomm.c` 负责 HF 注册和控制链路协商。没有采用参考项目中的自动批准、移除系统 SDP 记录或关闭认证做法。尚无证据证明此手机必须先连接 HFP。

**Android Auto，2026-12-02。** 共享 Linux 应用支持前台选择指定 USB 物理端口的 AOA 模式或本机 TCP 视频模式。独立 Host TLS 对端已覆盖双向认证、服务发现、视频启动、样本交付、ACK 和远端关闭。libusb 测试使用模拟设备，覆盖指定端口、切换时短暂消失、重新枚举、接口占用和超时的部分传输。Android Auto SDK 用 Clang 19 和 External Tree 的 mbedTLS 2.28.10 完成 ASan/UBSan 7/7。原有 CarPlay SDK 回归在隔离网络中通过 76/76。运行 `./build host-test` 与 `./build package-linux` 可分别复测协议和启用 libusb 的打包应用。

Luban-Lite 的独立复核使用历史平台提交 `feb066aed257683fa551dd9c6f7bd8c80ef79f1b`，将 `packages/third-party/rt-androidauto` 检出到 `5ee2f2053af31b8437742942f5f3f380fc0332a7`。先构建 `d21x_demo128-nand-carplay_baremetal_bootloader_defconfig`，再分别用 `scons --apply-def=<名称>` 和 `scons -j10` 构建 `d21x_demo128-nand_rt-thread_rtprojection_defconfig`、`d21x_demo128-nand_rt-thread_rtprojection_wireless_defconfig`。两项均完成实际 ELF 和 IMG。它们使用历史独立应用，当前 Luban-Lite 共享应用的双协议切换仍待集成。手机、板上运行和 Google DHU 留待实测。

| 能力 | Luban-Lite 参考 | Luban Linux 状态 |
| --- | --- | --- |
| Receiver、POSIX、身份和配对存储 | RT-Thread 适配、持久化配对 | Linux 实现和交叉编译完成。服务器验证 75 项 Receiver 测试，另测 RTSP、mDNS、身份复用、并发实例拒绝和退出。 |
| 有线 CarPlay | USBMUX、Lockdown、NCM | D213ECV-DEMO-V4-0 接入 iPhone 后有线 CarPlay 实测可用，串口确认 iAP2 事件和 `usb0` IPv6 RTSP 就绪。仍有间歇性 USB 枚举 `-71`，拔插稳定性及媒体专项待验收。 |
| 无线和有线优先 | Realtek/AIC8800、Classic iAP2、AP、重连 | Classic 发现修复后，D213ECV-DEMO-V4-0 和 AIC8800D40 实测可无线连接。日志确认 iAP2 握手、WPA2 关联、DHCP 和 AirPlay iAP2 隧道。新版投屏、重连和有线抢占待实测。 |
| 视频、显示和触控 | 硬解、VSync、Fusion、全屏、触摸路由 | MPP H.264、DMA-BUF、Framebuffer、异步 VSync、IDR 恢复和 evdev 多点触控已编译。Fusion 已接入 MPP 显示区域及按 VSync 生效的触摸路由。实机合成、30/60 FPS、延迟及长稳待验收。 |
| 音频 | 主音频、提示音、采集、音频焦点 | ALSA 播放/采集、混音、音频模式及 duck 控制已编译。Siri、电话双工、回声和导航提示待板测。 |
| Launcher / Phone Hub | 仪表、媒体、路况、设置 | 已接入专辑、进度、封面、三条转向和八条车道。用户反馈双页切换显示正常。模拟帧缓冲截图与真实手机联调分开记录。 |
| GNSS / 车辆 | 定点、路线、车速、串口 | 共享模拟发送器通过订阅、运动、到达和关闭回归。Linux 的实机定位订阅和 9600 baud 串口待测。 |
| 网络和时间 | 网络状态、STA、共享、RTC | 已接入 AP/STA 切换、以太网转发、手动和网络校时、iPhone UTC 与偏移。上板检查 DHCP、转发计数、RTC 保持及 USB 并发。 |
| 板级输入与存储 | 实体键、背光、音量、文件交换 | Linux 共享键位设置，Android Auto 按需声明键码。USB0 开发文件交换需串口手动启动。实机按键、USB 枚举与文件往返待验证。 |

板级使用条件和核对命令见 [Linux HMI 使用与验收](HMI.md)。

## 上板验收

共享页面已在隔离版 Luban-Lite `afcbfb6d` 上以 AIC8800D40 目标运行 `scons -j12`，完成 ELF、NAND IMG 与 OTA CPIO 打包。Linux 开发服务器在独立网络命名空间中启用 loopback multicast 后，完成 75 项 Receiver 测试与 Demo 的 RTSP、mDNS、持久化和退出冒烟测试。Fusion 区域快照通过 ASan/UBSan 测试。两端实际画面对照、Fusion 合成和触摸交接待上板验收。

首轮 D213ECV-DEMO-V4-0 实测已进入 Linux 串口控制台，BlueZ 启动成功，ALSA 进入混音器恢复。CarPlay 服务随后报告 `/var/lib/carplay` 不可用。该镜像的 NAND 根卷启动参数使用内核默认的只读模式，BusyBox init 中的读写重挂载被注释。CarPlay 专用 defconfig 已启用重挂载，构建校验要求它先于服务启动。修复版已在板上确认根卷为 `rw`、状态目录权限为 `0700`、CarPlay 进程运行。冷启动后的身份复用待确认。

旧镜像上可用 `awk '$2 == "/" {print}' /proc/mounts` 查看根卷。如果是 `ro`，用 `mount -o remount,rw /` 重挂载，成功后执行 `/etc/init.d/S98carplay restart`。修复版启动后应看到 `ubi0:rootfs` 为 `rw`，并且应用能创建仅服务账号可访问的 `/var/lib/carplay`。冷重启时核对已有身份是否保留。

修复版完整 NAND IMG 的 SHA-256 为 `ecfa25973c3ac92ad8eb90bf06437a73c44f1a21b8ab6475047a87447a704922`。服务器完成 75 项 Receiver 测试及 Linux 应用冒烟测试。直接从 IMG 抽取的 UBIFS 确认 `inittab` 在 `rcS` 前重挂载根卷，提取的 RISC-V 应用通过 QEMU C906 用户态的 RTSP/mDNS、状态目录创建和错误诊断、实例锁、身份复用和退出测试。

同一轮实测中，`iw list` 显示 `phy0` 及 AP 模式，`/sys/class/bluetooth` 为空。AP 能力来自 Wi-Fi 驱动，蓝牙还需根据实际模组接通 HCI，随后才能测试无线配对。板端可用 `iw dev`、`hciconfig -a`、`ls /dev/ttyS*` 和 `cat /sys/bus/sdio/devices/*/modalias` 识别接口及模组。

板卡和模组已确认为与 Luban-Lite 一致的 D213ECV-DEMO-V4-0 和 AIC8800D40。Luban-Lite 的 D40 使用 BSP 标为 D80 的 SDIO ID `c8a1:0082`，蓝牙使用 UART7、H:4、1.5 Mbps、RTS/CTS 和 PD.3 供电控制。Linux 镜像由 `S39carplay-bt` 在识别到已绑定的 SDIO 模组后调用 BlueZ `btattach`，并在 BlueZ 启动前开始挂接。D40 镜像 SHA-256 为 `30ec9842aeda8cb32f660672e7151b2c2de394a78be2ccb33d2af04af67698b0`。已验证完整镜像以及从其中提取的服务脚本和目标 `btattach`，UART 交互和配对待上板确认。

手工挂接板测已确认 `hci0` 通过 UART 注册，读到控制器地址、ACL/SCO MTU 和功能位。`hciconfig hci0 up` 返回 `ETIMEDOUT`，完整 HCI 初始化待验证。`dmesg | grep -Ei 'hci0|bluetooth|ttyS7|aic8800'` 可提取内核记录的超时 opcode。如果缺少 opcode，可在一次 `hciconfig hci0 up` 前后台启动 `hcidump -i hci0 -t -x`，尝试结束后停止抓取。

实板首个超时为 `0x0c52`（Write Extended Inquiry Response，含 H:4 帧头共 245 字节），随后 `0x0c45`、`0x0c58` 和 `0x1004` 也未应答。已修正 AIC 8250 的 `CRTSCTS` 配置，确保使用 MCR 自动流控且配置完成后不会恢复旧寄存器值。保留全部 HCI 命令和 UART7 DMA。刷入修复版后需冷启动并复测 `hciconfig hci0 up`、`hciconfig hci0 version` 及新的内核日志。

UART 流控修复版已交叉编译并通过完整 NAND IMG 校验，SHA-256 为 `18f7aed1437cdf473f38c8e82718a02cc955a6b3ada39a3fd18f7bcaab244cf3`。HCI 超时是否消失待板测。

原 `demo128_nand` 设备树启用了 USB1 EHCI/OHCI，但缺少指定 USB1 数据脚复用的 `pinctrl-0`。CarPlay 板级补充已绑定原厂 `usb1_pins_a`，与 SDK 的 `d211/demo` 配置一致。插入 U 盘和解锁 iPhone 分别检查 `lsusb`，Apple 厂商 ID 为 `05ac`。若未枚举，采集 `dmesg | grep -Ei 'ehci|ohci|usb [0-9]|10220000|10220400'`，并记录 iPhone 是否充电。以上命令及用于本地比对身份的 `sha256sum` 已随镜像提供。

USB1 引脚修复版完整 NAND IMG 的 SHA-256 为 `7bd819eb47bff1205020d02a1b4f0c62ee74af7596f753ebc5ab7ed9dff23467`。服务器验证了打包设备树中 USB1 控制器到数据脚组的绑定、13 个镜像组件的 CRC 及分区边界。USB 枚举待上板验证。

最新固件的板测中，`hciconfig hci0 up` 成功，`hciconfig hci0 version` 返回 HCI/LMP `0x0d`，本次日志没有先前的 HCI 命令超时。实测覆盖了手动启动控制器；BlueZ 配对、AP 切换及无线会话仍待验证。

USB1 上 EHCI、OHCI 均注册。EHCI 已检测到高速设备，并有一次以 USB 配置 `5`、接口 `2` 注册 `cdc_ncm` 和 `usb0`。其余尝试在地址设置或配置描述符读取时返回 `-71`（`EPROTO`），导致间歇性枚举失败。设备型号、成功枚举时的 `lsusb`、`usb0` IPv6 地址以及 Demo 的会话日志仍待补充。`48MHz clk not found` 是 BSP 对可选时钟的提示，控制器继续初始化。

后续对照确认 U 盘两次成功挂载，iPhone 重试后再次注册 `usb0`，随后记录了 `Lockdown pair failed (-1, )` 和 USB 断开。旧镜像的 `ip` 缺少 `libmnl.so.0`，当时可用 `cat /proc/net/if_inet6` 查看接口地址。新版将库纳入 CarPlay defconfig，构建时校验 `ip`、Wi-Fi 和蓝牙工具的共享库依赖。Lockdown 失败日志会记录当前操作。

`S41carplay-ethernet` 在拉起 GMAC0 前检查 MDIO 地址 1 的 PHY ID，匹配 RTL8201F 后才启动 `udhcpc`。无需再启动第二个 DHCP 客户端。USB NCM 单独观察 `lsusb`、`ip -6 addr show dev usb0` 及串口应用日志。

随后有线 CarPlay 在 D213ECV-DEMO-V4-0 上实测可用。串口先记录一次配置描述符读取失败 `-71`，随后记录有线 iAP2 事件和 `RTSP ready on usb0 [fe80:0000:0000:0000:dcb5:4fff:fe73:ddfc]:7000`。该结果确认本次无线发现修复之前的有线连接基线，连续拔插及 USB 错误复现仍待验证。

同一固件的无线测试中，串口记录 `AP-ENABLED`、`RTSP ready on wlan0`、DHCP、RFCOMM 及配对窗口就绪，iPhone 仍搜不到设备。CarPlay 板级配置现明确启用 BlueZ 双模和免提设备分类。BlueZ 通过内核管理接口在 Classic EIR 发布 Luban-Lite 的四个发现 UUID，SDP 保持 iAP2 RFCOMM 服务 UUID。hostapd 保留显式配置的 Apple Vendor IE，避免 SDK 的 Android 属性回退覆盖它。修复版需要重新上板确认空口发现及配对。

1. 核对丝印 **D213ECV-DEMO-V4-0**、128 MiB SPI NAND 和 2 KiB/128 KiB 几何。保留原固件和配对数据备份，用 SDK 的烧录工具写入通过 `sha256sum -c SHA256SUMS` 的完整 `.img`。完整烧录会重写 Linux 根文件系统。记录镜像哈希、板卡版本、无线模组和 iPhone/iOS 版本。
2. 接入板上的串口控制台，记录 OpenSBI、U-Boot、Linux 和服务启动。检查 `dmesg`、`cat /proc/mtd`、`cat /proc/mounts`、`cat /etc/config/linux.config`。确认 UBI 根卷、`/dev/i2c-0`、`/dev/fb0`、`/dev/input/event*` 和 ALSA 设备。MFi 位于参考板的 PD.6/PD.7 I²C0，器件地址为 `0x10`。对比上电和冷重启后 `/var/lib/carplay` 的权限及身份是否保留。
3. 使用 USB1 主机口和数据线接入解锁 iPhone，确认信任提示和 `RTSP ready on …`。检查 USB 配置、`ip -6 addr`、屏幕、单双指操作、电话和 Siri 麦克风、导航提示与音乐混音。测试拔插、锁屏、重连及多次服务重启。SDK 板级默认将 USB0 用于设备侧功能。
4. 无线验收时拔掉手机 USB，冷启动。串口出现 `Bluetooth pairing available for 120 seconds` 后，立即运行 `bluetoothctl show` 和 `hciconfig hci0`。预期名称为 `Luban CarPlay`，BlueZ 显示 `Powered: yes`、`Discoverable: yes`、`Pairable: yes`，HCI 显示 `UP RUNNING PSCAN ISCAN`。用 iPhone 的「设置 → 通用 → CarPlay」搜索，在两端确认相同的配对码。若 CarPlay 列表为空，可检查「设置 → 蓝牙」是否看到 `Luban CarPlay`。窗口到期可用 Phone Hub 的 `Connect phone` 重新打开。Wi-Fi 默认使用 `wlan0`，地址为 `192.168.74.1/24`，信道为 6，DHCP 租约范围为 `.20` 至 `.39`。网口名不同时可写入 `/etc/carplay/ap-interface` 后重启服务。每台设备的随机 WPA2 密钥与 SSID 标识保存在 `/var/lib/carplay/ap.seed`。配对成功后复测 AP 接入、重连、有线优先及拔线恢复无线。
5. `/etc/carplay/arguments` 支持按行覆盖应用参数。自管 AP 时提供 `--wired`、`--wireless`、AP 接口名、`--ap-config` 和 hostapd 配置的绝对路径，另行启动 DHCP。使用 `/etc/init.d/S20carplay restart` 应用设置。若板上连接 GNSS，在参数中提供 `--gnss` 和串口路径，每项一行。GNSS 输入使用 9600 baud、NMEA GGA/RMC。连接时检查手机订阅及实际位置，断开时检查旧会话清理。
6. 分别测试 `--fps 30` 和 `--fps 60`，记录有效帧率、投屏延迟、CPU、RSS、内核 CMA 余量、首帧时间和音频断流。持续连接并记录热启动、断电重启、媒体过载及 USB/无线交替。长稳通过条件由硬件数据确认。升级验证包括掉电、回滚和数据保留，当前发布入口生成的是全量 NAND 镜像。

服务将日志输出到串口控制台。停止服务使用 `/etc/init.d/S20carplay stop`。需要独立诊断时可运行 `rt-carplay-demo --headless --lan lo --state-dir /tmp/carplay-diag`，该模式提供本机 RTSP 与 mDNS 诊断。

## 认证配置验收

1. 刷写前执行 `sha256sum -c SHA256SUMS`，核对 Manifest 的 `wireless_module` 和 `authentication_profile`。开机执行 `cat /usr/share/carplay/radio /usr/share/carplay/auth-profile`，确认与板上模组和预期认证方式一致。
2. 硬件版使用装有芯片的 D213。检查有线首次信任、拔插重连和无线首次配对、冷启动自动重连。新版日志应有 `MFi hardware provider ready`，然后检查 iAP2 认证完成、RTSP 会话和投屏首帧。需要验证 MFi 2.0C 和 3.0 时分别使用对应芯片。
3. 将软件版刷到无芯片的同型号开发板。对于公开镜像，首次启动先留空身份目录，确认 Launcher 可操作，串口报告软件认证不可用。将设备获授权的 AuthV3 `certificate.p7b` 和 `identity.pk8` 部署到 `/var/lib/carplay-mfi`，目录权限 `0700`，文件属主 `root`，私钥权限 `0600`，然后运行 `/etc/init.d/S20carplay restart`。对于 Manifest 标记 `authentication_identity_embedded: true` 的私有镜像，刷写完整 NAND 镜像后直接检查启动日志。两种镜像都应确认 `MFi software provider ready (protocol 3)`，再分别验证有线和无线首次连接、重新连接及有线优先切换。
4. 两种配置分别验证音乐、Siri 与麦克风、拨打电话、两点触控、Now Playing 和导航。记录首次 iAP2 认证完成、MFiSAP 响应和首帧时刻，以便区分认证、配对和媒体延时。软件身份、AirPlay/USB 配对数据及蓝牙绑定各自备份到受控介质，重新刷入完整镜像后分别恢复。
5. Linux PC 可用 `rt-carplay-demo --headless --lan lo --i2c /nonexistent --mfi-mode software --mfi-protocol 3 --mfi-cert certificate.p7b --mfi-key identity.pk8 --state-dir /tmp/carplay-auth` 验证启动和监听。合成身份可用于 SDK 和 Demo 的 Host 测试。iPhone 互操作使用板上授权身份、USB 或可用的 Wi-Fi/蓝牙服务验证。

RTL8733BS 首次上板时，确认模组的 SDIO ID 为 `024c:b733` 或 `024c:b73a`。用 `dmesg` 检查 SDIO WLAN 绑定、`iw dev` 检查 `wlan0`，用 `hciconfig hci0 version` 确认 UART H5 和蓝牙固件加载，再测试 AP、Classic 发现与 iPhone 重连。现有用户报告的有线、无线实测基线使用 AIC8800D40。

## 启动性能

1. 同一块 D213ECV-DEMO-V4-0 上分别刷入基线和候选固件。记录镜像 SHA-256、配对和 AP 缓存状态、iOS 版本。每种配置冷启动至少五次，分别测量空载、已配对有线插机启动、已配对无线自动连接。首次建种和首次信任另行记录。
2. 从重新上电开始采集 UART，并用同一时间基准记录电源边沿、SPL/U-Boot、屏幕第一次出现 Launcher、首次触摸响应。板端运行 `carplay-boot-report`，每次输出保存到独立文件。旧固件使用相同外部测量和 `dmesg`，需要比较内部就绪点时在基线上加入同位置的采样。
3. 主机执行 `python3 carplay/scripts/boot-report.py --before before/*.log --after after/*.log`。工具分别显示 Linux 时钟和根据原厂 4 MHz GTC 换算的冷启动 POR 估计。用外部电源边沿校验 POR 估计，SPL/U-Boot 分段以 UART 或逻辑分析仪为准。

| 标记 | 采样条件 |
| --- | --- |
| `rootfs-mounted` / `rootfs-init` | Kernel 完成根卷挂载 / BusyBox 进入 CarPlay init 脚本 |
| `hmi-framebuffer` / `hmi-touch` | LVGL 第一帧最后一块写入 framebuffer / 打开并识别触摸设备 |
| `wifi-netdev` / `wifi-ap` / `wifi-address` | WLAN 接口出现 / hostapd 控制面确认 AP 已启用 / AP 地址配置成功 |
| `bluetooth-powered` / `bluetooth-profile` / `wireless-pairing` | BlueZ 电源请求成功 / RFCOMM 注册成功 / 进入可发现配对窗口 |
| `usb-watch` / `usb-phone` | libusb 接收设备事件或进入扫描 / Apple USB 设备打开成功 |
| `*-listener` / `wireless-mdns` | RTSP 可以监听 / mDNS 加入接口并启动 |
| `*-session` / `*-video` / `*-presentation` | 手机输入事件通道建立 / MPP 可用帧 / 应用切换到实际投屏布局 |

标记保存每次开机首次达到的时刻，应用重启继续使用同一份记录。屏幕点亮、触摸交互、iPhone DHCP 获租、音视频流畅度用实机观察确认。停止并恢复 `S40bluetooth`、拔插网线、拔插 iPhone，确认 Launcher 持续工作且连接可以恢复。空载与故障组分别记录，缺失阶段在汇总里显示 `—`。

进一步分解早期启动时，可以临时增加 `initcall_debug`，采集驱动初始化区间；用外部时间戳比较 SPI NAND 读取、UBI attach、Kernel 入口和首个用户态进程。量产配置保留当前 NAND 布局和启动链。Bootloader 已使用无交互延时配置，调整镜像压缩或 UBI 扫描前应同时测量启动成功率和恢复启动。

## USB 配对、持久化与以太网

- 比较 `carplay-pair` 串口记录。`drbg-seed`、`rsa-host`、`rsa-root`、`certificates-pem` 单独计时。`prepared-rsa-wait` 是插机后等待后台任务的剩余时间。`Pair` 包含 iPhone 响应时间，首配对比较时记录用户确认时刻。另看 `usbmux-start`、`cache-load`、`cache-save`、`SessionTLS`、`StartService` 和可能出现的 `ServiceTLS`。
- 首次配对用尚未信任本机的测试 iPhone。Linux 首次启动无 USB 缓存时，测试一组开机后立即插线，另一组等后台 RSA 完成再插线。可设置环境变量 `CARPLAY_SYNC_PAIR_KEYS=1` 用同一二进制测同步路径。比较拔插、断电重启和一次保留状态的升级后，确认 `cache-load result=0`、`resume result=0` 且没有新的 `rsa-host`/`rsa-root`。恢复被 iPhone 撤销的信任时，重新确认手机弹窗，再次拔插验证新记录复用。
- RSA 仍使用 2048 位和 65537，同一套临时密钥用一次并保留在内存。Mbed TLS CTR_DRBG 由平台安全随机源播种。Linux CE 提供已有密钥的 RSA 运算接口。当前私钥生成、素数测试仍走标准 Mbed TLS 路径，以板端分项结果决定是否测试大整数编译选项。
- `/var/lib/carplay` 保存 USB Pair Record、AirPlay 身份、无线 AP 凭据和 Launcher 设置，`/var/lib/bluetooth` 保存 BlueZ 绑定。更新根卷前停止 `S20carplay` 和 `S40bluetooth`，用 `tar` 把两目录备份到受控介质。原厂整包刷机会覆盖 RootFS。新固件停服务后恢复归档并保留目录 `0700`、文件私有权限，再冷启验证。归档含私钥和 AP 密码，应限制访问。兼容升级沿用 `RCPUSB01` 记录格式以及相同目标 ABI。
- 开机插网线并在 `ip link show eth0` 检查 `LOWER_UP`，随后用 `ip -4 addr show dev eth0`、`ip route` 检查 DHCP，测试拔插后获租和访问 LAN。若仍出现 `NO-CARRIER` 或 `Master/Slave resolution failed`，采集 `cat /sys/bus/mdio_bus/devices/*/phy_id`、`dmesg | grep -Ei 'aicmac|phy|eth0'`，测 PE10 25 MHz 和 PE6 复位释放。`usb0` 的 IPv6 link-local、LAN 的 DHCP 和 `wlan0` 的 CarPlay AP 应分别验证。
- 开机先看 boot logo 和 Launcher 是否连续可见。两系统分别测试设置中的背光、音量、麦克风静音、语言、外观、30/60 FPS 和 Fusion 切换。重启验证偏好。投屏后用 iPhone 上的 OEM 图标或 Fusion 返回按钮回到 Launcher，再从 Phone Hub 恢复并验证触摸。记录有线优先切换、Siri、音乐、通话及连续拔插。

在有线和无线连接中各验证一次自动投屏、返回及恢复。连接后预期依次出现 RTSP TCP、RECORD、事件和视频就绪的状态变化，以及 `display Fusion` 或 `display Fullscreen`。Fusion 可点右栏 `Dashboard` 返回。Fullscreen 从 CarPlay 应用列表点 `rt-carplay`，预期串口打印 `phone requested host UI` 并显示 Dashboard。随后在 Phone Hub 点击 `Resume CarPlay`，采集 `projection resume rc=` 和 `display` 日志。切换 Settings → Display → CarPlay display 后再次恢复，最后冷启动验证投屏布局与蓝牙配对保留。若旧关联没有显示 OEM 图标，重新建立 CarPlay 关联后复测。

验证端点切换时，先连接无线 CarPlay，在 Fusion 或全屏中按住投屏区域，同时插入 USB。等待 `RTSP ready on usb0` 后抬手，再用新触点操作。随后拔掉 USB 并复测无线重连，检查新会话是否出现误触或无法点击。播放有时长信息的曲目，回到 Phone Hub，检查暂停、恢复和切歌时进度显示是否及时更新。记录 `RTSP ready`、`RTSP tcp=`、`projection` 和 `display` 串口日志，注明每次操作前后的投屏模式。

在 1024×600 面板上，各用有线和无线连接验证 Fullscreen 和 Fusion 间的双向切换。切换时会重建投屏会话。检查 `RTSP ready` 分别报告 `1024x600` 和 `768x600`，再用 `video source` 核对 iPhone 实际发送的尺寸。Fusion 下应看到 `viewport 768x600` 和等高的投屏输出。点测画面四角和中线，最后用 60 FPS 复测同样的操作。

无线首配对测试先拔掉 USB，从 Launcher 打开配对窗口，保留从操作前到结果的完整串口日志。检查 `Bluetooth pairing`、`Bluetooth RFCOMM`、`wireless iAP2`、`pair_setup`、`pair_verify`、`auth_setup`、`RTSP tcp=` 和 `wireless setup timed out`，并记录是否出现 iPhone 确认、`AP-STA-CONNECTED` 和 DHCP ACK。成功后冷启并复测自动重连，保留此前绑定。首配对失败时记录当次最后达到的阶段和手机提示。

AIC8800D40 基线已在冷启动后成功进入无线 Fusion，iPhone 视频源和显示区域均为 768×600，监听配置为 60 FPS。同次连接的首次 Pair-Setup 期间出现重复邀请，随后 TCP 断开，第二条 TCP 连接完成认证。候选固件在 RTSP TCP 已接入时暂停邀请，连接断开后恢复到期的重试。RTC 无关的 `RFCOMM to event` 日志按单调时钟记录传输交接耗时。分别做 5 次已配对冷启动和 5 次首次配对，记录成功次数、RFCOMM 到事件通道耗时、是否出现重复握手，以及 Fusion 首帧。首次配对应另记用户确认耗时。

实机曾读到 `0x6969a5a5` 并出现虚假的千兆链路。该板通过 `aic,reset-before-mdio` 选择与 RT-Thread `aicmac_init` 相同的顺序：先执行有超时的 MAC 软件复位，再由 MDIO 对 PE6 拉低 50 ms，释放 50 ms 后扫描。其他板不启用。冷启动后执行 `cat /sys/bus/mdio_bus/devices/aicgmac-0:01/phy_id`、`cat /sys/class/net/eth0/carrier` 和 `ip -4 addr show dev eth0`。插线时预期为 `0x001cc816`、稳定的 10/100 Mbps 链路和 DHCP 地址。异常时采集 `dmesg | grep -Ei 'gmac|mdio|phy|eth0'`，测 PE10 的 25 MHz、PE3 的 50 MHz、PE6 复位以及 PE8/PE9 的 MDC/MDIO。不可用强制 PHY ID 掩盖错误。复位顺序能否解决实机故障待验证。

Android Auto AP 启动后用 `ip -4 addr show dev wlan0` 检查 `192.168.75.1/24` 的标签为 `wlan0`，不能是 `wlan0:XXXXXX`。Linux `SIOCGIFADDR` 按接口标签查找，后者会导致 BusyBox `udhcpd` 启动失败。验证手机获得租约、WPP 后 TCP 建连，切换协议及异常重启后地址清理正常。有线 DHCP 客户端和无线 DHCP 服务端分别验收。

## CarPlay 服务与 Launcher 进程验收

在板端分别建立有线和无线投屏。记录 `pidof carplayd` 与 `pidof carplay-launcher` 的输出，再对 Launcher 发送 `SIGTERM`。确认 supervisor 拉起新的 Launcher，`carplayd` 的 PID 保持不变，手机无需重新配对即可恢复投屏。恢复后测试触摸、返回车机界面、重新进入投屏、麦克风与音量。再验证拔插 USB 时有线优先和无线回退。冷启动采样使用 `carplay-boot-report`，分别记录服务监听、投屏帧和首次显示。 [本地接口](IPC.md)

本地使用项目的 `artinchip-d21x-d213ecv-demo` 整机 QEMU，从本次 AIC8800D40／硬件认证固件生成 NAND 后端并冷启动至 `riscv64` Linux 串口。默认配置启动时报告 MFi 硬件不可用。将快照中的 `/etc/carplay/arguments` 设为逐行 `--lan` 与 `lo` 后，验证了 `S20carplay` 启停、两个 IPC socket 建立、Launcher 把显示规格从 1024×600 协商为 768×600、Launcher 终止后 PID 更新而 `carplayd` PID 保持，以及停止后两个 socket 清理。实机手机配对、USB/无线切换、MPP 显示及音频仍按上述板端用例验收。

CI 使用 `qemu-riscv64 -cpu thead-c906` 和配套 rootfs，执行解包后的 `carplayd` IPC 测试及 `carplay-launcher` 缺少 framebuffer 的启动测试。 [复现命令](LINUX.md)
