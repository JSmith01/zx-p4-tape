"""tools/p4build.py's binaries load a block: one piece, and split with the
rest of the loader in contended RAM, guided, with a hook, and with border
stripes.

    python3 tests/test_build.py
"""

import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
import harness                                          # noqa: E402
import p4format                                         # noqa: E402
from z80 import Z80                                     # noqa: E402

HOOK = 0x7f00                   # or a / ret
STUB = 0x7f10                   # call P4_LOAD / halt


def check(name, args, group):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'p4'
        subprocess.run([sys.executable, str(ROOT / 'tools' / 'p4build.py'), '-o', str(out)] + args,
                       check=True, capture_output=True)
        info = json.loads(out.with_suffix('.json').read_text())
        cpu = Z80(machine='128k')
        for fname, f in info['files'].items():
            data = (Path(tmp) / fname).read_bytes()
            cpu.mem[f['org']:f['org'] + len(data)] = data
    load = info['entries']['load']
    cpu.mem[HOOK:HOOK + 2] = bytes([0xb7, 0xc9])
    cpu.mem[STUB:STUB + 4] = bytes([0xcd, load & 0xff, load >> 8, 0x76])
    data = random.Random(len(name)).randbytes(5000)
    profile = p4format.PROFILES[str(info['profile'])]
    edges, first, end = channel.play(p4format.block_pulses(data, 9, group, profile), channel.WORN, seed=3)
    cpu.port_in = harness.Ear(edges, first)
    cpu.sp, cpu.pc = 0x7ff0, STUB
    cpu.ix, cpu.de, cpu.a, cpu.c = 0xc000, 5000, 9, group
    stop = cpu.run(frozenset({STUB + 3}), int(end) + 4 * 3_546_900)
    ok = stop == STUB + 3 and cpu.a == 0 and bytes(cpu.mem[0xc000:0xc000 + 5000]) == data
    sizes = ', '.join(f'{k} {v["size"]} B' for k, v in info['files'].items())
    print(('ok   ' if ok else 'FAIL ') + f'{name}: {sizes}, status {cpu.a}')
    return ok


def main():
    results = [
        check('one piece, parity', ['--org', '0x8000', '--work', '0xb000', '--parbuf', '0xa000'], 8),
        check('split, guided, hook, no parity',
              ['--org', '0x8000', '--load-org', '0x6000', '--work', '0xb000', '--no-parity', '--guided',
               '--hook', hex(HOOK)], 0),
        check('profile 855, no tracking, saver included',
              ['--org', '0x9000', '--work', '0xb000', '--parbuf', '0xa000', '--profile', '855', '--no-track',
               '--save'], 4),
        check('one piece, parity, border stripes',
              ['--org', '0x8000', '--work', '0xb000', '--parbuf', '0xa000', '--load-border'], 8),
    ]
    sys.exit(0 if all(results) else 1)


if __name__ == '__main__':
    main()
