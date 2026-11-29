#!/usr/bin/env python3
"""src/p4save.asm against tools/p4format.py, in the T-state exact sim/z80.py.

Run: python3 tests/test_p4save.py [--quick]   (exit status 0 = passed)

Every OUT to $FE must flip MIC; the half-pulses between them, split into
chunks at the silences, must match p4format.block_pulses split the same way:
same counts, each half within TOL[machine] T-states. Also checked: the
silences between chunks (< 30 ms), the argument checks, the border colours
and a build without a parity buffer.
"""

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import savehelp as sh  # noqa: E402
import p4format  # noqa: E402

TOL = {None: 8, 'pentagon': 8, 'plus3': 8, '48k': 16, '128k': 16}
MAX_GAP = 30e-3 * p4format.CLOCK
LENGTHS = (1, 255, 256, 257, 3000)
GROUPS = (0, 3, 8)
PROFILES = (570, 855)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print('FAIL:', msg)
    return cond


def compare(run, data, block_id, group, profile, machine):
    """-> (max deviation, gaps); records failures."""
    tag = 'len %d group %d profile %d %s' % (len(data), group, profile, machine)
    if not check(run.stopped and run.carry, tag + ': did not return with carry'):
        return None, []
    mic = [v >> 3 & 1 for v in run.values]
    check(all(a != b for a, b in zip(mic, mic[1:])), tag + ': an OUT that does not flip MIC')
    got, gaps = sh.split_chunks(run.edges)
    want = sh.reference_chunks(data, block_id, group, profile)
    if not check(len(got) == len(want), tag + ': %d chunks, want %d' % (len(got), len(want))):
        return None, gaps
    worst = 0
    for k, (g, w) in enumerate(zip(got, want)):
        if not check(len(g) == len(w), tag + ': chunk %d has %d halves, want %d' % (k, len(g), len(w))):
            continue
        dev = max(abs(a - b) for a, b in zip(g, w))
        worst = max(worst, dev)
        if dev > TOL[machine]:
            i = next(i for i, (a, b) in enumerate(zip(g, w)) if abs(a - b) == dev)
            check(False, tag + ': chunk %d half %d is %d T, want %d' % (k, i, g[i], w[i]))
    for gap in gaps:
        check(gap < MAX_GAP, tag + ': silence of %.1f ms' % (gap / p4format.CLOCK * 1e3))
    return worst, gaps


def matrix(machines, lengths, groups, profiles):
    rng = random.Random(4)
    progs = {}
    stats = {}
    for machine in machines:
        for profile in profiles:
            for length in lengths:
                for group in groups:
                    prog = progs.setdefault(profile, None) or sh.build(profile, parity=True)
                    progs[profile] = prog
                    data = bytes(rng.randrange(256) for _ in range(length))
                    block_id = rng.randrange(256)
                    src = sh.SRC + rng.randrange(0x100)
                    t0 = time.time()
                    run = sh.run_save(prog, data, block_id, group, machine, src=src)
                    dev, gaps = compare(run, data, block_id, group, profile, machine)
                    s = stats.setdefault(machine, dict(dev=0, gaps=[], runs=0, secs=0))
                    s['dev'] = max(s['dev'], dev or 0)
                    s['gaps'] += gaps
                    s['runs'] += 1
                    s['secs'] += time.time() - t0
                    if machine is None and length == 3000:
                        pulses = p4format.block_pulses(data, block_id, group,
                                                       p4format.PROFILES[str(profile)])
                        span = run.edges[-1] - run.edges[0]
                        print('  profile %d, 3000 bytes, group %d: %d chunks, call %d T, '
                              'tape %.3f s (p4format.duration %.3f s, +%.1f%% silences)'
                              % (profile, group, len(gaps) + 1, run.t, span / p4format.CLOCK,
                                 p4format.duration(pulses),
                                 100 * (span / sum(pulses) - 1)))
    for machine, s in stats.items():
        g = s['gaps']
        print('  %-8s %3d runs: max deviation %2d T (tolerance %d), silences %.1f-%.1f ms (%.0fs)'
              % (machine, s['runs'], s['dev'], TOL[machine],
                 min(g) / p4format.CLOCK * 1e3 if g else 0,
                 max(g) / p4format.CLOCK * 1e3 if g else 0, s['secs']))


def test_profile_427():
    prog = sh.build(427, parity=True)
    rng = random.Random(7)
    data = bytes(rng.randrange(256) for _ in range(700))
    for machine in (None, '48k'):
        dev, _ = compare(sh.run_save(prog, data, 0x5A, 2, machine), data, 0x5A, 2, 427, machine)
        print('  profile 427 %s: max deviation %s T' % (machine, dev))


def test_arguments():
    prog = sh.build(570, parity=True)
    for de, c, ok in ((0, 0, False), (32769, 0, False), (0xFFFF, 0, False),
                      (10, 128, False), (10, 255, False), (10, 127, True), (32768, 1, True)):
        run = sh.run_save(prog, b'', 1, c, length=de, t_limit=3_000_000)
        if ok:
            check(len(run.edges) > 100, 'DE=%d C=%d: should be saving' % (de, c))
        else:
            check(run.stopped and not run.carry and not run.edges,
                  'DE=%d C=%d: should return NC without output' % (de, c))
    # no parity buffer: group 0 works, any group is refused
    prog = sh.build(570, parity=False)
    data = bytes(range(200))
    compare(sh.run_save(prog, data, 9, 0), data, 9, 0, 570, None)
    run = sh.run_save(prog, data, 9, 3)
    check(run.stopped and not run.carry and not run.edges, 'no parity buffer: group 3 not refused')
    print('  arguments, no-parity build: checked; code size %d bytes (parity), %d (none)'
          % (sh.build(570, parity=True).code_size, prog.code_size))


def test_border():
    prog = sh.build(570, parity=True, border=1)
    data = bytes(range(256)) * 2
    run = sh.run_save(prog, data, 3, 1)
    compare(run, data, 3, 1, 570, None)
    chunks, _ = sh.split_chunks(run.edges)
    pos, colours = 0, []
    for c in chunks:
        n = len(c) + 1 - 2 - 261 * 8            # pilot OUTs, the start edge included
        colours.append((set(v & 7 for v in run.values[pos:pos + n]),
                        set(v & 7 for v in run.values[pos + n:pos + len(c) + 1])))
        pos += len(c) + 1
    check(all(p == {2, 5} and d == {1, 6} for p, d in colours),
          'border: pilot red/cyan, data blue/yellow: %r' % colours)
    prog = sh.build(570, parity=True, border=0)
    run = sh.run_save(prog, data, 3, 0)
    check(all(v & 7 == 0 for v in run.values), 'border 0: black')


def main():
    quick = '--quick' in sys.argv
    t0 = time.time()
    print('pulse match, gaps (machine=None, pentagon: full matrix):')
    matrix((None, 'pentagon'), LENGTHS, GROUPS, PROFILES)
    print('contended machines:')
    if quick:
        matrix(('48k', '128k', 'plus3'), (257, 3000), (3,), (570,))
    else:
        matrix(('48k', '128k', 'plus3'), LENGTHS, GROUPS, PROFILES)
    test_profile_427()
    test_arguments()
    test_border()
    print('%s (%d failures, %.0f s)' % ('FAILED' if FAILS else 'passed', len(FAILS), time.time() - t0))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
