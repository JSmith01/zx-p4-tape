#!/usr/bin/env python3
"""Build the P4 demo's tape with the digital max-speed format (profile A1)
in place of P4: the same BASIC loader, with only the A1 loader and the few
bytes that start it (dig/boot.asm) packed in its REM line
(example/remstub.asm), then three A1 blocks: the demo's code (dig/show.asm),
the screen and the 14 KB block.

    python3 dig/make_show.py [--profile A1] [--out build/dig/show] [--no-wav]

Writes OUT/digshow.tzx, digshow.pzx, digshow-44k.wav, digshow-48k.wav, and
OUT/digshow.json and digshow.sym (boot's and the code's symbols) with what
tests/test_digshow.py and dig/video.py need.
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
CODE_AT = 0x8400                    # show.asm, after boot.asm and the loader at $8000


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


def boot(out, code_len):
    """Assemble boot.asm for a code block of code_len bytes: its symbols."""
    (out / 'boot.inc').write_text(f'CODE_AT equ ${CODE_AT:04x}\nCODE_LEN equ {code_len}\n')
    asm(f'-I{out}', f'--raw={out / "boot.bin"}', f'--sym={out / "boot.sym"}', ROOT / 'dig' / 'boot.asm')
    sym = symbols(out / 'boot.sym')
    sym.pop('CODE_LEN', None)
    return sym


def build(out, profile='A1'):
    """Assemble, pack and lay out the tape; returns a digtape.Tape."""
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = make_example.block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    # boot first, for the address of its load routine: nothing in it moves
    # with the code's length, which it gets in the second pass
    first = boot(out, 1)
    (out / 'demo-data.inc').write_text(f'EXPECTED_SUM equ {sum(data) & 0xffff}\n'
                                       f'DATA_LEN equ {len(data)}\n'
                                       f'W87_FRAMES equ ${make_example.DATA_AT:04x}\n'
                                       f'W87_LOWER equ ${at_lower:04x}\n'
                                       f'W87_UPPER equ ${at_upper:04x}\n'
                                       f'CODE_AT equ ${CODE_AT:04x}\n'
                                       f'boot_load equ ${first["load"]:04x}\n')
    asm(f'-I{out}', f'--raw={out / "show.bin"}', f'--sym={out / "show.sym"}', ROOT / 'dig' / 'show.asm')
    code = (out / 'show.bin').read_bytes()
    if boot(out, len(code)) != first:
        raise RuntimeError("boot.asm's symbols moved with the code's length")
    rem = (out / 'boot.bin').read_bytes()
    subprocess.run([ZX0, '-f', str(out / 'boot.bin'), str(out / 'demo.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DDEMO_LEN={len(rem)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    # one symbol file for the tests and the video: boot's and the code's
    sym = {**first, **symbols(out / 'show.sym')}
    (out / 'digshow.sym').write_text(''.join(f'{k}: EQU 0x{v:08X}\n' for k, v in sorted(sym.items())))
    tape = digtape.Tape()
    tape.rom_basic('digshow', make_example.BASIC, autostart=2, pause_ms=PAUSE_MS, rem_code={1: stub})
    tape.dig(code, profile, PAUSE_MS)
    tape.dig(scr, profile, PAUSE_MS)
    tape.dig(data, profile, PAUSE_MS)
    (out / 'digshow.json').write_text(json.dumps({
        'symbols': 'digshow.sym', 'screen': 'screen.scr', 'data': 'data.bin', 'profile': profile,
        'boot': len(rem), 'code': len(code), 'packed': len(stub), 'pause_ms': PAUSE_MS,
        'blocks': tape.map()}, indent=1) + '\n')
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
    p.add_argument('--out', default=str(ROOT / 'build' / 'dig' / 'show'))
    p.add_argument('--no-wav', action='store_true', help='TZX and PZX only')
    a = p.parse_args()
    out = Path(a.out)
    tape = build(out, a.profile)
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
          f'boot {info["boot"]} bytes, {info["packed"]} packed in the REM line; code {info["code"]} bytes; '
          f'tape {secs:.1f} s (ROM stage {rom:.1f} s, three {a.profile} blocks {dig:.1f} s)')


if __name__ == '__main__':
    main()
