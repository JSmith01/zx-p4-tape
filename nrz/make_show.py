#!/usr/bin/env python3
"""Build the P4 demo's tape with NRZ in place of P4: the same BASIC loader
with the packed code in its REM line (remstub.asm), then the same screen and
14 KB block, each an NRZ block (nrz.asm), loaded by nrz/show.asm.

    python3 nrz/make_show.py [--cell 1000] [--out build/nrz/show]

Writes OUT/nrzshow.tzx, and OUT/nrzshow.json with what tests/test_nrz.py
and nrz/video.py need.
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


def asm(*args):
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', *map(str, args)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)


def build(out, cell=1000):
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
                                       f'NRZ_CELL equ {cell}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'nrz' / 'show.asm')
    code = (out / 'show.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'show.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(code)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    blocks = zxtap.basic_blocks('nrzshow', make_example.BASIC, autostart=2, rem_code={1: stub})
    (out / 'nrzshow.json').write_text(json.dumps({'symbols': 'show.sym', 'screen': 'screen.scr',
                                                  'data': 'data.bin', 'cell': cell,
                                                  'code': len(code), 'packed': len(stub)}) + '\n')
    return blocks, scr, data


def tape_pulses(blocks, scr, data, cell=1000, gap=3_500_000):
    """The whole tape as one pulse list, a second of silence after each
    block as the TZX has it: for the tests and the video."""
    pulses = []
    for b in blocks:
        pulses += zxtap_pulses(b) + [gap]
    pulses += nrztape.pulses(scr, cell) + [cell, gap]
    return pulses + nrztape.pulses(data, cell) + [cell]


def zxtap_pulses(block):
    import p4format
    return p4format.rom_pulses(block)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--cell', type=int, default=1000)
    p.add_argument('--out', default=str(ROOT / 'build' / 'nrz' / 'show'))
    a = p.parse_args()
    out = Path(a.out)
    blocks, scr, data = build(out, a.cell)
    tape = nrztape.Tape()
    for k, b in enumerate(blocks):
        last = k == len(blocks) - 1
        tape.rom(b, pause_ms=1000, realtime=last)
    tape.nrz(scr, cell=a.cell)
    tape.nrz(data, cell=a.cell)
    tape.write(out / 'nrzshow.tzx')
    secs = sum(tape_pulses(blocks, scr, data, a.cell)) / 3_500_000
    info = json.loads((out / 'nrzshow.json').read_text())
    print(f'{out / "nrzshow.tzx"}: code {info["code"]} bytes, {info["packed"]} packed in the REM line, '
          f'tape {secs:.1f} s')


if __name__ == '__main__':
    main()
