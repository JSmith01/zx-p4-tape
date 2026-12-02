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
    python3 sim/linecode.py --groups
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


# Markers (kind 'nrzm'): the frame is cut into groups of `group` bytes.
# Each group is its 4B5B bits and a closing 1, so it is exactly
# 10 * bytes + 1 cells and ends on an edge. Between groups comes a marker:
#   'long'  one gap of 5 cells, which 4B5B data never makes (its longest is 4);
#   'jk'    the rest of FDDI's J K delimiter (11000 10001, its first 1 being
#           the closing one): gaps of 1, 4 and 4 cells. Data never makes two
#           4-cell gaps in a row, and no gap is longer than the data's own.
MARKERS = {'long': [5], 'jk': [1, 4, 4]}


# The biphase family (kind 'bi'): FM (biphase mark), Manchester (biphase
# level) and MFM, written as half-bit windows of `cell` T, '1' where an edge
# ends the window. The sync's last edge is time 0.
#   fm          an edge at every bit boundary, and one mid-bit for a 1:
#               gaps of 1 and 2 windows, DC-free;
#   manchester  an edge mid-bit always (its direction is the bit), and one
#               at the boundary between equal bits: gaps of 1 and 2, DC-free;
#   mfm         an edge mid-bit for a 1, and at the boundary between two 0s:
#               gaps of 2, 3 and 4 windows, not DC-free.
# Manchester and MFM start from a preamble bit 1 whose mid-bit edge is the
# sync's last edge.


def bits_of(data):
    return ''.join(f'{b:08b}' for b in data)


def windows_bi(code, bits):
    if code == 'fm':
        return ''.join(b + '1' for b in bits)
    b = '1' + bits + '1'            # preamble; the trailing 1 only settles the last boundary
    w = []
    for i in range(len(b) - 1):
        if code == 'mfm':
            w += [b[i], '1' if b[i] == '0' == b[i + 1] else '0']
        else:
            w += ['1', '1' if b[i] == b[i + 1] else '0']
    return ''.join(w)[1:]


