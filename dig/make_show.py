#!/usr/bin/env python3
"""Build the P4 demo's tape with the digital max-speed format (profile A1)
in place of P4: the same BASIC loader with the packed code in its REM line
(example/remstub.asm), then the same screen and 14 KB block, each an A1
block, loaded by dig/show.asm.

    python3 dig/make_show.py [--profile A1] [--layout fast|standard] [--out build/dig/show] [--no-wav]

The 'fast' layout (the default) writes the ROM blocks at dig/romfast.py's
F10 timing, with short pilots and pauses; 'standard' is the ROM's own SAVE
timing with a 1 s pause after every block.

Writes OUT/digshow.tzx, digshow.pzx, digshow-44k.wav, digshow-48k.wav, and
OUT/digshow.json with what tests/test_show.py and dig/video.py need.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'dig'), str(ROOT / 'tools'), str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]
import digtape                                          # noqa: E402
import figure                                           # noqa: E402
import make_example                                     # noqa: E402

TOOLS = Path(os.environ.get('TOOLS_PATH', ROOT.parent / 'zx3d' / '.tools'))
SJASMPLUS = os.environ.get('SJASMPLUS', str(TOOLS / 'sjasmplus' / 'sjasmplus'))
ZX0 = os.environ.get('ZX0', str(TOOLS / 'z88dk' / 'bin' / 'z88dk-zx0'))
PAUSE_MS = 1000                     # after every block, as the ROM tape has it


class Layout:
    """The ROM blocks' timing (dig/romfast.py) and the pauses: after the
    header, after the BASIC block (while the program unpacks and starts),
    between the screen and the block, and after the block."""

    def __init__(self, rom='standard', header=PAUSE_MS, basic=PAUSE_MS, between=PAUSE_MS, end=PAUSE_MS):
        self.rom, self.header, self.basic, self.between, self.end = rom, header, basic, between, end


LAYOUTS = {
    'standard': Layout(),
    # the ROM blocks at romfast's F10, with their 1.6 s pilots and no pause
    # after the header; the A1 blocks follow as soon as the program and the
    # loader can take them (tests/test_digshow.py measures the slack).
    'fast': Layout('F10', header=0, basic=300, between=100, end=100),
}
DEFAULT_LAYOUT = 'fast'


def asm(*args):
    r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', *map(str, args)], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() or r.stderr.strip():
        raise RuntimeError(r.stdout + r.stderr)


def build(out, profile='A1', layout=DEFAULT_LAYOUT):
    """Assemble, pack and lay out the tape; returns a digtape.Tape."""
    lay = LAYOUTS[layout] if isinstance(layout, str) else layout
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = make_example.block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    (out / 'demo-data.inc').write_text(f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'DATA_LEN equ {len(data)}\n'
                                       f'W87_FRAMES equ ${make_example.DATA_AT:04x}\n'
                                       f'W87_LOWER equ ${at_lower:04x}\n'
                                       f'W87_UPPER equ ${at_upper:04x}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'dig' / 'show.asm')
    code = (out / 'show.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'show.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(code)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    tape = digtape.Tape(lay.rom)
    tape.rom_basic('digshow', make_example.BASIC, autostart=2, pause_ms=lay.basic, rem_code={1: stub},
                   header_pause_ms=lay.header)
    tape.dig(scr, profile, lay.between)
    tape.dig(data, profile, lay.end)
    (out / 'digshow.json').write_text(json.dumps({
        'symbols': 'show.sym', 'screen': 'screen.scr', 'data': 'data.bin', 'profile': profile,
        'code': len(code), 'packed': len(stub), 'rom_timing': lay.rom,
        'pauses_ms': [lay.header, lay.basic, lay.between, lay.end], 'blocks': tape.map()}, indent=1) + '\n')
    return tape


def tape_pulses(tape):
    """The whole tape as one pulse list in T-states (3.5 MHz), each pause
    one long pulse: for the tests and the video, as an emulator plays the
    TZX."""
    out = []
    for it in tape.items:
        out += [int(round(p)) for p in it.pulses()]
        if it.pause_ms:
            out.append(it.pause_ms * 3500)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--profile', default='A1')
    p.add_argument('--layout', default=DEFAULT_LAYOUT, choices=list(LAYOUTS),
                   help="the ROM blocks' timing and the pauses (default %(default)s)")
    p.add_argument('--out', default=str(ROOT / 'build' / 'dig' / 'show'))
    p.add_argument('--no-wav', action='store_true', help='TZX and PZX only')
    a = p.parse_args()
    out = Path(a.out)
    tape = build(out, a.profile, a.layout)
    tape.write_tzx(out / 'digshow.tzx')
    tape.write_pzx(out / 'digshow.pzx')
    if not a.no_wav:
        tape.write_wav(out / 'digshow-44k.wav', 44100)
        tape.write_wav(out / 'digshow-48k.wav', 48000)
    info = json.loads((out / 'digshow.json').read_text())
    secs = sum(tape_pulses(tape)) / 3_500_000
    rom = info['blocks'][0]['start']
    dig = sum(b['end'] - b['start'] for b in info['blocks'])
    print(f'{out}/digshow.{{tzx,pzx}}{"" if a.no_wav else ", digshow-44k.wav, digshow-48k.wav"}: '
          f'code {info["code"]} bytes, {info["packed"]} packed in the REM line; '
          f'tape {secs:.1f} s (ROM stage {rom:.1f} s, two {a.profile} blocks {dig:.1f} s)')


if __name__ == '__main__':
    main()
