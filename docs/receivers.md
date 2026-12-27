# CarPlay 与 Android Auto 接收器 API

[文档主页](README.md) · [SDK 安装与链接](sdk.md) · [CarPlay HMI 接口](IPC.md)

两个接收器是独立 C API。需要自定义传输、媒体处理或协议生命周期时使用本页。替换 Linux 界面时，让守护进程继续持有会话，选择 [CarPlay IPC v2](IPC.md) 或 [Android Auto 客户端](../components/rt-carplay-demo/docs/zh-CN/aa-status.md)。

| 操作 | CarPlay | Android Auto |
| --- | --- | --- |
| 公开头文件 | `rtcp/receiver.h`、`rtcp/media.h`、`rtcp/input.h` | `rtaa/receiver.h`、`rtaa/core.h`、`rtaa/tls.h` |
| 实例与配置 | `rtcp_receiver_t *`、`rtcp_receiver_config_t` | `rtaa_receiver *`、`rtaa_receiver_config` |
| 启动 | `rtcp_receiver_create`、`rtcp_receiver_start` | `rtaa_receiver_create`、`rtaa_receiver_start` |
| 推进连接 | `rtcp_receiver_poll(receiver, timeout_ms)` | `rtaa_receiver_poll(receiver)` |
| 状态与统计 | `rtcp_receiver_get_state`、`rtcp_receiver_get_diagnostics` | `rtaa_receiver_state`、`rtaa_receiver_statistics`、`rtaa_receiver_error` |
| 退出 | `rtcp_receiver_stop`、`rtcp_receiver_destroy` | `rtaa_receiver_shutdown`、`rtaa_receiver_destroy` |

## CarPlay 会话

以 [receiver.h](../components/rt-carplay/include/rtcp/receiver.h) 为准。Linux 应用的实际组装过程见 [main.c](../components/rt-carplay-demo/runtime/platform/linux/main.c)。

1. 准备 `platform`，提供 OS、网络、设备身份和认证能力。`media` 提供视频、音频和输入后端。无线隧道可通过 `iap2` 接入。`port=0` 使用默认 RTSP 端口 7000，`screen_port=0` 由系统分配。
2. 调用 `rtcp_receiver_create(&config, &receiver)`。成功后由调用者管理实例。配置结构和初始 `/info` 数据会复制，OS、网络表、身份数据、回调上下文要保持有效直至销毁。
3. 在同一线程调用 `start` 和 `poll`。`timeout_ms=0` 为非阻塞轮询。`on_state` 和媒体回调同步执行。其他线程通过队列提交触摸、音量和切换请求。
4. `stop` 同步关闭端点，成功后可用相同的提供方重新 `start`。在生命周期通知中请求退出时，先记录退出意图，等回调返回再停止。`destroy` 成功后指针失效；失败时实例仍归调用者持有。

### 媒体与焦点

| 回调或方法 | 数据和处理要求 |
| --- | --- |
| `media.on_video` | Annex B H.264 配置或访问单元。发送时间为纳秒，本机到达时间为单调时钟微秒，两个时钟域不能直接相减 |
| `media.on_audio` | LPCM 为交错小端 S16，AAC 和 Opus 仍需解码。RTP 时间戳按流采样率解释，`arrival_time_us` 为本地微秒 |
| `media.on_audio_stop_ex` | 按槽位结束音频，清空对应队列与解码状态 |
| `rtcp_receiver_send_touch` | 每次发送完整触摸槽状态，坐标为逻辑显示像素。释放时也提交对应槽位 |
| `rtcp_receiver_set_projection_enabled` | 请求切换主屏。成功表示请求已写出，用 `rtcp_receiver_get_projection_owner` 确认实际归属 |
| `rtcp_receiver_request_screen_keyframe` | 在接收器所属线程请求新的主屏关键帧 |

视频、音频和元数据指针只在回调期间有效。交给工作线程时先复制到自有缓冲区。音视频回调成功返回 `RTCP_OK`，失败返回负值。窗口离开投屏时如果只想保留音乐，用焦点切换操作保留连接。

