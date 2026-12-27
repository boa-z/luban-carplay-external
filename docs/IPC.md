# Linux CarPlay 本地接口 v2

本接口由 `carplayd` 提供，适用于 `carplay` 和 `dual` 固件。可直接使用 `carplayctl status` 或安装 [C 客户端](../components/rt-carplay-demo/runtime/platform/linux/carplay_client.h)。Android Auto 使用独立的 [IPC v3 客户端](../components/rt-carplay-demo/docs/zh-CN/aa-status.md)。

接入方写的是 HMI 客户端。它与 `carplayd` 运行在同一台 Linux 设备、使用同一个 Unix UID。用控制连接收状态、送触摸和配对命令，用视频连接取 H.264，再用自己的解码器和窗口显示。手机连接、身份、配对记录和音频设备继续由 `carplayd` 管理。

| 套接字 | Linux 类型 | 在你的代码中负责什么 |
| --- | --- | --- |
| `<状态目录>/control.sock` | `AF_UNIX` + `SOCK_SEQPACKET` | 请求 `STATUS`、注册 HMI、设置投屏尺寸、发送触摸及配对命令。 |
| `<状态目录>/video.sock` | `AF_UNIX` + `SOCK_STREAM` | 读取 `CPV1` 视频包，从中取出 H.264 并解码。 |

## USB 和手机都未连接时，先跑通控制接口

在已安装 `carplayd` 的 Linux 开发机上，用同一账号打开两个终端。终端 A 启动服务并保持运行。

```sh
state_dir=$(mktemp -d /tmp/carplay-ipc.XXXXXX)
printf '%s\n' "$state_dir"
carplayd --headless --lan lo --state-dir "$state_dir"
```

在终端 B 的 External Tree 根目录，把下面的路径替换为终端 A 打印的值。

```sh
state_dir=/tmp/carplay-ipc.XXXXXX
python3 scripts/carplay-client.py --state-dir "$state_dir" status
python3 scripts/carplay-client.py --state-dir "$state_dir" hmi 800 480 30 2
```

第一条命令应打印以 `STATE 1` 开头的快照。第二条命令持有主 HMI 连接，申请 `800×480 @ 30 fps` 和两个触摸槽。看到 `display=800x480@30 ... receiver=True` 就表示控制端到端已接通。没有手机时 `video=False`、`touch=False` 是预期状态。按 Ctrl+C 关闭客户端、释放主 HMI，然后可重复执行第二条命令。已安装 `.deb` 时，Python 示例在 `/usr/share/doc/rt-carplay-demo/scripts/carplay-client.py`。

## 在 D213 实机替换内置 Launcher

1. 在板端用 root 执行 `mkdir -p /etc/carplay && touch /etc/carplay/no-launcher`，然后执行 `/etc/init.d/S20carplay restart`。这个文件只控制内置 Launcher，继续使用固件当前的 USB、无线 AP、MFi 与 ALSA 配置。
2. 从 SDK 根目录编译独立 C 示例。它只依赖目标系统的 libc，可直接用在未安装 Python 的板上。

   ```sh
   output/d211-carplay/host/bin/riscv64-unknown-linux-gnu-gcc \
     -O2 -Wall -Wextra carplay/examples/carplay-hmi.c -o /tmp/carplay-hmi
   ```

3. 将编译得到的 `carplay-hmi` 文件传到板上，在板端用与 `carplayd` 相同的账号执行 `./carplay-hmi /var/lib/carplay`。默认固件的服务账号为 root。如果 `/etc/carplay/arguments` 自定义了 `--state-dir`，传相同的目录。示例注册 HMI、配置显示并打印状态，保持运行可以观察手机连接前后的变化。
4. 改为启动自己的 HMI 时，先退出示例。恢复内置界面时删除 `/etc/carplay/no-launcher`，然后重启 `S20carplay`。自定义参数中的 `--no-launcher` 和 `--headless` 也会停用内置 Launcher。 [固件和运行库安装](LINUX.md)

状态目录必须是服务账号拥有的 `0700` 绝对路径，完整 socket 路径最长 107 字节。`--headless` 跳过 ALSA 初始化。D213 用上述标记文件替换 HMI 时，原有音频配置继续生效。

## 在自己的程序中实现什么

