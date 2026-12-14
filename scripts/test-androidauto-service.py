import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


overlay = Path(__file__).resolve().parents[1] / 'board/d211/rootfs'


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
        run(service, 'enable', 'wireless')
        assert not (root / 'var/run/carplay.pid').exists()
        wait_for('ready')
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
        assert 'profile=baseline' in run(service, 'status')
        run(service, 'restart', 'usb', 'unknown', expected=2)
        run(service, 'restart', 'usb', 'identity', 'default', expected=2)
        assert 'profile=baseline' in run(service, 'status')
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
        assert 'profile=baseline' in run(service, 'status')
        assert '--capture' not in console.read_text()
        run(service, 'disable')
        time.sleep(0.3)
        assert (root / 'var/run/carplay.pid').exists()
        assert not (config / 'boot-mode').exists()
    finally:
        run(service, 'stop')
        run(carplay, 'stop')


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    if shutil.which('busybox'):
        (root / 'start-stop-daemon').symlink_to(shutil.which('busybox'))
        (root / 'ash').symlink_to(shutil.which('busybox'))
        os.environ['PATH'] = directory + ':' + os.environ['PATH']
    check_service(root)