进一步阅读 [公开接收器接口](../components/rt-carplay/docs/zh-CN/receiver-api.md)、[生命周期](../components/rt-carplay/docs/zh-CN/lifecycle-and-ownership.md) 和 [媒体类型定义](../components/rt-carplay/include/rtcp/media.h)。

## Android Auto 会话

以 [receiver.h](../components/rt-androidauto/include/rtaa/receiver.h) 和 [core.h](../components/rt-androidauto/include/rtaa/core.h) 为准。Linux 的 [androidauto.c](../components/rt-carplay-demo/runtime/platform/linux/androidauto.c) 展示了 USB、回环 TCP 与无线连接如何共用接收、播放和退出逻辑。

1. 填入 `memory`、`transport`、`tls`、`sink`、`geometry`、`channels` 以及设备名称、厂商和型号。`memory_limit` 包括接收器缓冲区与 TLS 包装层，Mbed TLS 内部分配需另外计入平台预算。
2. 创建前用 `rtaa_geometry_validate` 检查帧尺寸与视口。应用应同时确认手机支持所请求的分辨率。`io_timeout_ms`、`heartbeat_ms`、`session_timeout_ms` 都以毫秒计。
3. `rtaa_receiver_create` 失败时由调用者关闭传输。成功后，传输立即归接收器持有，即使 `start` 失败也要用 `destroy` 清理，不能再手动关闭同一传输。
4. 串行调用 `start`、`poll` 和输入 API。回调不得重入同一对象。遇到 `RTAA_AGAIN` 可以继续推进；出现负值时记录错误与状态，处理终止并释放资源。终止关闭或销毁只会释放传输一次。

### 媒体、输入和按键

`sink.start`、`sink.data`、`sink.stop` 按 `rtaa_role` 区分视频、媒体、系统音和语音。`data` 的时间戳单位为微秒。必须在回调内消费或复制数据，媒体回调返回错误会关闭会话。没有音频焦点回调时默认报告丢失焦点。手机状态和媒体信息按增量交付，更新本地快照时保留本次缺省的字段。

`rtaa_receiver_touch(receiver, action, id, x, y, us)` 的 `action` 为按下 `0`、释放 `1`、拖动 `2`。按下必须位于视口内，后续事件沿用相同的 `id`。越界拖动返回 `RTAA_EBOUNDS`，越界释放使用上次有效位置。失去显示焦点或取消手势时调用 `rtaa_receiver_touch_cancel`。实体键只发送已经绑定的键码，每次按下必须配对释放。

### 板端前台入口

双协议系统先执行 `/etc/init.d/S20carplay stop`。以下示例中的文件和对端名需替换为实际配置。仅 Android Auto 的系统可以直接启动。

```sh
rt-carplay-demo androidauto-usb auto client.pem client.key ca.pem peer.example \
    --display --playback default --capture default
```

`--display` 使用 AIC MPP 和本地 Launcher。去掉 `--display` 时，视频标准输出需要重定向到普通文件或解码管道。TCP 入口主动连接本机回环地址，无线入口在 AP 上接受手机连接，详见 [Android Auto 操作指南](LINUX.md#android-auto-video-receiver)。应用退出后，双协议系统可执行 `/etc/init.d/S20carplay start` 恢复服务。

## 排查错误

两个 SDK 的错误码不同。日志应同时记录协议、调用名、返回值和会话状态。例如 `-7` 在 CarPlay 是 `RTCP_ESTATE`，在 Android Auto 是 `RTAA_ECANCEL`。

| 症状 | 优先检查 |
| --- | --- |
| CarPlay `poll` 返回 `RTCP_ESTATE` | 确认 `start` 成功，检查是否已停止，生命周期操作是否发生在回调内 |
| Android Auto 创建失败 | 检查视口、内存预算、通道上限、所启用服务的回调是否齐全，同时释放未移交的传输 |
| 能连接但无视频 | 确认焦点、视频通道、配置帧与关键帧顺序，以及队列是否及时消费 |
| 音频断续 | 记录到达时间、队列深度和设备写入耗时，区分传输抖动、解码积压与播放欠载 |
| 重连后触摸异常 | 重新获取几何信息，清除旧会话触摸状态。IPC 客户端同时更新 `session` 和 `stream` |
