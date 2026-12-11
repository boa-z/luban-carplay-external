import argparse
import socket
import struct
import sys
from pathlib import Path


def read_exact(stream, length):
    data = stream.read(length)
    if len(data) != length:
        raise EOFError('CarPlay video connection closed')
    return data


def video(directory):
    header = struct.Struct('!4sIIIQQQ')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.connect(str(directory / 'video.sock'))
        with client.makefile('rb') as stream:
            while True:
                magic, kind, length, *_ = header.unpack(read_exact(stream, header.size))
                if magic != b'CPV1' or kind not in (1, 2) or not 0 < length <= 1024 * 1024:
                    raise ValueError('Invalid CarPlay video header')
                sys.stdout.buffer.write(read_exact(stream, length))


def control(directory, command, watch):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
        client.connect(str(directory / 'control.sock'))
        client.sendall(command.encode('ascii'))
        while True:
            packet = client.recv(2048)
            if not packet:
                raise EOFError('CarPlay control connection closed')
            print(packet.decode(), flush=True)
            if packet.startswith(b'ERR '):
                return 1
            if not watch:
                return 0


def main():
    parser = argparse.ArgumentParser(description='Read state or video from carplayd')
    parser.add_argument('--state-dir', type=Path, default=Path('/var/lib/carplay'))
    parser.add_argument('action', choices=('status', 'watch', 'command', 'video'))
    parser.add_argument('arguments', nargs='*')
    args = parser.parse_args()
    if bool(args.arguments) != (args.action == 'command'):
        parser.error('provide a wire command only with the command action')
    try:
        if args.action == 'video':
            video(args.state_dir)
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
