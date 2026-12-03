#!/usr/bin/env python3
"""Build the P4 demo's tape with NRZ in place of P4: the same BASIC loader,
with only the NRZ loader packed in its REM line (nrz/boot.asm and
example/remstub.asm), then three NRZ blocks (nrz.asm): the demo's code
(nrz/show.asm), the screen and the 14 KB block.

    python3 nrz/make_show.py [--cell 1000] [--out build/nrz/show]

Writes OUT/nrzshow.tzx, and OUT/nrzshow.json and nrzshow.sym with what
tests/test_nrz.py and nrz/video.py need.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]
import figure                                           # noqa: E402
import make_example                                     # noqa: E402
import nrztape                                          # noqa: E402
import zxtap                                            # noqa: E402

TOOLS = ROOT.parent / 'zx3d' / '.tools'
SJASMPLUS = os.environ.get('SJASMPLUS', str(TOOLS / 'sjasmplus' / 'sjasmplus'))
ZX0 = os.environ.get('ZX0', str(TOOLS / 'z88dk' / 'bin' / 'z88dk-zx0'))
CODE_AT = 0x8400                    # show.asm, after boot.asm and the loader at $8000
GAP = 3_500_000                     # a second of silence after each block, as the TZX has it


def asm(*args):
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', *map(str, args)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)


def symbols(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        name, _, val = line.partition(': EQU ')
        if val:
            out[name.strip()] = int(val, 16)
    return out


def build(out, cell=1000):
    """Assemble and pack; returns (rom blocks, code, screen, data)."""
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
                                       f'CODE_AT equ ${CODE_AT:04x}\n')

    def boot(code_len):
        (out / 'boot.inc').write_text(f'CODE_AT equ ${CODE_AT:04x}\n'
                                      f'CODE_LEN equ {code_len}\n'
                                      f'NRZ_CELL equ {cell}\n')
        asm(f'-I{out}', f'-I{ROOT / "nrz"}', f'--raw={out / "boot.bin"}', f'--sym={out / "boot.sym"}',
            ROOT / 'nrz' / 'boot.asm')
        return symbols(out / 'boot.sym')

    # the REM line's program, boot.asm and the loader, first with no length
    # to give the code load_block's address; then with the code's length
    first = boot(0)
    (out / 'boot-sym.inc').write_text(f'load_block equ ${first["load_block"]:04x}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'nrz' / 'show.asm')
    code = (out / 'show.bin').read_bytes()
    final = boot(len(code))
    if {**final, 'CODE_LEN': 0} != first:
        raise RuntimeError('boot.asm moved with the length of the code')
    loader = (out / 'boot.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'boot.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(loader)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    blocks = zxtap.basic_blocks('nrzshow', make_example.BASIC, autostart=2, rem_code={1: stub})
    # one symbol file for the tests and the video: boot's and the code's
    sym = {**final, **symbols(out / 'show.sym')}
    (out / 'nrzshow.sym').write_text(''.join(f'{k}: EQU 0x{v:08X}\n' for k, v in sorted(sym.items())))
    (out / 'nrzshow.json').write_text(json.dumps({'symbols': 'nrzshow.sym', 'screen': 'screen.scr',
                                                  'data': 'data.bin', 'cell': cell, 'boot': len(loader),
                                                  'code': len(code), 'packed': len(stub)}) + '\n')
    return blocks, code, scr, data


def tape_pulses(blocks, code, scr, data, cell=1000, gap=GAP, spans=None):
    """The whole tape as one pulse list, a second of silence after each
    block as the TZX has it: for the tests and the video. spans, a list,
    gets the (start, end) in T of each NRZ block: the code, the screen, the
    block."""
    pulses = []
    for b in blocks:
        pulses += zxtap_pulses(b) + [gap]
    for k, part in enumerate((code, scr, data)):
        t = sum(pulses)
        pulses += nrztape.pulses(part, cell) + [cell]
        if spans is not None:
            spans.append((t, sum(pulses)))
        if k < 2:
            pulses.append(gap)
    return pulses


def zxtap_pulses(block):
    import p4format
    return p4format.rom_pulses(block)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--cell', type=int, default=1000)
    p.add_argument('--out', default=str(ROOT / 'build' / 'nrz' / 'show'))
    a = p.parse_args()
    out = Path(a.out)
    blocks, code, scr, data = build(out, a.cell)
    tape = nrztape.Tape()
    for k, b in enumerate(blocks):
        last = k == len(blocks) - 1
        tape.rom(b, pause_ms=1000, realtime=last)
    for part in (code, scr, data):
        tape.nrz(part, cell=a.cell)
    tape.write(out / 'nrzshow.tzx')
    secs = sum(tape_pulses(blocks, code, scr, data, a.cell)) / 3_500_000
    info = json.loads((out / 'nrzshow.json').read_text())
    print(f'{out / "nrzshow.tzx"}: loader {info["boot"]} bytes, {info["packed"]} packed in the REM line; '
          f'code {info["code"]} bytes in NRZ; tape {secs:.1f} s')


if __name__ == '__main__':
    main()
