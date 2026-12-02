# 独立 Linux 应用

GitHub Actions 为 Ubuntu 24.04 的 amd64 和 arm64 构建 `rt-carplay-demo`，每种架构的产物包括 `.deb` 和对应的源码归档。应用包含 POSIX Receiver、USB（libusb）、BlueZ 集成、ALSA 以及 Linux I²C/软件认证支持。D213 的 LVGL Launcher、MPP 视频渲染、启动服务和网络初始化由板级固件提供。Linux 包适用于无界面 Receiver、协议集成和 Linux 主机上的开发验证。

ArtInChip D213ECV-DEMO-V4-0 使用 Luban V1.3.2 的 RISC-V 64 位工具链和板级运行库。要在空板安装系统，在 **D213 RISC-V firmware** 工作流中选择匹配无线模组和认证配置的 `D213ECV-DEMO-V4-0-riscv64-nand-<模组>-<认证配置>` 镜像。要在同版本板级系统上单独调试应用，可下载同一次构建的 `rt-carplay-demo-linux-riscv64-D213-<模组>-<认证配置>`，解压 Actions 附件后执行：

```sh
tar -xzf rt-carplay-demo-d213-riscv64.tar.gz
jq -er '.application_sha256 + "  usr/bin/rt-carplay-demo"' firmware-manifest.json | sha256sum -c -
```

归档保留程序的可执行权限。板端调试时使用固件中的 `/usr/local/lib`（MPP）、显示、音频驱动及启动配置。CI 使用匹配的 rootfs 在 QEMU C906 下运行解包后的程序。

## 安装与运行

```sh
sudo apt install ./rt-carplay-demo_*_$(dpkg --print-architecture).deb
rt-carplay-demo --version
rt-carplay-demo --headless --lan lo --state-dir "$HOME/.local-carplay"
```

状态目录使用绝对路径，由当前账号拥有，权限为 `0700`。回环模式可验证 RTSP/mDNS 监听。接入物理设备时需要可用的 USB 配置或由系统管理的 AP、BlueZ 和网络接口，以及设备获授权的 MFi 认证身份。Linux 有线兼容性取决于内核能否提供手机需要的 Apple USB 配置和网络接口。`--headless` 关闭本地媒体输入输出。使用 `rt-carplay-demo --help` 查看接口、认证和媒体参数。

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
  -DCARPLAY_ALSA=ON -DCARPLAY_USB=ON -DCARPLAY_BLUEZ=ON -DCARPLAY_BUILD_TESTS=ON
cmake --build output/native --parallel
ctest --test-dir output/native --output-on-failure
```
## Android Auto video receiver

For a wired phone, use `lsusb -t` to identify its physical route. For example, `rt-carplay-demo androidauto-usb 1-2 client.pem client.key ca.pem peer.example > /mnt/sdcard/aa.h264` selects bus 1, port 2. Monitor `dmesg -w` on another console. Expect the phone to re-enumerate on the same port with a Google accessory device ID and for the application to claim its bulk interface. On unplug the command should exit and release the interface. Repeat on the same route to check a fresh session. The packaged receiver and native USB route tests cover this code. D213 USB timing, actual Android trust provisioning and frame presentation await hardware validation.

Both D213 radio defconfigs enable `BR2_PACKAGE_RT_CARPLAY_DEMO_ANDROIDAUTO`. Clear it for a CarPlay-only application. The enabled build links CarPlay and Android Auto against the same mbedTLS configuration. The firmware manifest records the Android Auto SDK revision. The running system service uses the existing CarPlay configuration. Android Auto TCP is a foreground developer-mode entry point.

For board acceptance, check `rt-carplay-demo --help` for `androidauto-tcp`, provide a localhost forward to the test phone and provision the client PEM identity, CA and expected TLS peer name. Capture to a writable filesystem using `rt-carplay-demo androidauto-tcp 5277 client.pem client.key ca.pem peer.example > /mnt/sdcard/aa.h264`. Inspect the elementary stream with `ffprobe -f h264 /mnt/sdcard/aa.h264`. Check dimensions, timestamps in the decoder, visual continuity and recovery across a disconnect and fresh invocation. Stdout carries only elementary stream bytes, so transport timestamps require separate instrumentation. This acceptance path does not exercise Bluetooth bootstrap, automatic switching or the board's MPP presentation path. The native test drives an independent TLS peer through the installed application's protocol entry point.

For the D213 screen, release the running receiver service and use the same command with `--display` after the TLS peer name, without stdout redirection. USB and TCP share this option. Check for a `video source` log with the decoded, viewport and output dimensions, compare with the actual picture, and verify that teardown restores the local display. The board build enables the ArtInChip MPP decoder and LVGL launcher. Image and QEMU checks cover linkage, receiver startup and failure handling. Visible frames and focus transitions require a board and video source.

Connect the evdev touchscreen before starting the display session. After the phone binds its input channel, press, drag and release inside the video rectangle. In Fusion mode check that the local dashboard strip retains local input. Move a held finger outside the video, release it, then begin a fresh gesture inside. Repeat after disconnecting the input device. Record the firmware hash, phone version, layout and observed coordinates for physical acceptance.

In both Fullscreen and Fusion, pinch on a map that supports zoom. Lift the first finger and continue dragging with the second, then repeat in reverse order. Hold one finger on the local strip while dragging the other inside the projected map. Unplug during a two-finger gesture and verify that the next session starts with no held pointers.

On a type-B panel, use `evtest /dev/input/eventN` to check `ABS_MT_SLOT` and the number of active tracking IDs. For Android Auto, place up to five fingers inside the projected area, lift a middle contact, then move the others. Record the input trace alongside the phone's response. System gestures and applications may consume different numbers of contacts.

Add `--playback default` to the foreground USB or TCP command to use the board ALSA output. Confirm the intended card in `/proc/asound/cards`. Play music, trigger a navigation prompt, listen for media attenuation during speech, release audio focus, then reconnect. Record the card, phone version, observed interruptions and `cat /proc/asound/card*/pcm*p/sub*/status` while streaming. CI exercises all three output channels using a synthetic peer and an ALSA recording on the packaged RISC-V binary.

For microphone acceptance add `--capture default`, start a voice assistant request, speak a known phrase, dismiss the assistant and repeat while music plays. Check `cat /proc/asound/card*/pcm*c/sub*/status` during and after capture. Record the phone build, ALSA device and whether the phone receives both requests after reconnecting. CI uses a synthetic microphone and delays uplink ACKs during downlink playback.
