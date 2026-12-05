"""The demo end to end on the Z80 core: boot the 48K ROM, type LOAD "", and
play the whole demo tape to it (clean, then through the worn deck, on a 48K
and a 128K; then the build with P4's border stripes). The ROM loads the BASIC loader, which runs the REM line's code;
that unpacks the boot, which loads the demo code in P4; the code loads the
other P4 blocks, plays the show until a key is pressed (here after
SHOW_FRAMES frames) and returns to BASIC.
The REM line's code is also run on its own from another address, as it
would be with Interface 1 or TR-DOS moving the program, and SPACE is held
while the code loads and while the screen loads.

    python3 tests/test_example.py           # builds the example first
"""

from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'example' / 'w87')]

import channel                                          # noqa: E402
import figure                                           # noqa: E402
import harness                                          # noqa: E402
import p4format                                         # noqa: E402
import zxtap                                            # noqa: E402
from z80 import Z80                                     # noqa: E402

OUT = ROOT / 'build' / 'example'
STEM = 'p4demo'                                         # the demo's file names in OUT
ROM = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
WAIT_KEY = 0x15d4                                       # the ROM waiting for a key
MAIN_4 = 0x1303                                         # the HALT before a report
LAST_K, FLAGS, ERR_NR = 23560, 23611, 23610
TAPE_ERROR = 26                                         # report R
KEYS = [0xef, 0x22, 0x22, 0x0d]                         # LOAD "" ENTER
SECOND = int(p4format.CLOCK)
SHOW_FRAMES = 50


def load_info():
    info = json.loads((OUT / f'{STEM}.json').read_text())
    sym = {}
    for line in (OUT / info['symbols']).read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    return info, sym


def tape_pulses(info):
    """The demo tape as one pulse list, each block followed by a second of
    silence as the tape writer puts it: the BASIC loader, then the code, the
    screen and the block in P4."""
    pulses = []
    for block in zxtap.tap_blocks(OUT / info['rom_blocks']):
        pulses += p4format.rom_pulses(block) + [SECOND]
    for fname, block_id, group in info['p4_blocks']:
        pulses += p4format.block_pulses((OUT / fname).read_bytes(), block_id, group) + [SECOND]
    return pulses[:-1]


def booted(machine):
    cpu = Z80(machine=machine)
    cpu.mem[0:16384] = ROM.read_bytes()
    return cpu if cpu.run(frozenset({WAIT_KEY}), 80_000_000) else None


def show(cpu, sym, shown, limit):
    """Run to MAIN_4 or WAIT_KEY, taking the frame interrupts the show waits
    for at its HALTs and between instructions while they are on; shown[0]
    counts the show's frames."""
    halts = {sym['w87.vsync'], sym['w87.detect.sync']}
    while True:
        next_int = cpu.t - (cpu.t + cpu.frame_offset) % cpu.frame + cpu.frame
        stop = cpu.run(frozenset(halts | {MAIN_4, WAIT_KEY}), min(limit, next_int))
        if stop in halts:
            shown[0] += stop == sym['w87.vsync']
            harness.interrupt(cpu)
        elif stop is not None or cpu.t >= limit:
            return stop
        elif cpu.iff1 and cpu.pc in range(sym['w87.play'], sym['w87.tables']):
            harness.interrupt(cpu)


