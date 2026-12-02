#!/usr/bin/env python3
"""Build the P4 demo's tape with FM, Manchester or MFM in place of P4: the
same BASIC loader with the packed code in its REM line (remstub.asm), then
the same screen and 14 KB block, each a bi block (bi.asm), loaded by
bi/show.asm.

    python3 bi/make_show.py [--code fm|manchester|mfm] [--cell T] [--out DIR]

The defaults are FM at a window of 570 T. Writes OUT/<code><cell>.tzx and
.pzx, and
OUT/show.json with what bi/video.py needs. By default OUT is
build/bi/<code><cell>.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]
import bitape                                           # noqa: E402
import figure                                           # noqa: E402
import make_example                                     # noqa: E402
import p4format                                         # noqa: E402
import zxtap                                            # noqa: E402

TOOLS = ROOT.parent / 'zx3d' / '.tools'
SJASMPLUS = os.environ.get('SJASMPLUS', str(TOOLS / 'sjasmplus' / 'sjasmplus'))
ZX0 = os.environ.get('ZX0', str(TOOLS / 'z88dk' / 'bin' / 'z88dk-zx0'))
CODE_NUM = {'fm': 0, 'manchester': 1, 'mfm': 2}


def asm(*args):
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', *map(str, args)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)


def name(code, cell):
    return f'{code}{cell}'


def build(out, code='fm', cell=570):
    """Assemble and pack; returns (rom blocks, screen, data)."""
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = make_example.block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    (out / 'demo-data.inc').write_text(f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'DATA_LEN equ {len(data)}\n'
                                       f'W87_FRAMES equ ${make_example.DATA_AT:04x}\n'
                                       f'W87_LOWER equ ${at_lower:04x}\n'
                                       f'W87_UPPER equ ${at_upper:04x}\n'
                                       f'BI_CODE equ {CODE_NUM[code]}\n'
                                       f'BI_CELL equ {cell}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'bi' / 'show.asm')
    binary = (out / 'show.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'show.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(binary)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    blocks = zxtap.basic_blocks(name(code, cell)[:10], make_example.BASIC, autostart=2, rem_code={1: stub})
    (out / 'show.json').write_text(json.dumps({'symbols': 'show.sym', 'screen': 'screen.scr',
                                               'data': 'data.bin', 'code_name': code, 'cell': cell,
                                               'code': len(binary), 'packed': len(stub)}) + '\n')
    return blocks, scr, data


def tape_pulses(blocks, scr, data, code='fm', cell=570, gap=3_500_000):
    """The whole tape as one pulse list, a second of silence after each
    block as the TZX has it: for the tests and the video."""
    pulses = []
    for b in blocks:
        pulses += p4format.rom_pulses(b) + [gap]
    pulses += bitape.pulses(scr, code, cell) + [cell, gap]
    return pulses + bitape.pulses(data, code, cell) + [cell]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--code', default='fm', choices=tuple(CODE_NUM))
    p.add_argument('--cell', type=int)
    p.add_argument('--out')
    a = p.parse_args()
    cell = a.cell or bitape.DEFAULT_CELL[a.code]
    out = Path(a.out) if a.out else ROOT / 'build' / 'bi' / name(a.code, cell)
    blocks, scr, data = build(out, a.code, cell)
    tape = bitape.Tape()
    for k, b in enumerate(blocks):
        tape.rom(b, pause_ms=1000, realtime=k == len(blocks) - 1)
    tape.bi(scr, a.code, cell)
    tape.bi(data, a.code, cell)
    path = out / f'{name(a.code, cell)}.tzx'
    tape.write(path)
    tape.write_pzx(path.with_suffix('.pzx'))
    secs = sum(tape_pulses(blocks, scr, data, a.code, cell)) / 3_500_000
    info = json.loads((out / 'show.json').read_text())
    print(f'{path} and .pzx: code {info["code"]} bytes, {info["packed"]} packed in the REM line, tape {secs:.1f} s')


if __name__ == '__main__':
    main()
