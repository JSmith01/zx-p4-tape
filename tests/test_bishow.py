#!/usr/bin/env python3
"""The FM, Manchester and MFM demo tapes (bi/make_show.py) end to end on the
Z80 core, as tests/test_example.py runs the P4 demo: boot the ROM, type
LOAD "", and play the whole tape. The ROM loads the BASIC loader, whose REM
line unpacks the loader (bi/boot.asm); that loads the demo's code
(bi/show.asm) from the first bi block, which loads the screen and the 14 KB
block, checks the block's sum, plays the show until a key is pressed (here
after SHOW_FRAMES frames) and returns to BASIC with 0 OK.

  - each option of bi/README.md, the TZX's pulses as an emulator plays
    them, on a 48K and a 128K;
  - SPACE while bi.load waits for a pilot (the code's, and the screen's):
    report D BREAK - CONT repeats, as LOAD gives;
  - a dropout in the middle of the 14 KB block: report R Tape loading error,
    as LOAD gives.

    python3 tests/test_bishow.py        # about a minute on 10 cores; or make test-bi
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'bi'), str(ROOT / 'tools'), str(ROOT / 'tests'),
                str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]

import bitape                                           # noqa: E402
import channel                                          # noqa: E402
import figure                                           # noqa: E402
import harness                                          # noqa: E402
import make_show                                        # noqa: E402
import p4format                                         # noqa: E402
import test_example as tx                               # noqa: E402

OPTIONS = [('fm', 570), ('fm', 499), ('manchester', 570), ('mfm', 285), ('mfm', 499)]
CLOCKS = {'48k': channel.CLOCK_48, '128k': channel.CLOCK_128}
GAP = 3_500_000                                         # make_show.tape_pulses' silence after a block
LEAD = 0.3                                              # channel.ideal's silence before the tape
REPORT_D = 0x0c                                         # D BREAK - CONT repeats


def bi_blocks(blocks, payloads, code, cell):
    """(start, end) in seconds of each bi block in make_show.tape_pulses."""
    t = sum(sum(p4format.rom_pulses(b)) + GAP for b in blocks)
    out = []
    for p in payloads:
        n = sum(bitape.pulses(p, code, cell)) + cell
        out.append(((t + LEAD * 3_500_000) / 3_500_000, (t + n + LEAD * 3_500_000) / 3_500_000))
        t += n + GAP
    return out


def screen_ok(cpu, scr):
    """Rows 2-20 around the show's box, bitmap and attributes: the demo
    prints on rows 0-1 and 21 and the show draws in its box."""
    return all(cpu.mem[0x4000 + figure.screen_addr(r, y, c)] == scr[figure.screen_addr(r, y, c)]
               and cpu.mem[0x5800 + r * 32 + c] == scr[6144 + r * 32 + c]
               for r in range(2, 21) for y in range(8) for c in range(32)
               if not (figure.FIG_ROW <= r < figure.FIG_ROW + figure.FIG_H
                       and figure.FIG_COL <= c < figure.FIG_COL + figure.FIG_W))


def run(job):
    code, cell, machine, case = job
    name = f'{code} {cell}, {machine}' + {'': '', 'space 0': ', SPACE before the code block\'s pilot',
                                          'space 1': ', SPACE before the screen\'s pilot',
                                          'dropout': ', a dropout in the 14 KB block'}[case]
    clock = CLOCKS[machine]
    with tempfile.TemporaryDirectory() as tmp:
        blocks, payloads = make_show.build(Path(tmp), code, cell)
        sym = make_show.symbols(Path(tmp) / 'show.sym')
    _, scr, data = payloads
    edges, first, end = channel.ideal(make_show.tape_pulses(blocks, payloads, code, cell), clock=clock)
    spans = bi_blocks(blocks, payloads, code, cell)
    if case == 'dropout':                               # 2 ms with no edges, mid-block
        mid = (spans[2][0] + spans[2][1]) / 2 * clock
        gap = [e for e in edges if mid <= e < mid + 0.002 * clock]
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
    cpu.mem[sym['result']] = 0xff                       # the ROM's RAM check left 0 there
    ear = harness.Ear([e + t0 for e in edges], first)
    shown = [0]
    if case.startswith('space'):                        # halfway through the pause before the pilot
        at = t0 + int((spans[int(case[-1])][0] - 0.5) * clock)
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
    elif case:
        ok = report == (tx.TAPE_ERROR if case == 'dropout' else REPORT_D) and shown[0] == 0 and result == 0xff
    else:
        ok = report == 0xff and result == 0 and s_ok and d_ok and shown[0] >= tx.SHOW_FRAMES
    return name, ok, (f'reported {said if stop == tx.MAIN_4 else stop}, result {result}, '
                      f'screen {s_ok}, data {d_ok}, show {shown[0]} frames, {(cpu.t - t0) / clock:.1f} s')


def main():
    jobs = [(code, cell, m, '') for code, cell in OPTIONS for m in CLOCKS]
    jobs += [('fm', 570, '48k', 'space 0'), ('mfm', 285, '128k', 'space 1'),
             ('fm', 570, '48k', 'dropout'), ('manchester', 570, '128k', 'dropout'),
             ('mfm', 285, '48k', 'dropout')]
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