1. **建立持久控制连接。** `connect` 后发送 `UI 1`，收到 `OK 0` 再发 `DISPLAY`。保持同一个文件描述符，直至 HMI 退出或失去连接。`carplay-client.py command` 每次调用都在结束时关闭连接，适合诊断单条命令。HMI 示例用固定的一个连接完成注册和轮询。 [C 控制端示例](../examples/carplay-hmi.c) · [Python 控制与视频示例](../scripts/carplay-client.py)
2. **用快照更新界面。** 最简单的实现是在控制连接上定期发送 `STATUS`，等待一条快照，再发送下一条命令。希望收到异步更新时，另开一个控制连接发送 `WATCH`，专门接收快照。等 `STATE` 中的宽高和帧率更新后，才使用新的逻辑尺寸。
3. **配对和触摸使用最新编号。** 无线配对按钮在持久控制连接上发送 `PAIR`。当 `pairing` 非零且 `passkey` 有效时，显示六位配对码，用户确认后发送 `CONFIRM <pairing> 1`。触摸先检查 `flags & 64`，再将窗口坐标换算为逻辑像素。下图以 `session=12`、`stream=3` 为例。任一编号变化都要清空本地触点并丢弃排队中的旧命令。
4. **就绪后打开视频。** `flags & 16` 为真时连接 `video.sock`。先读满 40 字节头，再按头中的长度读满负载。从解码配置和 IDR 开始，将 H.264 送给自己的解码器。Python 示例的 `video` 模式可把负载写给 `ffplay`，适合在具备 Python 和播放器的设备上做单次排查。
5. **重新连接。** 控制断开后关闭旧媒体连接、清掉触摸和解码状态，重新连接并发送 `UI 1`、`DISPLAY`、`STATUS`。`session` 变化时丢弃旧触摸及视频。仅 `stream` 变化时重置视频解码器。服务进程重启后编号可重复，重连后的首条快照是新的起点。

```mermaid
sequenceDiagram
    participant H as 你的 HMI
    participant D as carplayd
    H->>D: control.sock · UI 1
    D-->>H: OK 0
    H->>D: DISPLAY 800 480 30 2
    D-->>H: OK 0
    H->>D: STATUS
    D-->>H: STATE 1（显示规格、session、flags）
    Note over H,D: 等待手机连接，继续轮询 STATUS
    H->>D: STATUS
    D-->>H: STATE 1（视频和输入已就绪）
    H->>D: 连接 video.sock
    D-->>H: CPV1 解码配置和 H.264
    H->>D: control.sock · TOUCH 12 3 100 200 1 0 0 0
    D-->>H: OK 0
```

## 控制与状态

下面的顺序适合需要显示视频并提交触摸的主 HMI。箭头表示独立的消息或连接，`STATE` 里的编号以服务实际返回为准。

```mermaid
sequenceDiagram
    participant H as 自定义 HMI
    participant C as control.sock
    participant V as video.sock
    H->>C: UI 1
    C-->>H: OK 0
    H->>C: DISPLAY 800 480 30 2
    C-->>H: OK 0
    H->>C: WATCH
    C-->>H: OK 0
    C-->>H: STATE 1 ...
    H->>V: 建立视频连接
    V-->>H: CPV1 配置和关键帧
    opt 输入就绪且当前 session 为 12
        H->>C: TOUCH 12 3 100 200 1 0 0 0
        C-->>H: OK 0
        H->>C: TOUCH 12 3 100 200 0 0 0 0
        C-->>H: OK 0
    end
```

控制连接断开后，在新连接上重新注册 `UI 1`、提交显示配置并订阅。收到新快照前不要重放旧的触摸或配对指令。只有视频连接断开时可单独重连视频，保留控制连接。

一条命令占一个包，ASCII 编码，无换行和 NUL。参数之间用一个空格。命令包最多 255 字节，服务最多接受八个控制连接，每次接收预留 2048 字节。除 `VERSION`、`CAPS` 和 `STATUS` 外，直接回复为 `OK 0` 或 `ERR <负数>`。`OK 0` 表示请求已接受，协商结果通过后续快照确认。在 `WATCH` 连接上，`OK 0` 和初始 `STATE` 是两个包，后续状态推送会合并。请在未订阅的连接上执行控制命令。

