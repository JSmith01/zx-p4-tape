"""Experiment: NRZ line codes (4B5B in NRZI, 8b/10b in NRZ) against P4 on the
simulated decks.

A reader on Reddit suggested that a run-length-limited NRZ code, as in
100BASE-X, could carry more bits for the same tape bandwidth than P4's four
period lengths. On paper it does: with a cell of c T, both codes spend 1.25
cells a bit, and their shortest pulse is one cell. At c = 570 (P4's shortest
half, the same treble demand) that is 712.5 T a bit against P4's 998 T; at
c = 798 it matches P4's speed with 40% wider pulses and a 399 T margin.

The catch, argued in docs/format.md 3.1 and 4.3, is that an NRZ code is read
one edge-to-edge interval at a time, so it loses P4's cancellation of the
comparator offset, and 4B5B is not DC-free, so AC coupling moves the
baseline. This script measures that instead of arguing it.

Nothing here runs on the Z80. Every format is read by a Python model of a
loader that works like p4fast.asm: a 38 T sampling loop, a debounce after
every edge, lock on 16 pilot halves, calibration on the next 64, sync on two
short halves. The P4 model is checked against the Z80 sweep (sim/sweep.py)
so the NRZ numbers have a baseline from the same model.

    python3 sim/linecode.py [--seeds N] [--deck-seeds N] [--json FILE]
    python3 sim/linecode.py --residue
"""

import argparse
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
import json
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

# ---------------------------------------------------------------- the codes

FOUR_B5B = ['11110', '01001', '10100', '10101', '01010', '01011', '01110', '01111',
            '10010', '10011', '10110', '10111', '11010', '11011', '11100', '11101']
FOUR_B5B_INV = {c: i for i, c in enumerate(FOUR_B5B)}

# 8b/10b, IBM's code as in Fibre Channel and 1000BASE-X: the RD- column; for
# RD+ an unbalanced sub-block is complemented (and D.07's 111000 too).
SIX = ['100111', '011101', '101101', '110001', '110101', '101001', '011001', '111000',
       '111001', '100101', '010101', '110100', '001101', '101100', '011100', '010111',
       '011011', '100011', '010011', '110010', '001011', '101010', '011010', '111010',
       '110011', '100110', '010110', '110110', '001110', '101110', '011110', '101011']
FOUR = ['1011', '1001', '0101', '1100', '1101', '1010', '0110', '1110']
A7 = '0111'


def _flip(s):
    return s.translate(str.maketrans('01', '10'))


def _disparity(s):
    return 2 * s.count('1') - len(s)


def enc8b10b(data):
    rd = -1
    out = []
    for b in data:
        x, y = b & 31, b >> 5
        six = SIX[x]
        if rd > 0 and (_disparity(six) or x == 7):
            six = _flip(six)
        if _disparity(six):
            rd = -rd
        if y == 7 and ((rd < 0 and x in (17, 18, 20)) or (rd > 0 and x in (11, 13, 14))):
            four = A7
        else:
            four = FOUR[y]
        if rd > 0 and (_disparity(four) or y in (3,)):
            four = _flip(four)
        if _disparity(four):
            rd = -rd
        out.append(six + four)
    return ''.join(out)


DEC8B10B = {}
for _b in range(256):
    for _rd in (-1, 1):
        # encode one byte from a given running disparity
        _x, _y = _b & 31, _b >> 5
        _six = SIX[_x]
        _r = _rd
        if _r > 0 and (_disparity(_six) or _x == 7):
            _six = _flip(_six)
        if _disparity(_six):
            _r = -_r
        if _y == 7 and ((_r < 0 and _x in (17, 18, 20)) or (_r > 0 and _x in (11, 13, 14))):
            _four = A7
        else:
            _four = FOUR[_y]
        if _r > 0 and (_disparity(_four) or _y == 3):
            _four = _flip(_four)
        DEC8B10B[_six + _four] = _b


def bits_4b5b(data):
    return ''.join(FOUR_B5B[b >> 4] + FOUR_B5B[b & 15] for b in data)


