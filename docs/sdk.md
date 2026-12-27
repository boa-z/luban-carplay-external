# 把协议 SDK 接入自己的应用

[文档主页](README.md) · [配置参考](configuration.md) · [接收器 API](receivers.md)

本文从 External Tree 根目录执行命令。主机安装需要 Git、Bash、CMake 3.20 或更高版本、Make、C 编译器、Python 3、rsync、tar 和 flock。使用 pkg-config 时另装 `pkg-config`。只用 C SDK 无需启动图形界面、连接手机或安装 LVGL。

## 1. 安装并链接第一个程序

```text
Luban Linux → External Tree → rt-carplay-demo ← Luban-Lite / RT-Thread
                              ├─ rtcarplay::core + rtcarplay::linux → TLS
                              └─ rtandroidauto::core → TLS + nanopb
```

两个协议 SDK 可分别交付。Linux 的 `carplayd` 和 `androidautod` 保持独立。第三方 HMI 可单独安装 [Android Auto C Client](../components/rt-carplay-demo/docs/zh-CN/aa-status.md)，订阅状态及 H.264 视频、确认配对、控制会话并发送输入。客户端无需链接协议库、Mbed TLS 或 LVGL。独立 Android Auto 应用使用 Runtime 提供的 ALSA、触摸、布局与 MPP 适配。

```sh
git submodule update --init --recursive
./build sdk --protocol dual
prefix="$PWD/output/sdk-dual-pin/prefix"
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
cmake -S components/rt-carplay/examples/installed -B output/example-cp -DCMAKE_PREFIX_PATH="$prefix"
cmake --build output/example-cp
./output/example-cp/receiver-info
cmake -S components/rt-androidauto/examples/installed -B output/example-aa -DCMAKE_PREFIX_PATH="$prefix"
cmake --build output/example-aa
./output/example-aa/receiver-geometry
```

第一个程序打印 SDK 版本、Git 提交和单调时钟。第二个程序校验 1280 × 720 显示区域。两者只使用公开头文件和安装目录。真正接收手机会话还需要平台、传输和媒体回调，见[接收器 API](receivers.md)。

`--dev` 的目录后缀为 `-worktree`，默认 `--release` 为 `-pin`。`CARPLAY_OUTPUT` 可替换 `output` 目录。以构建最后打印的路径为准。

## 2. 在项目中声明依赖

为一个已经有 `main.c` 的应用增加以下 `CMakeLists.txt`。只接入一种协议时删除另一种协议的 `find_package` 和对应链接目标。

```cmake
cmake_minimum_required(VERSION 3.20)
project(headunit LANGUAGES C)
find_package(rtcarplay CONFIG REQUIRED)
find_package(rtandroidauto CONFIG REQUIRED)
add_executable(headunit main.c)
target_link_libraries(headunit PRIVATE rtcarplay::core rtcarplay::linux rtandroidauto::core)
```

使用 `cmake -S . -B build -DCMAKE_PREFIX_PATH="$prefix"` 配置。`CMAKE_PREFIX_PATH` 指向 `prefix`，其中应包含 `include/` 和 `lib/cmake/`。如果项目没有使用 CMake，可沿用第一节设置的 `PKG_CONFIG_PATH`。

```sh
pkg-config --modversion rtcarplay rtandroidauto
cc -std=c11 components/rt-carplay/examples/installed/main.c -o output/receiver-info \
    $(pkg-config --cflags --libs rtcarplay)
cc -std=c11 components/rt-androidauto/examples/installed/main.c -o output/receiver-geometry \
    $(pkg-config --cflags --libs rtandroidauto)
```

静态链接时将库放在引用它们的对象文件之后。双协议应用请用同一次 `dual` 构建生成的库，避免混用两种 Mbed TLS 配置。整体搬迁后重新指定 `CMAKE_PREFIX_PATH` 和 `PKG_CONFIG_PATH` 即可。两套 SDK 的独立 Linux 构建分别使用 `RTCP_SHARED=ON`、`RTAA_SHARED=ON` 安装动态库；请为静态和动态构建选择不同前缀。0.x 不承诺跨版本 API/ABI 兼容，更新时重新编译应用。