| 命令 | 行为 |
| --- | --- |
| `VERSION` | 连接后先检查 `VERSION 2 STATE 1 CPV1`。控制、快照和视频分别版本化。 |
| `CAPS` | 返回 `CAPS 2 <mask>`。按公开头文件的 `CP_CAP_*` 位检查功能。 |
| `STATUS` | 返回当前 `STATE` 快照。 |
| `WATCH` / `UNWATCH` | 订阅或取消订阅。订阅后推送初始快照，慢读时合并状态变化。 |
| `UI 1` / `UI 0` | 注册或释放主 HMI。每次只允许一个连接注册，关闭连接自动释放资格。手机请求车机界面时，主 HMI 根据 `host_ui` 变化处理。 |
| `DISPLAY <width> <height> <fps> <touches>` | 提交逻辑显示尺寸（宽高各为 1–65535）、30 或 60 fps 和本地触摸槽数（0–2）。尺寸与帧率发生变化时服务重新协商，重复提交相同规格保留现有会话。CarPlay HID 使用固定的双槽格式，触摸槽数限制允许提交的按下槽位。 |
| `PAIR` / `CONFIRM <pairing> <0\|1>` | 主 HMI 打开配对窗口，或对快照中当前配对编号作出拒绝或接受。`pairing=0` 表示无待确认请求。 |
| `PROJECTION <session> <stream> <0\|1>` | 请求主屏切到车机或手机 CarPlay，保留 Classic 会话。 |
| `APPEARANCE <session> <stream> <mode> <ui_night> <map_night>` | 更新外观。模式 0、1、2 分别为自动、亮色、暗色，两个夜间参数为 0 或 1。 |
| `TOUCH <session> <stream> <x0> <y0> <down0> <x1> <y1> <down1>` | 提交完整的双槽触摸报告。两个槽的坐标均须位于协商后的逻辑像素范围内，`down` 为 0 或 1。 |
| `RELEASE <session> <stream>` | 释放所有触点。主 HMI 断开时服务也会释放触点。 |
| `KEY <session> <stream> <action>` | 主 HMI 发送一次按键。0 至 5 依次为返回、主页、上一曲、播放/暂停、下一曲和 Siri。 |
| `PAIRINGS` / `PAIRINGS?` | 主 HMI 刷新或读取配对快照。`BUSY` 表示蓝牙操作进行中，稍后用 `PAIRINGS?` 轮询。`LIST ` 后每行是十进制令牌、空格和显示名称。`MORE ` 表示只读取了部分记录。 |
| `FORGET <token>` | 手机断开后，删除当前快照中的单条记录。用 `PAIRINGS?` 确认操作完成，重新获取快照后旧令牌失效。 |
| `KEYFRAME <session> <stream>` | 请求当前主屏流的关键帧。 |
| `VOLUME <0–100>` / `MUTE <0\|1>` | 设置本地 ALSA 播放音量和麦克风静音。 |

首行以空格分隔，格式如下。后续是六个以换行分隔的 UTF-8 字段，依次为标题、艺人、运营商、当前道路、目的地、距离。字段可为空，字段内控制字符替换为空格，最后一项后没有额外换行。

```text
STATE 1 flags owner stream session host_ui pairing passkey width height fps battery charging signal call
title
artist
carrier
road
destination
distance
```

`flags` 是十进制位掩码，从最低位到最高位依次是 Receiver 运行、传输连接、认证、会话建立、视频就绪、音频就绪、输入就绪、有线端点、启用无线、媒体正在播放、电池信息有效、充电信息有效、信号信息有效、通话信息有效、飞行模式。`owner` 的 0、1、2 分别表示未知、手机、车机。`passkey=-1` 表示没有待确认配对码。显示配对码时应补齐六位。`session` 变化后清理旧触摸和视频，`stream` 变化后重置解码器。HMI 把窗口坐标换算成快照中的逻辑尺寸，窗口移动和本地缩放在 HMI 内完成。

