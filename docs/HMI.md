# D213 Linux HMI 使用与验收

板端使用 1024×600 屏幕。点击底栏进入主页、手机互联或系统设置。双协议镜像在手机互联页提供协议切换，单协议镜像直接启动对应接收端。界面示例来自运行在 RISC-V QEMU 的 Linux Launcher，车辆与手机信息由测试数据提供。[中英文截图](https://github.com/boa-z/rt-carplay-demo/tree/main/docs/screenshots)

## 连接与显示

| 入口 | 操作与生效条件 |
| --- | --- |
| 手机互联 | 查看连接状态、曲目、专辑、进度和手机详情。CarPlay 在收到 iAP2 数据后显示 JPEG 或 PNG 封面、剩余距离、最多三条转向和八条车道。高亮箭头表示手机推荐方向。 |
| 连接 → 蓝牙 | 在无线 CarPlay 下打开 120 秒配对窗口。输入 1–32 字节名称，应用后重启 S20carplay，再用 bluetoothctl show 查看 Alias。修改的是 BlueZ 适配器别名，热点 SSID 保持独立。 |
| 连接 → 已配对设备 | 在 CarPlay 中分别列出 AirPlay、USB 和当前蓝牙适配器的记录。断开手机，选中记录，核对标识后确认删除。彻底重新配对时还要清除手机端对应记录。 |
| 显示 | 修改背光、浅色或深色、全屏或融合布局。融合需要 MPP 和可裁剪的 UI 图层。CarPlay 还可单独设置手机外观。 |
| 声音 | 调整本地播放音量、切换话筒静音。重连后检查语音输入和音乐输出。 |
| 通用 → 实体按键 | K4 至 K7 默认为返回、主页、语音助手、播放/暂停。还可选择上一曲、下一曲或无操作。两套 Launcher 共用保存的映射。Android Auto 需要手机绑定相应键码并获取投屏焦点。 |
| 开发者选项 | 保存 30 或 60 FPS 后重启接收服务，下一次显示协商生效。命令行显式指定帧率时使用命令行值。 |
| 系统 → 关于 | 核对接收端、Demo 提交前 12 位与 UTC 构建时间。直接从源码配置且缺少版本文件时显示 local。 |

启动日志中的 `HMI 1024x600 virtual_height=1200 pages=2` 表示启用双页翻转。连续切换主页、手机互联和设置，检查是否出现分块刷新、旧帧残影或触摸偏移。屏幕分辨率正确但只有一页时，核对设备树的 `height-virtual`、驱动的 `ypanstep` 和显存大小。

## 日期与时间

进入「通用 → 日期与时间」，点输入框调出键盘。Linux 系统时钟与 RTC 使用 UTC，界面按保存的 UTC 偏移显示。默认沿用本地系统偏移。配置保存在 Launcher 状态目录，板端默认为 `/var/lib/carplay`。

- **手动**填写 `YYYY-MM-DD`、`HH:MM:SS` 和 `±HH:MM`，例如 `+08:00`。点击「应用」后切换为手动模式。可设置 2020 至 2099 年，偏移范围为 UTC−12 至 UTC+14。
- **与 iPhone 同步**从有线或无线 CarPlay 的 iAP2 运行链路取得 UTC 和时区，手机未提供时显示等待状态。开启后持续生效，手动应用时间可退出。
- **联网校时**从可达的 NTP 服务器获取一次时间样本。默认 `pool.ntp.org`，可改成局域网主机名或 IPv4 地址。要求 DNS 可用或直接输入 IP，并允许 UDP 123。联网校时沿用当前偏移和模式。

用 `date -u` 和 `hwclock -r -u` 交叉检查。写系统时钟需要相应权限，有 RTC 时还应断电重启确认时间保持。Android Auto 证书有效期检查使用系统时钟。

## 以太网和 Wi-Fi

状态栏图标反映接口链路和 IPv4 地址。「连接 → 有线网络」显示 eth0 的链路、地址、掩码、网关、系统首个 DNS 和 MAC。接入网线后由 S41carplay-ethernet 申请 DHCP 租约。

默认的无线 CarPlay 由 `carplay-ap` 管理 wlan0。自定义 `/etc/carplay/arguments` 时由宿主管理 AP，界面仅显示网络信息。使用集成网络功能请刷入完整新版固件，以便一起更新内核、iptables 扩展和服务脚本。

### 维护模式

1. 在「连接 → Wi-Fi」点击「暂停 CarPlay 并连接 Wi-Fi」。无线热点会关闭，有线 USB 仍可使用。
2. 扫描完成后选择网络，输入 WPA/WPA2-PSK 密码，点「连接」。界面最多列出 24 个可见 SSID，支持 8–63 字节密码。当前输入框不支持密码中的双引号。等待 IPv4 地址后即可联网校时。
3. 「重新连接」读取上次保存的 `/var/lib/carplay/station.conf`。「忘记网络」停止 STA 和 DHCP 并删除凭据。配置文件按 0600 权限保存。
4. 点击「退出 Wi-Fi 维护模式」。确认 `wpa_supplicant` 已退出，`wlan0` 回到 `192.168.74.1/24`，出现 `RTSP ready on wlan0` 后重连手机。重启服务也会恢复默认热点。

### 通过热点共享有线网络

默认关闭。在 AP 模式点击「通过热点共享有线网络」。当 eth0 有载波、默认路由和可用的 IPv4 DNS 配置时，服务建立专用 `CP_FORWARD` 转发链和 MASQUERADE 规则，给新 DHCP 租约提供网关和 DNS。已有租约的手机可能需要重新连接。上行条件消失时撤销共享，退出 AP 时恢复接口原有转发开关。共享状态表示网关配置已生效，手机是否实际选择该路由需检查流量计数。

~~~sh
ip -4 addr show dev wlan0
ip -4 route
cat /run/carplay/wifi-state
iptables -nvL CP_FORWARD
iptables -t nat -nvL POSTROUTING
~~~

## 模拟定位与串口

在无线 CarPlay 的「开发者选项 → 模拟定位」填写十进制度数，最多六位小数，南纬和西经使用负号。选择「固定点」只使用 A，选择「A 点到 B 点」还需填写不同的终点及 1–300 km/h 的速度。首次开启后重新连接无线 CarPlay，使新 iAP2 会话声明定位能力。手机订阅后按秒发送所请求的 GGA、RMC 和 PASCD，界面显示运动状态、累计入队数和失败数。到达 B 后保持静止。点击「关闭」立即停止模拟，重启服务默认关闭。

配置 `--gnss /dev/ttySx` 时使用 9600 baud 串口，转发 GGA/RMC，模拟入口受限。测试真实定位前核对串口引脚和波特率。仪表显示的是独立模拟车辆数据。

## USB0 开发文件交换

USB0 连接电脑，USB1 保留给手机。板端串口执行 `projection-usb-files`，保持前台运行。该命令通过 FunctionFS 启动独立网络命名空间和受限文件根目录中的 adbd，使用 UID 2000。开发文件放在 `/var/lib/projection-files`，在电脑端对应 `/files`。使用可信开发主机，操作结束后在串口按 Ctrl+C 释放 USB0。

~~~sh
adb devices
adb push sample.bin /files/sample.bin
adb pull /files/sample.bin returned.bin
cmp sample.bin returned.bin
~~~

## 上板检查顺序

先检查 USB0 文件往返与 USB1 音乐同时运行，再测试无线音乐和触摸、蓝牙改名与重新配对。切换 STA 前保存当前网络状态，退出后复测无线重连。使用真实导航软件检查转向顺序、车道高亮和路线结束后的清空行为。最后切换到 Android Auto 验证实体按键、音量及 30/60 FPS 协商。[验证记录](VALIDATION.md) · [本地接口](IPC.md)
