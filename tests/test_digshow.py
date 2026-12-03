#!/usr/bin/env python3
"""The A1 demo tape (dig/make_show.py) end to end on the Z80 core, as
tests/test_example.py runs the P4 demo: boot the 48K ROM, type LOAD "", and
play the whole tape. The ROM loads the BASIC loader, whose REM line unpacks
the A1 loader (dig/boot.asm); that loads the demo's code (dig/show.asm),
which loads the screen and the 14 KB block, checks the block's sum, plays
the show until a key is pressed (here after SHOW_FRAMES frames) and returns
to BASIC with 0 OK.

  - the TZX's pulses, as an emulator plays them, on a 48K and a 128K;
  - the 44.1 and 48 kHz WAVs through the player model (sim/digital.py), at
    each machine's clock;
  - SPACE while the loader waits for a pilot (before the code block, and
    before the 14 KB block): report D, as LOAD gives;
  - a dropout in the 14 KB block: report R Tape loading error, as LOAD gives.

All of it is simulation.

    python3 tests/test_digshow.py       # about 20 s on 10 cores; or make test-digshow
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig'), str(ROOT / 'tools'), str(ROOT / 'tests'),
                str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]

import digital                                          # noqa: E402
import digtape                                          # noqa: E402
import figure                                           # noqa: E402
import harness                                          # noqa: E402
import make_show                                        # noqa: E402
import test_example as tx                               # noqa: E402

CLOCKS = {'48k': digital.CLOCK_48, '128k': digital.CLOCK_128}


def symbols(path):
    sym = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    return sym


def signal(tape, how, machine, tmp):
    """(edges, first level, end) of the whole tape, from the clock's zero."""
    clock = CLOCKS[machine]
    if how == 'tzx':
        return digital.ideal(make_show.tape_pulses(tape), clock=clock)
    rate = int(how[4:])
    path = Path(tmp) / f'{rate}.wav'
    tape.write_wav(path, rate)
    r, x = digtape.read_wav(path)
    return digital.Samples(x, digital.Player(rate=r, clock=clock)).signal()


def screen_ok(cpu, scr):
    """Rows 2-20 around the show's box, bitmap and attributes: the demo
    prints on rows 0-1 and 21 and the show draws in its box."""
    return all(cpu.mem[0x4000 + figure.screen_addr(r, y, c)] == scr[figure.screen_addr(r, y, c)]
               and cpu.mem[0x5800 + r * 32 + c] == scr[6144 + r * 32 + c]
               for r in range(2, 21) for y in range(8) for c in range(32)
               if not (figure.FIG_ROW <= r < figure.FIG_ROW + figure.FIG_H
                       and figure.FIG_COL <= c < figure.FIG_COL + figure.FIG_W))


REPORT_D = 0x0c                                         # D BREAK - CONT repeats
CASES = {'': '', 'space code': ', SPACE before the code block', 'space': ', SPACE before the 14 KB block',
         'dropout': ', a dropout in the 14 KB block'}


def run(job):
    how, machine, case = job
    name = f'show tape, {how}, {machine}' + CASES[case]
    with tempfile.TemporaryDirectory() as tmp:
        tape = make_show.build(Path(tmp))
        sym = symbols(Path(tmp) / 'digshow.sym')
        scr = (Path(tmp) / 'screen.scr').read_bytes()
        data = (Path(tmp) / 'data.bin').read_bytes()
        edges, first, end = signal(tape, how, machine, tmp)
    blocks = tape.map()                                 # the code, the screen, the 14 KB block
    if case == 'dropout':                               # 2 ms with no edges, mid-block
        mid = (blocks[2]['start'] + blocks[2]['end']) / 2 * CLOCKS[machine]
        gap = [e for e in edges if mid <= e < mid + 0.002 * CLOCKS[machine]]
        edges = [e for e in edges if e not in gap[:len(gap) // 2 * 2]]
    cpu = tx.booted(machine)
    if cpu is None:
        return name, False, 'the ROM did not boot'
    for key in tx.KEYS:                                 # the editor takes one key a wait
        cpu.mem[tx.LAST_K] = key
        cpu.mem[tx.FLAGS] |= 0x20
        cpu.run(frozenset(), cpu.t + 1)
        if key != tx.KEYS[-1] and cpu.run(frozenset({tx.WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'the editor did not take the keys'
    t0 = cpu.t
    ear = harness.Ear([e + t0 for e in edges], first)
    shown = [0]
    if case.startswith('space'):                        # half a second before the block's pilot
        at = t0 + int((blocks[0 if case == 'space code' else 2]['start'] - 0.5) * CLOCKS[machine])
        ready = lambda: cpu.t >= at                     # noqa: E731
    else:
        ready = lambda: shown[0] >= tx.SHOW_FRAMES      # noqa: E731
    cpu.port_in = harness.Space(ear, ready, cpu.frame)
    stop = tx.show(cpu, sym, shown, t0 + int(end) + 10 * 3_546_900)
    result, report = cpu.mem[sym['result']], cpu.mem[tx.ERR_NR]
    s_ok, d_ok = screen_ok(cpu, scr), bytes(cpu.mem[0xc000:0xc000 + len(data)]) == data
    said = {0xff: '0 OK', REPORT_D: 'D BREAK', tx.TAPE_ERROR: 'R Tape loading error'}.get(report, report)
    if stop != tx.MAIN_4:
        ok = False
    elif case == 'space code':                          # the code never came in
        ok = report == REPORT_D and shown[0] == 0
    elif case:                                          # the screen did; the show never started
        ok = report == (REPORT_D if case == 'space' else tx.TAPE_ERROR) and s_ok and shown[0] == 0
    else:
        ok = report == 0xff and result == 0 and s_ok and d_ok and shown[0] >= tx.SHOW_FRAMES
    return name, ok, (f'reported {said if stop == tx.MAIN_4 else stop}, result {result}, '
                      f'screen {s_ok}, data {d_ok}, show {shown[0]} frames, '
                      f'{(cpu.t - t0) / CLOCKS[machine]:.1f} s')


def main():
    jobs = [(how, m, '') for how in ('tzx', 'wav 44100', 'wav 48000') for m in ('48k', '128k')]
    jobs += [('tzx', '48k', 'space code'), ('tzx', '48k', 'space'), ('tzx', '48k', 'dropout'),
             ('wav 48000', '128k', 'dropout')]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    print(f'{len(results) - failed}/{len(results)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