def unwindows_bi(code, w, nbits):
    if code == 'fm':
        if '0' in w[1:2 * nbits:2]:
            return None
        bits = w[0:2 * nbits:2]
    elif code == 'mfm':
        bits = w[1:2 * nbits:2]
    else:
        if '0' in w[1:2 * nbits:2]:
            return None
        out, b = [], '1'
        for i in range(nbits):
            if w[2 * i] == '0':
                b = '0' if b == '1' else '1'
            out.append(b)
        bits = ''.join(out)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, 8 * (nbits // 8), 8))


def mark_groups(group, n=FRAME_BYTES):
    return [group] * (n // group) + ([n % group] if n % group else [])


class Format:
    def __init__(self, name, kind, cell, code=None, mark=None, group=None):
        self.name, self.kind, self.cell, self.code = name, kind, cell, code
        self.mark, self.group = mark, group
        self.pilot_half = 4 * (570 if kind == 'p4' else cell)
        self.max_run = {'4b5b': 4, '8b10b': 5, 'fm': 2, 'manchester': 2, 'mfm': 4}.get(code)
        self.min_run = 2 if code == 'mfm' else 1
        # the shortest half on tape, which sets the debounce
        self.short = 570 if kind == 'p4' else self.min_run * cell
        if mark:
            self.mark_cells = sum(MARKERS[mark])
            self.span = 10 * group + 1 + self.mark_cells    # cells, group start to group start

    def chunk_halves(self, frame):
        if self.kind == 'p4':
            out = [570, 570]
            for b in frame:
                out += p4format.byte_pulses(b, p4format.DEFAULT_PROFILE)
            return out
        if self.kind == 'nrzm':
            runs, at = [], 0
            sizes = mark_groups(self.group, len(frame))
            for k, size in enumerate(sizes):
                runs += runs_nrzi(bits_4b5b(frame[at:at + size]) + '1')
                at += size
                if k < len(sizes) - 1:
                    runs += MARKERS[self.mark]
            return [self.cell, self.cell] + [r * self.cell for r in runs]
        if self.kind == 'bi':
            runs = runs_nrzi(windows_bi(self.code, bits_of(frame)))
            return [self.short, self.short] + [r * self.cell for r in runs]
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
    Format('4B5B, 5-cell marker /4 bytes, c570', 'nrzm', 570, '4b5b', 'long', 4),
    Format('4B5B, J K marker /4 bytes, c570', 'nrzm', 570, '4b5b', 'jk', 4),
    Format('4B5B, J K marker /8 bytes, c570', 'nrzm', 570, '4b5b', 'jk', 8),
    Format('FM h570', 'bi', 570, 'fm'),
    Format('FM h499', 'bi', 499, 'fm'),
    Format('Manchester h570', 'bi', 570, 'manchester'),
    Format('MFM, shortest 570', 'bi', 285, 'mfm'),
    Format('MFM, shortest 998', 'bi', 499, 'mfm'),
]
FORMAT = {f.name: f for f in FORMATS}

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


def read_bi(ed, fmt, p, bias, mode):
    """FM, Manchester, MFM, one gap at a time. mode 0, 1, 2 as read_nrz;
    mode 3, decision feedback: each gap is read as the period it makes with
    the gap before, less that gap's decided length. The two gaps of a period
    have opposite levels, so the comparator offset cancels as on P4's full
    periods; the speed error doubles, and a tracked offset (as read_p4)
    takes it out. A wrong decision is carried into the next one."""
    c = p / 4
    nbits = FRAME_BYTES * 8
    need = 2 * nbits + (0 if fmt.code == 'fm' else 1)
    timeout = (fmt.max_run + 0.5) * c + 2 * LOOP
    off = [0.0, 0.0]
    offp = 0.0
    b0 = bias if mode else [0.0, 0.0]
    t0 = ed.t
    pieces, have = [], 0
    prev = None
    while have < need:
        r = ed.next(timeout)
        if r is None:
            return None
        t, lvl = r
        raw = t - t0
        t0 = t
        if mode == 3:
            m = (raw - bias[lvl] if prev is None else raw + prev[0] - prev[1] * c) - offp / 8
        else:
            m = raw - b0[lvl] - (off[lvl] / 8 if mode == 2 else 0)
        n = int(m / c + 0.5)
        if not fmt.min_run <= n <= fmt.max_run:
            return None
        if mode == 3:
            offp += m - n * c
        else:
            off[lvl] += m - n * c
        prev = raw, n
        pieces.append('0' * (n - 1) + '1')
        have += n
    return unwindows_bi(fmt.code, ''.join(pieces)[:need], nbits)


def read_nrzm(ed, fmt, p, bias, mode, log=None):
    """4B5B with markers. Returns (frame, flagged group numbers, suspects)
    or None; a suspect is (group, gap readings in cells) for every group the
    reader knows is doubtful: flagged, mended by the length fix, or cut out
    by time.

    mode 'resync': the markers only put the reader back in step; cell from
        the pilot, bias by level, tracked bias (the best plain reader).
    mode 'fix': also, each group is timed between its markers and its gaps
        are rounded with that cell (the group's length is known), and when
        the cells add up to one too many or too few, the gap whose reading
        was nearest the other side is moved by one.
    mode 'fix+track': 'fix' with the bias tracked as well.
    mode 'fix+track+time': also, a marker that has not turned up by the time
        a group and its marker are due (plus 2 cells) is placed by time: the
        group ends at the edge nearest its length, the marker at the edge
        nearest its own end, and the group is a suspect.
    mode '...+repair' reads as '...'; load() then repairs the suspects."""
    c = p / 4
    sizes = mark_groups(fmt.group)
    # long enough to ride through a dropout and pick up the next marker
    timeout = 2 * fmt.span * c
    track = mode == 'resync' or mode.startswith('fix+track')
    fix = mode != 'resync'
    by_time = '+time' in mode
    off = [0.0, 0.0]
    out, flagged, suspects = bytearray(), [], []
    t0 = ed.t
    gi = 0
    pattern = MARKERS[fmt.mark]
    ahead = []

    def gap():
        nonlocal t0
        r = ed.next(timeout)
        if r is None:
            return None
        t, lvl = r
        m = t - t0 - bias[lvl] - (off[lvl] / 8 if track else 0)
        t0 = t
        if track:                       # decision-directed, after every gap, as P4 does
            off[lvl] += m - max(1, int(m / c + 0.5)) * c
        return m, lvl

    def shaped(ms):
        """The marker by its shape alone (used when the count went wrong)."""
        if fmt.mark == 'long':
            return ms[-1][0] >= 4.5 * c
        return (len(ms) >= 3 and ms[-1][0] >= 3.5 * c and ms[-2][0] >= 3.5 * c
                and ms[-3][0] < 1.5 * c)

    while gi < len(sizes):
        last = gi == len(sizes) - 1
        target = 10 * sizes[gi] + 1
        ms, marker = [], None
        lost = cut = False
        while True:
            g = ahead.pop(0) if ahead else gap()
            if g is None:
                lost = True
                break
            ms.append(g)
            cells = sum(max(1, int(x / c + 0.5)) for x, _ in ms)
            if last:
                if cells >= target:
                    break
                continue
            k = len(pattern)
            if shaped(ms) and sum(x for x, _ in ms[:-k]) >= 0.75 * target * c:
                marker = sum(x for x, _ in ms[-k:])
                del ms[-k:]
                break
            if cells == target and not ahead:
                # the marker is due now: accept it by position, loosely
                nxt = [gap() for _ in pattern]
                if None in nxt:
                    lost = True
                    break
                if all(abs(x / c - e) < 1.5 for (x, _), e in zip(nxt, pattern)):
                    marker = sum(x for x, _ in nxt)
                    break
                ahead = nxt
            if by_time and sum(x for x, _ in ms) >= (target + fmt.mark_cells + 2) * c:
                acc, cum = 0.0, [0.0]
                for x, _ in ms:
                    acc += x
                    cum.append(acc)
                i = min(range(1, len(cum)), key=lambda i: abs(cum[i] - target * c))
                j = min(range(i + 1, len(cum)),
                        key=lambda j: abs(cum[j] - (target + fmt.mark_cells) * c), default=None)
                if j is not None:
                    marker = cum[j] - cum[i]
                    ahead = ms[j:] + ahead
                    del ms[i:]
                    cut = True
                    break
            if len(ms) > 4 * target:
                break
        if lost:
            if not out and not ms:
                return None
            # signal gone: what is left of the frame is lost
            while len(out) < FRAME_BYTES:
                flagged.append(gi)
                out += bytes(sizes[gi])
                gi += 1
            return bytes(out), flagged, suspects
        span = sum(x for x, _ in ms) + (marker or 0)
        k = max(1, int(span / (fmt.span * c) + 0.5)) if marker is not None else 1
        if k > 1:                       # a marker was missed: lose the groups it spans
            if log is not None:
                log.append((gi, 'missed', k))
            for _ in range(min(k, len(sizes) - gi)):
                flagged.append(gi)
                out += bytes(sizes[gi])
                gi += 1
            continue
        cg = span / fmt.span if (fix and marker is not None) else c
        ns = [max(1, int(x / cg + 0.5)) for x, _ in ms]
        if fix and marker is not None:
            c += (cg - c) / 2           # follow speed from group to group
        d = sum(ns) - target
        if log is not None:
            log.append((gi, d, list(ns)))
        if fix and d in (1, -1):
            cand = [j for j in range(len(ns)) if 1 <= ns[j] - d <= 4]
            if cand:
                j = min(cand, key=lambda j: abs(ms[j][0] / cg - (ns[j] - 0.5 * d)))
                ns[j] -= d
        if log is not None and d:
            log[-1] = log[-1] + (list(ns),)
        bits = ''.join('0' * (n - 1) + '1' for n in ns)
        data = None
        if len(bits) == target and max(ns) <= 4:
            data = unbits_4b5b(bits[:-1])
        if data is None:
            flagged.append(gi)
            data = bytes(sizes[gi])
        if data is None or d or cut or gi in flagged:
            suspects.append((gi, [x / cg for x, _ in ms]))
        out += data
        gi += 1
    return bytes(out), flagged, suspects


# ---- repairing suspect groups, with the chunk's CRC as the judge

REPAIR_TRIES = 64                   # CRC checks a chunk may spend; a wrong pass is ~tries/65536
REPAIR_KEEP = 8                     # candidates kept for each suspect group


def group_candidates(raw, target):
    """Readings (in cells) of a doubtful group -> its likely true gap lists,
    each with a cost (lower is likelier), only those that make a whole,
    valid group: one edit, or two when no single edit works.
      round the other way  a gap read near the boundary between two counts
      merge three          an extra edge pair (hiss across a sagging run)
                           left a tiny gap: join it with its neighbours
      split in three       a short pulse never crossed the threshold: one
                           gap stands for three"""
    n = [max(1, int(x + 0.5)) for x in raw]
    ops = []                                        # (cost, start, end, replacement)
    for j, x in enumerate(raw):
        other = n[j] + (1 if x > n[j] else -1)
        if other >= 1:
            ops.append((0.5 - abs(x - n[j]), j, j + 1, [other]))
    for j in range(1, len(raw) - 1):
        if raw[j] < 0.8:
            ops.append((0.1 + raw[j], j - 1, j + 2, [max(1, int(raw[j - 1] + raw[j] + raw[j + 1] + 0.5))]))
    for j in range(len(raw)):
        for sh in (1, 2):
            for a in range(1, n[j] - sh):
                ops.append((0.6 + 0.2 * (sh - 1), j, j + 1, [a, sh, n[j] - sh - a]))

    def apply(edits):
        m = list(n)
        for _, a, b, rep in sorted(edits, key=lambda e: -e[1]):
            m[a:b] = rep
        return m

    def ok(m):
        if sum(m) != target or max(m) > 4:
            return None
        return unbits_4b5b(''.join('0' * (k - 1) + '1' for k in m)[:-1])

    found = {}
    data = ok(n)
    if data is not None:
        found[data] = 0.0               # as read
    for e in ops:
        data = ok(apply([e]))
        if data is not None:
            found[data] = min(found.get(data, 9), e[0])
    if len(found) <= 1:
        flips = sorted((e for e in ops if e[3] and len(e[3]) == 1 and e[2] - e[1] == 1), key=lambda e: e[0])[:8]
        for e1 in flips + [e for e in ops if e[2] - e[1] != 1 or len(e[3]) != 1]:
            for e2 in flips:
                if e1 is e2 or not (e1[2] <= e2[1] or e2[2] <= e1[1]):
                    continue
                data = ok(apply([e1, e2]))
                if data is not None:
                    found[data] = min(found.get(data, 9), e1[0] + e2[0])
    return sorted(found.items(), key=lambda kv: kv[1])[:REPAIR_KEEP]


def frame_ok(frame, layout):
    idx = frame[1]
    return (frame[0] == BLOCK_ID and frame[2] == idx ^ 0xff and idx in layout
            and p4format.crc16(frame[:2] + frame[3:259]) == int.from_bytes(frame[259:], 'big'))


def repair(frame, suspects, fmt, layout):
    """Try the suspects' candidates, likeliest combinations first, until the
    CRC passes. Returns (frame or None, CRC checks spent)."""
    sizes = mark_groups(fmt.group)
    starts = [sum(sizes[:g]) for g in range(len(sizes))]
    combos = [()]
    for g, raw in suspects:
        cands = group_candidates(raw, 10 * sizes[g] + 1)
        if not cands:
            return None, 0
        combos = sorted((c + ((g, d, w),) for c in combos for d, w in cands),
                        key=lambda c: sum(w for _, _, w in c))[:REPAIR_TRIES]
    for tries, combo in enumerate(combos, 1):
        f = bytearray(frame)
        for g, data, _ in combo:
            f[starts[g]:starts[g] + sizes[g]] = data
        if frame_ok(f, layout):
            return bytes(f), tries
    return None, len(combos)


DECODERS = {
    'p4': [('untracked', False), ('tracked', True)],
    'nrz': [('pilot cell', 0), ('+ bias by level', 1), ('+ tracked bias', 2)],
    'bi': [('pilot cell', 0), ('+ bias by level', 1), ('+ tracked bias', 2),
           ('decision feedback, tracked', 3)],
    'nrzm': [('markers resync', 'resync'), ('+ group clock, length fix', 'fix'),
             ('+ tracked bias', 'fix+track'), ('+ markers by time', 'fix+track+time'),
             ('+ repair search', 'fix+track+time+repair')],
}

ERASE_GROUPS = 2                    # flagged groups an erasure code is assumed to refill


def load(signal, fmt, mode, layout, truth=None):
    """Good chunk indexes from one pass over the tape, and (with `truth`,
    the frames on tape by index) those an erasure code for ERASE_GROUPS
    flagged groups would also save: every byte outside the flagged groups
    right. That second set is an oracle: no such code is on the tape."""
    db = 0.42 * fmt.short
    ed = Edges(signal, db)
    good, saved = set(), set()
    stats = {'repaired': 0, 'wrong': 0, 'tries': 0}
    while True:
        r = find_pilot(ed, fmt)
        if r is None:
            return good, good | saved, stats
        p, bias, _ = r
        flagged, suspects = [], []
        if fmt.kind == 'p4':
            frame = read_p4(ed, p, mode)
        elif fmt.kind == 'nrz':
            frame = read_nrz(ed, fmt, p, bias, mode)
        elif fmt.kind == 'bi':
            frame = read_bi(ed, fmt, p, bias, mode)
        else:
            r = read_nrzm(ed, fmt, p, bias, mode)
            frame, flagged, suspects = r if r else (None, [], [])
        if frame is None or len(frame) != FRAME_BYTES:
            continue
        if 'repair' in str(mode) and suspects and not frame_ok(frame, layout):
            fixed, tries = repair(frame, suspects, fmt, layout)
            stats['tries'] = max(stats['tries'], tries)
            if fixed is not None:
                stats['repaired'] += 1
                if truth and truth.get(fixed[1]) != fixed:
                    stats['wrong'] += 1         # the CRC let a wrong repair through
                    continue
                good.add(fixed[1])
                continue
        if truth and 0 < len(flagged) <= ERASE_GROUPS:
            bad = {g * fmt.group + i for g in flagged for i in range(fmt.group)}
            for idx, want in truth.items():
                if all(frame[i] == want[i] for i in range(FRAME_BYTES) if i not in bad):
                    saved.add(idx)
                    break
        idx = frame[1]
        if frame_ok(frame, layout):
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
    name, label, deck, seed = job
    fmt = FORMAT[name]
    payload = random.Random(seed * 7919 + 1).randbytes(LENGTH)
    pulses = fmt.pulses(payload)
    layout = set(p4format.layout(LENGTH, GROUP))
    n = p4format.chunk_count(LENGTH)
    s1 = channel.play(pulses, deck, seed=seed)
    s2 = channel.play(pulses, deck, seed=seed + 50_000)
    truth = {i: p4format.frame(BLOCK_ID, i, body) for i, body in p4format.chunks(payload, GROUP)}
    out = []
    for name, mode in DECODERS[fmt.kind]:
        g1, e1, st1 = load(s1, fmt, mode, layout, truth)
        g2, e2, st2 = load(s2, fmt, mode, layout, truth)
        out.append((fmt.name, name, label, len(g1), len(layout), whole(g1, n), whole(g1 | g2, n),
                    st1['repaired'] + st2['repaired'], st1['wrong'] + st2['wrong'],
                    max(st1['tries'], st2['tries'])))
        if fmt.kind == 'nrzm' and mode == 'fix+track':
            out.append((fmt.name, f'+ erasure code, {ERASE_GROUPS} groups (oracle)', label,
                        len(e1), len(layout), whole(e1, n), whole(e1 | e2, n), 0, 0, 0))
    return out


def self_test(formats=FORMATS):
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
    # every pair of code words: data never makes two 4-cell gaps in a row
    for a in FOUR_B5B:
        for b in FOUR_B5B:
            for c_ in FOUR_B5B:
                runs = runs_nrzi('1' + a + b + c_ + '1')
                assert all(not (x == 4 and y == 4) for x, y in zip(runs, runs[1:])), (a, b, c_)
    layout = set(p4format.layout(LENGTH, GROUP))
    payload = rng.randbytes(LENGTH)
    for code in ('fm', 'manchester', 'mfm'):
        w = windows_bi(code, bits_of(data))
        runs = runs_nrzi(w)
        assert set(runs) == ({2, 3, 4} if code == 'mfm' else {1, 2}), (code, set(runs))
        assert unwindows_bi(code, w, 8 * len(data)) == data, code
    for fmt in formats:
        for name, mode in DECODERS[fmt.kind]:
            for clock in (channel.CLOCK_48, channel.CLOCK_128):
                good, _, _ = load(channel.ideal(fmt.pulses(payload), clock), fmt, mode, layout)
                assert good == layout, (fmt.name, name, clock, sorted(layout - good))


def residue(formats=FORMATS):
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
        for fmt in formats:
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
            if fmt.kind == 'bi':
                # decision feedback: each gap with the one before, as a period
                errs = [meas[i - 1] + meas[i] - nom[i - 1] - nom[i] for i in data if roles[i] == 'd']
                mean = sum(errs) / len(errs)
                rms = (sum((e - mean) ** 2 for e in errs) / len(errs)) ** 0.5
                worst = max(abs(e) for e in errs)
                print(f'| {dname} | {fmt.name}, decision feedback | - | - | {rms:.0f} | {worst:.0f} | '
                      f'{margin:.0f} | {worst / margin:.2f} |')


def groups(deck=DECKS['bad'], seeds=6):
    """What becomes of each marker group on a deck, judged against the
    tape: the reader's own count (one cell off is what the length fix can
    mend) and the truth (a lost or extra edge, a wrong group that adds up)."""
    from collections import Counter
    print('| format | groups | clean | one cell off | of them mended | 2+ cells off | lost or extra edge | '
          'wrong but adds up | lost to a missed marker | lost with the signal |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for fmt in FORMATS:
        if fmt.kind != 'nrzm':
            continue
        cnt = Counter()
        sizes = mark_groups(fmt.group)
        for seed in range(seeds):
            payload = random.Random(seed).randbytes(LENGTH)
            roles = []
            pulses = fmt.pulses(payload, roles)
            chunks = p4format.chunks(payload, GROUP)
            scale = deck.clock / p4format.CLOCK / (1 + deck.speed)
            starts, acc = [], 0.3 * deck.clock      # channel.play's lead
            for i, q in enumerate(pulses):
                acc += q * scale
                if roles[i] == 's' and roles[i + 1] == 'd':
                    starts.append(acc)
            ed = Edges(channel.play(pulses, deck, seed=seed), 0.42 * fmt.cell)
            while True:
                r = find_pilot(ed, fmt)
                if r is None:
                    break
                k = min(range(len(starts)), key=lambda k: abs(starts[k] - ed.t))
                if abs(starts[k] - ed.t) > 20000:
                    continue                        # a sync found inside data
                want = p4format.frame(BLOCK_ID, *chunks[k])
                true, at = [], 0
                for size in sizes:
                    true.append(runs_nrzi(bits_4b5b(want[at:at + size]) + '1'))
                    at += size
                log = []
                read_nrzm(ed, fmt, r[0], r[1], 'fix+track', log)
                cnt['groups'] += len(sizes)
                seen = 0
                for gi, d, ns, *fixed in log:
                    if d == 'missed':
                        cnt['missed'] += ns
                        seen += ns
                        continue
                    seen += 1
                    if len(ns) != len(true[gi]):
                        cnt['edges'] += 1
                    elif d:
                        cnt['one' if abs(d) == 1 else 'two'] += 1
                        if abs(d) == 1 and fixed and fixed[0] == true[gi]:
                            cnt['mended'] += 1
                    elif ns != true[gi]:
                        cnt['adds'] += 1
                    else:
                        cnt['clean'] += 1
                cnt['signal'] += len(sizes) - seen
        n = cnt['groups']
        cols = ['clean', 'one', 'mended', 'two', 'edges', 'adds', 'missed', 'signal']
        print(f'| {fmt.name} | {n} | ' + ' | '.join(f'{cnt[k]} ({100 * cnt[k] / n:.1f}%)'
                                                    for k in cols) + ' |')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, default=6)
    ap.add_argument('--deck-seeds', type=int, default=24)
    ap.add_argument('--json')
    ap.add_argument('--residue', action='store_true', help='only the deterministic timing error')
    ap.add_argument('--groups', action='store_true', help='what becomes of marker groups on the bad deck')
    ap.add_argument('--only', help='comma-separated substrings: run only the formats whose name has one')
    a = ap.parse_args()
    formats = [f for f in FORMATS if not a.only or any(k in f.name for k in a.only.split(','))]
    self_test(formats)
    if a.residue:
        residue(formats)
        return
    if a.groups:
        groups()
        return
    payload = random.Random(0).randbytes(LENGTH)
    print('| format | 2 KB block with 8+1, tape s | raw T a bit | shortest half, T |')
    print('|---|---|---|---|')
    for f in formats:
        frame_halves = f.chunk_halves(p4format.frame(0, 0, payload[:256]))[2:]
        per_bit = sum(frame_halves) / (FRAME_BYTES * 8)
        print(f'| {f.name} | {p4format.duration(f.pulses(payload)):.2f} | {per_bit:.0f} | '
              f'{f.short} |')
    print()
    jobs = []
    for f in formats:
        for fault, value in POINTS:
            jobs += [(f.name, f'{fault}={value}', GOOD.but(**{fault: value}), s) for s in range(a.seeds)]
        for deck in DECKS:
            jobs += [(f.name, f'deck={deck}', DECKS[deck], 1000 + s) for s in range(a.deck_seeds)]
    with ProcessPoolExecutor() as pool:
        results = [r for rs in pool.map(trial, jobs, chunksize=1) for r in rs]
    if a.json:
        Path(a.json).write_text(json.dumps(results))
    report(results)


def report(results):
    cols = list(dict.fromkeys((f, d) for f, d, *_ in results))
    cells = {}
    rep = {}
    for f, d, label, good, total, ok1, ok2, *extra in results:
        if extra and extra[0]:
            r = rep.setdefault((f, d), [0, 0, 0])
            r[0] += extra[0]
            r[1] += extra[1]
            r[2] = max(r[2], extra[2])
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
    if rep:
        print('Repair search: chunks it repaired, how many of those the CRC let through wrong '
              '(counted as lost above), and the most CRC checks one chunk took:\n')
        print('| format | reader | repaired | wrong | most checks |')
        print('|---|---|---|---|---|')
        for (f, d), (n, w, t) in rep.items():
            print(f'| {f} | {d} | {n} | {w} | {t} |')
        print()


if __name__ == '__main__':
    main()
