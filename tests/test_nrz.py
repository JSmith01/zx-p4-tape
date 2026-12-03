#!/usr/bin/env python3
"""Tests of the NRZ model (dig/nrz.py). Simulation only.

  1. The formats: stuffing round-trips and caps every run at k cells; a
     burst's sync edge is always there; the pulse lists add up.
  2. The sampler: the IN times of a 24 T loop on the Z80 core (48K, 128K,
     +3, contention and all) are what Sampler predicts.
  3. Perfect signals: every format reads back its bytes on the 48K, 128K
     and +3, both polarities.
  4. A wrong edge is caught: a run one cell long, a burst edge a cell late.
  5. The control: the Python reader's A1 and A5 margins against the Z80
     loader's (dig/sweep.py, dig/eye.py) on the same renderings, data and
     frame phases, at five points and both rates: the worst over the loads
     at a point within 8 T, and pass or fail the same unless both are within
     6 T of zero (on a 48K a single load's margin moves by that much with the
     sampling phase the sync leaves, which the Python reader draws at random).
  6. The ROM stage of the A1 loader comes to the 23 s the write-up gives;
     packed with ZX0 it unpacks to itself on the core (skipped if $ZX0,
     which the Makefile exports, is not there).

    python3 tests/test_nrz.py            # about 10 s on 10 cores
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig'), str(ROOT / 'tools')]

import digital                                          # noqa: E402
import digrun                                           # noqa: E402
import nrz                                              # noqa: E402
import sweep                                            # noqa: E402


def data(n=600, seed=11):
    rng = random.Random(seed)
    return bytes(rng.randrange(256) for _ in range(n))


# ---------------------------------------------------------------- 1

def formats():
    out = []
    d = data()
    body = nrz.body_of(d)
    for f in nrz.RL_FORMATS:
        runs, ov = nrz.rl_runs(body, f)
        ok = nrz.rl_decode(runs, f) == body and max(runs) <= f.k and min(runs) >= 1
        pl, _ = nrz.pulses(f, d)
        ok = ok and pl[-1] == f.term and all(p % f.c == 0 for p in pl[1026:-1])
        out.append((f'{f.name}: stuffing round-trips, runs 1-{f.k}', ok, f'overhead {100 * ov:.2f}%'))
    zeros = bytes(64)
    for k in (4, 8):
        runs, _ = nrz.rl_runs(zeros, nrz.RL(96, k))
        out.append((f'all zeros, k={k}: every run is k but the first', set(runs[1:-1]) == {k}, ''))
    for f in nrz.BURST_FORMATS:
        bursts, cells = nrz.burst_cells(body, f)
        ok = all(cells[c0] != cells[c0 - 1] for c0, _ in bursts if c0)
        pl, info = nrz.pulses(f, d)
        ok = ok and sum(pl[1026:]) == len(cells) * f.c + f.term
        ok = ok and all(c0 + 1 + f.bits in info['edge_of'] for c0, _ in bursts)
        out.append((f'{f.name}: every burst starts with an edge', ok, f'{len(bursts)} bursts'))
    return out


# ---------------------------------------------------------------- 2

def sampler(machine):
    """ld bc,$fffe / l: in f,(c) / jr l  at $8000: an IN every 24 T."""
    from z80 import Z80
    log = []
    ear = digrun.Ear([], False, (), log)
    phase = 12345
    cpu = Z80(port_in=ear, machine=machine)
    cpu.frame_offset = phase
    cpu.mem[0x8000:0x8007] = bytes([0x01, 0xfe, 0xff, 0xed, 0x70, 0x18, 0xfc])
    cpu.pc = 0x8000
    cpu.run(frozenset(), 3 * 70908)
    ts = [t for t, _ in log]
    s = nrz.Sampler(machine, phase)
    bad = sum(s.at(a + 24) != b for a, b in zip(ts, ts[1:]))
    slips = sum(b - a != 24 for a, b in zip(ts, ts[1:]))
    return (f'sampler, {machine}: every IN of a 24 T loop where the core puts it', bad == 0,
            f'{len(ts)} INs, {slips} delayed, {bad} wrong')


# ---------------------------------------------------------------- 3

def perfect(fmt, machine, invert):
    d = data(300, 5)
    pl, info = nrz.pulses(fmt, d)
    edges, first, end = digital.ideal(pl, nrz.MACH[machine][0])
    sig = (edges, first ^ invert, end)
    worst, ok = [], True
    for ph in (0, 23456, 51111):
        rng = random.Random(ph)
        if isinstance(fmt, nrz.Burst):
            for corr in nrz.CORRECTIONS:
                rd = nrz.read_burst(sig, edges, fmt, info, machine, ph, rng, nrz.CADENCE, corr)
                bits = [b for _, data_ in info['bursts'] for b in data_]
                ok = ok and rd.ok and rd.decided == bits
                worst.append(rd.worst)
        else:
            rd = nrz.read_interval(sig, edges, fmt, info, machine, ph, rng)
            if isinstance(fmt, nrz.RL):
                ok = ok and nrz.rl_decode([c + 1 for c in rd.decided], fmt) == nrz.body_of(d)
            ok = ok and rd.ok
            worst.append(rd.worst)
    ok = ok and min(worst) > 0
    return (f'perfect signal, {nrz.fmt_name(fmt)}, {machine}{", inverted" if invert else ""}: reads its bytes',
            ok, f'worst {min(worst):.0f} T')


# ---------------------------------------------------------------- 4

def damage():
    """Move one edge a cell later (the half before it a cell longer, the one
    after a cell shorter): the reader must say so."""
    out = []
    d = data(200, 9)
    for f in (nrz.RL(96, 8), nrz.Burst(96, 8)):
        pl, info = nrz.pulses(f, d)
        i = next(j for j in range(1026 + 20, len(pl) - 2) if pl[j + 1] >= 2 * f.c)
        pl2 = list(pl)
        pl2[i] += f.c
        pl2[i + 1] -= f.c
        sig = digital.ideal(pl2, nrz.CLOCK_48)
        if isinstance(f, nrz.RL):
            rd = nrz.read_interval(sig, sig[0], f, info, '48k', 0, random.Random(1))
        else:
            rd = nrz.read_burst(sig, sig[0], f, info, '48k', 0, random.Random(1), 1.0, 'none')
        out.append((f'{f.name}: an edge a cell late is caught', not rd.ok, rd.note))
    return out


# ---------------------------------------------------------------- 5

CONTROL_POINTS = [('base', ''), ('offset', 0.3), ('in_highpass_hz', 200.0), ('in_lowpass_hz', 10000.0),
                  ('corner', 'harsh')]


def control_job(job):
    """One rendering group, both readers, the same seeds and phases."""
    prof, rate, seed, axis, value = job
    pt = [p for a, v, p in sweep.points() if (a, v) == (axis, value)][0]
    render = {k: pt[k] for k in sweep.RENDER_KEYS}
    z = sweep.run_render((prof, rate, seed, 1024, render, [(axis, value, pt)]))
    py = nrz.run_group((prof, rate, seed, 1024, render, [(axis, value, pt)]))
    return job, z, py


def control():
    jobs = [(p, r, s, a, v) for p in nrz.CONTROLS for r in (44100, 48000) for s in range(2)
            for a, v in CONTROL_POINTS]
    with ProcessPoolExecutor() as pool:
        res = list(pool.map(control_job, jobs))
    agg = {}
    for (p, r, s, a, v), z, py in res:
        k = (p, r, a, v)
        x = agg.setdefault(k, [0, 0, nrz.NONE, nrz.NONE])
        for zr, pr in zip(z, py):
            assert zr['machine'] == pr['machine']
            x[0] += not zr['ok']
            x[1] += not pr['ok']
            x[2] = min(x[2], zr['worst'])
            x[3] = min(x[3], pr['worst'])
    out = []
    for (p, r, a, v), (zf, pf, zw, pw) in sorted(agg.items(), key=str):
        if zf == 0 and pf == 0:
            ok = abs(pw - zw) <= 8
        elif (zf == 0) != (pf == 0):
            ok = abs(zw) <= 6 and abs(pw) <= 6
        else:
            ok = True
        out.append((f'control {p} {r / 1000:g} kHz {a} {v}: Python reader against the Z80 loader', ok,
                    f'Z80 {zw:.0f} ({zf} fail), Python {pw:.0f} ({pf} fail)'))
    return out


# ---------------------------------------------------------------- 6

def rom_stage():
    t = nrz.rom_stage(len(digrun.build('A1')[0]))
    return 'ROM stage of the A1 loader in a REM line: 14 s', 13.5 < t < 14.5, f'{t:.2f} s'


def packed():
    """The ZX0-packed A1 loader unpacks to itself on the core, in the time
    and size the write-up gives. Skipped without the packer ($ZX0)."""
    from z80 import Z80
    a1 = digrun.build('A1')[0]
    pk = nrz.zx0_pack(a1)
    if pk is None:
        return 'ZX0-packed A1 loader (skipped: no packer; set ZX0)', True, ''
    src = (ROOT / 'example' / 'zx0' / 'dzx0_standard.asm').read_text()
    data = '\n'.join('    db ' + ','.join(str(b) for b in pk[i:i + 16]) for i in range(0, len(pk), 16))
    binary, sym = digrun.assemble('start:\n    ld hl,packed\n    ld de,$8000\n    call dzx0_standard\n'
                                  'done:\n    halt\n' + src + '\npacked:\n' + data + '\n', org=0x6000)
    cpu = Z80()
    cpu.mem[0x6000:0x6000 + len(binary)] = binary
    cpu.pc, cpu.sp = 0x6000, 0x5ff0
    stop = cpu.run(frozenset([sym['done']]), 10_000_000)
    ok = stop == sym['done'] and bytes(cpu.mem[0x8000:0x8000 + len(a1)]) == a1
    ok = ok and len(pk) <= 520 and cpu.t < 100_000
    return 'ZX0-packed A1 loader unpacks to itself', ok, f'{len(a1)} -> {len(pk)} bytes, {cpu.t} T'


def single(fn, *a):
    try:
        r = fn(*a)
        return r if isinstance(r, list) else [r]
    except Exception:                                   # noqa: BLE001
        import traceback
        return [(f'{fn.__name__}{a}', False, traceback.format_exc(limit=4))]


def main():
    jobs = [(formats,), (damage,), (rom_stage,), (packed,)] + [(sampler, m) for m in ('48k', '128k', 'plus3')]
    for f in ['A1', nrz.RL(96, 8), nrz.RL(104, 6), nrz.RL(120, 4), nrz.Burst(96, 8), nrz.Burst(112, 16),
              nrz.Burst(144, 4)]:
        for m in ('48k', '128k', 'plus3'):
            jobs.append((perfect, f, m, m == '128k'))
    with ProcessPoolExecutor() as pool:
        futures = [pool.submit(single, *j) for j in jobs]
        results = [x for fu in futures for x in fu.result()]
    results += single(control)
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + str(detail))
    print(f'{len(results) - failed}/{len(results)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
