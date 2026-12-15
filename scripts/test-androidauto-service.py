import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time


overlay = Path(__file__).resolve().parents[1] / 'board/d211/rootfs'
services = ('etc/init.d/S95androidauto', 'usr/libexec/androidauto-supervisor')


def check_boot(root):
    config = root / 'build.config'
    config.write_text('BR2_PACKAGE_RT_ANDROIDAUTO=y\n')
    (root / 'bin').mkdir()
    (root / 'bin/patchelf').symlink_to(shutil.which('true'))
    for path in services:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(overlay / path, root / path)
    boot = root / 'etc/androidauto/boot-mode'
    env = dict(os.environ, BR2_CONFIG=str(config), HOST_DIR=str(root), CARPLAY_PRIVATE_MFI_DIR='')
    env.pop('ANDROID_AUTO_BOOT', None)
    command = ['sh', Path(__file__).with_name('post-build'), root]
    for policy in (None, 'auto', 'usb', 'wireless', 'wireless-first', 'off'):
        if policy:
            env['ANDROID_AUTO_BOOT'] = policy
        subprocess.run(command, env=env, check=True)
        assert all(os.access(root / path, os.X_OK) for path in services)
        assert stat.S_IMODE(boot.parent.stat().st_mode) == 0o700
        if policy == 'off':
            assert not boot.exists()
        else:
            assert boot.read_bytes() == f'{policy or "auto"} standard auto auto auto\n'.encode()
    config.write_text('BR2_PACKAGE_RT_ANDROIDAUTO=y\nBR2_PACKAGE_RT_CARPLAY=y\n')
    (root / 'usr/libexec/carplay-ap').touch()
    env.pop('ANDROID_AUTO_BOOT')
    subprocess.run(command, env=env, check=True)
    assert not boot.exists()
    env['ANDROID_AUTO_BOOT'] = 'bad'
    assert subprocess.run(command, env=env, capture_output=True).returncode == 2
    config.write_text('')
    boot.touch()
    subprocess.run(command, env=env, check=True)
    assert not boot.exists() and not any((root / path).exists() for path in services)


