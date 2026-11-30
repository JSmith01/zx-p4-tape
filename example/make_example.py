"""Build the demo tape: a BASIC loader in the ROM format with the demo code
packed in its REM line, then a screen and a 14 KB block in P4 (profile 570
unless --profile says otherwise, parity after every 8). The screen and the
block come from w87/figure.py and w87/notes.py.

    python3 example/make_example.py [--sjasmplus PATH] [--zx0 PATH] [--out build/example]

Writes OUT/p4demo.tzx, .pzx and .wav, OUT/p4demo-rom.tap with the tape's
standard blocks, and OUT/p4demo.json with the payloads' file names for
tests/test_example.py.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'example' / 'w87')]
import figure                                           # noqa: E402
import notes                                            # noqa: E402
import p4tape                                           # noqa: E402
import zxtap                                            # noqa: E402

# Line 1 is a REM with remstub.asm's code, which starts at PROG + 5.
BASIC = '2 CLEAR VAL "32767": RANDOMIZE USR (PEEK VAL "23635"+VAL "256"*PEEK VAL "23636"+VAL "5")'


DATA_AT = 0xc000


def block():
    """The P4 block: the figure's frames, each its cell rows of 8 bitmap
    lines and then the attributes (the order play.asm copies them in), then
    the tune's two voices. Returns (bytes, the voices' addresses)."""
    data = bytearray()
    for bitmap, attrs in figure.frames(16):
        for r in range(figure.FIG_H):
            for y in range(8):
                data += bitmap[r * 8 + y]
            data += attrs[r * figure.FIG_W:(r + 1) * figure.FIG_W]
    lower, upper = notes.streams()
    at_lower = DATA_AT + len(data)
    data += lower
    at_upper = DATA_AT + len(data)
    data += upper
    return bytes(data), at_lower, at_upper


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--sjasmplus', default=os.environ.get(
        'SJASMPLUS', str(ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus')))
    p.add_argument('--zx0', default=os.environ.get(
        'ZX0', str(ROOT.parent / 'zx3d' / '.tools' / 'z88dk' / 'bin' / 'z88dk-zx0')))
    p.add_argument('--out', default=str(ROOT / 'build' / 'example'))
    p.add_argument('--profile', default='570', choices=('570', '855', '427'))
    p.add_argument('--no-track', action='store_true', help='build the loader without wow tracking')
    p.add_argument('-D', dest='define', action='append', default=[], type=lambda d: '-D' + d,
                   help='a define for demo.asm, as NAME=VALUE')
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    (out / 'demo-data.inc').write_text(f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'DATA_LEN equ {len(data)}\n'
                                       f'W87_FRAMES equ ${DATA_AT:04x}\n'
                                       f'W87_LOWER equ ${at_lower:04x}\n'
                                       f'W87_UPPER equ ${at_upper:04x}\n'
                                       f'P4_PROFILE equ {a.profile}\n'
                                       f'P4_TRACK equ {0 if a.no_track else 1}\n')
    subprocess.run([a.sjasmplus, '--nologo', '--msg=war', f'-I{out}', *a.define, f'--raw={out / "demo.bin"}',
                    f'--sym={out / "demo.sym"}', str(ROOT / 'example' / 'demo.asm')], check=True)
    code = (out / 'demo.bin').read_bytes()
    subprocess.run([a.zx0, '-f', str(out / 'demo.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run([a.sjasmplus, '--nologo', '--msg=war', f'-I{out}', f'-DDEMO_LEN={len(code)}',
                    f'--raw={out / "remstub.bin"}', str(ROOT / 'example' / 'remstub.asm')], check=True)
    stub = (out / 'remstub.bin').read_bytes()
    tape = p4tape.Tape()
    tape.rom_basic('p4demo', BASIC, autostart=2, rem_code={1: stub})
    zxtap.write_tap(out / 'p4demo-rom.tap', [it.payload for it in tape.items])
    tape.p4(scr, 1, group=8, profile=a.profile)
    tape.p4(data, 2, group=8, profile=a.profile)
    tape.write_tzx(out / 'p4demo.tzx')
    tape.write_pzx(out / 'p4demo.pzx')
    tape.write_wav(out / 'p4demo.wav')
    (out / 'p4demo.json').write_text(json.dumps({'code': 'demo.bin', 'symbols': 'demo.sym',
                                                 'stub': 'remstub.bin', 'rom_blocks': 'p4demo-rom.tap',
                                                 'screen': 'screen.scr', 'data': 'data.bin'}) + '\n')
    print(f'p4demo: code {len(code)} bytes, {len(stub)} packed in the REM line, '
          f'tape {tape.duration():.1f} s -> {out}')


if __name__ == '__main__':
    main()
