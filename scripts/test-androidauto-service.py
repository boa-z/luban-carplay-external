import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time


overlay = Path(__file__).resolve().parents[1] / 'board/d211/rootfs'
services = ('etc/init.d/S95androidauto', 'usr/libexec/androidauto-supervisor')
shared = ('usr/libexec/projection-process', 'usr/libexec/projection-service')
switch = 'usr/libexec/projection-switch'
carplay_services = ('etc/init.d/S20carplay', 'usr/libexec/carplay-supervisor')


def check_packages(root):
    target = root / 'target'
    images = root / 'images'
    images.mkdir(parents=True)
    shutil.copytree(overlay, target)
    for protocol in ('carplay', 'androidauto'):
        for suffix in ('d', '-launcher', 'ctl'):
            program = target / 'usr/bin' / (protocol + suffix)
            program.write_text(program.name)
            program.chmod(0o755)
    shutil.copy(target / 'usr/bin/carplayd', target / 'usr/bin/rt-carplay-demo')
    (target / 'etc/androidauto').mkdir()
    (target / 'etc/androidauto/client.key').write_text('fixture')

    def digest(name):
        return hashlib.sha256((target / 'usr/bin' / name).read_bytes()).hexdigest()

    for protocols in (('carplay',), ('androidauto',), ('carplay', 'androidauto')):
        (root / '.config').write_text(''.join(f'BR2_PACKAGE_RT_{name.upper()}=y\n' for name in protocols))
        programs = ('carplayd', 'carplay-launcher', 'carplayctl') if 'carplay' in protocols else ()
        manifest = {'application_sha256': digest('rt-carplay-demo'),
                    'carplay_programs_sha256': {name: digest(name) for name in programs}}
        (images / 'firmware-manifest.json').write_text(json.dumps(manifest))
        package = root / '-'.join(protocols)
        subprocess.run([Path(__file__).with_name('package-d213-app'), root, package], check=True)
        with tarfile.open(next(package.glob('*.tar.gz'))) as archive:
            names = set(archive.getnames())
            assert set(shared) <= names and (switch in names) == (len(protocols) == 2)
            assert not any(name.startswith('etc/androidauto/') for name in names)
            for protocol, paths in (('carplay', carplay_services), ('androidauto', services)):
                for path in (*paths, f'usr/bin/{protocol}ctl', f'usr/bin/{protocol}d', f'usr/bin/{protocol}-launcher'):
                    assert (path in names) == (protocol in protocols), path
                    if path in names:
                        assert archive.getmember(path).mode & 0o111


def check_boot(root):
    config = root / 'build.config'
    config.write_text('BR2_PACKAGE_RT_ANDROIDAUTO=y\n')
    (root / 'bin').mkdir()
    (root / 'bin/patchelf').symlink_to(shutil.which('true'))
    for path in (*services, *shared, switch):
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
        assert not (root / switch).exists()
        assert stat.S_IMODE(boot.parent.stat().st_mode) == 0o700
        if policy == 'off':
            assert not boot.exists()
        else:
            assert boot.read_bytes() == f'{policy or "auto"} standard auto auto auto\n'.encode()
    config.write_text('BR2_PACKAGE_RT_ANDROIDAUTO=y\nBR2_PACKAGE_RT_CARPLAY=y\n')
    shutil.copy(overlay / switch, root / switch)
    (root / 'usr/libexec/carplay-ap').touch()
    env.pop('ANDROID_AUTO_BOOT')
    subprocess.run(command, env=env, check=True)
    assert not boot.exists()
    assert os.access(root / switch, os.X_OK)
    env['ANDROID_AUTO_BOOT'] = 'bad'
    assert subprocess.run(command, env=env, capture_output=True).returncode == 2
    config.write_text('')
    boot.touch()
    subprocess.run(command, env=env, check=True)
    assert not boot.exists() and not any((root / path).exists() for path in services)
    assert not (root / switch).exists()


