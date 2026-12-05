"""Build the demo tape: a BASIC loader in the ROM format with the demo's boot
(the P4 loader and its glue) packed in its REM line, then in P4 the demo
code, a screen and a 14 KB block (profile 570 unless --profile says
otherwise, parity after every 8). The screen and the block come from
w87/figure.py and w87/notes.py.

    python3 example/make_example.py [--sjasmplus PATH] [--zx0 PATH] [--out build/example]

Writes OUT/p4demo.tzx, .pzx and .wav, OUT/p4demo-rom.tap with the tape's
standard blocks, and OUT/p4demo.json with the payloads' file names for
tests/test_example.py: boot.bin (at $8000), code.bin (at code_at), the P4
blocks in tape order, and demo.sym with both parts' symbols.

With --border the P4 loader draws ROM-like border stripes (P4_LOAD_BORDER),
into build/example-border as p4demo-border.*; the hook then leaves the
border to them.

With --rom it builds the baseline instead, into build/example-rom: the same
demo with the code, the screen and the block as headerless ROM-format
blocks, loaded by the ROM's LD-BYTES (demo.asm with DEMO_ROM). Its files are
romdemo.*.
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


def symbols(path):
    """sjasmplus's symbol file as a dict."""
    sym = {}
    for line in path.read_text().splitlines():
        name, _, val = line.partition(': EQU ')
        if val:
            sym[name.strip()] = int(val, 16)
    return sym


def build(out, sjasmplus, zx0, profile='570', track=True, rom=False, define=(), border=False):
    """Build the demo into OUT and return its p4tape.Tape."""
    name = 'romdemo' if rom else 'p4demo'
    stem = name + ('-border' if border else '')        # file names; the BASIC name stays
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
                                       f'P4_PROFILE equ {profile}\n'
                                       f'P4_TRACK equ {1 if track else 0}\n'
                                       f'P4_LOAD_BORDER equ {1 if border else 0}\n')
    define = [*define, '-DDEMO_ROM=1'] if rom else list(define)
    subprocess.run([sjasmplus, '--nologo', '--msg=war', f'-I{out}', *define, f'--outprefix={out}/',
                    f'--sym={out / "demo.sym"}', str(ROOT / 'example' / 'demo.asm')], check=True)
    sym = symbols(out / 'demo.sym')
    boot = (out / 'boot.bin').read_bytes()
    code = (out / 'code.bin').read_bytes()
    assert sym['CODE_AT'] == 0x8000 + len(boot) and sym['CODE_LEN'] == len(code)
    subprocess.run([zx0, '-f', str(out / 'boot.bin'), str(out / 'boot.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run([sjasmplus, '--nologo', '--msg=war', f'-I{out}', f'-DBOOT_LEN={len(boot)}',
                    f'--raw={out / "remstub.bin"}', str(ROOT / 'example' / 'remstub.asm')], check=True)
    stub = (out / 'remstub.bin').read_bytes()
    tape = p4tape.Tape()
    tape.rom_basic(name, BASIC, autostart=2, rem_code={1: stub})
    zxtap.write_tap(out / f'{stem}-rom.tap', [it.payload for it in tape.items])
    blocks = [('code.bin', sym['CODE_ID']), ('screen.scr', sym['SCREEN_ID']), ('data.bin', sym['DATA_ID'])]
    for fname, block_id in blocks:
        if rom:
            tape.rom(zxtap.data_block((out / fname).read_bytes()))
        else:
            tape.p4((out / fname).read_bytes(), block_id, group=sym['GROUP'], profile=profile)
    tape.write_tzx(out / f'{stem}.tzx')
    tape.write_pzx(out / f'{stem}.pzx')
    tape.write_wav(out / f'{stem}.wav')
    (out / f'{stem}.json').write_text(json.dumps({
        'boot': 'boot.bin', 'code': 'code.bin', 'code_at': sym['CODE_AT'], 'symbols': 'demo.sym',
        'stub': 'remstub.bin', 'rom_blocks': f'{stem}-rom.tap', 'screen': 'screen.scr', 'data': 'data.bin',
        'p4_blocks': [] if rom else [[f, i, sym['GROUP']] for f, i in blocks]}) + '\n')
    print(f'{stem}: boot {len(boot)} bytes, {len(stub)} packed in the REM line; code {len(code)} bytes; '
          f'tape {tape.duration():.1f} s -> {out}')
    return tape


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--sjasmplus', default=os.environ.get(
        'SJASMPLUS', str(ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus')))
    p.add_argument('--zx0', default=os.environ.get(
        'ZX0', str(ROOT.parent / 'zx3d' / '.tools' / 'z88dk' / 'bin' / 'z88dk-zx0')))
    p.add_argument('--out', help='build/example, or build/example-rom with --rom')
    p.add_argument('--profile', default='570', choices=('570', '855', '427'))
    p.add_argument('--no-track', action='store_true', help='build the loader without wow tracking')
    p.add_argument('--rom', action='store_true', help='the baseline: screen and block in the ROM format')
    p.add_argument('--border', action='store_true', help='the P4 loader draws ROM-like border stripes')
    p.add_argument('-D', dest='define', action='append', default=[], type=lambda d: '-D' + d,
                   help='a define for demo.asm, as NAME=VALUE')
    a = p.parse_args()
    if a.rom and a.border:
        p.error('--border is for the P4 demo')
    out = Path(a.out or ROOT / 'build' / ('example-rom' if a.rom else 'example-border' if a.border else 'example'))
    build(out, a.sjasmplus, a.zx0, a.profile, not a.no_track, a.rom, a.define, a.border)


if __name__ == '__main__':
    main()
