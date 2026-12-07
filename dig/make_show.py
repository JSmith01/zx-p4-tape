#!/usr/bin/env python3
"""Build the P4 demo's tape with the digital max-speed format (profile A1,
or another) in place of P4: the same BASIC loader, with only the A1 loader packed in its
REM line (dig/boot.asm and example/remstub.asm), then three plain A1 blocks:
the demo's code (dig/show.asm), the screen and the 14 KB block.

    python3 dig/make_show.py [--profile A1] [--layout fast|standard] [--out build/dig/show] [--no-wav]

The 'fast' layout (the default) writes the ROM blocks at dig/romfast.py's
F10 timing, with short pilots and pauses; 'standard' is the ROM's own SAVE
timing with a 1 s pause after every block; 'bt' is the ROM's own timing
with the short pauses and twice the digital pilot, for the BT profiles.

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
import digformat                                        # noqa: E402
import digtape                                          # noqa: E402
import gen_loader                                       # noqa: E402
import figure                                           # noqa: E402
import make_example                                     # noqa: E402

TOOLS = Path(os.environ.get('TOOLS_PATH', ROOT.parent / 'zx3d' / '.tools'))
SJASMPLUS = os.environ.get('SJASMPLUS', str(TOOLS / 'sjasmplus' / 'sjasmplus'))
ZX0 = os.environ.get('ZX0', str(TOOLS / 'z88dk' / 'bin' / 'z88dk-zx0'))
PAUSE_MS = 1000                     # after every block, as the ROM tape has it
CODE_AT = 0x8400                    # show.asm, after boot.asm and the loader at $8000
BASIC_PAUSE_MS = 150                # after the BASIC block: the loader looks for the pilot 0.16 s after it,
                                    # and A1's pilot loads if it starts up to 0.15 s before that


class Layout:
    """The ROM blocks' timing (dig/romfast.py) and the pauses: after the
    header, after the BASIC block (while the loader unpacks and starts),
    after the code and the screen, and after the last block."""

    def __init__(self, rom='standard', header=PAUSE_MS, basic=PAUSE_MS, between=PAUSE_MS, end=PAUSE_MS,
                 pilot=digformat.PILOT):
        self.rom, self.header, self.basic, self.between, self.end = rom, header, basic, between, end
        self.pilot = pilot              # each digital block's pilot, in halves


LAYOUTS = {
    'standard': Layout(),
    # the ROM blocks at romfast's F10, with no pause after the header; each A1
    # block follows as soon as the loader can take it
    'fast': Layout('F10', header=0, basic=BASIC_PAUSE_MS, between=100, end=100),
    # for a Bluetooth link into a deck (the BT profiles): the ROM's own timing,
    # which such a path is known to load, the short pauses of 'fast', and
    # pilots twice as long, for a receiver that fades in after silence
    'bt': Layout('standard', header=0, basic=BASIC_PAUSE_MS, between=100, end=100, pilot=2 * digformat.PILOT),
}
DEFAULT_LAYOUT = 'fast'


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
    # assembled from OUT, so that its INCLUDE finds the profile's digload.asm
    # there before dig/'s (A1's), which sits next to the original
    (out / 'boot.asm').write_text((ROOT / 'dig' / 'boot.asm').read_text())
    asm(f'-I{out}', f'--raw={out / "boot.bin"}', f'--sym={out / "boot.sym"}', out / 'boot.asm')
    sym = symbols(out / 'boot.sym')
    sym.pop('CODE_LEN', None)
    return sym


def build(out, profile='A1', layout=DEFAULT_LAYOUT):
    """Assemble, pack the REM line and lay out the tape; returns a
    digtape.Tape."""
    lay = LAYOUTS[layout] if isinstance(layout, str) else layout
    out.mkdir(parents=True, exist_ok=True)
    scr = figure.backdrop()
    data, at_lower, at_upper = make_example.block()
    (out / 'screen.scr').write_bytes(scr)
    (out / 'data.bin').write_bytes(data)
    # boot first, for the address of its load routine: nothing in it moves
    # with the code's length, which it gets in the second pass
    # boot.asm includes the loader for the profile, which goes first on the path
    (out / 'digload.asm').write_text(gen_loader.build_asm(profile)[0])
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
    subprocess.run([ZX0, '-f', str(out / 'boot.bin'), str(out / 'boot.zx0')], check=True,
                   stdout=subprocess.DEVNULL)
    asm(f'-I{out}', f'-DBOOT_LEN={len(rem)}', f'--raw={out / "remstub.bin"}', ROOT / 'example' / 'remstub.asm')
    stub = (out / 'remstub.bin').read_bytes()
    # one symbol file for the tests and the video: boot's and the code's
    sym = {**first, **symbols(out / 'show.sym')}
    (out / 'digshow.sym').write_text(''.join(f'{k}: EQU 0x{v:08X}\n' for k, v in sorted(sym.items())))
    tape = digtape.Tape(lay.rom)
    tape.rom_basic('digshow', make_example.BASIC, autostart=2, pause_ms=lay.basic, rem_code={1: stub},
                   header_pause_ms=lay.header)
    tape.dig(code, profile, lay.between, lay.pilot)
    tape.dig(scr, profile, lay.between, lay.pilot)
    tape.dig(data, profile, lay.end, lay.pilot)
    (out / 'digshow.json').write_text(json.dumps({
        'symbols': 'digshow.sym', 'screen': 'screen.scr', 'data': 'data.bin', 'profile': profile,
        'boot': len(rem), 'code': len(code), 'packed': len(stub), 'rom_timing': lay.rom,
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
    p.add_argument('--profile', default='A1', choices=list(digformat.PROFILES))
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
          f'loader {info["boot"]} bytes, {info["packed"]} packed in the REM line; '
          f'code {info["code"]} bytes in {a.profile}; '
          f'tape {secs:.1f} s (ROM stage {rom:.1f} s, {a.profile} {dig:.1f} s)')


if __name__ == '__main__':
    main()
