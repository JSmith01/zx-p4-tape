#!/usr/bin/env python3
"""The ROM stage at the fast edge of what LD-BYTES takes, for a digital player.

A standard block is a pilot of 2168 T halves (8063 of them before a header,
3223 before data, 5.0 s and 2.0 s), a sync of 667 and 735 T, then each bit as
two halves of 855 T (0) or 1710 T (1). The ROM's LD-BYTES (at $0556, the
same code in every model's 48 BASIC ROM) takes much less:

  pilot   It waits about 1 s after the first edge it sees, without looking,
          then needs 256 pilot periods in a row, each 43 to 99 of its 59 T
          counts (halves of about 1750 to 3350 T). So a block needs about
          1.32 s of 2168 T pilot from when LD-BYTES starts looking, and no
          more: the rest of the 5 s and 2 s are for a deck being started by
          hand, and the 1 s pause after a block is for the tape motor.
  bits    A bit is one full period, counted from B = $B0; 28 counts or more
          is a 1. On the core that puts the shortest 1 at 1312 T a half on a
          48K (1292 on a 128K, whose clock is faster). A 0 has no lower
          threshold, but after each edge LD-BYTES spends 400 to 600 T before
          it samples again, and two edges inside that blind time lose a
          bit: 0 halves below 496 T fail.

From a digital player there is no motor and no speed error, so a profile
here moves the bits towards those cliffs, by a stated margin, and cuts the
pilots and the pauses down to what LD-BYTES and the program between the
blocks need.

    python3 dig/romfast.py                      # margins of each timing, ideal edges
    python3 dig/romfast.py --sweep [--json F]   # through the player model, a few minutes

The margin of a load is how much shorter every data half could be, as a
share, and it would still load: it is found by bisection on the Z80 core
with the ROM, the channel's own error on each edge kept. All simulation.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'dig')]
import digital                                          # noqa: E402
import eye                                              # noqa: E402
import harness                                          # noqa: E402
from z80 import Z80                                     # noqa: E402

CLOCK = 3_500_000
ROM48 = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
LD_BYTES = 0x0556
MACHINES = {'48k': digital.CLOCK_48, '128k': digital.CLOCK_128, 'plus3': digital.CLOCK_128}


@dataclass(frozen=True)
class RomTiming:
    name: str
    pilot: int = 2168               # pilot half, T
    header_pilot: int = 8063        # pilot halves before a header (flag < $80)
    data_pilot: int = 3223          # pilot halves before a data block
    sync1: int = 667
    sync2: int = 735
    zero: int = 855                 # half of a 0 bit
    one: int = 1710                 # half of a 1 bit
    pause_ms: int = 1000            # after a header
    note: str = ''

    def pilot_count(self, flag):
        return self.header_pilot if flag < 0x80 else self.data_pilot

    def byte_t(self, ones=4):
        """T-states of a byte with this many 1 bits."""
        return 2 * (ones * self.one + (8 - ones) * self.zero)


def _halves(seconds, half=2168):
    return int(round(seconds * CLOCK / half)) // 2 * 2 + 1      # odd: the sync starts high


# A block's pilot has to cover LD-BYTES's 1 s wait and 256 periods (1.32 s at
# 2168 T) from the moment LD-BYTES is looking. Before the data it starts
# looking 13 ms after the header's last edge (once it has printed the name),
# so the data can follow the header with no pause: 1.6 s leaves 0.27 s, 62
# pilot periods, to spare. Before the header it is looking already (LOAD ""
# was typed first), but a player may mute the first few hundred ms of a
# track, or PLAY be pressed a moment before ENTER: 2.0 s leaves 0.68 s.
HEADER_PILOT_S = 2.0
DATA_PILOT_S = 1.6
FAST = dict(header_pilot=_halves(HEADER_PILOT_S), data_pilot=_halves(DATA_PILOT_S), pause_ms=0)

TIMINGS = {t.name: t for t in [
    RomTiming('standard', note="the ROM's own SAVE timing"),
    RomTiming('P', **FAST, note='standard bits, pilots of 2.0 and 1.6 s, no pause after the header'),
    RomTiming('F14', **FAST, zero=640, one=1540, note='bits with a 14% margin'),
    RomTiming('F10', **FAST, zero=580, one=1500, note='bits with a 10% margin'),
    RomTiming('F5', **FAST, zero=540, one=1440, note='bits with a 5% margin'),
]}
DEFAULT = 'F10'


def timing(t):
    return t if isinstance(t, RomTiming) else TIMINGS[t]


def block_pulses(block, t=DEFAULT, pilot=None):
    """A standard block (flag, data, check, as in a .tap) at this timing."""
    t = timing(t)
    n = t.pilot_count(block[0]) if pilot is None else pilot
    out = [t.pilot] * n + [t.sync1, t.sync2]
    z, o = t.zero, t.one
    for b in block:
        for i in range(7, -1, -1):
            p = o if b >> i & 1 else z
            out += (p, p)
    return out


def tap_block(payload, flag=0xff):
    blk = bytes([flag]) + bytes(payload)
    c = 0
    for b in blk:
        c ^= b
    return blk + bytes([c])


# ---------------------------------------------------------------- on the core

def rom_load(signal, payload, flag=0xff, machine='48k', phase=0):
    """LD-BYTES from the 48K ROM on the core: True if it returned with carry
    and the payload in memory."""
    edges, first, end = signal
    cpu = Z80(port_in=harness.Ear(edges, first), machine=machine)
    cpu.frame_offset = phase
    cpu.mem[0:16384] = ROM48.read_bytes()
    n = len(payload)
    cpu.ix, cpu.d, cpu.e, cpu.a, cpu.f = 0x8000, n >> 8, n & 255, flag, 1
    cpu.sp = 0xff00 - 2
    cpu.mem[0xff00 - 2], cpu.mem[0xff00 - 1] = 0xf0, 0xff
    cpu.pc = LD_BYTES
    stop = cpu.run(frozenset({0xfff0}), int(end) + 3_546_900)
    return stop is not None and bool(cpu.f & 1) and bytes(cpu.mem[0x8000:0x8000 + n]) == bytes(payload)


SETTLE = 64                       # pilot halves rendered before the sync, for the channel to settle


def margin(t, payload, signal_for, machine, phase, lo=0.6):
    """The least scale s of the data halves at which the block still loads,
    by bisection to 0.5%; signal_for(s) gives the signal. 1.0 if it does not
    load as it is (then the margin is negative: reported as a failure)."""
    if not rom_load(signal_for(1.0), payload, machine=machine, phase=phase):
        return None
    good, bad = 1.0, lo
    if rom_load(signal_for(lo), payload, machine=machine, phase=phase):
        return lo
    while good - bad > 0.005:
        mid = (good + bad) / 2
        if rom_load(signal_for(mid), payload, machine=machine, phase=phase):
            good = mid
        else:
            bad = mid
    return good


def scaled_pulses(t, block, s, pilot):
    t = timing(t)
    out = block_pulses(block, t, pilot=pilot)
    d0 = pilot + 2
    return out[:d0] + [p * s for p in out[d0:]]


class Channel:
    """One rendering of a short block through the player; signals for the
    whole block at any data scale, with the rendering's error on each edge."""

    def __init__(self, t, block, player, pilot_s=DATA_PILOT_S):
        self.t, self.block, self.player = timing(t), block, player
        self.pilot = _halves(pilot_s, self.t.pilot)
        if player is None:
            self.err = None
            return
        short = block_pulses(block, self.t, pilot=SETTLE) + [self.t.pilot] * 4
        r = digital.Rendering(short, player, lead=0.02, tail=0.02)
        sig = r.signal(player)
        nom = r.nominal(player)
        got = eye.match(sig[0], nom, window=300)
        self.first = sig[1]
        self.err = [None if g is None else g - n for g, n in zip(got, nom)]
        self.lost = sum(e is None for e in self.err[SETTLE // 2:])
        self.extra = len(sig[0]) - sum(e is not None for e in self.err)
        d0 = SETTLE + 2
        errs = [self.err[i + 1] - self.err[i] for i in range(d0, len(nom) - 5)
                if self.err[i] is not None and self.err[i + 1] is not None]
        self.half_err = (min(errs), max(errs)) if errs else (0, 0)

    def signal(self, s=1.0):
        p = self.player
        clock = (p.clock * (1 + p.clock_error)) if p else MACHINES['48k']
        pulses = scaled_pulses(self.t, self.block, s, self.pilot) + [self.t.pilot] * 4
        edges, first, end = digital.ideal(pulses, clock=clock, lead=0.05)
        if self.err is None:
            return edges, first, end
        # the rendered edges are the last len(err) of the full block's
        off = len(edges) - len(self.err)
        out = list(edges[:off])
        for e, x in zip(edges[off:], self.err):
            if x is not None:
                out.append(e + x)
        out.sort()
        return out, first, end


def measure(job):
    """(timing, rate, axis, value, machine, seed) -> a result row."""
    tname, rate, axis, value, pt, machine, seed, nbytes = job
    t = timing(tname)
    rng = random.Random(seed * 7919 + 17)
    payload = bytes(rng.randrange(256) for _ in range(nbytes))
    block = tap_block(payload)
    player = None
    if rate:
        player = digital.Player(rate=rate, clock=MACHINES[machine], **pt)
    ch = Channel(t, block, player)
    phase = rng.randrange(70908)
    s = margin(t, payload, ch.signal, machine, phase)
    return dict(timing=tname, rate=rate, axis=axis, value=value, machine=machine, seed=seed,
                ok=s is not None, margin=None if s is None else round((1 - s) * 100, 1),
                lost=getattr(ch, 'lost', 0), half_err=getattr(ch, 'half_err', (0, 0)))


# The player points: dig/sweep.py's, so the ROM stage meets what A1 met.
BASE = dict(out_highpass_hz=5.0, in_highpass_hz=50.0, in_lowpass_hz=0.0, level=1.0, offset=0.0,
            hysteresis=0.0, clock_error=0.0)
AXES = [
    ('offset', [0.1, 0.2, 0.3, 0.5]),
    ('hysteresis', [0.2, 0.4]),
    ('level', [0.25, 2.0]),
    ('in_highpass_hz', [0.0, 100.0, 400.0]),
    ('in_lowpass_hz', [15000.0, 7000.0]),
    ('clock_error', [-0.01, 0.01]),
]
CORNERS = {
    'middling': dict(offset=0.2, hysteresis=0.1, in_highpass_hz=50.0, in_lowpass_hz=20000.0),
    'harsh': dict(offset=0.3, hysteresis=0.2, in_highpass_hz=100.0, in_lowpass_hz=15000.0),
}


def points():
    out = [('base', '', dict(BASE))]
    for k, vals in AXES:
        for v in vals:
            p = dict(BASE)
            if k == 'level':
                p.update(offset=0.1, hysteresis=0.1)
            p[k] = v
            out.append((k, v, p))
    for name, c in CORNERS.items():
        out.append(('corner', name, dict(BASE, **c)))
    return out


def run_jobs(jobs):
    with ProcessPoolExecutor() as pool:
        return list(pool.map(measure, jobs, chunksize=1))


def table(rows, names):
    pts = [('ideal', '')] + [(a, v) for a, v, _ in points()]
    combos = [(n, r) for n in names for r in sorted({r['rate'] for r in rows if r['rate']})]
    head = ['timing', 'kHz'] + [('TZX' if a == 'ideal' else a if a == 'base' else f'{a} {v}') for a, v in pts]
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for n, rate in combos:
        cells = [n, f'{rate / 1000:g}']
        for a, v in pts:
            rs = [r for r in rows if r['timing'] == n and r['axis'] == a and r['value'] == v
                  and (r['rate'] == rate or a == 'ideal')]
            if not rs:
                cells.append('')
                continue
            fails = sum(not r['ok'] for r in rs)
            cells.append(f'**{fails}/{len(rs)} fail**' if fails else f'{min(r["margin"] for r in rs):.1f}%')
        lines.append('| ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--sweep', action='store_true', help='through the player model too')
    ap.add_argument('--timings', default=','.join(TIMINGS))
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--bytes', type=int, default=128)
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    names = a.timings.split(',')
    jobs = [(n, None, 'ideal', '', {}, m, s, a.bytes) for n in names for m in MACHINES for s in range(a.seeds)]
    if a.sweep:
        for n in names:
            for rate in (44100, 48000):
                for axis, value, pt in points():
                    for m in MACHINES:
                        for s in range(a.seeds):
                            jobs.append((n, rate, axis, value, pt, m, s, a.bytes))
    rows = run_jobs(jobs)
    if a.json:
        Path(a.json).write_text(json.dumps(rows))
    print('| timing | zero | one | pilot s | byte, 4 ones | vs standard | ideal margin, worst |')
    print('|---|---|---|---|---|---|---|')
    std = TIMINGS['standard'].byte_t()
    for n in names:
        t = timing(n)
        rs = [r for r in rows if r['timing'] == n and r['axis'] == 'ideal']
        worst = 'fail' if not all(r['ok'] for r in rs) else f'{min(r["margin"] for r in rs):.1f}%'
        print(f'| {n} | {t.zero} | {t.one} | {t.data_pilot * t.pilot / CLOCK:.2f} | {t.byte_t()} T '
              f'| {t.byte_t() / std - 1:+.0%} | {worst} |')
    if a.sweep:
        print()
        print(table(rows, names))


if __name__ == '__main__':
    main()
