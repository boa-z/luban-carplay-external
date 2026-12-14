# D213 构建与配置

[文档主页](README.md) · [配置项与增量构建](configuration.md) · [SDK 接入](sdk.md)

本工程使用 ArtInChip Luban V1.3.2、Linux 5.10 和原厂 RISC-V 工具链，为 **D213ECV-DEMO-V4-0** 生成完整 128 MiB SPI NAND 固件。SDK 使用的板名为 `d211/demo128_nand`。首个目标镜像适用于 2 KiB 页、128 KiB 擦除块。上板验收状态见[验证记录](VALIDATION.md)。

本仓库是 Luban 的独立 External Tree。Ubuntu 24.04 可构建原生 `rt-carplay-demo` Debian 包，安装、运行与硬件要求见 [独立 Linux 应用](LINUX.md)。

## 构建

使用 x86-64 Debian 或 Ubuntu。安装 GCC/G++、Make、CMake、Git、Git LFS、Python 3、rsync、curl、bc、bison、flex、gawk、cpio、fakeroot、file、libncurses-dev、libssl-dev、dosfstools、mtools、pkg-config、unzip、wget 和 xz-utils。SDK 的目标工具链通过 Git LFS 获取，大部分依赖缓存随仓库提供。首次获取 LVGL 使用网络及固定 SHA-256 校验。

```sh
git clone https://github.com/boa-z/luban-carplay.git
cd luban-carplay
git submodule update --init --recursive
git lfs pull --include=toolchain/riscv64-linux-glibc-x86_64-V2.10.1.tar.gz --exclude= origin
./carplay/build host-test
env -u CARPLAY_OUTPUT JOBS=8 ./carplay/build firmware
(cd output/d211-carplay/images && sha256sum -c SHA256SUMS)
```

也可将本仓库单独检出，再通过 `CARPLAY_SDK_ROOT=/绝对路径/luban-carplay ./build firmware` 使用兼容的 SDK。SDK 主分支通过 `carplay/` 子模块固定经过集成的版本。独立检出后运行 `git submodule update --init --recursive` 获取组件。

## 选择协议和开发模式

在 SDK 根目录执行以下命令。`configure`、`app` 和 `firmware` 都支持 `--protocol` 和 `--dev`。默认构建双协议版本，使用 External Tree 已提交的 gitlink。

| 命令 | 默认模组的输出目录 | 运行方式 |
| --- | --- | --- |
| `./carplay/build firmware --protocol dual` | `output/d211-carplay` | 默认自启 CarPlay，可改为 Android Auto 无线或 USB 服务 |
| `./carplay/build firmware --protocol carplay` | `output/d211-carplay-only` | 仅 CarPlay 服务和 Launcher，另有调试程序 |
| `./carplay/build firmware --protocol androidauto` | `output/d211-carplay-androidauto` | 安装 Android Auto 服务，默认手动启动，支持无线或 USB 自启 |

