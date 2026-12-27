# 构建配置参考

[文档主页](README.md) · [首次构建与硬件依赖](build.md) · [链接 SDK](sdk.md)

## 选对构建入口

以下命令从 External Tree 根目录执行。`configure`、`app` 和 `firmware` 使用 Luban。独立检出时，先运行 `export CARPLAY_SDK_ROOT=/absolute/path/to/luban-carplay`。

| 命令 | 输入 | 输出 |
| --- | --- | --- |
| `./build sdk` | 主机 C 编译器与协议组件 | 可安装的主机头文件、静态库、CMake 和 pkg-config 元数据 |
| `./build configure` | 板级 defconfig、无线模组和协议选择 | 输出根目录的 `.config` |
| `./build app` | 配置、协议包和应用 | RISC-V 开发文件在 `staging/usr`，板端程序在 `target/usr/bin` |
| `./build firmware` | 应用、内核、U-Boot、根文件系统 | `images/` 下的 `.img`、`SHA256SUMS`、`firmware-manifest.json` |
| `./build host-test` | 固定版本的原生组件 | 主机协议与应用测试输出 |
| `./build package-linux` | 当前 External Tree 提交和固定组件 | 主机 `.deb` 与源码归档 |
| `./build firmware-private /absolute/path` | 本地软件认证配置 | 专用私有输出目录，详细要求见[构建指南](build.md) |

前四个命令支持 `--protocol dual|carplay|androidauto` 和 `--dev` 或 `--release`。`host-test`、`package-linux` 和 `firmware-private` 有自己的参数约定。

要生成包含公开 JVC Kenwood Android Auto 测试身份的专用镜像，执行 `./build firmware --protocol androidauto --jvc-test-identity`。产物位于 `output/d211-carplay-androidauto-jvc-test/images/`。该选项只适用于本地互操作测试；镜像包含公开发布的第三方私钥，不能用于表示其他厂商或作为产品身份。证书来源和限制见 `board/d211/androidauto-jvc-test-overlay/etc/androidauto/README.md`。

## 选项与环境变量

| 变量 | 默认值 | 影响范围 |
| --- | --- | --- |
| `PROJECTION_PROTOCOL` | `dual` | 显式 `--protocol` 优先。每个协议组合使用自己的目录 |
| `CARPLAY_SDK_ROOT` | External Tree 的父目录 | 应包含 `package/Makefile.sdk` |
| `CARPLAY_RADIO` | `aic8800d40` | 另可选 `rtl8733bs`，决定 defconfig、内核片段和蓝牙固件 |
| `CARPLAY_AUTH_PROFILE` | `hardware` | 含 CarPlay 时可选 `software`。仅 Android Auto 时请留空，清单记作 `none` |
| `CARPLAY_OUTPUT` | 按目标生成 | 板级目标指定完整输出目录。`sdk` 将它作为多个 SDK 目录的父目录。建议用绝对路径 |
| `JOBS` | `8` | 并行编译任务数，内存受限时可设为 `2` |
| `RTCP_SRC` | `components/rt-carplay` | `--dev` 下的 CarPlay 协议源码 |
| `RTAA_SRC` | `components/rt-androidauto` | `--dev` 下的 Android Auto 源码 |
| `PROJECTION_APP_SRC` | `components/rt-carplay-demo` | `app` 和 `firmware` 使用 `--dev` 时的应用源码 |

覆盖路径应指向一个 Git 工作区的根目录。`--release` 固定组件到 External Tree 的 `HEAD`，只暂存子模块指针还不会改变发布输入。板级脚本与配置来自当前工作区，查看清单的 `integration_dirty` 和 `sdk_dirty` 可以识别本地改动。

## 从一个本地改动到一次发布

```sh
export RTAA_SRC=/home/developer/src/rt-androidauto
./build app --protocol androidauto --dev
./build firmware --protocol androidauto --dev
./build firmware --protocol androidauto --release
```

前两条构建读取 `RTAA_SRC`。最后一条重新读取 `git rev-parse HEAD:components/rt-androidauto`。若要正式升级，在协议仓库提交并推送，更新 External Tree 的 gitlink 后提交，再运行 `--release`。外层 SDK 只需要更新 `carplay` 指针。

默认 AIC8800D40 的双协议、CarPlay 和 Android Auto 分别写入 `output/d211-carplay`、`output/d211-carplay-only` 和 `output/d211-carplay-androidauto`。无线模组后缀 `-rtl8733bs` 和认证后缀 `-software` 位于协议后缀前。不同组合不要共用 `CARPLAY_OUTPUT`。

## Buildroot 配置与依赖

| 目标 | Kconfig | 说明 |
| --- | --- | --- |
| `rt-carplay` | `BR2_PACKAGE_RT_CARPLAY` | 仅安装到 staging，包含 Linux 端口、编解码器和 TLS |
| `rt-androidauto` | `BR2_PACKAGE_RT_ANDROIDAUTO` | 仅安装到 staging。双协议时依赖 `rt-carplay` 提供 TLS |
| `rt-carplay-demo` | `BR2_PACKAGE_RT_CARPLAY_DEMO` | 至少选择一个协议。D213 应用使用 ALSA、libusb、AIC MPP 和 LVGL，CarPlay 另需 BlueZ |

两个协议包要求线程和 MMU。板级配置位于 [target/configs](../target/configs)，Kconfig 入口见 [Config.in](../Config.in)。自定义产品只消费静态库时，在自己的应用包中声明所需依赖，使用自己的启动脚本和根文件系统。这里的 D213 镜像打包脚本要求参考应用存在。

## 产物核对和常见问题

在 SDK 根目录检查默认双协议镜像。单协议时把第一行改为相应目录。

```sh
out=output/d211-carplay
grep '^BR2_PACKAGE_RT_' "$out/.config"
jq '{protocols,source_mode,components,wireless_module,authentication_profile,hardware_validated}' "$out/images/firmware-manifest.json"
(cd "$out/images" && sha256sum -c SHA256SUMS)
```

| 现象 | 处理 |
| --- | --- |
| 修改了组件却没有编入 | 使用 `--dev`。确认被修改文件未被 Git 忽略，并核对 `build/<包名>-custom/source/.source-revision` |
| `Missing ... at ...` | 在 External Tree 根目录运行 `git submodule update --init --recursive`，确认该提交可获取 |
| 配置提示协议或无线模组冲突 | 换用独立输出目录，在相同环境下执行 `configure` 和 `app` |
| 主机链接提示目标架构不匹配 | 主机使用 `sdk` 的前缀，D213 使用交叉工具链与对应的 staging，分别配置 CMake 构建目录 |
| 单协议 Android Auto 开机没有界面 | 从板端运行 `rt-carplay-demo --help`，按 [Linux 应用](LINUX.md) 配置 USB、TCP 或无线完整投屏并加 `--display` |

`hardware_validated` 记录硬件验收状态。构建过程校验 ELF、运行库、设备树、镜像分区和 CRC，真机配对、音视频和重连另见[验收记录](VALIDATION.md)。
