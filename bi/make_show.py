#!/usr/bin/env python3
"""Build the P4 demo's tape with FM, Manchester or MFM in place of P4: the
same BASIC loader, with only the loader and a few bytes to start it packed
in its REM line (bi/boot.asm and example/remstub.asm), then three bi blocks
(bi.asm): the demo's code (bi/show.asm), the screen and the 14 KB block.

    python3 bi/make_show.py [--code fm|manchester|mfm] [--cell T] [--out DIR]

The defaults are FM at a window of 570 T. Writes OUT/<code><cell>.tzx and
.pzx, and OUT/show.json and show.sym (boot's and the code's symbols) with
what bi/video.py and tests/test_bishow.py need. By default OUT is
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
CODE_AT = 0x8500                    # show.asm, after boot.asm and the loader at $8000 (each code's)


def symbols(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        name, _, val = line.partition(': EQU ')
        if val:
            out[name.strip()] = int(val, 16)
    return out


def asm(*args):
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', *map(str, args)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)


def name(code, cell):
    return f'{code}{cell}'


def build(out, code='fm', cell=570):
    """Assemble and pack; returns (rom blocks, [code, screen, data]): the
    ROM blocks, then what goes in the three bi blocks."""
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = make_example.block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    fixed = (f'CODE_AT equ ${CODE_AT:04x}\n'
             f'BI_CODE equ {CODE_NUM[code]}\n'
             f'BI_CELL equ {cell}\n')
    # boot.asm's layout does not depend on the code's length: assemble it
    # once for the address of its load, which show.asm calls, then again
    # with the length, and check that nothing moved
    (out / 'boot.inc').write_text(fixed + 'CODE_LEN equ 0\n')
    asm(f'-I{out}', f'-I{ROOT / "bi"}', f'--raw={out / "boot.bin"}', f'--sym={out / "boot.sym"}',
        ROOT / 'bi' / 'boot.asm')
    first = symbols(out / 'boot.sym')
    (out / 'boot-syms.inc').write_text(f'BOOT_LOAD equ ${first["load"]:04x}\n')
    (out / 'demo-data.inc').write_text(fixed + f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'DATA_LEN equ {len(data)}\n'
                                       f'W87_FRAMES equ ${make_example.DATA_AT:04x}\n'
                                       f'W87_LOWER equ ${at_lower:04x}\n'
                                       f'W87_UPPER equ ${at_upper:04x}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'bi' / 'show.asm')
    binary = (out / 'show.bin').read_bytes()
    (out / 'boot.inc').write_text(fixed + f'CODE_LEN equ {len(binary)}\n')
    asm(f'-I{out}', f'-I{ROOT / "bi"}', f'--raw={out / "boot.bin"}', f'--sym={out / "boot.sym"}',
        ROOT / 'bi' / 'boot.asm')
    sym = symbols(out / 'boot.sym')
    if {k: v for k, v in sym.items() if k != 'CODE_LEN'} != {k: v for k, v in first.items() if k != 'CODE_LEN'}:
        raise RuntimeError('boot.asm moved with the code\'s length')
    boot = (out / 'boot.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'boot.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(boot)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    blocks = zxtap.basic_blocks(name(code, cell)[:10], make_example.BASIC, autostart=2, rem_code={1: stub})
    # one symbol file for the tests and the video: boot's and the code's
    sym.update(symbols(out / 'show.sym'))
    (out / 'show.sym').write_text(''.join(f'{k}: EQU 0x{v:08X}\n' for k, v in sorted(sym.items())))
    (out / 'show.json').write_text(json.dumps({'symbols': 'show.sym', 'screen': 'screen.scr',
                                               'data': 'data.bin', 'code_name': code, 'cell': cell,
                                               'boot': len(boot), 'packed': len(stub),
                                               'code': len(binary)}) + '\n')
    return blocks, [binary, scr, data]


def tape_pulses(blocks, payloads, code='fm', cell=570, gap=3_500_000):
    """The whole tape as one pulse list, a second of silence after each
    block as the TZX has it: for the tests and the video."""
    pulses = []
    for b in blocks:
        pulses += p4format.rom_pulses(b) + [gap]
    for k, p in enumerate(payloads):
        pulses += bitape.pulses(p, code, cell) + [cell] + ([gap] if k < len(payloads) - 1 else [])
    return pulses


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--code', default='fm', choices=tuple(CODE_NUM))
    p.add_argument('--cell', type=int)
    p.add_argument('--out')
    a = p.parse_args()
    cell = a.cell or bitape.DEFAULT_CELL[a.code]
    out = Path(a.out) if a.out else ROOT / 'build' / 'bi' / name(a.code, cell)
    blocks, payloads = build(out, a.code, cell)
    tape = bitape.Tape()
    for k, b in enumerate(blocks):
        tape.rom(b, pause_ms=1000, realtime=k == len(blocks) - 1)
    for p in payloads:
        tape.bi(p, a.code, cell)
    path = out / f'{name(a.code, cell)}.tzx'
    tape.write(path)
    tape.write_pzx(path.with_suffix('.pzx'))
    secs = sum(tape_pulses(blocks, payloads, a.code, cell)) / 3_500_000
    info = json.loads((out / 'show.json').read_text())
    print(f'{path} and .pzx: loader {info["boot"]} bytes, {info["packed"]} packed in the REM line; '
          f'code block {info["code"]} bytes; tape {secs:.1f} s')


if __name__ == '__main__':
    main()
