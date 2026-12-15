import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


overlay = Path(__file__).resolve().parents[1] / 'board/d211/rootfs'


def check_boot(root):
    config = root / 'build.config'
    config.write_text('BR2_PACKAGE_RT_ANDROIDAUTO=y\n')
    (root / 'bin').mkdir()
    (root / 'bin/patchelf').symlink_to(shutil.which('true'))
    boot = root / 'etc/androidauto/boot-mode'
    for mode in ('usb', 'wireless', 'off'):
        env = dict(os.environ, BR2_CONFIG=str(config), HOST_DIR=str(root),
                   ANDROID_AUTO_BOOT=mode, CARPLAY_PRIVATE_MFI_DIR='')
        subprocess.run(['sh', Path(__file__).with_name('post-build'), root], env=env, check=True)
        if mode == 'off':
            assert not boot.exists()
        else:
            assert boot.read_bytes() == f'{mode} standard auto auto auto\n'.encode()


def check_service(root):
    def install(path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        for prefix in ('/etc/', '/var/run/', '/run/aa-ap-', '/usr/libexec/', '/usr/bin/', '/dev/console'):
            text = text.replace(prefix, str(root) + prefix)
        if (root / 'ash').exists():
            text = text.replace('/bin/sh', str(root / 'ash'))
        target.write_text(text)
        target.chmod(0o755)
        return target

    def run(script, *args, expected=0, reply=None):
        result = subprocess.run([script, *args], input=reply, text=True, stdout=subprocess.PIPE, timeout=15)
        assert result.returncode == expected, (args, result.stdout, result.returncode)
        return result.stdout

    def wait_for(text):
        for attempt in range(60):
            if console.exists() and text in console.read_text():
                return
            time.sleep(0.1)
        raise AssertionError(console.read_text())

    config = root / 'etc/androidauto'
    config.mkdir(parents=True)
    boot = config / 'boot-mode'
    (root / 'var/run').mkdir(parents=True)
    (root / 'dev').mkdir()
    console = root / 'dev/console'
    for path in ('etc/init.d/S20carplay', 'etc/init.d/S95androidauto', 'usr/libexec/androidauto-supervisor'):
        install(path, (overlay / path).read_text())
    carplay = root / 'etc/init.d/S20carplay'
    service = root / 'etc/init.d/S95androidauto'
    install('usr/libexec/carplay-supervisor', '''#!/bin/sh
trap 'rm -f /var/run/carplay.pid; exit 0' TERM
while :; do sleep 0.1; done
''')
    install('usr/bin/rt-carplay-demo', '''#!/bin/sh
echo "$@"
test -d /var/run/androidauto && test "$RTAA_STATUS_SOCKET" = /var/run/androidauto/status.sock || exit 2
echo "recovery=${AA_USB_RECOVER-unset} file=${AA_USB_RETRY_FILE-unset}"
if [ -f /var/run/recovery-test ]; then
    case "$(cat /var/run/recovery-test)" in
        first) echo device >"$AA_USB_RETRY_FILE"; echo reset >/var/run/recovery-test; exit 3 ;;
        reset) echo error >/var/run/recovery-test; exit 4 ;;
        error) rm /var/run/recovery-test; exit 1 ;;
    esac
fi
if [ ! -e /var/run/retry ]; then touch /var/run/retry; exit 1; fi
echo ready
trap 'echo stopped; exit 0' TERM
while :; do sleep 0.1; done
''')
    try:
        run(service, 'start')
        run(service, 'status', expected=3)
        run(service, 'enable', 'wireless', expected=1)
        assert not (config / 'boot-mode').exists()
        for name in ('client.key', 'client.crt', 'gal-root.pem'):
            (config / name).write_text('fixture')
        run(carplay, 'start')
        time.sleep(0.3)
        assert (root / 'var/run/carplay.pid').exists()
        for invalid in ('', 'wireless\n', 'usb standard auto auto\n', 'usb standard auto auto auto',
                        'usb standard auto auto auto extra\n', 'usb standard auto auto auto\n\n',
                        'usb standard auto auto auto\nwireless', 'usb  standard auto auto auto\n',
                        'usb baseline auto auto auto\n', 'usb mic off auto auto\n',
                        'usb standard auto null auto\n', 'usb standard auto auto 1-2.\n',
                        'off standard auto auto auto\n', 'usb standard auto auto auto\x00\n'):
            boot.write_text(invalid)
            run(service, 'start', expected=2)
            run(service, 'status', expected=2)
        assert (root / 'var/run/carplay.pid').exists()
        run(service, 'enable', 'wireless')
        assert boot.read_text() == 'wireless standard auto auto auto\n'
        assert not (root / 'var/run/carplay.pid').exists()
        wait_for('ready')
        wait_for('recovery=unset file=unset')
        assert console.read_text().count('androidauto-wireless wlan0') == 2
        wait_for('--trust android-auto-ca --display --channel 36 --pair-display --listen --hfp')
        run(service, 'pair', expected=1)
        request = root / 'run/aa-ap-test/pair-1.pending'
        request.parent.mkdir(parents=True)
        (request.parent / 'listening').touch()
        run(service, 'discover')
        assert (request.parent / 'discover').exists()
        for reply, decision in [('yes', 'yes'), ('y', 'no')]:
            request.write_text('mock request')
            assert 'mock request' in run(service, 'pair', reply=reply + '\n')
            assert Path(str(request) + '.' + decision).exists()
            run(service, 'pair', expected=1)
        run(service, 'stop')
        wait_for('stopped')
        run(carplay, 'start')
        assert not (root / 'var/run/carplay.pid').exists()
        (config / 'no-hfp').touch()
        run(service, 'start')
        assert 'mode=wireless' in run(service, 'status')
        assert '--hfp' not in console.read_text()
        run(service, 'restart', 'usb')
        wait_for('androidauto-usb auto')
        assert '--pair-display' not in console.read_text()
        assert 'boot=wireless' in run(service, 'status')
        assert 'mode=usb profile=standard capture=auto' in run(service, 'status')
        wait_for('--capture auto')
        run(service, 'restart', 'usb', 'unknown', expected=2)
        run(service, 'restart', 'usb', 'identity', 'default', expected=2)
        assert 'mode=usb profile=standard' in run(service, 'status')
        for mode, profile, extra, suffix in [
            ('wireless', 'identity', [], '--discovery-info'),
            ('usb', 'mic', [], '--capture default'),
            ('wireless', 'compat', ['plughw:0,0'], '--discovery-info --capture plughw:0,0'),
        ]:
            run(service, 'restart', mode, profile, *extra)
            wait_for(suffix)
            assert f'mode={mode} profile={profile}' in run(service, 'status')
            assert ('--capture' in console.read_text()) == (profile != 'identity')
            assert ('--discovery-info' in console.read_text()) == (profile != 'mic')
        run(service, 'restart')
        wait_for('--discovery-info --capture plughw:0,0')
        run(service, 'enable', 'usb', 'standard', 'plughw:0,0', 'hw:1,0', '1-1')
        run(service, 'stop')
        run(service, 'start')
        wait_for('androidauto-usb 1-1')
        wait_for('--capture plughw:0,0 --playback hw:1,0')
        assert 'mode=usb profile=standard capture=plughw:0,0 playback=hw:1,0 route=1-1' in run(service, 'status')
        for invalid in ('null', '--display', 'default\nusb', '$(id)'):
            run(service, 'enable', 'usb', 'standard', invalid, expected=2)
        run(service, 'restart', 'usb', 'baseline')
        assert '--capture' not in console.read_text()
        settings = root / 'var/run/androidauto.settings'
        settings.write_text('usb\n')
        run(service, 'restart', expected=2)
        run(service, 'status', expected=2)
        run(service, 'stop')
        retry = root / 'var/run/androidauto.retry'
        (root / 'var/run/recovery-test').write_text('first')
        run(service, 'start')
        wait_for('receiver exited rc=4')
        wait_for('receiver exited rc=1')
        wait_for('ready')
        assert [line for line in console.read_text().splitlines() if line.startswith('recovery=')] == [
            f'recovery={policy} file={retry}' for policy in ('0', '1', 'spent', 'spent')]
        assert 'state=receiver attempts=4 last_exit=1 retry_delay=0' in run(service, 'status')
        boot.write_text('wireless\n')
        run(service, 'disable')
        assert not retry.exists()
        time.sleep(0.3)
        assert (root / 'var/run/carplay.pid').exists()
        assert not (config / 'boot-mode').exists()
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
    check_service(root)
