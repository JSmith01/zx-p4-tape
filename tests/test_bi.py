#!/usr/bin/env python3
"""Tests for the FM, Manchester and MFM demo, bi/bi.asm, on the Z80 core,
for each of the five options of docs/experiments/fm-manchester.md.

  1. tools/bitape.py decodes what it writes, its windows are those of
     sim/linecode.py's model, and its PZX reads back as its pulses.
  2. The saver's edges are tools/bitape.py's pulses, to the T-state.
  3. Every path of the loader from an edge back into a sampling loop takes
     40k + 8 T and starts the loop with B = k: at every edge it sees, the
     time since the edge before is 40 B + 8.
  4. A damaged block, a block cut short, and a gap the code cannot make
     fail with the right code.
  5. Save, then load: straight, and through the simulated decks. Every
     block must load clean and on the good deck; the rest is reported (one
     block read in one pass, with no chunks, loses to any dropout).

    python3 tests/test_bi.py [--quick] [--seeds N] [--length N]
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
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'tests')]

import bitape                                           # noqa: E402
import channel                                          # noqa: E402
from harness import Ear                                 # noqa: E402
import linecode                                         # noqa: E402
import p4format                                         # noqa: E402
from z80 import Z80                                     # noqa: E402

SJASMPLUS = Path(os.environ.get('SJASMPLUS', ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'))
SRC, DEST, STACK = 0x9000, 0xc000, 0xbe00
CODE_NUM = {'fm': 0, 'manchester': 1, 'mfm': 2}
OPTIONS = [('fm', 570), ('fm', 499), ('manchester', 570), ('mfm', 285), ('mfm', 499)]
FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print('FAIL:', msg)


_built = {}


def build(code, cell, pilot=1024):
    key = (code, cell, pilot)
    if key not in _built:
        src = '\n'.join([
            f'BI_CODE equ {CODE_NUM[code]}', f'BI_CELL equ {cell}', f'BI_PILOT equ {pilot}',
            'BI_WORK equ $b000', '    org $8000',
            f'    INCLUDE "{ROOT}/bi/bi.asm"',
            'stub_save:', '    call bi.save', '    halt',
            'stub_load:', '    call bi.load', '    halt', ''])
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


def save(data, code, cell, machine=None):
    """Run bi.save: (edge T-states, port values, carry)."""
    binary, sym = build(code, cell)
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


def load(signal, length, code, cell, machine=None, watch=False, extra_s=1.0):
    """Run bi.load on an EAR signal: (A, carry, the bytes loaded, timing log).
    watch: stop at every edge the loader sees and log (where, T, B)."""
    binary, sym = build(code, cell)
    edges, first, end = signal
    cpu = Z80(port_in=Ear(edges, first), machine=machine) if machine else Z80(port_in=Ear(edges, first))
    cpu.mem[0x8000:0x8000 + len(binary)] = binary
    cpu.sp, cpu.pc, cpu.ix = STACK, sym['stub_load'], DEST
    cpu.d, cpu.e = length >> 8, length & 255
    halt = sym['stub_load'] + 3
    limit = int(end + extra_s * 3_546_900)
    log = []
    if watch:
        names = {sym['bi.' + n]: n for n in ('lock_e', 'cal_e', 'hunt_e', 'data_e', 'restart', 'thresholds')}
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

def test_format():
    rng = random.Random(3)
    for code in bitape.CODES:
        for data in (bytes([0, 255, 0x55, 0xaa, 1, 0x80]), rng.randbytes(500)):
            cell = bitape.DEFAULT_CELL[code]
            p = bitape.pulses(data, code, cell)
            got = bitape.decode(p[1024 + 2:], code, cell, len(data))
            check(got == (data, True), f'{code}: bitape decodes its own pulses')
            # the data's windows (all but the last bit's) are the model's
            stream = data + bitape.crc(data).to_bytes(2, 'big')
            w = ''.join(map(str, bitape.windows(code, data)))[:16 * len(stream)]
            model = linecode.windows_bi(code, linecode.bits_of(stream))[:16 * len(stream)]
            check(w == model, f'{code}: windows match sim/linecode.py')
            gaps = set(bitape.runs(bitape.windows(code, data)))
            check(gaps <= ({2, 3, 4} if code == 'mfm' else {1, 2}), f'{code}: gaps {sorted(gaps)}')


def test_pzx():
    """A tape of a ROM block and a bi block, written as PZX, reads back as
    the same pulses and pauses."""
    import test_p4tape
    import zxtap
    with tempfile.TemporaryDirectory() as tmp:
        for code, cell in OPTIONS:
            t = bitape.Tape()
            rom = zxtap.code_blocks('x', 32768, bytes(range(40)))[1]
            data = bytes(range(256)) * 2
            t.rom(rom, pause_ms=1000)
            t.bi(data, code, cell, pause_ms=500)
            path = Path(tmp, 't.pzx')
            t.write_pzx(path)
            events, _ = test_p4tape.read_pzx(path)
            want = [('pulses', p4format.rom_pulses(rom), 1000),
                    ('pulses', bitape.pulses(data, code, cell) + [cell], 500)]
            check(events == want, f'{code} {cell}: PZX pulses and pauses read back as written')


def test_save(code, cell, data):
    edges, values, carry = save(data, code, cell)
    check(carry, f'{code} {cell}: save returns carry set')
    check(all((a ^ b) == 0x08 for a, b in zip(values, values[1:])), 'every OUT flips MIC and nothing else')
    got = [b - a for a, b in zip(edges, edges[1:])]
    want = bitape.pulses(data, code, cell)
    first = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    check(got == want, f'{code} {cell}: saver pulses match bitape.pulses '
          f'(first difference at {first}: {got[first:first + 3]} against {want[first:first + 3]}, '
          f'{len(got)} against {len(want)} halves)')


def test_timing(code, cell, data):
    """At every edge the loader sees, T since the edge before = 40 B + 8."""
    p = bitape.pulses(data, code, cell)
    a, carry, got, log = load(channel.ideal(p, clock=channel.CLOCK_48), len(data), code, cell, watch=True)
    check(carry and a == 0 and got == data, f'{code} {cell}: an ideal tape loads (A={a})')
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
    check(not bad, f'{code} {cell}: {len(bad)} of {len(log)} edges off the 40 B + 8 rule, first {bad[:5]}')
    return len(log)


def test_errors(code, cell):
    data = bytes(range(200))
    p = bitape.pulses(data, code, cell)
    q = list(p)
    i = len(q) - 40                         # a data half one window longer
    q[i] += cell
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), code, cell)
    check(not carry and a in (2, 3), f'{code} {cell}: a damaged block fails with 2 or 3 (A={a})')
    q = p[:len(p) - 300]                    # the tape stops inside the data
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), code, cell)
    check(not carry and a == 1, f'{code} {cell}: a block cut short fails with 1 (A={a})')
    q = list(p)
    q[len(p) - 200] = 6 * cell              # a gap no code makes
    a, carry, _, _ = load(channel.ideal(q, clock=channel.CLOCK_48), len(data), code, cell)
    check(not carry and a == 2, f'{code} {cell}: a 6-window gap fails with 2 (A={a})')


DECKS = {'good': channel.GOOD,
         'worn': channel.WORN,
         'worn, no dropouts': channel.WORN.but(dropouts_per_s=0),
         'bad': channel.BAD,
         'bad, no dropouts': channel.BAD.but(dropouts_per_s=0)}
MUST_LOAD = ('clean', 'good')


def trip(job):
    deck_name, seed, code, cell, length, machine = job
    data = random.Random(seed).randbytes(length)
    edges, _, _ = save(data, code, cell, machine=machine)
    halves = [b - a for a, b in zip(edges, edges[1:])] + [cell]
    if deck_name == 'clean':
        signal = channel.ideal(halves, clock=channel.CLOCK_128)
    else:
        signal = channel.play(halves, DECKS[deck_name], seed=seed)
    a, carry, got, _ = load(signal, length, code, cell, machine=machine)
    return deck_name, code, cell, carry and got == data, a


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--seeds', type=int, default=8)
    ap.add_argument('--length', type=int, default=2048)
    args = ap.parse_args()

    test_format()
    test_pzx()
    rng = random.Random(1)
    for code, cell in OPTIONS:
        data = bytes([0, 255, 0x55, 0xaa, 1, 0x80]) + rng.randbytes(300)
        test_save(code, cell, data)
        n = test_timing(code, cell, data)
        test_errors(code, cell)
        print(f'{code} {cell}: saver exact, loader timing checked on {n} edges, errors reported')

    seeds = 2 if args.quick else args.seeds
    jobs = [('clean', s, code, cell, args.length, '48k') for code, cell in OPTIONS for s in range(2)]
    jobs += [(d, 100 + s, code, cell, args.length, None) for code, cell in OPTIONS
             for d in DECKS for s in range(seeds)]
    tally = {}
    with ProcessPoolExecutor() as pool:
        for deck_name, code, cell, ok, a in pool.map(trip, jobs):
            k = (code, cell, deck_name)
            n_ok, n, why = tally.get(k, (0, 0, {}))
            if not ok:
                why[a] = why.get(a, 0) + 1
            tally[k] = (n_ok + ok, n + 1, why)
    print(f'save then load, {args.length} bytes (failures by A):')
    for (code, cell, deck_name), (n_ok, n, why) in tally.items():
        print(f'  {code:10} {cell:4} {deck_name:17}: {n_ok:2}/{n}  {why or ""}')
        if deck_name in MUST_LOAD:
            check(n_ok == n, f'{code} {cell} {deck_name}: every block loads')

    print('FAILED' if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
