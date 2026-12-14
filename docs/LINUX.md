# 独立 Linux 应用

本文中的构建命令从 External Tree 根目录运行。D213 固件构建见[构建指南](build.md)。

GitHub Actions 为 Ubuntu 24.04 的 amd64 和 arm64 构建 `rt-carplay-demo`，每种架构的产物包括 `.deb` 和对应的源码归档。包内的 `carplayd` 提供 POSIX Receiver、USB（libusb）、BlueZ、ALSA 和 Linux I²C/软件认证。控制、状态和 H.264 通过本地 socket 暴露给其他项目。板级固件还提供独立的 LVGL/MPP `carplay-launcher`、启动服务和网络初始化。 [Linux CarPlay 本地接口](IPC.md)

ArtInChip D213ECV-DEMO-V4-0 使用 Luban V1.3.2 的 RISC-V 64 位工具链和板级运行库。要在空板安装系统，在 **D213 RISC-V firmware** 工作流中选择匹配无线模组和认证配置的 `D213ECV-DEMO-V4-0-riscv64-nand-<模组>-<认证配置>` 镜像。要在同版本板级系统上单独调试应用，可下载同一次构建的 `rt-carplay-demo-linux-riscv64-D213-<模组>-<认证配置>`，解压 Actions 附件后执行：

```sh
tar -xzf rt-carplay-demo-d213-riscv64.tar.gz
jq -er '.application_sha256 + "  usr/bin/rt-carplay-demo"' firmware-manifest.json | sha256sum -c -
jq -er '.carplay_programs_sha256 | to_entries[] | "\(.value)  usr/bin/\(.key)"' firmware-manifest.json | sha256sum -c -
```

归档保留程序的可执行权限。它依赖同一次构建的 D213 rootfs，包括 RISC-V LP64D 动态加载器、服务端的 USB/BlueZ/ALSA 运行库，以及 Launcher 的 `/usr/local/lib` 中的 MPP 运行库。同步应用前通过 `/etc/init.d/S20carplay stop` 停止固件服务，再将已校验的 `usr/bin/carplayd` 和 `usr/bin/carplay-launcher` 安装到板端 `/usr/bin`。恢复原配置时用 `/etc/init.d/S20carplay start` 启动。

四个无线模组与认证配置组合都在 CI 校验三个应用的 ELF、加载器、依赖和 SHA-256。CI 对解包后的 `carplayd` 执行 IPC 会话测试，并验证 `carplay-launcher` 的命令行和缺少 framebuffer 时的退出行为。可用带 `thead-c906` 的 `qemu-riscv64` 复现该步骤，第二个参数是解包目录。

```sh
sh scripts/test-d213-carplay /path/to/sdk/output/d211-carplay /path/to/extracted-archive
```

## 安装与运行

```sh
sudo apt install ./rt-carplay-demo_*_$(dpkg --print-architecture).deb
carplayd --version
carplayd --headless --lan lo --state-dir "$HOME/.local-carplay"
```

状态目录使用绝对路径，由当前账号拥有，权限为 `0700`。回环模式可验证 RTSP/mDNS 监听和控制 socket。接入物理设备时需要可用的 USB 配置或由系统管理的 AP、BlueZ 和网络接口，以及设备获授权的 MFi 认证身份。Linux 有线兼容性取决于内核能否提供手机需要的 Apple USB 配置和网络接口。`--headless` 关闭本地 ALSA，外部仍可接收 H.264。使用 `carplayd --help` 查看启动参数。Android Auto 调试子命令仍由 `rt-carplay-demo` 提供。

D213 板端可创建 `/etc/carplay/no-launcher` 并重启 `S20carplay`，以当前 USB、无线、认证和音频配置运行 `carplayd`。第三方 HMI 直接连接同一状态目录。集成指南提供无需手机的回环步骤、可在 D213 运行的 C 示例、Python 示例和板端恢复步骤。 [IPC v1 集成指南](IPC.md) · [启动顺序与可选依赖](ARCHITECTURE.md)

## 本地构建

```sh
sudo apt install build-essential cmake dpkg-dev libasound2-dev libglib2.0-dev libusb-1.0-0-dev openssl pkg-config python3 rsync
git submodule update --init --recursive
./build host-test
./build package-linux
```