def unbits_4b5b(bits):
    out = bytearray()
    for i in range(0, len(bits), 10):
        hi, lo = FOUR_B5B_INV.get(bits[i:i + 5]), FOUR_B5B_INV.get(bits[i + 5:i + 10])
        if hi is None or lo is None:
            return None
        out.append(hi << 4 | lo)
    return bytes(out)


def unbits_8b10b(bits):
    out = bytearray()
    for i in range(0, len(bits), 10):
        b = DEC8B10B.get(bits[i:i + 10])
        if b is None:
            return None
        out.append(b)
    return bytes(out)


def runs_nrz(bits):
    """Half lengths in cells for NRZ: a leading 1 (dropped by the reader)
    makes the first run's level known relative to the sync."""
    bits = '1' + bits
    out, n = [], 1
    for a, b in zip(bits, bits[1:]):
        if a == b:
            n += 1
        else:
            out.append(n)
            n = 1
    out.append(n)
    return out


def runs_nrzi(bits):
    """Half lengths in cells for NRZI: a 1 is an edge at the end of its cell."""
    if bits[-1] == '0':
        bits += '1'
    out, n = [], 0
    for b in bits:
        n += 1
        if b == '1':
            out.append(n)
            n = 0
    return out


class Format:
    def __init__(self, name, kind, cell, code=None):
        self.name, self.kind, self.cell, self.code = name, kind, cell, code
        self.pilot_half = 4 * (570 if kind == 'p4' else cell)
        self.max_run = {'4b5b': 4, '8b10b': 5}.get(code)

    def chunk_halves(self, frame):
        if self.kind == 'p4':
            out = [570, 570]
            for b in frame:
                out += p4format.byte_pulses(b, p4format.DEFAULT_PROFILE)
            return out
        if self.code == '4b5b':
            runs = runs_nrzi(bits_4b5b(frame))
        else:
            runs = runs_nrz(enc8b10b(frame))
        return [self.cell, self.cell] + [r * self.cell for r in runs]

    def pulses(self, data, roles=None):
        """Every half of a block; `roles`, a list, gets 'p' (pilot), 's'
        (sync) or 'd' (data) for each."""
        out = []
        for k, (index, body) in enumerate(p4format.chunks(data, GROUP)):
            pilot = [self.pilot_half] * (p4format.LEAD_PILOT if k == 0 else p4format.CHUNK_PILOT)
            rest = self.chunk_halves(p4format.frame(BLOCK_ID, index, body))
            out += pilot + rest
            if roles is not None:
                roles += 'p' * len(pilot) + 'ss' + 'd' * (len(rest) - 2)
        return out


FORMATS = [
    Format('P4 570', 'p4', 570),
    Format('4B5B NRZI c570', 'nrz', 570, '4b5b'),
    Format('4B5B NRZI c798', 'nrz', 798, '4b5b'),
    Format('8b10b NRZ c570', 'nrz', 570, '8b10b'),
    Format('8b10b NRZ c798', 'nrz', 798, '8b10b'),
]

# ------------------------------------------------------------ the reader