def run(job):
    global OUT, STEM
    deck_name, machine, seed, border = job
    if border:                                          # make_example.py --border
        OUT, STEM = ROOT / 'build' / 'example-border', 'p4demo-border'
    else:
        OUT, STEM = ROOT / 'build' / 'example', 'p4demo'
    info, sym = load_info()
    scr = (OUT / info['screen']).read_bytes()
    data = (OUT / info['data']).read_bytes()
    deck = None if deck_name == 'clean' else channel.DECKS[deck_name].but(
        clock=channel.CLOCK_48 if machine == '48k' else channel.CLOCK_128)
    pulses = tape_pulses(info)

    name = f'demo{" with stripes" if border else ""}, {deck_name} tape, {machine}, seed {seed}'
    cpu = booted(machine)
    if cpu is None:
        return name, False, 'the ROM did not boot'
    stripes = [0]                       # P4's data stripes: blue or yellow, MIC clear
    cpu.port_out = lambda port, v, t: stripes.__setitem__(0, stripes[0] + 1) \
        if not port & 1 and v & 0x1f in (1, 6) else None
    retries = 0
    while True:
        for key in KEYS:                                # the editor takes one key a wait
            cpu.mem[LAST_K] = key
            cpu.mem[FLAGS] |= 0x20
            cpu.run(frozenset(), cpu.t + 1)             # off WAIT_KEY
            if key != KEYS[-1] and cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
                return name, False, 'the editor did not take the keys'
        if deck is None:
            edges, first, end = channel.ideal(pulses, clock=channel.CLOCK_48)
        else:
            edges, first, end = channel.play(pulses, deck, seed=seed + 1000 * retries)
        ear = harness.Ear([e + cpu.t for e in edges], first)
        shown = [0]                                     # frames of the show so far
        cpu.port_in = harness.Space(ear, lambda: shown[0] >= SHOW_FRAMES, cpu.frame)
        stop = show(cpu, sym, shown, cpu.t + int(end) + 10 * 3_546_900)
        # "R Tape loading error" comes from the ROM's own loader: rewind and
        # type LOAD "" again, as a user would
        if stop != MAIN_4 or cpu.mem[ERR_NR] != TAPE_ERROR or retries == 3:
            break
        retries += 1
        cpu.pc, cpu.halted = MAIN_4 + 1, False          # the interrupt that ends the HALT
        if cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'no editor after the tape loading error'
    result = cpu.mem[sym['result']]
    # the demo prints on rows 0-1 and 21 and the show draws in its box:
    # compare rows 2-20 around the box, bitmap and attributes
    screen_ok = all(cpu.mem[0x4000 + figure.screen_addr(r, y, c)] == scr[figure.screen_addr(r, y, c)]
                    and cpu.mem[0x5800 + r * 32 + c] == scr[6144 + r * 32 + c]
                    for r in range(2, 21) for y in range(8) for c in range(32)
                    if not (figure.FIG_ROW <= r < figure.FIG_ROW + figure.FIG_H
                            and figure.FIG_COL <= c < figure.FIG_COL + figure.FIG_W))
    data_ok = bytes(cpu.mem[0xc000:0xc000 + len(data)]) == data
    report = cpu.mem[ERR_NR]
    ok = (stop == MAIN_4 and report == 0xff and result == 0 and screen_ok and data_ok
          and shown[0] >= SHOW_FRAMES and (stripes[0] > 100_000 if border else stripes[0] < 100))
    return (name, ok,
            f'reported {"0 OK" if stop == MAIN_4 and report == 0xff else (stop, report)} '
            f'result {result} screen {screen_ok} data {data_ok} show {shown[0]} frames '
            f'fixed {cpu.mem[sym["p4.fixed"]]} ROM retries {retries} stripes {stripes[0]} in {cpu.t / 3_546_900:.0f} s')


def relocated(at):
    """The REM line's code run from `at` unpacks the boot at $8000."""
    info, _ = load_info()
    stub = (OUT / info['stub']).read_bytes()
    boot = (OUT / info['boot']).read_bytes()
    cpu = booted(None)
    cpu.mem[at:at + len(stub)] = stub
    cpu.b, cpu.c = at >> 8, at & 255                    # USR passes its address in BC
    cpu.sp = 0x7ff0
    cpu.pc = at
    t0 = cpu.t
    stop = cpu.run(frozenset({0x8000}), cpu.t + 10 * 3_546_900)
    ok = stop == 0x8000 and bytes(cpu.mem[0x8000:0x8000 + len(boot)]) == boot
    return f'REM code run from {at}', ok, f'unpacked {len(boot)} bytes in {(cpu.t - t0) / 3_546.9:.0f} ms'


def stopped(part):
    """SPACE held with no tape, from the boot (loading the code) or from the
    code (loading the screen): "Stopped." on row 21 and back to BASIC."""
    info, sym = load_info()
    boot = (OUT / info['boot']).read_bytes()
    code = (OUT / info['code']).read_bytes()
    cpu = booted('48k')
    cpu.mem[0x8000:0x8000 + len(boot)] = boot
    if part == 'code':
        cpu.mem[info['code_at']:info['code_at'] + len(code)] = code
    back = 0x7f00
    cpu.sp = 0x7ff0
    cpu.mem[0x7ff0], cpu.mem[0x7ff1] = back & 255, back >> 8
    cpu.pc = 0x8000 if part == 'boot' else info['code_at']
    cpu.port_in = lambda port, t: 0xff if port & 1 or port & 0x8000 else 0xfe
    stop = cpu.run(frozenset({back}), cpu.t + 60 * 3_546_900)
    glyph = 0x3d00 + 8 * (ord('S') - 32)                # the ROM's font
    shown = bytes(cpu.mem[0x50a0 + 256 * y] for y in range(8)) == bytes(cpu.mem[glyph:glyph + 8])
    ok = stop == back and cpu.sp == 0x7ff2 and shown and (part == 'boot' or cpu.mem[sym['result']] == 2)
    return (f'SPACE while the {"code" if part == "boot" else "screen"} loads', ok,
            f'returned {stop == back}, "S" on row 21 {shown}, result {cpu.mem[sym["result"]]}')


def main():
    subprocess.run([sys.executable, str(ROOT / 'example' / 'make_example.py')], check=True)
    subprocess.run([sys.executable, str(ROOT / 'example' / 'make_example.py'), '--border'], check=True)
    jobs = [('clean', '48k', 0, 0), ('clean', '128k', 0, 0), ('worn', '48k', 1, 0), ('worn', '128k', 2, 0),
            ('clean', '48k', 0, 1), ('worn', '128k', 2, 1)]
    with ProcessPoolExecutor() as pool:
        results = [relocated(at) for at in (23760, 23760 + 58, 24001)]
        results += [stopped(part) for part in ('boot', 'code')]
        results += list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
