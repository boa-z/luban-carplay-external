#!/usr/bin/env python3
import argparse
import re
from pathlib import Path
from statistics import median


def read_trace(path):
    text = path.read_text(errors='replace')
    values = {name: float(stamp) for name, stamp in
              re.findall(r'carplay-boot (?!por-sample)([\w-]+) (\d+\.\d+)', text)}
    for name, needle in [('kernel-log', 'Linux version '), ('rootfs-mounted', 'VFS: Mounted root '),
                         ('kernel-exec-init', 'Run /sbin/init as init process')]:
        match = re.search(r'\[\s*(\d+\.\d+)\]\s+' + needle, text)
        if match:
            values[name] = float(match[1])
    sample = re.search(r'carplay-boot por-sample (\d+\.\d+) (\d+)', text)
    offset = float(sample[2]) / 4_000_000 - float(sample[1]) if sample else None
    if offset is not None and (offset < 0 or offset > 120):
        offset = None
    return values, offset


def describe(samples):
    if not samples:
        return '—'
    return f'{median(samples):.3f} [{min(samples):.3f}, {max(samples):.3f}] n={len(samples)}'


def display(groups, clock):
    print(f'\n{clock} seconds, median [min, max]')
    print(f'{"Stage":<28} {"Before":<31} {"After":<31} Δ median')
    stages = sorted({name for group in groups for values, _ in group for name in values})
    for name in stages:
        samples = [[values[name] + ((offset or 0) if clock == 'POR estimate' else 0) for values, offset in group
                    if name in values and (clock == 'Linux' or offset is not None)] for group in groups]
        if any(samples):
            before, after = samples
            delta = f'{median(after) - median(before):+.3f}' if before and after else '—'
            print(f'{name:<28} {describe(before):<31} {describe(after):<31} {delta}')


def main():
    parser = argparse.ArgumentParser(description='Compare board boot readiness reports, one file per cold boot.')
    parser.add_argument('--before', nargs='+', type=Path, default=[])
    parser.add_argument('--after', nargs='+', type=Path, required=True)
    args = parser.parse_args()
    groups = [[read_trace(path) for path in paths] for paths in (args.before, args.after)]
    if not any(values for group in groups for values, _ in group):
        parser.error('no boot markers found')
    display(groups, 'Linux')
    if any(offset is not None for group in groups for _, offset in group):
        display(groups, 'POR estimate')


if __name__ == '__main__':
    main()
