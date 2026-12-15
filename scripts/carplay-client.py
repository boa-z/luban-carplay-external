import argparse
import socket
import struct
import sys
import time
from pathlib import Path


def open_control(directory):
    client = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    client.settimeout(2)
    try:
        client.connect(str(directory / 'control.sock'))
        if request(client, 'VERSION') != 'VERSION 2 STATE 1 CPV1':
            raise ValueError('Unsupported CarPlay IPC version')
    except (OSError, ValueError, EOFError):
        client.close()
        raise
    return client


def receive_control(client):
    packet, _, flags, _ = client.recvmsg(2048)
    if flags & socket.MSG_TRUNC:
        raise ValueError('CarPlay control message exceeds 2048 bytes')
    if not packet:
        raise EOFError('CarPlay control connection closed')
    return packet.decode('utf-8', errors='replace')


def request(client, command):
    packet = command.encode('ascii')
    if client.send(packet) != len(packet):
        raise OSError('Incomplete CarPlay control command')
    return receive_control(client)


def parse_state(message):
    first, *metadata = message.split('\n')
    words = first.split()
    if len(words) != 16 or words[:2] != ['STATE', '1'] or len(metadata) != 6:
        raise ValueError(f'Invalid or unsupported CarPlay snapshot: {first}')
    fields = ('flags', 'owner', 'stream', 'session', 'host_ui', 'pairing', 'passkey',
              'width', 'height', 'fps', 'battery', 'charging', 'signal', 'call')
    state = dict(zip(fields, map(int, words[2:])))
    state.update(zip(('title', 'artist', 'carrier', 'road', 'destination', 'distance'), metadata))
    return state


def hmi(directory, display):
    with open_control(directory) as client:
        reply = request(client, 'UI 1')
        if reply != 'OK 0':
            raise ValueError(f'UI 1: {reply}. Check whether another HMI holds the control connection.')
        reply = request(client, 'DISPLAY ' + ' '.join(display))
        if reply != 'OK 0':
            raise ValueError(f'DISPLAY: {reply}')
        print('HMI registered. Press Ctrl+C to release it.', flush=True)
        previous = None
        while True:
            state = parse_state(request(client, 'STATUS'))
            if state != previous:
                flags = state['flags']
                print(f"display={state['width']}x{state['height']}@{state['fps']} "
                      f"session={state['session']} stream={state['stream']} "
                      f"receiver={bool(flags & 1)} video={bool(flags & 16)} touch={bool(flags & 64)}",
                      flush=True)
                if state['pairing'] and state['passkey'] >= 0:
                    print(f"pairing={state['pairing']} passkey={state['passkey']:06d}", flush=True)
                previous = state
            time.sleep(0.2)


def read_exact(stream, length):
    data = stream.read(length)
    if len(data) != length:
        raise EOFError('CarPlay video connection closed')
    return data


def video(directory):
    header = struct.Struct('!4sIIIQQQ')
    with open_control(directory) as owner, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        if request(owner, 'UI 1') != 'OK 0':
            raise ValueError('Another HMI owns the video stream')
        client.connect(str(directory / 'video.sock'))
        with client.makefile('rb') as stream:
            while True:
                magic, kind, length, *_ = header.unpack(read_exact(stream, header.size))
                if magic != b'CPV1' or kind not in (1, 2) or not 0 < length <= 1024 * 1024:
                    raise ValueError('Invalid CarPlay video header')
                sys.stdout.buffer.write(read_exact(stream, length))


def control(directory, command, watch):
    with open_control(directory) as client:
        reply = request(client, command)
        print(reply, flush=True)
        if reply.startswith('ERR '):
            return 1
        if not watch:
            return 0
        client.settimeout(None)
        while True:
            print(receive_control(client), flush=True)


def main():
    parser = argparse.ArgumentParser(description='Read state or video from carplayd')
    parser.add_argument('--state-dir', type=Path, default=Path('/var/lib/carplay'))
    parser.add_argument('action', choices=('status', 'watch', 'hmi', 'command', 'video'))
    parser.add_argument('arguments', nargs='*')
    args = parser.parse_args()
    if args.action == 'hmi' and len(args.arguments) != 4:
        parser.error('usage: hmi WIDTH HEIGHT FPS TOUCHES')
    if args.action == 'command' and not args.arguments:
        parser.error('provide a wire command')
    if args.action in ('status', 'watch', 'video') and args.arguments:
        parser.error(f'{args.action} takes no arguments')
    try:
        if args.action == 'video':
            video(args.state_dir)
        elif args.action == 'hmi':
            hmi(args.state_dir, args.arguments)
        else:
            command = ' '.join(args.arguments) if args.action == 'command' else args.action.upper()
            return control(args.state_dir, command, args.action == 'watch')
    except (EOFError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