Android Auto 单协议镜像不加载 Apple USB 枚举扩展，也不需要 MFi 配置。构建含 Android Auto 的固件时，`ANDROID_AUTO_BOOT` 可设为 `wireless`、`usb` 或 `off`（默认）。例如 `ANDROID_AUTO_BOOT=wireless ./carplay/build firmware --protocol dual` 在首次启动时由 Android Auto 接管投屏。选择自启不会提供 TLS 身份，缺失时服务停止并在串口提示。部署后也可在板端切换并保存选择，见 [服务管理](LINUX.md#android-auto-服务)。

```sh
./carplay/build app --protocol dual --dev
RTAA_SRC=/absolute/path/to/rt-androidauto ./carplay/build app --protocol androidauto --dev
./carplay/build firmware --protocol dual --release
```

`--dev` 使用组件工作区内已跟踪和未忽略的新增文件。可通过 `RTCP_SRC`、`RTAA_SRC` 和 `PROJECTION_APP_SRC` 指定其他 Git 检出目录。`--release` 使用 `HEAD:components/<name>` 对应的提交，忽略本地覆盖。每种协议组合使用独立输出目录。固件清单的 `protocols`、`source_mode` 和 `components` 记录实际选择，工作区有改动的组件版本后附 `-dirty`。

## 集成协议库

在 SDK 根目录执行 `./carplay/build sdk --protocol dual`，也可以在独立 External Tree 中执行 `./build sdk --protocol dual`。命令仅构建主机静态库和头文件，无需 Luban 交叉工具链。最后两行给出 CMake 和 pkg-config 搜索路径。可选 `--dev`、`--protocol carplay` 或 `--protocol androidauto`。例如在 SDK 根目录编译一个独立的 Android Auto 应用示例：

```sh
./carplay/build sdk --protocol androidauto
cmake -S carplay/components/rt-androidauto/examples/installed -B /tmp/receiver-geometry \
    -DCMAKE_PREFIX_PATH="$PWD/carplay/output/sdk-androidauto-pin/prefix"
cmake --build /tmp/receiver-geometry
```

`BR2_PACKAGE_RT_CARPLAY` 和 `BR2_PACKAGE_RT_ANDROIDAUTO` 可独立选择。第三方 Buildroot 应用在 `*_DEPENDENCIES` 中加入 `rt-carplay` 或 `rt-androidauto`，通过 staging 中的 CMake 包或 pkg-config 链接。`BR2_PACKAGE_RT_CARPLAY_DEMO` 单独控制参考应用。配置默认产品后，可直接运行 `make O="$PWD/output/d211-carplay" LUBAN_EXTERNAL="$PWD/carplay" rt-androidauto` 构建协议包及其依赖。

| SDK | CMake | 链接目标 | pkg-config |
| --- | --- | --- | --- |
| [CarPlay 示例](../components/rt-carplay/examples/installed) | `find_package(rtcarplay CONFIG REQUIRED)` | `rtcarplay::core`、`rtcarplay::linux` | `rtcarplay` |
| [Android Auto 示例](../components/rt-androidauto/examples/installed) | `find_package(rtandroidauto CONFIG REQUIRED)` | `rtandroidauto::core` | `rtandroidauto` |

双协议包共用 `rtcarplay::tls`。单独选择 Android Auto 时，`rt-androidauto` 使用自己的 Mbed TLS 静态库。两个 SDK 的公开接口可独立使用。D213 参考应用仍从 `rt-carplay` 源码复用平台头文件、时钟、显示布局和 PCM 处理，单协议 Android Auto 清单将这部分标为 `media-helpers`。

## 构建目标与无线模组

`host-test` 在 `output/carplay-host` 构建 Receiver 和原生 Demo。它验证 Release 协议测试及回环 RTSP、mDNS、身份持久化、单实例锁和退出。`configure` 初始化专用配置。`app` 更新目标应用和它的依赖。`firmware` 构建完整镜像并校验板型、NAND 分区、组件 CRC、ELF ABI 和依赖、内核配置及设备树。`CARPLAY_OUTPUT` 可指定独立固件输出目录。Buildroot 复用已有缓存和构建目录，应用补丁、内核及 U-Boot 输入变动会使相应构建阶段重新运行。SDK 打包包含时间相关元数据，重建产物的字节哈希可能发生变化。

无线模组选用独立的 Buildroot defconfig，认证配置可以独立组合。构建输出保留 SDK 生成的 `d211_demo128_nand_page_2k_block_128k_v1.0.0.img` 文件名。

| `CARPLAY_RADIO` | defconfig | 硬件认证输出 | 软件认证输出 |
| --- | --- | --- | --- |
| `aic8800d40`（默认） | `d211_demo128_nand_carplay_aic8800d40_defconfig` | `output/d211-carplay/images/` | `output/d211-carplay-software/images/` |
| `rtl8733bs` | `d211_demo128_nand_carplay_rtl8733bs_defconfig` | `output/d211-carplay-rtl8733bs/images/` | `output/d211-carplay-rtl8733bs-software/images/` |

`CARPLAY_AUTH_PROFILE=hardware` 使用 I²C MFi 2.0C / 3.0，`CARPLAY_AUTH_PROFILE=software` 使用 DiPlay LOCAL 兼容的 Classic AuthV3 和设备获授权的 P-256 身份。AIC8800D40 使用 BSP AIC SDIO 驱动和 UART7 H4。RTL8733BS 使用 BSP `8733bs` SDIO 模块和 UART7 H5，由固定版本的 `rtk_hciattach` 加载模组固件。

```sh
CARPLAY_AUTH_PROFILE=software ./carplay/build firmware
(cd output/d211-carplay-software/images && sha256sum -c SHA256SUMS)
CARPLAY_RADIO=rtl8733bs ./carplay/build firmware
(cd output/d211-carplay-rtl8733bs/images && sha256sum -c SHA256SUMS)
```

Luban SDK 的 CI 为四种组合分别上传 `D213ECV-DEMO-V4-0-linux-nand-<模组>-<认证>`。每个产物含镜像、`SHA256SUMS` 和 `firmware-manifest.json`。Manifest 分别记录 SDK、External Tree 和组件版本，以及无线模组、认证配置、配置和补丁哈希、应用和镜像哈希。

选择 CarPlay 自启时，D213 启动 `carplayd`、独立的 `carplay-launcher` 和 `wlan0` 上的无线接入。服务管理有线及无线 CarPlay，Launcher 通过本地接口取状态、投屏和处理触摸。无线服务和配对客户端就绪后自动打开 120 秒的蓝牙配对窗口，之后可在 Phone Hub 或设置页重新打开。首次配对仍需确认配对码。`/etc/carplay/ap-interface` 可指定专用 Wi-Fi 网口，空文件选择仅有线。使用 `/etc/carplay/arguments` 时由该文件提供完整的应用参数。变更后运行 `/etc/init.d/S20carplay restart`。 [启动与依赖架构](ARCHITECTURE.md) · [Linux CarPlay 本地接口](IPC.md)

软件版使用 `/var/lib/carplay-mfi/certificate.p7b`（PKCS#7 DER，最大 1536 字节）和 `/var/lib/carplay-mfi/identity.pk8`（未加密的 P-256 PKCS#8 DER，属主为服务账户，权限 `0600`）。镜像只创建空的私有配置目录。凭据由产品部署过程另行配置，缺失或不匹配时本地 Launcher 仍可运行，CarPlay 等待身份就绪。上板步骤见[认证配置验收](VALIDATION.md#认证配置验收)。

软件版内置 `/usr/share/carplay/diplay-local.args` 作为默认启动参数，源码位于 [`board/d211/diplay-local.args`](../board/d211/diplay-local.args)。两种软件版 CI 产物都附带同一份配置，`firmware-manifest.json` 的 `authentication_configuration` 记录源代码链接及配置的 SHA-256。[DiPlay LOCAL 参考源码](https://github.com/shihabal3amri/DiPlay/blob/32f00ff21790a4a57315f02714932d5d59fdfe54/shared/src/main/java/com/shilapi/xcertplay/mfi/LocalMfiAuthenticationClient.kt)

内部开发板可在本机构建时集成该设备获授权的身份，刷入完整 NAND 镜像后即可由服务读取，无需在板端另行复制。凭据目录位于仓库外，包含上述两个文件，由构建用户读取。

```sh
./carplay/build firmware-private /absolute/path/to/device-identity
```

私有镜像默认使用 AIC8800D40，产物保留 SDK 原始文件名，位于 `output/d211-carplay-software-private/images/`。使用 `CARPLAY_RADIO=rtl8733bs` 时对应 `output/d211-carplay-rtl8733bs-software-private/images/`。Manifest 中的 `authentication_identity_embedded` 标识是否包含身份。私有镜像和构建目录含可提取的设备私钥，按凭据材料保管，仅分发给获授权的设备和人员。GitHub Actions 发布的软件固件只含 DiPlay LOCAL 启动配置。`MFi software provider unavailable (-6)` 表示软件认证找不到所配置的证书或私钥。

Linux 与 RT-Thread 共用 Phone Hub、手机详情和设置的 LVGL 页面布局与组件。Linux 适配提供 PC7 PWM 背光、音量、麦克风静音、界面语言、CarPlay 外观、投屏布局和 30/60 FPS 请求设置。网络与时间页面当前显示状态，Linux 的 Wi-Fi STA 管理、时钟设置、GNSS 仿真和 OTA 控件仍待接入。

开发板执行 `carplay-boot-report` 可导出本次启动的就绪时间。`carplay/scripts/boot-report.py` 比较多次上板记录。配对阶段以 `carplay-pair` 开头单独记录，详见 [硬件验证指南](VALIDATION.md)。

## 平台分工

- `rt-carplay` 负责 Receiver、AirPlay、iAP2、USBMUX/Lockdown、协议媒体处理和 POSIX 端口。Linux 的监听套接字在绑定端口前限定到会话对应的网口。
- `rt-carplay-demo` 提供 Linux 服务和 Launcher。`carplayd` 的主线程持有 Receiver、BlueZ 和无线 iAP2。USB 工作线程处理 Lockdown 和 USB iAP2，通过端点代次发布可用的 IPv6 链路。USB 可用时优先使用 USB，旧 Receiver 完整退出后才启动新 Receiver。`carplay-launcher` 持有 evdev、LVGL 和 MPP。服务内的 ALSA 和 Launcher 内的 MPP/VSync 各由独立线程处理，跨进程视频使用有界队列。
- `rt-androidauto` 提供 Android Auto 接收器和 WPP 状态机。D213 参考应用启用 AOA USB、回环 TCP、[无线实验模式](LINUX.md#d213-无线启动与验收)、音频和本地显示。独立应用使用 `-DANDROID_AUTO_WIRELESS=ON` 启用 GIO/BlueZ 接入。
- 本仓库保存 gitlink、设备树补充、启动服务和打包校验。组件发布后更新对应的 gitlink。BlueZ 和 hostapd 的产品补丁仅用于含 CarPlay 的镜像。

Demo 的 `ui/launcher_layout` 为两端构造同一套 Dashboard、Phone Hub 连接、媒体和导航卡片，复用 LVGL 主题、字体和仪表。布局只依赖 LVGL 与共享 UI 代码。Linux 的 `platform/linux/launcher.c` 和 RT-Thread 的 `ui/lvgl_launcher.c` 在各自的 UI 线程把状态更新到这些控件，并处理平台连接入口、触摸与显示切换。Linux 设置页使用相同的选项卡和列表控件，当前提供本地主题切换。`app/fusion_display` 为媒体线程和 UI 提供有同步保护的投屏区域快照。

从全屏 CarPlay 返回时，打开 CarPlay 的应用列表，点击 `rt-carplay` 回到车机 Dashboard。Fusion 模式可直接点击右栏的 `Dashboard`。从车机 `Phone Hub` 点击 `Full screen` 或 `Fusion` 恢复投屏。

## 依赖选择

| 组件 | 版本与集成 |
| --- | --- |
| Receiver / Demo | `git submodule status --cached components` 显示固定版本。实际固件版本见 `firmware-manifest.json`。 |
| LVGL | 9.1.0，固定 `e1c0b21b` 并校验归档哈希。静态链接进 Demo，复用 Demo 的 launcher 布局、系统导航、主题、字体和图标。 |
| Mbed TLS | 2.28.10，固定 `2fc8413b`，静态链接到 Receiver。系统组件保留其各自的 TLS 依赖。 |
| BlueZ / GLib | SDK 的 BlueZ 5.62、GLib 2.68.4。CarPlay 从源码构建 BlueZ，通过 External Tree 补丁发布与 Luban-Lite 一致的 Classic 发现 UUID。Demo 使用 Profile1 和 Agent1，配对通过 LVGL 确认。 |
| RTL8733BS Bluetooth | 仅 RTL8733BS 镜像包含 `spacemit-com/rtk_hciattach` `8209100b` 及 SDK 的 `rtl8733bs_bt_fw` 1.0。对照 Linux 主线 `7cd8495c0` 和 5.10.275 `99112ea8`，两者的 `btrtl` 与 H5 设备表均未提供 RTL8733BS 专用固件装载。 |
| hostapd / wpa_supplicant | SDK 的 2.10 / 2.9。CarPlay 从源码构建 hostapd，使用 nl80211 和显式配置的 Apple Vendor IE。STA 由板上网络管理组件负责。 |
| libusb / USBMUX | SDK libusb 1.0.23，复用 Receiver 的 USBMUX、Lockdown 和证书逻辑。应用直接占用手机 USBMUX 接口，板上无需另启 usbmuxd。 |
| ALSA / 编解码 | SDK 的 alsa-lib 1.2.6。复用 Receiver 的音频格式与软件解码，设备输入输出走独立的 PCM 后端。视频使用 SDK AIC MPP H.264 解码器。 |
| 服务发现 | Receiver mDNS 在服务网口发布 `_airplay._tcp`。有线端点经 iAP2 交换。 |

这些版本以当前 SDK 的 ABI 和实际构建结果为依据。升级 Mbed TLS、LVGL、BlueZ 或无线组件时，需重跑配对、发现、媒体和重连用例。AIC MPP 安装在 `/usr/local/lib`，目标应用使用相对运行时库路径装载其依赖。

## D213 RISC-V CI 固件

在本仓库的 Actions 中打开 **D213 RISC-V firmware**，按开发板无线模组（`aic8800d40` 或 `rtl8733bs`）和认证配置（`hardware` 或 `software`）下载 `D213ECV-DEMO-V4-0-riscv64-nand-<模组>-<认证配置>`。解压后运行 `sha256sum -c SHA256SUMS`，使用校验通过的 `d211_*.img` 烧录 D213ECV-DEMO-V4-0 NAND 板。`firmware-manifest.json` 记录 SDK、External Tree 和协议组件版本。CI 检查应用的 RISC-V 64 位 ABI、目标运行库和固件镜像。上板启动、连接手机和媒体验收见 [VALIDATION.md](VALIDATION.md)。

CI 还用 QEMU C906 启动该固件中的应用，以合成 TCP 对端验证 Android Auto 双向 TLS、服务发现、视频数据接收、ACK 和关闭。

## SDK 同步

共同基线为 `42fe3bc9e26ff28f9fdc2147b7a497dbbf8fd3a5`。在 SDK 仓库使用 `upstream/master` 跟踪原厂 SDK 主线。本地运行 `./carplay/scripts/check-upstream --fetch` 检查候选更新及差异。逐项审核下表的修改，运行 Host Test 和完整构建，再按[硬件验收](VALIDATION.md)复测涉及的驱动。

构建入口通过 SDK 原生的 `LUBAN_EXTERNAL` 参数加载 CarPlay。D211 的内核配置片段和 host OpenSSL 依赖由 External Tree 在 CarPlay 板级配置下启用。

| SDK 路径 | 修改原因及影响 |
| --- | --- |
| `tools/support/kconfig/lxdialog/check-lxdialog.sh` | 使用带返回类型的探测程序，兼容新版 GCC。 |
| `package/utils/pkg-generic.mk` | 把 `patchelf` 放入预构建包的解包依赖，避免并行构建时在解包阶段调用尚未安装的工具。 |
| `package/uboot/uboot.mk` | 允许板配置提供 DTS 补充，并保留原厂 DTS 选择方式。CarPlay 配置启用与参考板匹配的 I²C0。 |
| `source/uboot-2021.10/arch/riscv/mach-artinchip/config.mk` | 将分区头文件加入 U-Boot 的准备阶段，修正并行依赖顺序。 |
| `source/linux-5.10/drivers/usb/core/` | 新的 `CONFIG_USB_APPLE_CARPLAY` 在读取 USB 配置之前请求 Apple 扩展配置，按描述符优先选择 NCM+USBMUX。它在 CarPlay 内核片段中显式启用，其他 defconfig 继续使用 SDK 默认选择。 |
| `source/linux-5.10/drivers/tty/serial/8250/8250_artinchip.c` | 向 8250 通用配置路径声明 MCR 硬件流控能力，并在退出 UART 内部回环后保留新配置。使用 `CRTSCTS` 的 AIC UART 会按硬件 RTS/CTS 工作。同步 SDK 后复测 UART7 HCI，以及使用硬件流控、红外和 RS-485 的串口。 |
| `package/utils/pkg-generic.mk`、`package/Makefile.sdk`、`package/artinchip/aic-{logo,mpp,cast}/` | 并行安装时按构建目录锁定共享 sysroot 的 libtool 路径修正，并在目标根文件系统组装阶段统一清理开发头文件。同步 SDK 后用并行完整构建检查 `.la` 文件修正和根文件系统打包。 |

每次同步保留 SDK 提供的板级分区和产物格式，如有变更同时更新镜像校验规则。D33x 需要自己的 defconfig、设备树、媒体后端选择与镜像校验。协议及应用所有权可以沿用。

修改 Linux 驱动前对照 [Linux 主线](https://github.com/torvalds/linux)和 [Linux stable](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/)，记录比较的提交和可用的上游修复。UART 流控已对照主线 `7cd8495c0f16275c4f9abe1cef09a7b5fcd6d046` 和 Linux 5.10.275 `99112ea818e35b606397c84fbc05e6fadb6ea162`。两者均由通用 8250 根据 `UART_CAP_AFE` 和 `CRTSCTS` 配置 `UART_MCR_AFE`。Luban 的 `8250_artinchip.c` 及其 `artinchip,aic-uart-v1.0` 绑定属于 BSP，修复沿用通用 8250 配置路径。

同一组官方版本也用于 USB 对照。主线 `cdc_ncm` 已包含 Apple tethering 和 private interface 匹配，5.10.275 缺少这些匹配。两个版本的 USB 枚举和配置选择路径均缺少 CarPlay 专用的扩展配置请求和 NCM/USBMUX 组合选择。当前 BSP 改动由 `CONFIG_USB_APPLE_CARPLAY` 控制。

## 来源与许可

构建脚本和板级集成按 GPL-2.0-or-later 发布，补丁保留对应上游源码的许可。`rt-carplay` 与 `rt-carplay-demo` 按 GPL-3.0-or-later 发布，`rt-androidauto` 使用 GPL-3.0-only。详见 [LICENSE](../LICENSE) 和各组件的许可证。