class Edges:
    """What a 38 T sampling loop with a debounce after each edge sees."""

    def __init__(self, signal, debounce):
        self.edges, first, self.end = signal
        self.first = 1 if first else 0
        self.db = -(-debounce // LOOP) * LOOP
        self.t = 0.0
        self.level = self.first

    def level_at(self, s):
        return self.first ^ (bisect_right(self.edges, s) & 1)

    def next(self, timeout):
        """Time of the next detected edge, or None after `timeout` T."""
        s = self.t + self.db
        limit = self.t + timeout
        edges = self.edges
        while s <= limit:
            if self.level_at(s) != self.level:
                before = self.level
                self.t, self.level = s, before ^ 1
                return s, before
            j = bisect_right(edges, s)
            if j >= len(edges):
                self.t = self.end
                return None
            s += -(-(edges[j] - s) // LOOP) * LOOP
        self.t = limit
        return None


def find_pilot(ed, fmt):
    """Lock, calibrate, sync. Returns (mean pilot half, bias by level, t)."""
    nominal = fmt.pilot_half
    lo, timeout = 0.72 * nominal, 1.87 * nominal
    while True:
        last = ed.t
        run, sums, counts = 0, [0.0, 0.0], [0, 0]
        while True:
            r = ed.next(timeout)
            if r is None:
                if ed.t >= ed.end:
                    return None
                last, run = ed.t, 0
                continue
            t, lvl = r
            h, last = t - last, t
            if h < lo:
                run, sums, counts = 0, [0.0, 0.0], [0, 0]
                continue
            run += 1
            if run > 16:
                sums[lvl] += h
                counts[lvl] += 1
            if run == 16 + 64:
                break
        p = sum(sums) / 64
        bias = [sums[k] / counts[k] - p for k in (0, 1)]
        short = 0.625 * p
        while True:
            r = ed.next(timeout)
            if r is None:
                break
            t, _ = r
            h, last = t - last, t
            if h >= short:
                continue
            r = ed.next(timeout)
            if r is None:
                break
            t, _ = r
            h, last = t - last, t
            if h < short:
                return p, bias, t
        # timeout while waiting for the sync: hunt again


def read_p4(ed, p, track):
    thr = [p * f for f in (0.625, 0.875, 1.125)]
    centre = [p * (0.5 + 0.25 * k) for k in range(4)]
    timeout = 1.68 * 1.25 * p
    off = 0.0
    out = bytearray()
    t0 = ed.t
    acc = 0
    for i in range(FRAME_BYTES * 4):
        a = ed.next(timeout)
        b = a and ed.next(timeout)
        if not b:
            return None
        m = b[0] - t0 - (off / 8 if track else 0)
        t0 = b[0]
        k = (m >= thr[0]) + (m >= thr[1]) + (m >= thr[2])
        off += m - centre[k]
        acc = acc << 2 | k
        if i & 3 == 3:
            out.append(acc)
            acc = 0
    return bytes(out)


def read_nrz(ed, fmt, p, bias, mode):
    """mode 0: cell from the pilot; 1: plus a bias per level from the pilot;
    2: plus decision-directed tracking of that bias, as P4 tracks wow."""
    c = p / 4
    need = FRAME_BYTES * 10
    timeout = (fmt.max_run + 0.5) * c + 2 * LOOP
    off = [0.0, 0.0]
    b0 = bias if mode else [0.0, 0.0]
    t0 = ed.t
    pieces, have = [], 0
    level = '1'
    first = True
    while have < need + (1 if fmt.code == '8b10b' else 0):
        r = ed.next(timeout)
        if r is None:
            return None
        t, lvl = r
        m = t - t0 - b0[lvl] - (off[lvl] / 8 if mode == 2 else 0)
        t0 = t
        n = int(m / c + 0.5)
        if not 1 <= n <= fmt.max_run + (1 if first and fmt.code == '8b10b' else 0):
            return None
        off[lvl] += m - n * c
        if fmt.code == '4b5b':
            pieces.append('0' * (n - 1) + '1')
        else:
            pieces.append(level * n)
            level = '0' if level == '1' else '1'
        have += n
        first = False
    s = ''.join(pieces)
    if fmt.code == '4b5b':
        return unbits_4b5b(s[:need])
    return unbits_8b10b(s[1:need + 1])


DECODERS = {
    'p4': [('untracked', False), ('tracked', True)],
    'nrz': [('pilot cell', 0), ('+ bias by level', 1), ('+ tracked bias', 2)],
}


def load(signal, fmt, mode, layout):
    """Good chunk indexes from one pass over the tape."""
    db = 0.42 * (570 if fmt.kind == 'p4' else fmt.cell)
    ed = Edges(signal, db)
    good = set()
    while True:
        r = find_pilot(ed, fmt)
        if r is None:
            return good
        p, bias, _ = r
        frame = read_p4(ed, p, mode) if fmt.kind == 'p4' else read_nrz(ed, fmt, p, bias, mode)
        if frame is None or len(frame) != FRAME_BYTES:
            continue
        idx = frame[1]
        if (frame[0] == BLOCK_ID and frame[2] == idx ^ 0xff and idx in layout
                and p4format.crc16(frame[:2] + frame[3:259]) == int.from_bytes(frame[259:], 'big')):
            good.add(idx)


def whole(good, n):
    """Can 8+1 parity rebuild the block from these chunks?"""
    for g in range(0, n, GROUP):
        group = set(range(g, min(g + GROUP, n)))
        missing = group - good
        if len(missing) > 1 or (missing and 0x80 + g // GROUP not in good):
            return False
    return True


# ------------------------------------------------------------- the sweep

POINTS = [('speed', 0.3), ('speed', -0.3), ('wow', 0.08), ('jitter_us', 10), ('jitter_us', 15),
          ('jitter_us', 20), ('lowpass_hz', 2000), ('lowpass_hz', 1500), ('azimuth_us', 250),
          ('offset', 0.5), ('offset', 0.9), ('hum', 0.3), ('highpass_hz', 300), ('highpass_hz', 800),
          ('snr_db', 14), ('dropouts_per_s', 10)]


def trial(job):
    fi, label, deck, seed = job
    fmt = FORMATS[fi]
    payload = random.Random(seed * 7919 + 1).randbytes(LENGTH)
    pulses = fmt.pulses(payload)
    layout = set(p4format.layout(LENGTH, GROUP))
    n = p4format.chunk_count(LENGTH)
    s1 = channel.play(pulses, deck, seed=seed)
    s2 = channel.play(pulses, deck, seed=seed + 50_000)
    out = []
    for name, mode in DECODERS[fmt.kind]:
        g1 = load(s1, fmt, mode, layout)
        g2 = g1 | load(s2, fmt, mode, layout)
        out.append((fmt.name, name, label, len(g1), len(layout), whole(g1, n), whole(g2, n)))
    return out


def self_test():
    rng = random.Random(1)
    data = rng.randbytes(4000)
    bits = enc8b10b(data)
    assert unbits_8b10b(bits) == data
    assert max(runs_nrz(bits)) <= 5, max(runs_nrz(bits))
    rd = 0
    for i in range(0, len(bits), 10):
        rd += _disparity(bits[i:i + 10])
        assert abs(rd) <= 2
    b4 = bits_4b5b(data)
    assert unbits_4b5b(b4) == data
    assert max(runs_nrzi(b4)) <= 4
    layout = set(p4format.layout(LENGTH, GROUP))
    payload = rng.randbytes(LENGTH)
    for fmt in FORMATS:
        for name, mode in DECODERS[fmt.kind]:
            for clock in (channel.CLOCK_48, channel.CLOCK_128):
                good = load(channel.ideal(fmt.pulses(payload), clock), fmt, mode, layout)
                assert good == layout, (fmt.name, name, clock, sorted(layout - good))


def residue():
    """Timing error per decision on the worn and bad decks with the random
    faults (hiss, jitter, dropouts, wow, flutter, hum) turned off: what the
    low-pass, azimuth, AC coupling and comparator offset do on their own.
    P4 decides on full periods; an NRZ code on halves, here after removing
    the bias per level that the last 64 halves of the lead pilot show."""
    payload = random.Random(5).randbytes(LENGTH)
    print('| deck | format | bias by level, T | pilot predicts, T | residue rms, T | '
          'worst, T | margin, T | worst / margin |')
    print('|---|---|---|---|---|---|---|---|')
    for dname in ('worn', 'bad'):
        deck = DECKS[dname].but(snr_db=200, dropouts_per_s=0, jitter_us=0, wow=0, flutter=0, hum=0)
        scale = deck.clock / p4format.CLOCK / (1 + deck.speed)
        for fmt in FORMATS:
            roles = []
            pulses = fmt.pulses(payload, roles)
            edges, first, _ = channel.play(pulses, deck, seed=1)
            edges = edges[:len(pulses)]             # the tail's decay can add one
            # meas[i] is pulses[i + 1] as timed on the replayed tape
            meas = [b - a for a, b in zip(edges, edges[1:])]
            nom = [p * scale for p in pulses[1:]]
            data = [i for i in range(len(meas)) if roles[i + 1] == 'd']
            if fmt.kind == 'p4':
                errs, run = [], []
                for i in range(len(meas)):
                    if roles[i + 1] != 'd':
                        run = []
                        continue
                    run.append(i)
                    if len(run) % 2 == 0:
                        errs.append(meas[i - 1] + meas[i] - nom[i - 1] - nom[i])
                bias = pred = '-'
            else:
                def lvl(i):
                    return (i + (0 if first else 1)) & 1
                lead = [i for i in range(len(meas)) if roles[i + 1] == 'p'][:p4format.LEAD_PILOT - 1]
                pil = {0: [], 1: []}
                for i in lead[-64:]:
                    pil[lvl(i)].append(meas[i] - nom[i])
                pb = {k: sum(v) / len(v) for k, v in pil.items()}
                by = {0: [], 1: []}
                for i in data:
                    by[lvl(i)].append(meas[i] - nom[i])
                errs = [e - pb[k] for k in (0, 1) for e in by[k]]
                bias = f'{sum(by[0]) / len(by[0]):+.0f} / {sum(by[1]) / len(by[1]):+.0f}'
                pred = f'{pb[0]:+.0f} / {pb[1]:+.0f}'
            mean = sum(errs) / len(errs)
            rms = (sum((e - mean) ** 2 for e in errs) / len(errs)) ** 0.5
            worst = max(abs(e) for e in errs)
            margin = 285 if fmt.kind == 'p4' else fmt.cell / 2
            print(f'| {dname} | {fmt.name} | {bias} | {pred} | {rms:.0f} | {worst:.0f} | '
                  f'{margin:.0f} | {worst / margin:.2f} |')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, default=6)
    ap.add_argument('--deck-seeds', type=int, default=24)
    ap.add_argument('--json')
    ap.add_argument('--residue', action='store_true', help='only the deterministic timing error')
    a = ap.parse_args()
    self_test()
    if a.residue:
        residue()
        return
    payload = random.Random(0).randbytes(LENGTH)
    print('| format | 2 KB block with 8+1, tape s | raw T a bit | shortest half, T |')
    print('|---|---|---|---|')
    for f in FORMATS:
        frame_halves = f.chunk_halves(p4format.frame(0, 0, payload[:256]))[2:]
        per_bit = sum(frame_halves) / (FRAME_BYTES * 8)
        print(f'| {f.name} | {p4format.duration(f.pulses(payload)):.2f} | {per_bit:.0f} | '
              f'{570 if f.kind == "p4" else f.cell} |')
    print()
    jobs = []
    for fi in range(len(FORMATS)):
        for fault, value in POINTS:
            jobs += [(fi, f'{fault}={value}', GOOD.but(**{fault: value}), s) for s in range(a.seeds)]
        for deck in DECKS:
            jobs += [(fi, f'deck={deck}', DECKS[deck], 1000 + s) for s in range(a.deck_seeds)]
    with ProcessPoolExecutor() as pool:
        results = [r for rs in pool.map(trial, jobs, chunksize=1) for r in rs]
    if a.json:
        Path(a.json).write_text(json.dumps(results))
    report(results)


def report(results):
    cols = list(dict.fromkeys((f, d) for f, d, *_ in results))
    cells = {}
    for f, d, label, good, total, ok1, ok2 in results:
        c = cells.setdefault((label, f, d), [0, 0, 0, 0, 0])
        c[0] += ok1
        c[1] += ok2
        c[2] += 1
        c[3] += total - good
        c[4] += total
    labels = list(dict.fromkeys(label for _, _, label, *_ in results))
    for f in dict.fromkeys(f for f, _ in cols):
        ds = [d for g, d in cols if g == f]
        print(f'### {f}\n')
        print('| fault | ' + ' | '.join(ds) + ' |')
        print('|---|' + '---|' * len(ds))
        for label in labels:
            row = []
            for d in ds:
                ok1, ok2, n, bad, total = cells[label, f, d]
                row.append(f'{ok1}/{n}' + (f' ({ok2})' if ok2 != ok1 else '')
                           + f', {100 * bad / total:.0f}%')
            print(f'| {label} | ' + ' | '.join(row) + ' |')
        print()


if __name__ == '__main__':
    main()
