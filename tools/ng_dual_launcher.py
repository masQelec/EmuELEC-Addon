"""Admit explicit dual-ABI launcher and no-libc AArch64 canary builds."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LAUNCHER = 'seccomp-launch'
CANARY = 'seccomp-arm64-canary'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def report(directory):
    result = {}
    for name, abi in ((LAUNCHER, (1, 40)), (CANARY, (2, 183))):
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing dual ABI binary')
        data = path.read_bytes()
        if (len(data) < 64 or data[:4] != b'\x7fELF' or data[5:7] != b'\x01\x01'
                or (data[4], int.from_bytes(data[18:20], 'little')) != abi):
            raise ValueError('Invalid dual ABI binary: ' + name)
        if name == LAUNCHER:
            if struct.unpack_from('<I', data, 36)[0] & 0x600 != 0x400 or b'MASQELEC_NG_DUAL_ABI=PASS' not in data:
                raise ValueError('Missing ARM hard-float dual filter')
        else:
            phoff = struct.unpack_from('<Q', data, 32)[0]
            entsize, count = struct.unpack_from('<HH', data, 54)
            if (struct.unpack_from('<H', data, 16)[0] != 2 or phoff < 64 or entsize != 56
                    or not 1 <= count <= 128 or phoff + entsize * count > len(data)):
                raise ValueError('Invalid canary program headers')
            types = {struct.unpack_from('<I', data, phoff + n * entsize)[0] for n in range(count)}
            if types & {2, 3} or 1 not in types:
                raise ValueError('Canary must not need a loader')
        result[name] = digest(data)
    return {'schema': 'emuelec-ng-dual-launcher/1', 'files': result,
            'sources': {name: digest((ROOT / 'src' / (name + '.c')).read_bytes()) for name in result}}


def verified_files(directory, reference):
    expected = report(directory)
    path = directory / 'receipt.json'
    if path.is_symlink() or json.loads(path.read_bytes()) != expected:
        raise ValueError('Invalid dual ABI launcher receipt')
    def dynamic(path):
        import re
        lines = subprocess.check_output(['readelf', '-W', '-d', str(path)], text=True)
        return sorted(line.strip() for line in lines.splitlines() if re.search(r'\((NEEDED|RUNPATH|RPATH)\)', line))
    # Compare canonical tags, ignoring different ELF dynamic table offsets.
    if dynamic(directory / LAUNCHER) != dynamic(reference):
        raise ValueError('Dual ABI launcher dependency continuity failed')
    files = {'runtime/' + name: (directory / name).read_bytes() for name in expected['files']}
    if any(digest(data) != expected['files'][Path(name).name] for name, data in files.items()):
        raise ValueError('Dual ABI launcher changed during admission')
    return files


if __name__ == '__main__':
    directory = Path(sys.argv[1])
    with (directory / 'receipt.json').open('x') as file:
        json.dump(report(directory), file, indent=2, sort_keys=True)
        file.write('\n')