包和源码归档位于 `output/linux-package/`。构建采用当前提交及其固定的组件版本。CI 在打包后解包并用包内的二进制验证回环 RTSP/mDNS、状态持久化和退出。板端及手机配对验证见 [硬件验证指南](VALIDATION.md)。

源码归档包含本仓库的构建脚本和对应的组件源码。解压后可离线使用 CMake 编译同一应用配置：

```sh
cmake -S components/rt-carplay-demo -B output/native -DCMAKE_BUILD_TYPE=Release \
  -DRTCP_MBEDTLS_DIR="$PWD/components/mbedtls" \
  -DRTCP_SOURCE_REVISION="$(cat components/rt-carplay/.source-revision)" \
  -DCARPLAY_ALSA=ON -DCARPLAY_USB=ON -DCARPLAY_BLUEZ=ON -DCARPLAY_BUILD_TESTS=ON \
  -DPROJECTION_ANDROIDAUTO=ON
cmake --build output/native --parallel
ctest --test-dir output/native --output-on-failure
```
## Android Auto 服务

含 Android Auto 的 D213 Linux 固件安装 `/etc/init.d/S95androidauto`。双协议默认启动 CarPlay，单协议默认等待手动启动。首次使用请核对 `date -u`，在 `/etc/androidauto/` 部署获授权的 `client.crt`、`client.key` 和 `gal-root.pem`。目录权限 `0700`，私钥由 root 持有且权限 `0600`。服务固定使用 `android-auto-ca` 严格验证和本地屏幕。

```sh
/etc/init.d/S95androidauto enable wireless compat
/etc/init.d/S95androidauto status
```

`enable wireless compat` 停止 CarPlay 并启动无线 Android Auto。仅在允许使用麦克风时选择 `compat`，否则可选 `identity`。`/etc/androidauto/boot-mode` 只保存传输方式，重启系统后回到 `baseline`。构建时可用 `ANDROID_AUTO_BOOT=wireless` 或 `ANDROID_AUTO_BOOT=usb` 预选传输方式。

### 首次 ChannelOpen 对照

