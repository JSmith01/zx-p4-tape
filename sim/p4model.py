"""Experiment: two loader ideas for P4, tried on a Python model of the loader
against the simulated decks.

1. CRC-aided repair (from Chase decoding and CRC-aided list decoding as in
   5G NR). A misread P4 symbol keeps its place: nothing after it shifts. So
   when a chunk's CRC fails, try the least certain symbols (those that came
   nearest a threshold) at the value across that threshold, singly and in
   pairs, likeliest first, at most 64 CRC checks, and let the CRC pick. No
   change to the format. Two ways to choose the symbols: the 12 nearest a
   threshold (top 12), or what a Z80 can note cheaply while loading, the
   first 16 that came within REPAIR_NEAR T of one (Z80 rule).

2. A sturdier sync.
   flywheel  (loader only; from MPEG-TS and telemetry sync, which confirm a
             sync and keep their timing when it fails) If symbols right after
             a sync are as long as pilot, the sync was a hiss glitch in the
             pilot: look for the sync again with the calibration in hand,
             instead of locking from scratch.
   sync 855  (format change) Sync halves of 855 T instead of 570, which sag
             affects less right after the pilot. The loader's rule (two halves
             under 5/8 of the pilot half, 1425 T) is unchanged; 855 keeps
             570 T from it.

The model loader samples with a 38 T loop, debounces after each edge, locks
on 16 pilot halves, calibrates on 64, syncs on two short halves and times
each symbol as a full period with wow tracking, like p4fast.asm. The same
model reproduced the Z80 sweep (sim/sweep.py) row for row in the NRZ
experiment (branch experiment/nrz-4b5b, docs/experiments/nrz-line-codes.md).

    python3 sim/p4model.py [--seeds N] [--deck-seeds N]
"""

import argparse
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
from channel import GOOD, DECKS                         # noqa: E402
import p4format                                         # noqa: E402

LOOP = 38                       # T per pass of the sampling loop
LENGTH = 2048
GROUP = 8
BLOCK_ID = 0x42
FRAME_BYTES = 261
PILOT = 2280                    # nominal pilot half, profile 570
CENTRES = [0.5, 0.75, 1.0, 1.25]  # symbol periods, in pilot halves
THRESHOLDS = [0.625, 0.875, 1.125]

REPAIR_KEEP = 12                # least certain symbols the loader remembers
REPAIR_NEAR = 57                # the Z80 rule: remember symbols this near a threshold (T),
                                # about 1.5 passes of the 38 T loop
REPAIR_LIST = 16                # ... the first this many of them, in tape order
REPAIR_TRIES = 64               # CRC checks a chunk may spend


def pulses(data, sync_half=570):
    """A block as p4format writes it, with the sync halves given."""
    out = []
    prof = p4format.DEFAULT_PROFILE
    for k, (index, body) in enumerate(p4format.chunks(data, GROUP)):
        out += [prof.pilot_half] * (p4format.LEAD_PILOT if k == 0 else p4format.CHUNK_PILOT)
        out += [sync_half, sync_half]
        for b in p4format.frame(BLOCK_ID, index, body):
            out += p4format.byte_pulses(b, prof)
    return out