## 3. 源码集成与 TLS

在上层 CMake 工程中也可以直接使用下列片段。示例假定 `components/` 与顶层 `CMakeLists.txt` 位于同一目录，`headunit` 已经定义。

```cmake
set(RTCP_MBEDTLS_DIR "${CMAKE_CURRENT_SOURCE_DIR}/components/mbedtls" CACHE PATH "TLS sources")
add_subdirectory(components/rt-carplay)
set(RTAA_MBEDTLS_TARGET rtcp_mbedcrypto CACHE STRING "Shared TLS provider")
add_subdirectory(components/rt-androidauto)
target_link_libraries(headunit PRIVATE rtcarplay::core rtcarplay::linux rtandroidauto::core)
```

| 使用场景 | 配置 |
| --- | --- |
| CarPlay 独立编译 | `RTCP_MBEDTLS_DIR` 指向 Mbed TLS 2.28.x 源码。需要 ChaCha20-Poly1305 和 HKDF |
| Android Auto 独立编译 | `RTAA_MBEDTLS_SOURCE` 指向 2.28.x 源码。留空且未提供目标时查找系统头文件和库 |
| 两种协议共用已安装 TLS | 先安装使用源码 TLS 的静态 CarPlay SDK，再对 Android Auto 设置 `RTAA_MBEDTLS_PACKAGE=rtcarplay`、`RTAA_MBEDTLS_TARGET=rtcarplay::tls`、`RTAA_MBEDTLS_PC_LIBS=-lrtcp_mbedcrypto` 和同一前缀。仅此部署方式要求两个包同时存在 |
| 上层已有 TLS 目标 | 分别传入 `RTCP_MBEDTLS_TARGET`、`RTAA_MBEDTLS_TARGET`。目标须携带兼容的头文件和编译定义。此方式用于源码集成，关闭对应的 `RTCP_INSTALL`、`RTAA_INSTALL` |
| 只编译 SDK | 顶层工程设 `RTCP_BUILD_TESTS=OFF`、`RTAA_TESTS=OFF`。作为子工程时测试和安装默认关闭 |

`RTCP_AUDIO_CODECS` 控制 AAC-LC 和 Opus，`RTCP_MFI_SOFTWARE` 控制软件认证后端。`RTAA_EMBEDDED_TLS_CONFIG` 仅在由 Android Auto 构建自己的 TLS 源码时选择。切换 TLS 来源请使用独立构建目录，避免复用旧的 CMake 缓存。

## 4. 在 Buildroot 中交叉编译

第三方包的 `Config.in` 需要声明相应的依赖。例如只使用 Android Auto 的应用可以这样配置。

```kconfig
config BR2_PACKAGE_MY_HEADUNIT
    bool "my-headunit"
    depends on BR2_PACKAGE_RT_ANDROIDAUTO
```

在已有包的 `.mk` 中加入 `MY_HEADUNIT_DEPENDENCIES += rt-androidauto`。同时支持两个协议时，Kconfig 也依赖 `BR2_PACKAGE_RT_CARPLAY`，Make 依赖再添加 `rt-carplay`。`cmake-package` 会使用正确的 sysroot。安装到 `staging/usr` 的静态库和开发头文件无需复制到板端。

也可以从 Luban 根目录直接交叉编译示例。这里使用已完成默认 `app` 构建的工具链。

```sh
out="$PWD/output/d211-carplay"
cmake -S carplay/components/rt-androidauto/examples/installed -B "$out/example-aa" \
    -DCMAKE_TOOLCHAIN_FILE="$out/host/share/luban/toolchainfile.cmake"
cmake --build "$out/example-aa"
readelf -h "$out/example-aa/receiver-geometry"
```

目标应为 ELF64 RISC-V。D213 参考应用还使用来自 `RTCP_ROOT` 的内部适配头文件；独立消费者只需使用公开 SDK。Linux 参考程序的 `PROJECTION_INSTALLED_SDK=ON` 表示协议库从安装目录链接，`OFF` 表示在源码树内构建。应用可选后端见[进程架构](ARCHITECTURE.md)。
