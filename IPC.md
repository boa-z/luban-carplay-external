# Linux CarPlay 本地接口 v1

`carplayd` 持有 Receiver、USB、蓝牙、认证、配对记录和可选的 ALSA 音频。板端的 `carplay-launcher` 是一个独立客户端，它持有 LVGL、触摸设备和 MPP。其他 HMI 可以用相同接口接入，服务端只输出编码后的主屏视频。

```sh
carplayd --headless --lan lo --state-dir /tmp/my-carplay
```

服务在状态目录下创建 `control.sock` 和 `video.sock`。目录必须是当前服务账号拥有的绝对路径，权限为 `0700`，整个 socket 路径最长 107 字节。服务通过 Unix 对端凭据要求客户端使用同一 UID。两个 socket 都在服务进程内创建和关闭。连接建立后，应重新获取快照，进程重启后的会话编号可以重复。`--headless` 关闭本地 ALSA，H.264 socket 和外部控制仍然可用。`--width`、`--height`、`--fps` 设置初始投屏规格。

## 控制与状态

用 `AF_UNIX`、`SOCK_SEQPACKET` 打开 `control.sock`。一条命令占一个包，ASCII 编码，无换行和 NUL。参数之间用一个空格。命令包最多 255 字节，服务最多接受八个控制连接。除 `STATUS` 外，命令的直接响应是 `OK 0` 或 `ERR <负数>`。`OK` 表示当前请求已接受或已写入手机控制通道，后续状态通过 `STATE` 确认。接收缓冲区应至少 2048 字节。使用 `WATCH` 时，异步的 `STATE` 与响应共享连接，客户端按消息前缀区分两者。每个连接按顺序发送命令并逐一等待响应。

| 命令 | 行为 |
| --- | --- |
| `STATUS` | 返回当前 `STATE` 快照。 |
| `WATCH` / `UNWATCH` | 订阅或取消订阅。订阅后推送初始快照，慢读时合并状态变化。 |
| `UI 1` / `UI 0` | 注册或释放主 HMI。每次只允许一个连接注册，关闭连接自动释放资格。手机请求车机界面时，主 HMI 根据 `host_ui` 变化处理。 |
| `DISPLAY <width> <height> <fps> <touches>` | 提交逻辑显示尺寸（宽高各为 1–65535）、30 或 60 fps 和本地触摸槽数（0–2）。尺寸与帧率发生变化时服务重新协商，重复提交相同规格保留现有会话。CarPlay HID 使用固定的双槽格式，触摸槽数限制允许提交的按下槽位。 |
| `PAIR` / `CONFIRM <pairing> <0\|1>` | 主 HMI 打开配对窗口，或对快照中当前配对编号作出拒绝或接受。`pairing=0` 表示无待确认请求。 |
| `PROJECTION <session> <0\|1>` | 请求主屏切到车机或手机 CarPlay，保留 Classic 会话。 |
| `APPEARANCE <session> <mode> <ui_night> <map_night>` | 更新外观。模式 0、1、2 分别为自动、亮色、暗色，两个夜间参数为 0 或 1。 |
| `TOUCH <session> <x0> <y0> <down0> <x1> <y1> <down1>` | 提交完整的双槽触摸报告。两个槽的坐标均须位于协商后的逻辑像素范围内，`down` 为 0 或 1。连接关闭时，服务释放该连接持有的触摸。 |
| `KEYFRAME <session>` | 请求当前主屏流的关键帧。 |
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

客户端按长度重组读取，收到配置后用接下来的 IDR 初始化解码器。会话或流编号变化时，丢弃上一代的帧。慢读使服务的有界发送队列溢出时，服务关闭视频连接，客户端可重新连接。服务保留当前流的解码配置并尝试请求关键帧，恢复时先发送配置和 IDR。控件退出、解码器重建、控制或媒体连接断开都可以独立恢复。手机的重新连接和 USB/无线切换由服务处理。

下面的脚本可查看快照、订阅状态或将码流交给外部播放器。实际视频需要已建立手机会话。

```sh
python3 scripts/carplay-client.py --state-dir /tmp/my-carplay status
python3 scripts/carplay-client.py --state-dir /tmp/my-carplay watch
python3 scripts/carplay-client.py --state-dir /var/lib/carplay video | ffplay -f h264 -i -
```

板端默认的 Launcher 占用主 HMI 和视频连接。替换为其他 HMI 时，在 `/etc/carplay/arguments` 保留产品所需的完整参数并加入 `--headless` 可以停用自带 Launcher，同时关闭服务侧 ALSA。如果需要保留 ALSA，在参数中使用 `--no-launcher` 单独停用 Launcher，服务仍启用正常音频路径。首次配置可用 `mkdir -p /etc/carplay` 创建父目录，参数文件每行一个参数，由 `/etc/init.d/S20carplay restart` 重新加载。

## 集成第三方 HMI

1. 让系统服务管理 `carplayd`，选择持久化状态目录。HMI 用服务账号启动，并将同一个状态目录作为配置传入。D213 使用 `--no-launcher` 替换 HMI 时，同时保留有线、无线、认证和音频所需的参数。采用自定义无线参数文件时，由集成方管理 AP。 [D213 安装与启动](LINUX.md)
2. 建立一个长期持有的控制连接，发送 `UI 1`，确认 `OK 0`。需要旁路监控时另开连接，只使用 `STATUS` 或 `WATCH`。主 HMI 的资格随控制连接关闭而释放。
3. 发送 `WATCH` 获取 `STATE 1`，并用 `DISPLAY` 提交逻辑显示尺寸。以快照中的尺寸确认协商结果，按当前 `session` 发送触摸、投屏切换和关键帧请求。收到未支持的状态版本时结束本次连接。
4. 在状态报告视频就绪后连接 `video.sock`，按 `CPV1` 拆包并交给本地解码器。媒体断开时可以独立重连。控制断开时清理当前触摸、解码器和媒体连接，再从 `UI 1` 开始获取新快照。

```mermaid
sequenceDiagram
    participant H as 外部 HMI
    participant D as carplayd
    H->>D: control.sock · UI 1
    D-->>H: OK 0
    H->>D: WATCH
    D-->>H: OK 0 + STATE 1（独立消息）
    H->>D: DISPLAY 800 480 30 2
    D-->>H: OK 0 + STATE 1（规格已更新）
    D-->>H: STATE 1（视频就绪）
    H->>D: 连接 video.sock
    D-->>H: CPV1 配置和 H.264 访问单元
    H->>D: TOUCH（当前 session 和逻辑坐标）
```