class Det:
    """Edges as a 38 T sampling loop with a debounce sees them, kept in a
    history so the reader can go back over the last few."""

    def __init__(self, signal, debounce=0.42 * 570):
        self.edges, first, self.end = signal
        self.first = 1 if first else 0
        self.db = -(-debounce // LOOP) * LOOP
        self.t = 0.0
        self.level = self.first
        self.hist = []              # detection times
        self.pos = 0                # next history entry to hand out

    def _detect(self, timeout):
        s = self.t + self.db
        limit = self.t + timeout
        edges = self.edges
        while s <= limit:
            if self.first ^ (bisect_right(edges, s) & 1) != self.level:
                self.t, self.level = s, self.level ^ 1
                return s
            j = bisect_right(edges, s)
            if j >= len(edges):
                self.t = self.end
                return None
            s += -(-(edges[j] - s) // LOOP) * LOOP
        self.t = limit
        return None

    def next(self, timeout):
        """The next edge time (from history if the reader went back)."""
        if self.pos < len(self.hist):
            self.pos += 1
            return self.hist[self.pos - 1]
        t = self._detect(timeout)
        if t is None:
            self.hist.append(None)          # a timeout breaks any run of halves
            self.pos = len(self.hist)
            return None
        self.hist.append(t)
        self.pos = len(self.hist)
        return t

    def last(self):
        """Time of the most recent edge handed out."""
        for k in range(self.pos - 1, -1, -1):
            if self.hist[k] is not None:
                return self.hist[k]
        return 0.0


def lock(det):
    """Lock and calibrate on the pilot: the mean pilot half, or None."""
    lo, timeout = 0.72 * PILOT, 1.87 * PILOT
    while True:
        last = det.last()
        run, total = 0, 0.0
        while True:
            t = det.next(timeout)
            if t is None:
                if det.t >= det.end:
                    return None
                last, run, total = det.t, 0, 0.0
                continue
            h, last = t - last, t
            if h < lo:
                run, total = 0, 0.0
                continue
            run += 1
            if run > 16:
                total += h
            if run == 16 + 64:
                return total / 64


def find_sync(det, p):
    """After calibration: the history index of the edge that ends the sync,
    or None when the pilot times out."""
    short, timeout = 0.625 * p, 1.87 * PILOT
    last = det.last()
    while True:
        t = det.next(timeout)
        if t is None:
            return None
        h, last = t - last, t
        if h >= short:
            continue
        t = det.next(timeout)
        if t is None:
            return None
        h, last = t - last, t
        if h < short:
            return det.pos - 1


def read_frame(det, origin, p, track=True):
    """Read the frame's symbols from the edge at history index `origin`.
    Returns (bytes, soft) where soft lists, for every symbol, how far it
    came from the nearest threshold (T at nominal speed) and the value
    across it; or None if the signal stops."""
    det.pos = origin + 1
    thr = [p * f for f in THRESHOLDS]
    centre = [p * f for f in CENTRES]
    timeout = 1.68 * 1.25 * p
    off = 0.0
    t0 = det.hist[origin]
    out, soft, acc = bytearray(), [], 0
    for i in range(FRAME_BYTES * 4):
        a = det.next(timeout)
        b = a is not None and det.next(timeout)
        if not b:
            return None
        m = b - t0 - (off / 8 if track else 0)
        t0 = b
        k = (m >= thr[0]) + (m >= thr[1]) + (m >= thr[2])
        off += m - centre[k]
        dist, j = min((abs(m - x), j) for j, x in enumerate(thr))
        soft.append((dist / p * PILOT, j if k == j + 1 else j + 1))
        acc = acc << 2 | k
        if i & 3 == 3:
            out.append(acc)
            acc = 0
    return bytes(out), soft


def header_ok(frame, layout):
    return frame[0] == BLOCK_ID and frame[2] == frame[1] ^ 0xff and frame[1] in layout


def frame_ok(frame, layout):
    return (header_ok(frame, layout)
            and p4format.crc16(frame[:2] + frame[3:259]) == int.from_bytes(frame[259:], 'big'))


def with_symbol(frame, i, v):
    f = bytearray(frame)
    shift = 6 - 2 * (i & 3)
    f[i >> 2] = f[i >> 2] & ~(3 << shift) | v << shift
    return f


def repair(frame, soft, layout, near=None):
    """Try the least certain symbols across their thresholds, singly and in
    pairs, likeliest (smallest total distance) first. With `near`, the
    symbols are those a Z80 could cheaply note while loading: the first
    REPAIR_LIST that came within `near` T of a threshold, sorted afterwards."""
    if near:
        worst = sorted([i for i in range(len(soft)) if soft[i][0] < near][:REPAIR_LIST],
                       key=lambda i: soft[i][0])
    else:
        worst = sorted(range(len(soft)), key=lambda i: soft[i][0])[:REPAIR_KEEP]
    tries = [(soft[i][0], (i,)) for i in worst]
    tries += [(soft[i][0] + soft[j][0], (i, j)) for a, i in enumerate(worst) for j in worst[a + 1:]]
    tries.sort()
    for n, (_, idx) in enumerate(tries[:REPAIR_TRIES], 1):
        f = frame
        for i in idx:
            f = with_symbol(f, i, soft[i][1])
        if frame_ok(f, layout):
            return bytes(f), n
    return None, min(len(tries), REPAIR_TRIES)


def load(signal, opts, layout, truth=None):
    """One pass: good chunk indexes and counters of what each idea did."""
    det = Det(signal)
    good = set()
    stats = dict(repaired=0, wrong=0, flywheel=0)
    while True:
        p = lock(det)
        if p is None:
            return good, stats
        frame = None
        for attempt in range(4):
            origin = find_sync(det, p)
            if origin is None:
                break
            r = read_frame(det, origin, p)
            if r is None:
                break
            frame, soft = r
            # flywheel: a pilot-length period among the first byte's symbols
            # (two pilot halves lie 0.875 of a pilot half past the top
            # threshold; no real symbol lies more than 0.125 from one) means
            # the "sync" was a glitch inside the pilot. Look for the sync
            # again, with the calibration in hand, from where a real loader
            # would notice: the end of that symbol. (The model reads on and
            # goes back to that point.)
            pilotlike = [i for i in range(4) if soft[i][0] > 0.4 * PILOT]
            if 'flywheel' in opts and pilotlike:
                # resume where a real loader would be: just after the first
                # pilot-length symbol among the first byte's four
                det.pos = origin + 1 + 2 * (pilotlike[0] + 1)
                stats['flywheel'] += 1
                frame = None
                continue
            break
        if frame is None:
            continue
        if frame_ok(frame, layout):
            good.add(frame[1])
            continue
        if 'repair' in opts or 'repair-z80' in opts:
            fixed, _ = repair(frame, soft, layout, REPAIR_NEAR if 'repair-z80' in opts else None)
            if fixed is not None:
                stats['repaired'] += 1
                if truth and truth.get(fixed[1]) != fixed:
                    stats['wrong'] += 1
                    continue
                good.add(fixed[1])


def whole(good, n):
    for g in range(0, n, GROUP):
        group = set(range(g, min(g + GROUP, n)))
        missing = group - good
        if len(missing) > 1 or (missing and 0x80 + g // GROUP not in good):
            return False
    return True


FORMATS = {'P4 570': 570, 'P4 570, sync 855': 855}
READERS = [
    ('as now', ()),
    ('+ repair (top 12)', ('repair',)),
    ('+ repair (Z80 rule)', ('repair-z80',)),
    ('+ flywheel', ('flywheel',)),
    ('+ Z80 repair + flywheel', ('repair-z80', 'flywheel')),
]
POINTS = [('speed', 0.3), ('speed', -0.3), ('wow', 0.08), ('jitter_us', 10), ('jitter_us', 12.5),
          ('jitter_us', 15), ('jitter_us', 17.5), ('jitter_us', 20), ('lowpass_hz', 1500),
          ('azimuth_us', 250), ('offset', 0.9), ('hum', 0.3), ('highpass_hz', 800), ('snr_db', 14),
          ('snr_db', 12), ('dropouts_per_s', 10)]


def trial(job):
    fname, label, deck, seed = job
    payload = random.Random(seed * 7919 + 1).randbytes(LENGTH)
    pl = pulses(payload, FORMATS[fname])
    layout = set(p4format.layout(LENGTH, GROUP))
    truth = {i: p4format.frame(BLOCK_ID, i, body) for i, body in p4format.chunks(payload, GROUP)}
    n = p4format.chunk_count(LENGTH)
    s1 = channel.play(pl, deck, seed=seed)
    s2 = channel.play(pl, deck, seed=seed + 50_000)
    out = []
    for name, opts in READERS:
        g1, st1 = load(s1, opts, layout, truth)
        g2, st2 = load(s2, opts, layout, truth)
        out.append((fname, name, label, len(g1), len(layout), whole(g1, n), whole(g1 | g2, n),
                    {k: st1[k] + st2[k] for k in st1}))
    return out


def self_test():
    layout = set(p4format.layout(LENGTH, GROUP))
    payload = random.Random(1).randbytes(LENGTH)
    for fname, sh in FORMATS.items():
        for name, opts in READERS:
            for clock in (channel.CLOCK_48, channel.CLOCK_128):
                good, _ = load(channel.ideal(pulses(payload, sh), clock), opts, layout)
                assert good == layout, (fname, name, clock, sorted(layout - good))
    # a frame with two symbols nudged across their thresholds is repaired
    frame = p4format.frame(BLOCK_ID, 3, payload[:256])
    soft = [(200.0, 0)] * (FRAME_BYTES * 4)
    bad = frame
    for i in (100, 900):
        v = (frame[i >> 2] >> (6 - 2 * (i & 3))) & 3
        w = v ^ 1
        bad = with_symbol(bad, i, w)
        soft[i] = (5.0, v)
    assert repair(bytes(bad), soft, layout)[0] == frame


def report(results):
    cells, stats = {}, {}
    for f, d, label, good, total, ok1, ok2, st in results:
        c = cells.setdefault((label, f, d), [0, 0, 0, 0, 0])
        c[0] += ok1
        c[1] += ok2
        c[2] += 1
        c[3] += total - good
        c[4] += total
        s = stats.setdefault((f, d), {})
        for k, v in st.items():
            s[k] = s.get(k, 0) + v
    labels = list(dict.fromkeys(r[2] for r in results))
    for f in FORMATS:
        print(f'### {f}\n')
        print('| fault | ' + ' | '.join(n for n, _ in READERS) + ' |')
        print('|---|' + '---|' * len(READERS))
        for label in labels:
            row = []
            for d, _ in READERS:
                ok1, ok2, n, bad, total = cells[label, f, d]
                row.append(f'{ok1}/{n}' + (f' ({ok2})' if ok2 != ok1 else '') + f', {100 * bad / total:.0f}%')
            print(f'| {label} | ' + ' | '.join(row) + ' |')
        print()
    print('What each idea did over all tapes (both passes): chunks repaired, of which the CRC let a '
          'wrong one through (counted as lost), flywheel resyncs.\n')
    print('| format | reader | repaired | wrong | flywheel |')
    print('|---|---|---|---|---|')
    for (f, d), s in stats.items():
        print(f'| {f} | {d} | {s["repaired"]} | {s["wrong"]} | {s["flywheel"]} |')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, default=6)
    ap.add_argument('--deck-seeds', type=int, default=24)
    a = ap.parse_args()
    self_test()
    jobs = []
    for f in FORMATS:
        for fault, value in POINTS:
            jobs += [(f, f'{fault}={value}', GOOD.but(**{fault: value}), s) for s in range(a.seeds)]
        for deck in DECKS:
            jobs += [(f, f'deck={deck}', DECKS[deck], 1000 + s) for s in range(a.deck_seeds)]
    with ProcessPoolExecutor() as pool:
        results = [r for rs in pool.map(trial, jobs, chunksize=1) for r in rs]
    report(results)


if __name__ == '__main__':
    main()
