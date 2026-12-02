import contextlib
import os
import pathlib
import plistlib
import socket
import struct
import subprocess
import sys
import tempfile
import time


@contextlib.contextmanager
def receiver(binary, state, port):
    with tempfile.TemporaryFile() as log:
        command = [*binary, '--headless', '--lan', 'lo', '--state-dir', state, '--port', str(port)]
        process = subprocess.Popen(command, stdout=log, stderr=log)
        try:
            for attempt in range(100):
                try:
                    connection = socket.create_connection(('127.0.0.1', port), timeout=1)
                    break
                except ConnectionRefusedError:
                    if process.poll() is not None:
                        raise RuntimeError('Receiver exited before listening')
                    time.sleep(0.05)
            else:
                raise RuntimeError('Receiver did not start')
            with connection:
                yield connection, command
        except Exception:
            log.seek(0)
            print(log.read().decode(errors='replace'), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    status = process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    raise
                if status != 0:
                    raise RuntimeError(f'Receiver shutdown returned {status}')


def get_info(connection):
    connection.sendall(b'GET /info RTSP/1.0\r\nCSeq: 1\r\nContent-Length: 0\r\n\r\n')
    with connection.makefile('rb') as stream:
        assert stream.readline().startswith(b'RTSP/1.0 200 ')
        headers = {}
        while (line := stream.readline()) != b'\r\n':
            name, value = line.split(b':', 1)
            headers[name.lower()] = value.strip()
        return plistlib.loads(stream.read(int(headers[b'content-length'])))


def check_mdns():
    question = b'\x08_airplay\x04_tcp\x05local\0' + struct.pack('!HH', 12, 0x8001)
    query = struct.pack('!6H', 0, 0, 1, 0, 0, 0) + question
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(1)
        client.sendto(query, ('127.0.0.1', 5353))
        reply, peer = client.recvfrom(2048)
        assert peer == ('127.0.0.1', 5353)
        assert struct.unpack_from('!H', reply, 6)[0] > 0 and b'luban carplay' in reply.lower()


binary = sys.argv[1:]
with tempfile.TemporaryDirectory(prefix='carplay-smoke-') as temporary:
    base = pathlib.Path(temporary)
    state = base / 'state'
    marks = base / 'boot'
    marks.mkdir()
    os.environ['CARPLAY_BOOT_TRACE'] = str(marks)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    seed = pathlib.Path(state, 'identity.seed')
    with receiver(binary, state, port) as (connection, command):
        identity = get_info(connection)['deviceID']
        check_mdns()
        listener_mark = (marks / 'lan-listener').read_text()
        assert float((marks / 'receiver-identity').read_text()) <= float(listener_mark)
        assert float(listener_mark) <= float((marks / 'lan-mdns').read_text())
        assert not (marks / 'lan-session').exists()
        initial_seed = seed.read_bytes()
        assert len(initial_seed) == 32 and seed.stat().st_mode & 0o077 == 0
        instance = subprocess.run(command, capture_output=True, timeout=5)
        assert instance.returncode == 1 and b'state lock in use by another instance' in instance.stderr
    with receiver(binary, state, port) as (connection, _):
        assert get_info(connection)['deviceID'] == identity and seed.read_bytes() == initial_seed
        assert (marks / 'lan-listener').read_text() == listener_mark
    seed.write_bytes(b'')
    instance = subprocess.run(command, capture_output=True, timeout=5)
    assert instance.returncode == 1 and b'could not load identity and pair records' in instance.stderr
    assert seed.read_bytes() == b''
    public = base / 'public'
    public.mkdir()
    public.chmod(0o755)
    for invalid, diagnostic in ((base / 'missing' / 'state', b'No such file or directory'),
                                (public, b'Permission denied')):
        command = [*binary, '--headless', '--lan', 'lo', '--state-dir', invalid]
        instance = subprocess.run(command, capture_output=True, timeout=5, env={**os.environ, 'LC_ALL': 'C'})
        assert instance.returncode == 1 and diagnostic in instance.stderr, instance.stderr
print('Linux Demo smoke passed: RTSP/mDNS, state creation and diagnostics, locking, identity reuse and corruption, shutdown')
