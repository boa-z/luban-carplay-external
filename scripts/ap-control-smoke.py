#!/usr/bin/env python3
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def check(command, scenario):
    with tempfile.TemporaryDirectory(prefix='carplay-ap-') as directory, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control:
        control.bind(str(Path(directory, 'wlan0')))
        control.settimeout(5)
        args = [*command, '-s', directory, '-p', directory, '-i', 'wlan0', 'wait_enabled']
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                request, client = control.recvfrom(4096)
                assert request == b'ATTACH'
                control.sendto(b'FAIL\n' if scenario == 'rejected' else b'OK\n', client)
                if scenario != 'rejected':
                    assert control.recvfrom(4096)[0] == b'STATUS'
                    if scenario == 'during-status':
                        control.sendto(b'<3>AP-ENABLED', client)
                    control.sendto(b'state=ENABLED\n' if scenario == 'already-enabled' else b'state=COUNTRY_UPDATE\n', client)
                    if scenario == 'after-status':
                        control.sendto(b'<3>AP-ENABLED', client)
                    assert control.recvfrom(4096)[0] == b'DETACH'
                    control.sendto(b'OK\n', client)
                stdout, stderr = process.communicate(timeout=5)
                assert process.returncode == (scenario == 'rejected'), (scenario, stdout, stderr)
            finally:
                if process.poll() is None:
                    process.kill()


for scenario in ('already-enabled', 'during-status', 'after-status', 'rejected'):
    check(sys.argv[1:], scenario)
print('hostapd AP control passed: initial readiness, asynchronous transition, and attach rejection')