def check_service(root):
    def install(path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        for prefix in ('/etc/', '/var/run/', '/usr/libexec/', '/usr/bin/', '/dev/console'):
            text = text.replace(prefix, str(root) + prefix)
        if (root / 'ash').exists():
            text = text.replace('/bin/sh', str(root / 'ash'))
        target.write_text(text.replace('@python@', sys.executable))
        target.chmod(0o755)
        return target

    def run(script, *args, expected=0, reply=''):
        result = subprocess.run([script, *args], input=reply, text=True, capture_output=True, timeout=20)
        assert result.returncode == expected, (args, result, console.read_text())
        return result.stdout

    def child(name, previous=None):
        for attempt in range(100):
            lines = console.read_text().splitlines()
            for line in reversed(lines):
                if line.startswith(name + ' ') and line.split()[1].isdigit():
                    _, pid, args = line.split(' ', 2)
                    if int(pid) != previous:
                        return int(pid), args
                    break
            time.sleep(0.05)
        raise AssertionError((name, lines))

    def stopped(*pids):
        for pid in pids:
            status = Path(f'/proc/{pid}/stat')
            assert not status.exists() or status.read_text().split()[2] == 'Z', pid
        assert not socket.exists() and not list(runtime.glob('*.pid'))
        assert not supervisor.exists() and not (runtime / 'settings').exists()

    config = root / 'etc/androidauto'
    config.mkdir(parents=True)
    boot = config / 'boot-mode'
    runtime = root / 'var/run/androidauto'
    runtime.parent.mkdir(parents=True)
    socket = runtime / 'control.sock'
    supervisor = runtime.parent / 'androidauto.pid'
    carplay_pid = runtime.parent / 'carplay.pid'
    console = root / 'dev/console'
    console.parent.mkdir()
    console.touch()
    for path in (*services, 'etc/init.d/S20carplay'):
        install(path, (overlay / path).read_text())
    carplay = root / 'etc/init.d/S20carplay'
    service = root / services[0]
    install('usr/libexec/carplay-supervisor', '''#!/bin/sh
trap 'rm -f /var/run/carplay.pid; exit 0' TERM
while :; do sleep 0.1; done
''')
    daemon = 'androidautod'
    launcher = 'androidauto-launcher'
    for name in (daemon, launcher):
        install('usr/bin/' + name, '''#!@python@
import os, signal, socket, sys
name = os.path.basename(sys.argv[0])
assert 'AA_USB_RECOVER' not in os.environ and 'AA_USB_RETRY_FILE' not in os.environ
if name == 'androidautod':
    control = socket.socket(socket.AF_UNIX)
    control.bind(sys.argv[sys.argv.index('--socket') + 1])
elif os.path.exists('/var/run/ignore-term'):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
print(name, os.getpid(), *sys.argv[1:], flush=True)
signal.pause()
''')
    install('usr/bin/androidautoctl', '''#!/bin/sh
[ "$1" = --socket ] && [ "$2" = /var/run/androidauto/control.sock ] && [ -S "$2" ] || exit 4
shift 2
echo "ctl $*"
if [ "$1" = pair ]; then
    printf 'Confirm (yes/no) '
    read -r reply || exit 1
    echo "$reply"
fi
''')
    try:
        runtime.symlink_to(config)
        run(service, 'start', expected=1)
        runtime.unlink()
        run(service, 'start')
        run(service, 'status', expected=3)
        run(service, 'enable', expected=1)
        assert not boot.exists()
        for name in ('client.key', 'client.crt', 'gal-root.pem'):
            (config / name).write_text('fixture')
        run(carplay, 'start')
        time.sleep(0.3)
        assert carplay_pid.exists()
        for invalid in ('', 'wireless\n', 'usb standard auto auto\n', 'usb standard auto auto auto',
                        'usb standard auto auto auto extra\n', 'usb standard auto auto auto\n\n',
                        'usb standard auto auto auto\nwireless', 'usb  standard auto auto auto\n',
                        'usb baseline auto auto auto\n', 'usb mic off auto auto\n',
                        'usb standard auto null auto\n', 'usb standard auto auto 1-2.\n',
                        'off standard auto auto auto\n', 'usb standard auto auto auto\x00\n'):
            boot.write_text(invalid)
            run(service, 'start', expected=2)
            run(service, 'status', expected=2)
        assert carplay_pid.exists()
        run(service, 'enable')
        assert boot.read_text() == 'auto standard auto auto auto\n'
        assert not carplay_pid.exists()
        assert stat.S_IMODE(runtime.stat().st_mode) == 0o700
        lock = runtime.parent / 'projection-start'
        lock.mkdir()
        run(service, 'stop', expected=1)
        lock.rmdir()
        default = f'--policy auto --capture auto --playback auto --route auto --socket {socket}'
        server, args = child(daemon)
        assert args == default
        display, args = child(launcher)
        assert args == f'--socket {socket}'
        run(service, 'start')
        assert 'ctl status' in run(service, 'status')
        for reply in ('yes', 'no'):
            assert 'Confirm (yes/no) ' + reply in run(service, 'pair', reply=reply + '\n')
        for command in ('discover', 'disconnect', 'connect', 'connect auto', 'connect usb', 'connect wireless'):
            assert run(service, *command.split()) == f'ctl {command}\n'
        assert run(service, 'connect', 'wireless-first') == 'ctl connect wireless-first\n'
        run(service, 'pair', 'yes', expected=2)
        os.kill(server, signal.SIGKILL)
        server, args = child(daemon, server)
        assert args == default and child(launcher)[0] == display
        os.kill(display, signal.SIGKILL)
        display, args = child(launcher, display)
        assert args == f'--socket {socket}' and child(daemon)[0] == server
        run(service, 'stop')
        stopped(server, display)
        run(carplay, 'start')
        assert not carplay_pid.exists()
        (config / 'no-hfp').touch()
        (config / 'no-launcher').touch()
        run(service, 'start')
        assert child(daemon)[1] == default + ' --no-hfp'
        assert not (runtime / 'androidauto-launcher.pid').exists()
        (config / 'no-launcher').unlink()
        run(service, 'restart', 'wireless-first', 'identity')
        assert '--capture auto' in child(daemon)[1] and '--discovery-info' in child(daemon)[1]
        (runtime.parent / 'ignore-term').touch()
        run(service, 'restart', 'wireless-first', 'identity', 'auto', 'off', '1-2.3')
        (runtime.parent / 'ignore-term').unlink()
        stubborn = child(launcher)[0]
        assert child(daemon)[1] == (f'--policy wireless-first --capture auto --playback off --route 1-2.3 '
                                    f'--socket {socket} --discovery-info --no-hfp')
        run(service, 'restart')
        assert not Path(f'/proc/{stubborn}').exists()
        status = run(service, 'status')
        assert 'boot=auto' in status and 'policy=wireless-first profile=identity' in status
        for invalid in ('null', '--display', 'default\nusb', '$(id)'):
            run(service, 'enable', 'usb', 'standard', invalid, expected=2)
        run(service, 'restart', 'usb', 'unknown', expected=2)
        run(service, 'enable', 'usb', 'standard', 'plughw:0,0', 'hw:1,0', '1-1')
        assert boot.read_text() == 'usb standard plughw:0,0 hw:1,0 1-1\n'
        assert '--capture plughw:0,0 --playback hw:1,0 --route 1-1' in child(daemon)[1]
        (runtime / 'settings').write_text('usb\n')
        run(service, 'restart', expected=2)
        run(service, 'status', expected=2)
        server, display = child(daemon)[0], child(launcher)[0]
        os.kill(int(supervisor.read_text()), signal.SIGKILL)
        time.sleep(0.2)
        boot.write_text('wireless\n')
        run(service, 'disable')
        stopped(server, display)
        time.sleep(0.3)
        assert carplay_pid.exists() and not boot.exists()
    finally:
        run(service, 'stop')
        run(carplay, 'stop')


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    check_boot(root)
    root = root / 'service'
    root.mkdir()
    if shutil.which('busybox'):
        (root / 'start-stop-daemon').symlink_to(shutil.which('busybox'))
        (root / 'ash').symlink_to(shutil.which('busybox'))
        os.environ['PATH'] = str(root) + ':' + os.environ['PATH']
    else:
        os.environ['PATH'] += ':/usr/sbin:/sbin'
    check_service(root)
