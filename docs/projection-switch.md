# 双协议固件切换

双协议固件可在手机中心右上角选择 **CarPlay** 或 **Android Auto**，高亮项表示当前协议。也可在串口执行下列命令。先在 `/etc/androidauto/` 部署授权的 `client.crt`、`client.key` 和 `gal-root.pem`，检查 `date -u`。切换会中断投屏和原来的无线热点。

```sh
/usr/libexec/projection-switch androidauto
/etc/init.d/S95androidauto status
/usr/libexec/projection-switch carplay
/etc/init.d/S20carplay status
```

Launcher 通过 `fork` 创建子进程，子进程执行 `setsid()`，关闭继承的设备和 IPC 描述符，再用绝对路径 `exec` 切换程序。父进程继续运行，直到 supervisor 通知其退出。不要在 UI 线程等待子进程。若预检失败，当前 Launcher 继续工作，应回收子进程并允许重试。命令行调用会等到切换完成，成功返回 0，参数错误返回 2，其他非零值表示失败。

`projection-service` 通过 `/var/run/projection-start` 串行处理两个 init 脚本和切换请求。预检通过后先停止原 supervisor，等待 Launcher、守护进程和托管的 CarPlay AP 退出。新服务须通过 `androidautoctl` 或 `carplayctl` 的 `status` 检查，启用的 Launcher 也须在运行。启动失败时先清理目标，再按之前的运行参数重启原服务。停止超时会阻止另一套服务启动。故障时查看串口、两个 init 脚本的 `status` 及 `/var/run/{carplay,androidauto}/` 下的 PID 和设置。状态检查只验证本机服务，手机连接和屏幕显示需上板确认。

`/etc/androidauto/boot-mode` 存在时开机选择 Android Auto。切回 CarPlay 时将当前策略、配置、采集 PCM、播放 PCM 和 USB 路由保存在 `/etc/androidauto/last-mode`，再删除自启记录。再次切回时恢复这些参数，首次使用默认为 `auto standard auto auto auto`。CarPlay 继续读取 `/etc/carplay/arguments`、`ap-interface` 和 `no-launcher`。切换不清除配对记录。单协议固件不安装 `projection-switch`。

在 External Tree 运行 `python3 scripts/test-androidauto-service.py`，验证启动选择、进程退出、失败恢复和三种应用归档。板端再分别验证双向切换、断电重启后的选择、触摸、音频和热点释放。
