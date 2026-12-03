#!/usr/bin/env python3
"""Tests for the NRZ demo, nrz/nrz.asm, on the Z80 core.

  1. The saver's edges are tools/nrztape.py's pulses, to the T-state.
  2. Every path of the loader from an edge back into a sampling loop takes
     40k + 8 T and starts the loop with B = k: at every edge it sees, the
     time since the edge before is 40 B + 8.
  3. The demo tape (nrz/make_demo.py) end to end: boot the 48K ROM, type
     LOAD "", play the tape; the ROM loads the BASIC and the code, the code
     loads the screen in NRZ and shows it.
  4. The P4 demo with its tape in NRZ (nrz/make_show.py) the same way, as
     tests/test_example.py runs it: the REM line's loader (nrz/boot.asm)
     loads the code, the code loads the screen and the block, the show
     plays and the demo returns to BASIC with 0 OK. SPACE while the loader
     waits for the code's pilot ends in report D, and a dropout in the
     block in report R Tape loading error, as LOAD gives.
  5. Save, then load: straight, and through the simulated decks. Every
     block must load on the clean and good decks and on the worn deck
     without its dropouts. With them, and on the bad deck, it only reports:
     one block read in one pass cannot get past a dropout (P4 gets past them
     with chunks, parity and a second pass).

    python3 tests/test_nrz.py [--quick] [--seeds N] [--length N]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

sys.path[:0] = [str(ROOT / 'nrz'), str(ROOT / 'tests'), str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]
import channel                                          # noqa: E402
import harness                                          # noqa: E402
from harness import Ear                                 # noqa: E402
import make_demo                                        # noqa: E402
import nrztape                                          # noqa: E402
import p4format                                         # noqa: E402
from z80 import Z80                                     # noqa: E402

SJASMPLUS = Path(os.environ.get('SJASMPLUS', ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'))
SRC, DEST, STACK = 0x9000, 0xc000, 0xbe00
FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print('FAIL:', msg)


_built = {}


def build(cell=1000, pilot=1024):
    key = (cell, pilot)
    if key not in _built:
        src = '\n'.join([
            f'NRZ_CELL equ {cell}', f'NRZ_PILOT equ {pilot}', 'NRZ_WORK equ $b000',
            '    org $8000',
            f'    INCLUDE "{ROOT}/nrz/nrz.asm"',
            'stub_save:', '    call nrz.save', '    halt',
            'stub_load:', '    call nrz.load', '    halt', ''])
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 't.asm').write_text(src)
            r = subprocess.run([str(SJASMPLUS), '--nologo', '--msg=war', f'--raw={tmp}/t.bin',
                                f'--sym={tmp}/t.sym', f'{tmp}/t.asm'], capture_output=True, text=True)
            if r.returncode or r.stdout.strip() or r.stderr.strip():
                raise RuntimeError(r.stdout + r.stderr)
            binary = Path(tmp, 't.bin').read_bytes()
            sym = {}
            for line in Path(tmp, 't.sym').read_text().splitlines():
                m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
                if m:
                    sym[m.group(1)] = int(m.group(2), 16)
        _built[key] = binary, sym
    return _built[key]


def save(data, cell=1000, pilot=1024, machine=None):
    """Run nrz.save: (edge T-states, port values, carry)."""
    binary, sym = build(cell, pilot)
    edges, values = [], []

    def port_out(port, value, t):
        if port & 1 == 0:
            edges.append(t)
            values.append(value)

    cpu = Z80(port_out=port_out, machine=machine) if machine else Z80(port_out=port_out)
    cpu.mem[0x8000:0x8000 + len(binary)] = binary
    cpu.mem[SRC:SRC + len(data)] = data
    cpu.sp, cpu.pc, cpu.ix = STACK, sym['stub_save'], SRC
    cpu.d, cpu.e = len(data) >> 8, len(data) & 255
    stop = cpu.run({sym['stub_save'] + 3}, 400_000_000)
    return edges, values, stop is not None and bool(cpu.f & 1)


def load(signal, length, cell=1000, pilot=1024, machine=None, watch=False, extra_s=1.0):
    """Run nrz.load on an EAR signal: (A, carry, the bytes loaded, timing log).
    watch: stop at every edge the loader sees and log (where, T, B)."""
    binary, sym = build(cell, pilot)
    edges, first, end = signal
    cpu = Z80(port_in=Ear(edges, first), machine=machine) if machine else Z80(port_in=Ear(edges, first))
    cpu.mem[0x8000:0x8000 + len(binary)] = binary
    cpu.sp, cpu.pc, cpu.ix = STACK, sym['stub_load'], DEST
    cpu.d, cpu.e = length >> 8, length & 255
    halt = sym['stub_load'] + 3
    limit = int(end + extra_s * 3_546_900)
    log = []
    if watch:
        names = {sym['nrz.' + n]: n for n in ('lock_e', 'cal_e', 'hunt_e', 'data_e', 'restart', 'thresholds')}
        stops = frozenset(names) | {halt}
        while True:
            pc = cpu.run(stops, limit)
            if pc is None or pc == halt:
                break
            log.append((names[pc], cpu.t, cpu.b))
            cpu.step()
    else:
        pc = cpu.run({halt}, limit)
    if pc != halt:
        return None, False, b'', log
    return cpu.a, bool(cpu.f & 1), bytes(cpu.mem[DEST:DEST + length]), log


# ---------------------------------------------------------------- tests

def test_save(cell, data):
    edges, values, carry = save(data, cell)
    check(carry, 'save returns carry set')
    check(all((a ^ b) == 0x08 for a, b in zip(values, values[1:])), 'every OUT flips MIC and nothing else')
    got = [b - a for a, b in zip(edges, edges[1:])]
    want = nrztape.pulses(data, cell)
    check(got == want, f'cell {cell}: saver pulses match nrztape.pulses '
          f'(first difference at {next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))}, '
          f'{len(got)} against {len(want)} halves)')
    return got


def test_timing(cell, data):
    """At every edge the loader sees, T since the edge before = 40 B + 8."""
    p = nrztape.pulses(data, cell)
    a, carry, got, log = load(channel.ideal(p, clock=channel.CLOCK_48), len(data), cell, watch=True)
    check(carry and a == 0 and got == data, f'cell {cell}: an ideal tape loads (A={a})')
    bad, prev = [], None
    for where, t, b in log:
        if where in ('restart', 'thresholds'):
            prev = None
            continue
        if prev is not None and t - prev != 40 * b + 8:
            bad.append((where, t - prev, b))
        prev = t
    kinds = {w for w, _, _ in log}
    check(kinds >= {'lock_e', 'cal_e', 'hunt_e', 'data_e'}, f'every loop seen: {sorted(kinds)}')
    check(not bad, f'cell {cell}: {len(bad)} of {len(log)} edges off the 40 B + 8 rule, first {bad[:5]}')
    return len(log)


def test_errors(cell):
    data = bytes(range(200))
    p = nrztape.pulses(data, cell)
    q = list(p)
    i = len(q) - 40                         # a data half one cell longer: the code breaks or the CRC fails
    q[i] += cell
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), cell)
    check(not carry and a in (2, 3), f'a damaged block fails with 2 or 3 (A={a})')
    q = p[:len(p) - 300]                    # the tape stops inside the data
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), cell)
    check(not carry and a == 1, f'a block cut short fails with 1 (A={a})')
    q = list(p)
    for k in range(5):                      # a 4B5B code word the code does not have: 00000 + ...
        q[len(p) - 200 + k] = cell
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), cell)
    check(not carry and a in (2, 3), f'garbage in the data fails with 2 or 3 (A={a})')


ROM = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
WAIT_KEY = 0x15d4                                       # the ROM waiting for a key
LAST_K, FLAGS = 23560, 23611
KEYS = [0xef, 0x22, 0x22, 0x0d]                         # LOAD "" ENTER


def demo(job):
    """The demo tape played to the ROM: (name, ok, detail)."""
    deck_name, machine = job
    name = f'demo tape, {deck_name}, {machine}'
    with tempfile.TemporaryDirectory() as tmp:
        code = make_demo.assemble(Path(tmp), 1000)
        sym = {}
        for line in Path(tmp, 'nrzdemo.sym').read_text().splitlines():
            m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
            if m:
                sym[m.group(1)] = int(m.group(2), 16)
    scr = make_demo.screen()
    blocks = make_demo.rom_blocks(code)
    pulses = []
    for k, b in enumerate(blocks):
        pulses += p4format.rom_pulses(b) + [350_000 if k == len(blocks) - 1 else 3_500_000]
    pulses += nrztape.pulses(scr, 1000) + [1000]
    cpu = Z80(machine=machine)
    cpu.mem[0:16384] = ROM.read_bytes()
    if cpu.run(frozenset({WAIT_KEY}), 80_000_000) is None:
        return name, False, 'the ROM did not boot'
    for key in KEYS:                                    # the editor takes one key a wait
        cpu.mem[LAST_K] = key
        cpu.mem[FLAGS] |= 0x20
        cpu.run(frozenset(), cpu.t + 1)
        if key != KEYS[-1] and cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'the editor did not take the keys'
    if deck_name == 'clean':
        edges, first, end = channel.ideal(pulses, clock=channel.CLOCK_48)
    else:
        deck = DECKS[deck_name].but(clock=channel.CLOCK_48 if machine == '48k' else channel.CLOCK_128)
        edges, first, end = channel.play(pulses, deck, seed=7)
    cpu.port_in = Ear([e + cpu.t for e in edges], first)
    t0 = cpu.t
    stop = cpu.run(frozenset({sym['ready']}), cpu.t + int(end) + 3_546_900)
    result = cpu.mem[sym['result']]
    shown = bytes(cpu.mem[0x4000:0x4000 + 6912]) == scr
    ok = stop == sym['ready'] and result == 0 and shown
    return name, ok, f'result {result}, screen {"right" if shown else "wrong"}, {(cpu.t - t0) / 3_500_000:.0f} s of tape'


REPORT_D = 0x0c                                         # D BREAK - CONT repeats


def show_demo(job):
    """nrz/make_show.py's tape played to the ROM, as test_example.run.
    case: '' to the show, 'space' for SPACE in the pause before the code's
    pilot, 'dropout' for 2 ms with no edges in the middle of the block."""
    import test_example as tx
    import make_show
    deck_name, machine, case = job
    name = f'show tape, {deck_name}, {machine}' + {'': '', 'space': ', SPACE before the code',
                                                   'dropout': ', a dropout in the block'}[case]
    with tempfile.TemporaryDirectory() as tmp:
        blocks, code, scr, data = make_show.build(Path(tmp))
        sym = make_show.symbols(Path(tmp) / 'nrzshow.sym')
    spans = []
    pulses = make_show.tape_pulses(blocks, code, scr, data, spans=spans)
    cpu = tx.booted(machine)
    if cpu is None:
        return name, False, 'the ROM did not boot'
    for key in KEYS:
        cpu.mem[LAST_K] = key
        cpu.mem[FLAGS] |= 0x20
        cpu.run(frozenset(), cpu.t + 1)
        if key != KEYS[-1] and cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'the editor did not take the keys'
    clock = channel.CLOCK_48 if machine == '48k' else channel.CLOCK_128
    lead = 0.3                                          # channel.ideal's and channel.play's
    if deck_name == 'clean':
        edges, first, end = channel.ideal(pulses, clock=channel.CLOCK_48, lead=lead)
        clock = channel.CLOCK_48
    else:
        deck = DECKS[deck_name].but(clock=clock)
        edges, first, end = channel.play(pulses, deck, seed=5)
    at = lambda t: (lead + t / channel.TAPE_CLOCK) * clock   # noqa: E731  tape T -> machine T
    if case == 'dropout':                               # remove an even number of edges in 2 ms
        mid = at(sum(spans[2]) / 2)
        gap = [e for e in edges if mid <= e < mid + 0.002 * clock]
        drop = set(gap[:len(gap) // 2 * 2])
        edges = [e for e in edges if e not in drop]
    t0 = cpu.t
    ear = Ear([e + t0 for e in edges], first)
    shown = [0]
    if case == 'space':                                 # half a second before the code's pilot
        press = t0 + at(spans[0][0]) - 0.5 * clock
        ready = lambda: cpu.t >= press                  # noqa: E731
    else:
        ready = lambda: shown[0] >= tx.SHOW_FRAMES      # noqa: E731
    cpu.port_in = harness.Space(ear, ready, cpu.frame)
    stop = tx.show(cpu, sym, shown, cpu.t + int(end) + 10 * 3_546_900)
    screen_ok = all(cpu.mem[0x4000 + tx.figure.screen_addr(r, y, c)] == scr[tx.figure.screen_addr(r, y, c)]
                    and cpu.mem[0x5800 + r * 32 + c] == scr[6144 + r * 32 + c]
                    for r in range(2, 21) for y in range(8) for c in range(32)
                    if not (tx.figure.FIG_ROW <= r < tx.figure.FIG_ROW + tx.figure.FIG_H
                            and tx.figure.FIG_COL <= c < tx.figure.FIG_COL + tx.figure.FIG_W))
    data_ok = bytes(cpu.mem[0xc000:0xc000 + len(data)]) == data
    result, report = cpu.mem[sym['result']], cpu.mem[tx.ERR_NR]
    said = {0xff: '0 OK', REPORT_D: 'D BREAK', tx.TAPE_ERROR: 'R Tape loading error'}.get(report, report)
    if stop != tx.MAIN_4:
        ok = False
    elif case == 'space':
        ok = report == REPORT_D and shown[0] == 0
    elif case == 'dropout':
        ok = report == tx.TAPE_ERROR and screen_ok and shown[0] == 0
    else:
        ok = report == 0xff and result == 0 and screen_ok and data_ok and shown[0] >= tx.SHOW_FRAMES
    return name, ok, (f'reported {said if stop == tx.MAIN_4 else stop}, '
                      f'result {result}, screen {screen_ok}, data {data_ok}, show {shown[0]} frames, '
                      f'{(cpu.t - t0) / clock:.0f} s')


DECKS = {'good': channel.GOOD,
         'worn': channel.WORN,
         'worn, no dropouts': channel.WORN.but(dropouts_per_s=0),
         'bad': channel.BAD,
         'bad, no dropouts': channel.BAD.but(dropouts_per_s=0)}
MUST_LOAD = ('clean', 'good', 'worn, no dropouts')


def trip(job):
    deck_name, seed, cell, length, machine = job
    data = random.Random(seed).randbytes(length)
    edges, _, _ = save(data, cell, machine=machine)
    halves = [b - a for a, b in zip(edges, edges[1:])] + [cell]
    if deck_name == 'clean':
        signal = channel.ideal(halves, clock=channel.CLOCK_128)
    else:
        signal = channel.play(halves, DECKS[deck_name], seed=seed)
    a, carry, got, _ = load(signal, length, cell, machine=machine)
    return deck_name, cell, carry and got == data, a


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--seeds', type=int, default=8)
    ap.add_argument('--length', type=int, default=2048)
    args = ap.parse_args()

    rng = random.Random(1)
    for cell in (1000, 600, 1600):
        data = bytes([0, 255, 0x55, 0xaa]) + rng.randbytes(300)
        test_save(cell, data)
        n = test_timing(cell, data)
        print(f'cell {cell}: saver exact, loader timing checked on {n} edges')
    test_errors(1000)

    seeds = 2 if args.quick else args.seeds
    jobs = [('clean', s, 1000, args.length, '48k') for s in range(2)]
    jobs += [(d, 100 + s, c, args.length, None) for c in ((1000,) if args.quick else (1000, 800))
             for d in DECKS for s in range(seeds)]
    tally = {}
    demos = [('clean', '48k'), ('worn, no dropouts', '128k')] if ROM.exists() else []
    if not demos:
        print(f'no 48K ROM at {ROM}: the demo tape is not checked')
    shows = [(d, m, '') for d, m in demos]
    shows += [('clean', '48k', 'space'), ('clean', '48k', 'dropout'), ('worn, no dropouts', '128k', 'dropout')] \
        if demos else []
    with ProcessPoolExecutor() as pool:
        for name, ok, detail in pool.map(demo, demos):
            print(('ok   ' if ok else 'FAIL ') + name + ': ' + detail)
            check(ok, name)
        for name, ok, detail in pool.map(show_demo, shows):
            print(('ok   ' if ok else 'FAIL ') + name + ': ' + detail)
            check(ok, name)
        for deck_name, cell, ok, a in pool.map(trip, jobs):
            k = (cell, deck_name)
            n_ok, n, why = tally.get(k, (0, 0, {}))
            if not ok:
                why[a] = why.get(a, 0) + 1
            tally[k] = (n_ok + ok, n + 1, why)
    print(f'save then load, {args.length} bytes (failures by A):')
    for (cell, deck_name), (n_ok, n, why) in sorted(tally.items()):
        print(f'  cell {cell:4} {deck_name:17}: {n_ok:2}/{n}  {why or ""}')
        if deck_name in MUST_LOAD:
            check(n_ok == n, f'cell {cell} {deck_name}: every block loads')

    print('FAILED' if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
