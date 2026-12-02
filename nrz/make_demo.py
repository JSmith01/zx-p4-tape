#!/usr/bin/env python3
"""Build the NRZ demo tape: a BASIC loader and the demo code in the ROM
format, then a screen in 4B5B NRZI (nrz.asm).

    python3 nrz/make_demo.py [--cell 1000] [--out build/nrz]

Writes OUT/nrzdemo.tzx, OUT/nrzdemo.bin and OUT/nrzdemo.sym.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools')]
import nrztape                                          # noqa: E402
import zxtap                                            # noqa: E402

SJASMPLUS = os.environ.get('SJASMPLUS', str(ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'))
BASIC = '10 CLEAR VAL "32767": LOAD "" CODE: RANDOMIZE USR VAL "32768"'
ORG = 0x8000

FONT = {                                                # 4 x 5
    'N': ['1001', '1101', '1011', '1001', '1001'],
    'R': ['1110', '1001', '1110', '1010', '1001'],
    'Z': ['1111', '0010', '0100', '1000', '1111'],
    '4': ['1010', '1010', '1111', '0010', '0010'],
    'B': ['1110', '1001', '1110', '1001', '1110'],
    '5': ['1111', '1000', '1110', '0001', '1110'],
}


def screen():
    """Diagonal stripes, and NRZ 4B5B in big attribute letters."""
    scr = bytearray(6912)
    for y in range(192):
        addr = (y & 0xc0) << 5 | (y & 7) << 8 | (y & 0x38) << 2
        for x in range(32):
            scr[addr + x] = 0x33 << (y // 2 % 2) & 0xff if (x + y // 8) % 2 else 0x0f << (y % 4) & 0xff
    for r in range(24):
        for c in range(32):
            scr[6144 + r * 32 + c] = 0x40 | (1 + (r // 3) % 6) << 3 | 7   # bright, paper by row, white ink
    for text, row in (('NRZ', 5), ('4B5B', 13)):
        col = (32 - (5 * len(text) - 1)) // 2
        for k, ch in enumerate(text):
            for dy, line in enumerate(FONT[ch]):
                for dx, bit in enumerate(line):
                    if bit == '1':
                        scr[6144 + (row + dy) * 32 + col + 5 * k + dx] = 0x40 | 6 << 3 | 2   # yellow on red
    return bytes(scr)


def assemble(out, cell):
    out.mkdir(parents=True, exist_ok=True)
    src = out / 'nrzdemo.asm'
    src.write_text(f'NRZ_CELL equ {cell}\n    INCLUDE "{ROOT / "nrz" / "demo.asm"}"\n')
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', f'--raw={out / "nrzdemo.bin"}',
                        f'--sym={out / "nrzdemo.sym"}', str(src)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)
    return (out / 'nrzdemo.bin').read_bytes()


def rom_blocks(code):
    return zxtap.basic_blocks('nrzdemo', BASIC, autostart=10) + zxtap.code_blocks('nrzcode', ORG, code)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--cell', type=int, default=1000)
    p.add_argument('--out', default=str(ROOT / 'build' / 'nrz'))
    args = p.parse_args()
    out = Path(args.out)
    code = assemble(out, args.cell)
    tape = nrztape.Tape()
    blocks = rom_blocks(code)
    for k, b in enumerate(blocks):
        last = k == len(blocks) - 1
        tape.rom(b, pause_ms=100 if last else 1000, realtime=last)
    tape.nrz(screen(), cell=args.cell)
    tape.write(out / 'nrzdemo.tzx')
    secs = sum(nrztape.pulses(screen(), args.cell)) / 3_500_000
    print(f'{out / "nrzdemo.tzx"}: code {len(code)} bytes, screen in NRZ {secs:.1f} s')


if __name__ == '__main__':
    main()