在 Redmi Note 8 上，[实机验证](VALIDATION.md#支持矩阵)通过的配置为 `compat`。核对 UTC 和采集设备后，按接入方式选择一条重启命令。临时切换不改变开机选择。

```sh
date -u
cat /proc/asound/pcm
/etc/init.d/S95androidauto restart wireless compat default
/etc/init.d/S95androidauto restart usb compat default
/etc/init.d/S95androidauto status
```

| 配置 | 发现响应 | 采集 |
|---|---|---|
| `baseline` | 原字段 | 关闭 |
| `mic` | 原字段加通道 8 | 开启 |
| `compat` | 补齐描述字段并加通道 8 | 开启 |
| `identity` | 仅补齐描述字段 | 关闭 |

`identity` 和 `compat` 使用开发板测试描述 `Development board`、`2026`、`Luban-Lab-01`、`dev`，明确声明语音识别期间不支持本地媒体播放。它们不改变 TLS 身份。仅在允许采集时指定 `mic` 或 `compat`。`default` 可换为板上实际的 ALSA 采集 PCM，例如 `plughw:0,0`。设备打开成功才会看到 `mic=8`，收到手机请求后才启动采集。打开失败会打印 `could not open capture device`，可用 `restart wireless baseline` 恢复。不要用空设备冒充麦克风。

服务自动重试沿用本次配置。开机或未指定配置的 `restart` 恢复 `baseline`，`enable` 只保存传输方式。`Connected` 表示本地已发出响应。TCP 失败时查看 `AA TCP failure` 的 `op`、`errno`、`revents` 和 `epoch_ms`，`recv-eof` 表示读到流结束，`recv` 加 `ECONNRESET` 表示连接复位，`cancel` 表示本地取消。断开原因仍需对齐手机日志。

For the same experiment in the foreground, append `--discovery-info` for the lab metadata and `--capture PCM` for an authorized ALSA input. Combine both for `compat` or omit both for `baseline`. USB, wireless and loopback TCP use the same options. Service retries preserve the selection until restart. Boot defaults to capture off. Check the first accepted ChannelOpen and the video start separately.

| 同一脚本的参数 | 行为 |
|---|---|
| `start wireless` 或 `start usb` | 服务停止时临时启动，不改变开机选择 |
| `stop` | 停止接收器并释放资源，保留开机选择 |
| `pair` | 从当前串口查看待确认的设备和请求，核对后输入 `yes`，其他输入拒绝 |
| `discover` | 保持热点、DHCP 和 RFCOMM 监听，重新开放 120 秒蓝牙配对窗口 |
| `start` | 按已保存的 Android Auto 模式启动，未启用时跳过 |
| `restart` 或 `restart usb` | 重启当前模式或临时切换模式 |
| `disable` | 停止并清除自启选择，双协议系统立即恢复 CarPlay |

无线服务使用 `wlan0`、信道 36 和 `hci0`。请在当地允许使用该信道时启用。看到 `AA hci0 UUID verified` 后，在手机蓝牙列表选择 `Luban-AA`。无线服务启用 `--listen`，120 秒后关闭新配对和可发现状态，已配对手机仍可连接。若要添加手机，执行 `/etc/init.d/S95androidauto discover`。投屏退出、WPP 失败或依赖进程退出后，守护进程仍会清理并重新启动接收器，重试间隔上限 8 秒。

服务默认通过 `--hfp` 启动 BlueALSA 3.1.0 的 `hfp-hf`，车机提供 Hands-Free（111E），手机提供 Audio Gateway（111F）。`AA hci0 HFP HF UUID 111e verified` 只证明本地发布成功。手机连接时分别确认 HFP 和 Android Auto 的授权请求。`AA BlueALSA HFP PCM update` 表示收到音频参数变化，`AA BlueZ RFCOMM NewConnection` 表示 BlueZ 将 Android Auto 连接交给接收器。只有 `AA BlueZ paired RFCOMM accepted` 才表明通过车机配对及加密检查。当前未接入 SCO 通话音频路由，测试时请勿依赖车机接听电话。

对照测试可执行 `touch /etc/androidauto/no-hfp` 后 `/etc/init.d/S95androidauto restart wireless compat`。删除此文件并用相同命令重启服务恢复 HFP。

手机和车机分别确认。若触屏不可用，看到 `RequestConfirmation` 后在同一串口执行 `/etc/init.d/S95androidauto pair`，核对设备和手机上的六位数字后输入小写 `yes` 并回车。若随后出现 `AuthorizeService`，再次执行 `pair` 并核对服务请求。每个请求从 BlueZ 发起时起限时 20 秒，串口和触屏任选一个。命令不会延长期限或批准下一次请求。查看 `AA BlueZ request confirmed (serial)` 确认处理结果。`declined (timeout)` 表示超时，`declined (Cancel)` 表示 BlueZ 取消请求。

`status` 报告开机选择、守护进程、传输方式和当前配置。默认日志保留连接阶段、TLS 结果、视频通道、首包和错误。需要逐帧诊断时执行 `AA_TRACE=1 /etc/init.d/S95androidauto restart wireless compat`。复测前用不带环境变量的相同重启命令关闭跟踪。要运行下方前台诊断命令，先停止当前投屏服务。

## Android Auto video receiver

在 D213 上选择前台运行模式。双协议固件先运行 `/etc/init.d/S20carplay stop`，退出后用 `/etc/init.d/S20carplay start` 恢复。仅 Android Auto 的固件没有这个服务。以下参数名来自 `rt-carplay-demo --help`。

| 参数 | 用法 |
| --- | --- |
| `androidauto-usb auto` | 自动选择 USB 路由，多个设备时用 `1-2` 一类的物理端口路径替代 `auto` |
| `androidauto-tcp 5277` | 主动连接本机回环端口，先准备相应转发 |
| `androidauto-wireless wlan0 --bootstrap-only` | 无线实验：只验证至手机主动连入 TCP 5288，无需证书 |
| `androidauto-wireless wlan0` | 后接 TLS 参数，继续验证投屏。两种无线模式均可在末尾指定 `--channel 36` 或 `--channel 6` |
| `CERT.pem KEY.pem CA.pem PEER_NAME` | 按此顺序提供客户端证书、私钥、信任链与预期对端名。私钥由当前用户持有，组和其他用户不能有访问权限 |
| `--state-dir DIR` | 使用当前用户所有、权限 `0700` 的绝对路径，默认 `/var/lib/carplay` |
| `--playback PCM`、`--capture PCM` | 分别选择 ALSA 播放和采集设备。`--mic-status-first` 只与 `--capture` 一起使用 |
| `--dashboard` | 显示本地媒体界面，仍需把视频标准输出重定向到文件或管道 |
| `--display` | 启用 D213 MPP 显示及本地界面，可直接在终端运行。主机原生包没有该选项 |

For wired operation, use `/etc/init.d/S95androidauto restart usb compat` with an authorized capture device. Check the AOA route, TLS verification and video ChannelOpen. An occasional empty USB read timeout during discovery is normal. Use `lsusb -t` to identify the route if several phones are attached. The foreground command accepts a physical route in place of `auto`.

Both D213 radio defconfigs enable `BR2_PACKAGE_RT_CARPLAY` and `BR2_PACKAGE_RT_ANDROIDAUTO`. Use `./build firmware --protocol androidauto` for a foreground USB/TCP/wireless receiver without the CarPlay service or `--protocol carplay` for CarPlay alone. The default `dual` build shares one TLS implementation and starts the CarPlay service. Stop that service before starting the Android Auto receiver.

### D213 无线启动与验收

使用串口或有线网络操作，不要通过即将切换为热点的 `wlan0` 登录。双协议系统先停止 `S20carplay`。用 `rt-carplay-demo --help` 确认包含 `androidauto-wireless`。运行 `date -u`、`iw dev`、`iw list`、`ip addr`、`ip route` 和 `bluetoothctl show`，确认时钟正确、无线接口空闲、驱动支持 AP、目标信道允许发射、`192.168.75.0/24` 未占用且蓝牙控制器可用。

**单串口测试** 先退出 `bluetoothctl`，回到 `[aic@] #`。确认之前的后台实例已经退出。以 root 在前台执行，不加 `&`，不要重定向标准输入。

```sh
rt-carplay-demo androidauto-wireless wlan0 --bootstrap-only --channel 36 --pair
```

`--pair` 临时上电 `hci0`，设置别名 `Luban-AA`，注册默认 BlueZ 代理并核对本地 Android Auto UUID，随后开启可配对和可发现状态。手机选择 `Luban-AA`。核对设备和手机显示的配对码后，每次提示在 20 秒内输入 `yes` 并回车。其他输入、取消或超时均拒绝。配对记录保留，已配对手机可能只请求 Android Auto 服务授权。程序退出时尝试恢复原控制器状态。已有外部代理时可省略 `--pair`，由外部管理上电、发现和授权。

| 最后观察点 | 下一步检查 |
| --- | --- |
| `AA starting hostapd` | 默认 36/5180 MHz。确认没有其他 AP 管理进程。当地允许时可用 `--channel 6` 对照，手机未必支持 2.4 GHz 无线投屏。不要修改监管限制。 |
| `AA AP enabled` | 表示 AP 状态和频率已核对、DHCP 进程已启动，不代表已发出租约。检查系统 D-Bus 和 `bluetoothd`。 |
| `AA BlueZ RegisterProfile accepted` | BlueZ 已接受注册请求。`--pair` 还会检查 `hci0` 上的 UUID，缺失时报告 `UUID missing`。 |
| `AA hci0 UUID verified` | 默认前台等待 120 秒。留意 `Connected`、`Paired`、`ServicesResolved` 变化。配对不等于手机已打开 RFCOMM 9。前台可在 `--pair` 后增加 `--listen --hfp` 对照服务行为。 |
| `AA BlueZ paired RFCOMM accepted` | 检查 WPP 6.0 版本应答（消息 5、状态 0），记录失败消息号。暂不支持 setup-info 11。 |
| `AA WPP credentials transmitted` | 此时仍需确认关联和 DHCP。另用 `iw dev wlan0 station dump` 检查关联，手机网络详情核对地址是否为 `192.168.75.20` 至 `.39`。WPP 和 TCP 共用 60 秒期限。 |
| `AA wireless TCP accepted` | 手机已接入 `192.168.75.1:5288`，无需 ADB 转发。仅启动测试到此退出并拆除热点，不能据此认定 TLS 或投屏成功。 |

**完整投屏：** 配置经授权且匹配的测试身份、CA 和正确的系统时间。再次启动后从手机重新连接。程序每次生成新热点，不沿用上次密码。

```sh
rt-carplay-demo androidauto-wireless wlan0 \
  /etc/androidauto/client.crt /etc/androidauto/client.key /etc/androidauto/gal-root.pem \
  - --trust android-auto-ca --channel 36 --display --pair --listen --hfp \
  --discovery-info --capture default
```

与 USB、回环 TCP 对照时，保持同一手机、应用版本、TLS 策略、显示、音频和触摸设备。分别保存标准错误，比较 `AA discovery`、`AA SDP hex=` 和首个不同的入站消息。三种传输均请求 AAP 1.7、H.264 800×480@30，首次通道打开后才主动发空闲 Ping。`Connected` 只表示本地已发出发现响应。依次核对 `AA TLS complete=1` 和 `verify=0x00000000`、视频 `AA ChannelOpen`、`AA video Start H.264`、`AA first H.264 payload`、实际画面和触摸响应。首包可能只有参数集。持续串口 trace 会影响时序，复测时可关闭。

断开手机或按 Ctrl+C，让程序正常清理。检查 `ip addr show dev wlan0` 不再包含 `192.168.75.1`，确认本次启动的 `hostapd` 和 `udhcpd` 已退出，再执行同一命令验证第二次连接。当前不自动重连。完成后恢复蓝牙原状态并退出代理，双协议系统恢复 `/etc/init.d/S20carplay start`。

For board acceptance, check `rt-carplay-demo --help` for `androidauto-tcp`, provide a localhost forward to the test phone and provision the client PEM identity, CA and expected TLS peer name. Capture to a writable filesystem using `rt-carplay-demo androidauto-tcp 5277 client.pem client.key ca.pem peer.example > /mnt/sdcard/aa.h264`. Inspect the elementary stream with `ffprobe -f h264 /mnt/sdcard/aa.h264`. Check dimensions, timestamps in the decoder, visual continuity and recovery across a disconnect and fresh invocation. Stdout carries only elementary stream bytes, so transport timestamps require separate instrumentation. This acceptance path does not exercise Bluetooth bootstrap, automatic switching or the board's MPP presentation path. The native test drives an independent TLS peer through the installed application's protocol entry point.

For the D213 screen, release the running receiver service and use the same command with `--display` after the TLS peer name, without stdout redirection. USB and TCP share this option. Check for a `video source` log with the decoded, viewport and output dimensions, compare with the actual picture, and verify that teardown restores the local display. The board build enables the ArtInChip MPP decoder and LVGL launcher. Image and QEMU checks cover linkage, receiver startup and failure handling. Visible frames and focus transitions require a board and video source.

Connect the evdev touchscreen before starting the display session. After the phone binds its input channel, press, drag and release inside the video rectangle. In Fusion mode check that the local dashboard strip retains local input. Move a held finger outside the video, release it, then begin a fresh gesture inside. Repeat after disconnecting the input device. Record the firmware hash, phone version, layout and observed coordinates for physical acceptance.

In both Fullscreen and Fusion, pinch on a map that supports zoom. Lift the first finger and continue dragging with the second, then repeat in reverse order. Hold one finger on the local strip while dragging the other inside the projected map. Unplug during a two-finger gesture and verify that the next session starts with no held pointers.

On a type-B panel, use `evtest /dev/input/eventN` to check `ABS_MT_SLOT` and the number of active tracking IDs. For Android Auto, place up to five fingers inside the projected area, lift a middle contact, then move the others. Record the input trace alongside the phone's response. System gestures and applications may consume different numbers of contacts.

Add `--playback default` to the foreground USB or TCP command to use the board ALSA output. Confirm the intended card in `/proc/asound/cards`. Play music, trigger a navigation prompt, listen for media attenuation during speech, release audio focus, then reconnect. Record the card, phone version, observed interruptions and `cat /proc/asound/card*/pcm*p/sub*/status` while streaming. CI exercises all three output channels using a synthetic peer and an ALSA recording on the packaged RISC-V binary.

For microphone acceptance add `--capture default`, start a voice assistant request, speak a known phrase, dismiss the assistant and repeat while music plays. Check `cat /proc/asound/card*/pcm*c/sub*/status` during and after capture. Record the phone build, ALSA device and whether the phone receives both requests after reconnecting. CI uses a synthetic microphone and delays uplink ACKs during downlink playback.
