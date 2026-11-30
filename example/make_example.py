"""Build the demo tape: a BASIC loader and the demo code in the ROM format,
then a screen and a 16 KB block in P4 (profile 570 unless --profile says
otherwise, parity after every 8).

    python3 example/make_example.py [--sjasmplus PATH] [--out build/example]

Writes OUT/p4demo.tzx, .pzx and .wav, and OUT/p4demo.json with the payloads'
file names for tests/test_example.py.
"""

import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import p4tape                                           # noqa: E402

BASIC = '10 CLEAR VAL "32767": LOAD "" CODE: RANDOMIZE USR VAL "32768"'


def screen():
    """A test card: colour bars, a stripe pattern and a solid P4 in blocks."""
    bitmap = bytearray(6144)
    for y in range(192):
        for xb in range(32):
            addr = ((y & 0xc0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | xb
            bitmap[addr] = 0x55 if (y >> 1) & 1 else 0xaa
    glyph = ['#### #  #', '#  # #  #', '#### ####', '#       #', '#       #']
    attrs = bytearray(768)
    for row in range(24):
        for col in range(32):
            ink = (col // 4) & 7
            attrs[row * 32 + col] = 0x40 | (ink << 3) | (7 - ink)
    for gy, line in enumerate(glyph):
        for gx, c in enumerate(line):
            if c == '#':
                for dy in range(2):
                    for dx in range(2):
                        attrs[(8 + gy * 2 + dy) * 32 + 7 + gx * 2 + dx] = 0x7f & 0x38 | 0x40 | 0x00
    return bytes(bitmap + attrs)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--sjasmplus', default=os.environ.get(
        'SJASMPLUS', str(ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus')))
    p.add_argument('--out', default=str(ROOT / 'build' / 'example'))
    p.add_argument('--profile', default='570', choices=('570', '855', '427'))
    p.add_argument('--no-track', action='store_true', help='build the loader without wow tracking')
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scr = screen()
    data = random.Random(4).randbytes(16384)
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    (out / 'demo-data.inc').write_text(f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'P4_PROFILE equ {a.profile}\n'
                                       f'P4_TRACK equ {0 if a.no_track else 1}\n')
    subprocess.run([a.sjasmplus, '--nologo', '--msg=war', f'-I{out}', f'--raw={out / "demo.bin"}',
                    f'--sym={out / "demo.sym"}', str(ROOT / 'example' / 'demo.asm')], check=True)
    code = (out / 'demo.bin').read_bytes()
    tape = p4tape.Tape()
    tape.rom_basic('p4demo', BASIC, autostart=10)
    tape.rom_code('p4demo', 32768, code)
    tape.p4(scr, 1, group=8, profile=a.profile)
    tape.p4(data, 2, group=8, profile=a.profile)
    tape.write_tzx(out / 'p4demo.tzx')
    tape.write_pzx(out / 'p4demo.pzx')
    tape.write_wav(out / 'p4demo.wav')
    (out / 'p4demo.json').write_text(json.dumps({'code': 'demo.bin', 'symbols': 'demo.sym',
                                                 'screen': 'screen.scr', 'data': 'data.bin'}) + '\n')
    print(f'p4demo: code {len(code)} bytes, tape {tape.duration():.1f} s -> {out}')


if __name__ == '__main__':
    main()