| 遇到的现象 | 检查方法 |
| --- | --- |
| 连接报找不到文件或权限不足 | 检查 `carplayd` 是否仍在运行，路径和 `--state-dir` 是否一致，客户端 UID 是否与服务一致。 |
| `UI 1` 返回 `ERR -7` | 已有主 HMI。退出另一个示例，或按 D213 步骤停用内置 Launcher。 |
| `TOUCH` / `CONFIRM` 返回 `ERR -7` | 重新读取快照，检查输入就绪位、当前 `session` 或 `pairing`、无线配置和主 HMI 连接。 |
| 命令返回 `ERR -2` | 核对命令拼写、参数范围和参数个数。 |
| `VOLUME` / `MUTE` 返回 `ERR -3` | 检查该构建的 ALSA 功能、设备配置及 `--headless`。 |
| 视频一直没有数据 | 检查 `flags & 16` 和手机投屏状态，并确认只有一个视频消费者。 |

## 扩展快照、封面和模拟定位

主 HMI 使用已申请显示权的命令连接。`CP_CAP_DETAILS` 为位 11，`CP_CAP_SIMULATION` 为位 12。基础 `STATE 1`、`WATCH` 和 CPV1 的格式保持兼容。客户端优先调用 `cp_client_details`，核对 session 后使用数据。参考 Launcher 每 500 ms 查询一次，切歌或会话变化时立即刷新。

~~~text
DETAILS 1 session utc offset has_zone has_playing has_duration has_elapsed duration_ms elapsed_ms artwork_revision mode speed advertised requested motion sent failed lat lon end_lat end_lon
album
remaining
maneuver0
maneuver1
maneuver2
lanes
~~~

- `DETAILS` 返回上面的七行，空字段保留空行。utc 是手机提供并按单调时钟推算的 Unix 秒，0 表示暂无样本。offset 是已合并夏令时的有符号分钟。播放状态值取自基础快照，时长和位置单位为毫秒。lanes 依次使用 l、u、r 表示左、直、右，大写为高亮。
- `COVER <revision>` 返回一个二进制消息，最多 192 KiB。版本为 0 时清空封面。旧版本返回 `ERR -6`，重新获取快照。JPEG 输入尺寸上限为 2048×2048，PNG 为 512×512。第三方客户端可用 `cp_client_cover`。
- `cp_client_simulate` 接受有符号微度坐标。线上命令 `SIMULATE mode lat lon end_lat end_lon speed` 中纬度加 90000000、经度加 180000000，使参数均为非负整数。mode 为 0 关闭、1 固定、2 路线，speed 单位为 km/h。`DETAILS` 回包中坐标恢复为有符号微度。advertised 表示当前隧道已声明定位，requested 位 0、1、2 对应 GGA、RMC、PASCD，motion 为 0 固定、1 行驶、2 到达。

Android Auto 实体键通过独立的 AA_KEY 发送按下与释放。D213 服务启动时声明 4、3、88、85、87、231，依次对应返回、主页、上一曲、播放暂停、下一曲和语音助手。

## H.264 媒体

用 `AF_UNIX`、`SOCK_STREAM` 打开 `video.sock`。服务同时向一个客户端发送完整的主屏视频流。每条消息是 40 字节头加指定长度的 Annex-B H.264 数据。所有整数都是大端序。

| 偏移 | 类型 | 字段 |
| --- | --- | --- |
| 0 | 4 字节 | ASCII `CPV1` |
| 4 | `uint32` | 1 表示解码配置，2 表示访问单元 |
| 8 | `uint32` | 数据长度，上限 1 MiB |
| 12 | `uint32` | 流编号 |
| 16 | `uint64` | 会话编号 |
| 24 | `uint64` | 手机时间戳，纳秒 |
| 32 | `uint64` | 本地完整消息接收时间，单调时钟微秒 |

客户端按长度重组读取，收到配置后用接下来的 IDR 初始化解码器。会话或流编号变化时，丢弃上一代的帧。慢读导致发送队列溢出时，服务保留已发送部分字节的队头，丢弃未发送的积压包，不关闭视频连接。服务保留当前流的解码配置并限频请求关键帧，恢复时依次发送配置和 IDR。相同配置不触发解码器重建。视频套接字单独断开时重新订阅，只有显示所有权、会话和流代次仍有效时才保留上一帧。控制连接断开或流结束仍释放显示与输入。手机的重新连接和 USB/无线切换由服务处理。

仅主 HMI 进程能打开视频连接。先退出其他 HMI，再运行以下命令。`video` 模式持有 `UI 1` 控制连接并去掉每个 `CPV1` 头。

```sh
python3 scripts/carplay-client.py --state-dir /var/lib/carplay video | ffplay -f h264 -i -
```