def check_service(root):
    def install(path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        for prefix in ('/etc/', '/var/run/', '/var/lib/', '/usr/share/', '/usr/libexec/', '/usr/bin/', '/dev/console'):
            text = text.replace(prefix, str(root) + prefix)
        if (root / 'ash').exists():
            text = text.replace('/bin/sh', str(root / 'ash'))
        target.write_text(text.replace('@python@', sys.executable))
        target.chmod(0o755)
        return target

    def run(script, *args, expected=0, reply=''):
        result = subprocess.run([script, *args], input=reply, text=True, capture_output=True,
                                timeout=30, start_new_session=True)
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

    def gone(*pids):
        for pid in pids:
            status = Path(f'/proc/{pid}/stat')
            assert not status.exists() or status.read_text().split()[2] == 'Z', pid

    def stopped(*pids):
        gone(*pids)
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
    for path in (*services, *shared, switch, *carplay_services):
        install(path, (overlay / path).read_text())
    carplay = root / 'etc/init.d/S20carplay'
    service = root / services[0]
    helper = root / switch
    install('usr/libexec/carplay-boot-mark', '#!/bin/sh\nexit 0\n')
    install('usr/bin/carplayctl', '''#!/bin/sh
[ "$1" = --state-dir ] && [ -S "$2/control.sock" ] && [ "$3" = status ] || exit 4
echo 'ctl status'
''')
    daemon = 'androidautod'
    launcher = 'androidauto-launcher'
    for name in (daemon, launcher, 'carplayd', 'carplay-launcher', 'carplay-ap'):
        install(('usr/libexec/' if name == 'carplay-ap' else 'usr/bin/') + name, '''#!@python@
import os, signal, socket, sys
name = os.path.basename(sys.argv[0])
assert 'AA_USB_RECOVER' not in os.environ and 'AA_USB_RETRY_FILE' not in os.environ
if os.path.exists('/var/run/fail-' + name):
    sys.exit(1)
if name == 'androidautod':
    control = socket.socket(socket.AF_UNIX)
    control.bind(sys.argv[sys.argv.index('--socket') + 1])
elif name == 'carplayd':
    directory = sys.argv[sys.argv.index('--state-dir') + 1]
    os.makedirs(directory, exist_ok=True)
    path = directory + '/control.sock'
    if os.path.exists(path):
        os.unlink(path)
    control = socket.socket(socket.AF_UNIX)
    control.bind(path)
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
        keys = ' --keycode 4 --keycode 3 --keycode 88 --keycode 85 --keycode 87 --keycode 231'
        default = f'--policy auto --capture auto --playback auto --route auto --socket {socket}' + keys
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
                                    f'--socket {socket}{keys} --discovery-info --no-hfp')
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
        run(helper, expected=2)
        run(helper, 'bad', expected=2)
        run(helper, 'androidauto', 'carplay', expected=2)
        original = carplay_pid.read_text()
        run(helper, 'carplay')
        assert carplay_pid.read_text() == original and 'ctl status' in run(carplay, 'status')
        (config / 'client.crt').unlink()
        run(helper, 'androidauto', expected=1)
        assert carplay_pid.read_text() == original and not boot.exists()
        (config / 'client.crt').write_text('fixture')
        previous = [int(path.read_text()) for path in (runtime.parent / 'carplay').glob('*.pid')]
        assert len(previous) == 3
        run(helper, 'androidauto')
        gone(*previous)
        assert not carplay_pid.exists() and boot.read_text() == 'auto standard auto auto auto\n'
        run(service, 'restart', 'wireless-first', 'identity', 'hw:2,0', 'off', '1-2.3')
        selected = 'wireless-first identity hw:2,0 off 1-2.3\n'
        active = supervisor.read_text()
        run(helper, 'androidauto')
        assert active == supervisor.read_text() and boot.read_text() == selected
        server, display = child(daemon)[0], child(launcher)[0]
        run(helper, 'carplay')
        stopped(server, display)
        assert not boot.exists() and (config / 'last-mode').read_text() == selected
        assert carplay_pid.exists()
        failure = runtime.parent / 'fail-androidautod'
        failure.touch()
        run(helper, 'androidauto', expected=1)
        assert not boot.exists() and not supervisor.exists() and not lock.exists()
        run(carplay, 'status')
        failure.unlink()
        run(helper, 'androidauto')
        assert boot.read_text() == selected and (runtime / 'settings').read_text() == selected
        failure = runtime.parent / 'fail-carplay-launcher'
        failure.touch()
        run(helper, 'carplay', expected=1)
        assert not carplay_pid.exists() and boot.read_text() == selected
        assert (runtime / 'settings').read_text() == selected and not lock.exists()
        run(service, 'status')
        failure.unlink()
        run(service, 'stop')
        run(carplay, 'start')
        assert not carplay_pid.exists()
        run(service, 'start')
        assert (runtime / 'settings').read_text() == selected
        run(helper, 'carplay')
        assert carplay_pid.exists() and not boot.exists()
    finally:
        run(service, 'stop')
        run(carplay, 'stop')


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    check_packages(root / 'packages')
    check_boot(root)
    root = root / 'service'
    root.mkdir()
    if shutil.which('busybox'):
        (root / 'start-stop-daemon').symlink_to(shutil.which('busybox'))
        (root / 'ash').symlink_to(shutil.which('busybox'))
        (root / 'usleep').symlink_to(shutil.which('busybox'))
        os.environ['PATH'] = str(root) + ':' + os.environ['PATH']
    else:
        os.environ['PATH'] += ':/usr/sbin:/sbin'
        if not shutil.which('usleep'):
            delay = root / 'usleep'
            delay.write_text('#!/bin/sh\nsleep 0.$1\n')
            delay.chmod(0o755)
            os.environ['PATH'] = str(root) + ':' + os.environ['PATH']
    check_service(root)
