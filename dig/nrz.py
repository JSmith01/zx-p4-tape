#!/usr/bin/env python3
"""NRZ for the digital max-speed loader, in the player model (experiment).

Two NRZ schemes beside the A profiles, both modelled in Python only (no Z80
reader exists for them):

  run-length NRZ   NRZI with bit stuffing: a cell of c T per bit, an edge at
                   the start of every 1, and a 1 stuffed after k-1 zeros, so
                   every half is n * c T with 1 <= n <= k. Read like the A
                   profiles: a chain of 24 T samples from the edge before,
                   the run length decided against thresholds at mid-cell.
  byte-burst NRZ   NRZ-L in bursts, a UART: one sync cell whose level is the
                   opposite of the cell before (so its leading edge is
                   guaranteed), then `bits` data cells, each read by one
                   sample at a fixed time after the detected sync edge.

Both start like an A block: the same pilot (offset measured on it in 8 T
steps, as the loader does), the sync of 360 and 480 T, whose end is the
first data edge. The Fletcher check bytes come first, as in A.

The readers model the Z80's timing as the loader has it: every sample is an
IN f,(c) on a path that is a multiple of 8 T from the one before; on the 48K
and 128K the I/O cycle of each IN is contended by the ULA's table (the
48K locks once, the 128K slips 4 T at each display line), the +3 has no I/O
contention; the machine clock is 3.5 MHz or 3.5469 MHz. A reader for the A
profiles, using the loader's own sample tables (gen_loader.py), is the
control: its margins must agree with the Z80 loader's (dig/eye.py).

    python3 dig/nrz.py --seeds 2 --json build/dig/nrz.json > build/dig/nrz.md
"""

import argparse
import bisect
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'sim'), os.path.join(HERE, '..', 'tools')]
import digformat                                        # noqa: E402
import digital                                          # noqa: E402
import eye                                              # noqa: E402
import gen_loader                                       # noqa: E402

CLOCK = digformat.CLOCK
CLOCK_48, CLOCK_128 = digital.CLOCK_48, digital.CLOCK_128
SCALE_MID = gen_loader.CLOCK_MID / CLOCK          # the A loader's thresholds sit here
SLOT = 24                                         # T a sample
NONE = eye.NONE

# ---------------------------------------------------------------- the machines

MACH = {
    # clock, frame, line, first contended T, contended T a line, pattern, I/O contended
    '48k': (CLOCK_48, 69888, 224, 14335, 128, (6, 5, 4, 3, 2, 1, 0, 0), True),
    '128k': (CLOCK_128, 70908, 228, 14361, 128, (6, 5, 4, 3, 2, 1, 0, 0), True),
    'plus3': (CLOCK_128, 70908, 228, 14365, 128, (1, 0, 7, 6, 5, 4, 3, 2), False),
}


class Sampler:
    """When the INs of a chain happen. An IN f,(c) with BC = $FFFE has the
    cycles N:1, C:3: its contended cycle starts 3 T before the end, and on
    the 48K and 128K waits delay[phase] T there (sim/contention.py).
    at(t) takes the IN's end as the code would place it and gives it with
    the delay."""

    def __init__(self, machine, phase):
        self.machine, self.phase = machine, phase
        (self.clock, self.frame, self.line, self.first, self.cont, self.pattern,
         self.io) = MACH[machine]

    def delay(self, t):
        if not self.io:
            return 0
        u = (int(round(t)) + self.phase) % self.frame - self.first
        if u < 0:
            return 0
        ln, x = divmod(u, self.line)
        if ln >= 192 or x >= self.cont:
            return 0
        return self.pattern[x % 8]

    def at(self, t):
        return t + self.delay(t - 3)

    def chain(self, anchor, offsets):
        """Sample times after an IN at `anchor`, the code's offsets (from the
        anchor, multiples of 8) taken in order with the delays as they come."""
        out, t, prev = [], anchor, 0
        for s in offsets:
            t = self.at(t + s - prev)
            prev = s
            out.append(t)
        return out


# ---------------------------------------------------------------- formats

def round8(x):
    return int(8 * round(x / 8))


@dataclass(frozen=True)
class RL:
    """Run-length NRZ (NRZI, stuffed): cells of c T, runs of 1 to k cells."""
    c: int
    k: int

    @property
    def name(self):
        return f'RL{self.c}k{self.k}'

    @property
    def lengths(self):
        return [n * self.c for n in range(1, self.k + 1)]

    @property
    def term(self):
        return max(2 * (self.k + 1) * self.c, 1500)

    def kbps(self, overhead):
        return CLOCK / self.c / (1 + overhead) / 1000


@dataclass(frozen=True)
class Burst:
    """Byte-burst NRZ-L: a sync cell and `bits` data cells of c T."""
    c: int
    bits: int

    @property
    def name(self):
        return f'B{self.c}x{self.bits}'

    @property
    def kbps(self):
        return CLOCK / self.c * self.bits / (self.bits + 1) / 1000

    @property
    def term(self):
        return 1500


def stuff(bits, k):
    """A 1 after every k-1 zeros in a row: no run of more than k cells."""
    out, z = [], 0
    for b in bits:
        out.append(b)
        z = z + 1 if b == 0 else 0
        if z == k - 1:
            out.append(1)
            z = 0
    return out


def unstuff(bits, k):
    out, z, i = [], 0, 0
    while i < len(bits):
        b = bits[i]
        out.append(b)
        z = z + 1 if b == 0 else 0
        if z == k - 1:
            i += 1                                   # the stuffed 1
            if i < len(bits) and bits[i] != 1:
                raise ValueError('stuffing broken')
            z = 0
        i += 1
    return out


def to_bits(data):
    return [b >> (7 - j) & 1 for b in data for j in range(8)]


def from_bits(bits):
    return bytes(sum(bits[i + j] << (7 - j) for j in range(8)) for i in range(0, len(bits) - 7, 8))


def rl_runs(body, fmt):
    """The run lengths (in cells) of a body: the sync's last edge is a 1,
    then the stuffed bits, then a closing 1."""
    s = stuff(to_bits(body), fmt.k)
    seq = [1] + s + [1]
    ones = [i for i, b in enumerate(seq) if b]
    return [b - a for a, b in zip(ones, ones[1:])], len(s) / (8 * len(body)) - 1


def rl_decode(runs, fmt):
    seq = []
    for n in runs:
        seq += [1] + [0] * (n - 1)
    return from_bits(unstuff(seq[1:], fmt.k))


def overhead(fmt, nbytes=65536, seed=1):
    rng = random.Random(seed)
    return rl_runs(bytes(rng.randrange(256) for _ in range(nbytes)), fmt)[1]


def burst_cells(body, fmt):
    """[(burst start cell index, [data levels])]: levels relative to the
    first sync cell (bit b is level b), the sync cell the opposite of the
    cell before it."""
    bits = to_bits(body)
    out, cells = [], []
    last = 1                       # so the first sync cell is level 0
    for i in range(0, len(bits), fmt.bits):
        sync = last ^ 1
        data = bits[i:i + fmt.bits]
        data += [data[-1]] * (fmt.bits - len(data))      # pad the last burst
        out.append((len(cells), data))
        cells += [sync] + data
        last = data[-1]
    cells.append(last ^ 1)         # the closing edge, then the terminator
    return out, cells


def body_of(data):
    return bytes(digformat.check_bytes(data)) + bytes(data)


def pulses(fmt, data, pilot=digformat.PILOT):
    """(pulse list, decoding info) of one block in format fmt."""
    a1 = digformat.profile('A1')
    head = digformat.pilot_pulses(a1, pilot) + [a1.sync_a, a1.sync_b]
    body = body_of(data)
    if isinstance(fmt, RL):
        runs, ov = rl_runs(body, fmt)
        return head + [n * fmt.c for n in runs] + [fmt.term], dict(runs=runs, overhead=ov)
    if isinstance(fmt, Burst):
        bursts, cells = burst_cells(body, fmt)
        halves, edge_of = [], {}
        for i, lv in enumerate(cells):
            if i == 0 or lv != cells[i - 1]:
                edge_of[i] = len(head) + len(halves)       # the edge that starts cell i
                halves.append(0)
            halves[-1] += 1
        out = head + [h * fmt.c for h in halves[:-1]] + [halves[-1] * fmt.c + fmt.term]
        return out, dict(bursts=bursts, cells=cells, edge_of=edge_of)
    p = digformat.profile(fmt)
    return digformat.block_pulses(data, p, pilot), dict(symbols=digformat.symbols(body))


def fmt_name(fmt):
    return fmt if isinstance(fmt, str) else fmt.name


def fmt_kbps(fmt):
    if isinstance(fmt, RL):
        return fmt.kbps(overhead(fmt))
    if isinstance(fmt, Burst):
        return fmt.kbps
    return digformat.profile(fmt).kbps


# ---------------------------------------------------------------- the interval reader

_META = {}


def interval_tables(fmt, V=None):
    """{position: [(offset, class)]} sample tables, the slide V, and how a
    half's position follows. For an A profile, the loader's own chains;
    for run-length NRZ, one chain built the same way (gen_loader.samples):
    thresholds at mid-cell less 12 T, on multiples of 8, at the middle of
    the two clocks, a 24 T grid back from the first, the first no later than
    c - 4."""
    if isinstance(fmt, str):
        if fmt not in _META:
            _META[fmt] = gen_loader.build_asm(fmt)[1]
        meta = _META[fmt]
        names = {1: 'c1_A', 2: 'c2_A', 3: 'c3_A'}

        def table(q):
            pos, rnd = q % 4, q // 4
            if pos:
                return meta['chains'][names[pos]]['samples']
            name = 'hentry_A' if rnd == 0 else 'hs1_A' if rnd == 1 else 'hs2_A' if rnd == 2 else 'h_A'
            return meta['chains'][name]['samples']
        return table, meta['V']
    L = [x * SCALE_MID for x in fmt.lengths]
    theta = [round8((L[n] + L[n + 1]) / 2 - SLOT / 2) for n in range(len(L) - 1)]
    fall = L[-1] + (L[-1] - L[-2]) / 2 + SLOT / 2
    first = theta[0]
    while first - SLOT >= 0 and first > L[0] - 4:
        first -= SLOT
    smp = [(t, 0) for t in range(first, theta[0] + 1, SLOT)]
    for n in range(1, len(theta)):
        reg, t = [], theta[n]
        while t >= theta[n - 1] + SLOT:
            reg.append((t, n))
            t -= SLOT
        smp += reversed(reg)
    t = theta[-1] + SLOT
    while True:
        smp.append((t, len(L) - 1))
        if t >= fall:
            break
        t += SLOT
    return (lambda q: smp), (5 if V is None else V)


def pilot_v(ed, first, pilot, V):
    """The loader's v: high halves are 16v T longer than low ones, over the
    256 pilot halves before the sync, clamped to +-V."""
    hi, lo = [], []
    for i in range(pilot - 256, pilot):
        if ed[i] is None or ed[i + 1] is None:
            continue
        lvl = first ^ ((i + 1) & 1)
        (hi if lvl else lo).append(ed[i + 1] - ed[i])
    if not hi or not lo:
        return 0, 0.0
    x = sum(hi) / len(hi) - sum(lo) / len(lo)
    return max(-V, min(V, int(round(x / 16)))), x / 2


@dataclass
class Read:
    ok: bool
    worst: float
    margins: list                    # [(class or cell, early, late)]
    v: int
    ofs: float
    note: str = ''
    decided: list = None             # the class of each half, or each burst's levels as read


def first_anchor(sampler, t_edge, rng):
    """The IN that sees the sync's last edge: the search samples every 24 T
    at a phase the pilot left."""
    t = t_edge - rng.uniform(0, SLOT)
    while True:
        t = sampler.at(t + SLOT)
        if t >= t_edge:
            return t


def read_interval(sig, ed, fmt, info, machine, phase, rng, pilot=digformat.PILOT):
    """Read a run-length NRZ or A block from the real edges `sig` (matched
    to the nominal ones in `ed`), as a chain reader would."""
    edges, first, _ = sig
    table, V = interval_tables(fmt)
    v, ofs = pilot_v(ed, first, pilot, V)
    smp = Sampler(machine, phase)
    a0 = pilot + 2                                   # the sync's last edge
    syms = info['symbols'] if 'symbols' in info else [n - 1 for n in info['runs']]
    if ed[a0] is None:
        return Read(False, -NONE, [], v, ofs, 'no sync')
    A = first_anchor(smp, ed[a0], rng)
    j0 = bisect.bisect_right(edges, ed[a0])          # the next real edge
    out, ok, note, dec = [], True, '', []
    for q, sym in enumerate(syms):
        b = edges[j0 + q] if j0 + q < len(edges) else None
        bn = ed[a0 + q + 1]
        if b is None or bn is None or abs(b - bn) > 1e-6:
            return Read(False, -NONE, out, v, ofs, f'edge {q} lost or extra')
        lvl = first ^ ((a0 + q + 1) & 1)             # the level of the half being timed
        tab = table(q)
        slide = 8 * v if lvl else -8 * v
        offs = [s + slide for s, _ in tab]
        S = smp.chain(A, offs)
        cls = [c for _, c in tab]
        j = next((i for i, t in enumerate(S) if t >= b), None)
        if j is None:
            return Read(False, -NONE, out, v, ofs, f'half {q} too long')
        x = b - A
        rel = [t - A for t in S]
        lo = max((rel[i] for i in range(len(S)) if cls[i] < sym), default=None)
        hi = max((rel[i] for i in range(len(S)) if cls[i] == sym), default=None)
        early = x - lo if (sym and lo is not None) else NONE
        late = hi - x if hi is not None else -NONE
        if cls[j] != sym:
            ok = False
            note = note or f'half {q}: {cls[j]} for {sym}'
        out.append((sym, early, late))
        dec.append(cls[j])
        A = S[j]
    worst = min(min(e, l) for _, e, l in out) if out else -NONE
    return Read(ok, worst, out, v, ofs, note, dec)


# ---------------------------------------------------------------- the burst reader

CORRECTIONS = ('none', 'sync', 'edge')


def burst_offsets(fmt, cadence):
    """Each data sample's offset from the IN that saw the sync edge: the
    middle of cell j+1 less the mean 12 T lag, in machine T at `cadence`
    machine T a tape T, on multiples of 8."""
    return [round8((j + 1.5) * fmt.c * cadence - SLOT / 2) for j in range(fmt.bits)]


def read_burst(sig, ed, fmt, info, machine, phase, rng, cadence, correct='none',
               pilot=digformat.PILOT):
    """Read a byte-burst block. correct: 'none'; 'sync' moves the samples by
    the sync edge's own offset (two code paths a burst); 'edge' also moves
    each sample by the offset of the edge it would see (the polarity is the
    opposite of the level sampled before it: two variants of every sample
    slot). The offset is applied in 8 T steps: with high halves x T longer
    than low ones, each edge is x / 4 T off, so u = round(x / 32)."""
    edges, first, _ = sig
    v, ofs = pilot_v(ed, first, pilot, 5)
    x = 2 * ofs
    u = max(-3, min(3, int(round(x / 32))))        # an edge's shift in 8 T steps
    smp = Sampler(machine, phase)
    a0 = pilot + 2
    if ed[a0] is None:
        return Read(False, -NONE, [], v, ofs, 'no sync')
    lvl0 = first ^ ((a0 + 1) & 1)                    # the first sync cell's level, as seen
    offs = burst_offsets(fmt, cadence)
    cells, edge_of = info['cells'], info['edge_of']
    out, ok, note, dec = [], True, '', []
    A = first_anchor(smp, ed[a0], rng)

    def shift(rising):
        # with x > 0 high halves are longer: rising edges come early by x/4
        return -8 * u if rising else 8 * u

    for bi, (c0, data) in enumerate(info['bursts']):
        sync_rel = cells[c0]                        # its level after the edge
        o = list(offs)
        if correct in ('sync', 'edge'):
            o = [t - shift((sync_rel ^ lvl0) == 1) for t in o]
        S, t, prev = [], A, 0
        prev_lvl = sync_rel
        for j in range(fmt.bits):
            target = o[j]
            if correct == 'edge':
                target += shift((prev_lvl ^ lvl0) == 0)     # an edge here rises if the level was low
            t = smp.at(t + target - prev)
            prev = target
            S.append(t)
            prev_lvl = data[j]
        for j in range(fmt.bits):
            seen = (first ^ (bisect.bisect_right(edges, S[j]) & 1)) ^ lvl0
            dec.append(seen)
            if seen != data[j]:
                ok = False
                note = note or f'burst {bi} cell {j}'
            ce = c0 + 1 + j
            if ce in edge_of:
                b = ed[edge_of[ce]]
                if b is None:
                    return Read(False, -NONE, out, v, ofs, f'burst {bi} edge lost')
                before = S[j - 1] if j else A
                out.append((j, b - before, S[j] - b))
        # the next sync edge: after the last sample; found by the wait loop
        cn = c0 + 1 + fmt.bits
        b = ed[edge_of[cn]] if cn in edge_of else None
        if b is None:
            return Read(False, -NONE, out, v, ofs, f'burst {bi}: no sync edge')
        out.append(('sync', b - S[-1], NONE))
        t = S[-1]
        while True:
            t = smp.at(t + SLOT)
            if t >= b:
                break
        A = t
    worst = min(min(e, l) for _, e, l in out) if out else -NONE
    return Read(ok, worst, out, v, ofs, note, dec)


# ---------------------------------------------------------------- the sweep

def points():
    import sweep
    return sweep.points()


RENDER_KEYS = ('out_highpass_hz', 'in_highpass_hz', 'in_lowpass_hz')
MACHINES = [('48k', CLOCK_48), ('128k', CLOCK_128)]
RL_FORMATS = [RL(c, k) for c in (96, 104, 112, 120, 144) for k in (4, 5, 6, 8)]
BURST_FORMATS = [Burst(c, b) for c in (96, 104, 112, 120, 144) for b in (4, 8, 16)]
CONTROLS = ['A1', 'A5']
# The universal tape's cadence: an edge comes at 1.0 machine T a tape T on a
# 48K, 1.0134 on a +3 and a 128K in the border; in the display lines the
# 128K's samples lose 4 T in 228, so they see 1.0134 / (1 + 4/228). The
# middle of that range:
_DISPLAY = (CLOCK_128 / CLOCK) / (1 + 4 / 228)
CADENCE = ((CLOCK_128 / CLOCK) + _DISPLAY) / 2


# NRZ's 96 T cells at 44.1 kHz peak at 3.1 times the written level once the
# writer has precompensated them (1.6 times at 104 T), so the NRZ tapes are
# written at 0.3 of full scale, the A profiles at 0.5 as before. The
# comparator works in units of the written level, so only the headroom
# changes.
def amplitude(fmt):
    return 0.5 if isinstance(fmt, str) else 0.3


def data_for(seed, rate, nbytes):
    rng = random.Random(seed * 7919 + rate)
    return rng, bytes(rng.randrange(256) for _ in range(nbytes))


def run_group(job):
    """All the points that share one rendering, for one format."""
    fmt, rate, seed, nbytes, render, pts = job
    rng, data = data_for(seed, rate, nbytes)
    pl, info = pulses(fmt, data)
    base = digital.Player(rate=rate, amplitude=amplitude(fmt), **render)
    r = digital.Rendering(pl, base)
    out = []
    for axis, value, pt in pts:
        for mname, clock in MACHINES:
            player = base.but(clock=clock, level=pt['level'], offset=pt['offset'],
                              hysteresis=pt['hysteresis'], clock_error=pt['clock_error'])
            sig = r.signal(player)
            nom = r.nominal(player)
            ed = eye.match(sig[0], nom, window=120)
            phase = rng.randrange(70908)
            row = dict(fmt=fmt_name(fmt), rate=rate, seed=seed, axis=axis, value=value, machine=mname)
            if isinstance(fmt, Burst):
                for corr in CORRECTIONS:
                    rd = read_burst(sig, ed, fmt, info, mname, phase, random.Random(phase), CADENCE, corr)
                    out.append(dict(row, fmt=f'{fmt.name}/{corr}', ok=rd.ok, worst=rd.worst, ofs=rd.ofs,
                                    note=rd.note))
            else:
                rd = read_interval(sig, ed, fmt, info, mname, phase, random.Random(phase))
                out.append(dict(row, ok=rd.ok, worst=rd.worst, v=rd.v, ofs=rd.ofs, note=rd.note))
            if isinstance(fmt, RL):
                out[-1]['runs'] = run_errors(ed, nom, info, fmt)
    return out


def run_errors(ed, nom, info, fmt, pilot=digformat.PILOT):
    """{n: (count, mean, min, max)} of each run's length error (T) by its
    length in cells, and the same split by level: 'n+' high, 'n-' low."""
    a0 = pilot + 2
    acc = {}
    for q, n in enumerate(info['runs']):
        a, b = ed[a0 + q], ed[a0 + q + 1]
        if a is None or b is None:
            continue
        e = (b - a) - (nom[a0 + q + 1] - nom[a0 + q])
        acc.setdefault(n, []).append(e)
        acc.setdefault(f'{n}{"+" if q % 2 == 0 else "-"}', []).append(e)
    return {str(k): (len(v), sum(v) / len(v), min(v), max(v)) for k, v in acc.items()}


def jobs(formats, seeds, nbytes, rates=(44100, 48000), pts=None):
    pts = pts or points()
    groups = {}
    for axis, value, pt in pts:
        groups.setdefault(tuple(pt[k] for k in RENDER_KEYS), []).append((axis, value, pt))
    out = []
    for fmt in formats:
        for rate in rates:
            for seed in range(seeds):
                for key, grp in groups.items():
                    out.append((fmt, rate, seed, nbytes, dict(zip(RENDER_KEYS, key)), grp))
    return out


def sweep_rows(formats, seeds=2, nbytes=1024, rates=(44100, 48000), pts=None):
    rows = []
    with ProcessPoolExecutor() as pool:
        for out in pool.map(run_group, jobs(formats, seeds, nbytes, rates, pts)):
            rows += out
    return rows


# ---------------------------------------------------------------- machine-matched bursts

def burst_length_rows(job):
    """Margin against burst length on a tape cut for one machine (48K at
    3.5 MHz, +3 at 3.5469 MHz, cadence 1.0), at one point."""
    c, bits, mname, rate, seed, axis, value, pt = job
    fmt = Burst(c, bits)
    rng, data = data_for(seed, rate, 1024)
    pl, info = pulses(fmt, data)
    clock = MACH[mname][0]
    scale = CLOCK / clock
    pl = [p * scale for p in pl]                    # lengths in tape T for this clock
    base = digital.Player(rate=rate, amplitude=amplitude(fmt), **{k: pt[k] for k in RENDER_KEYS})
    r = digital.Rendering(pl, base)
    player = base.but(clock=clock, level=pt['level'], offset=pt['offset'], hysteresis=pt['hysteresis'],
                      clock_error=pt['clock_error'])
    sig = r.signal(player)
    ed = eye.match(sig[0], r.nominal(player), window=120)
    phase = rng.randrange(70908)
    rd = read_burst(sig, ed, fmt, info, mname, phase, random.Random(phase), 1.0, 'sync')
    return dict(c=c, bits=bits, machine=mname, rate=rate, seed=seed, axis=axis, value=value, ok=rd.ok,
                worst=rd.worst)


LENGTH_BITS = (8, 16, 32, 64, 128)
LENGTH_POINTS = ('base', 'clock_error', 'offset', 'in_highpass_hz', 'corner')


def length_rows(seeds=2, cells=(120, 144)):
    pts = [(a, v, pt) for a, v, pt in points()
           if a == 'base' or (a, v) in (('clock_error', -0.01), ('clock_error', -0.005), ('clock_error', 0.005),
                                        ('clock_error', 0.01), ('offset', 0.3), ('in_highpass_hz', 200.0),
                                        ('corner', 'harsh'), ('corner', 'middling'))]
    js = [(c, b, m, rate, seed, a, v, pt) for c in cells for b in LENGTH_BITS for m in ('48k', 'plus3')
          for rate in (44100, 48000) for seed in range(seeds) for a, v, pt in pts]
    with ProcessPoolExecutor() as pool:
        return list(pool.map(burst_length_rows, js))


# ---------------------------------------------------------------- total time

def rom_stage(code_len, sample_code=None):
    """Seconds for the ROM stage: a BASIC program whose line 1 REM holds the
    loader (as the probe tape does), one header and one data block at ROM
    speed, with tools/p4tape.py's pilots and a 1 s pause after each. The
    bytes' ones count matters (a 1 is twice as long as a 0), so the code is
    the A1 loader's bytes, repeated or cut to length."""
    import digrun
    import digtape
    if sample_code is None:
        sample_code = digrun.build('A1')[0]
    code = (sample_code * (code_len // len(sample_code) + 1))[:code_len]
    t = digtape.Tape()
    t.rom_basic('loader', '10 CLEAR VAL "32767": RANDOMIZE USR VAL "23760"\n', 10, pause_ms=1000,
                rem_code={1: code})
    return t.duration()


def payload_time(fmt, nbytes, seed=3):
    rng = random.Random(seed)
    data = bytes(rng.randrange(256) for _ in range(nbytes))
    return sum(pulses(fmt, data)[0]) / CLOCK


# Loader sizes in bytes: A1 as built; the others are estimates from the
# sketches in docs/experiments/digital-max-speed.md (no Z80 code exists).
SIZES = {
    'A1 chain loader': None,                 # dig/digload.asm, measured
    'run-length NRZ chain reader, c=120, k=4': 5500,
    'byte-burst reader': 400,
    'A1 chains generated at start-up': 1100,
}


DZX0 = 68                          # example/zx0/dzx0_standard.asm
UNPACK_STUB = 12                   # ld hl,packed / ld de,$8000 / call dzx0 / jp $8000


def zx0_pack(binary):
    """The ZX0-packed bytes (z88dk-zx0, $ZX0 as the Makefile exports it), or
    None if the packer is not there."""
    import subprocess
    import tempfile
    exe = os.environ.get('ZX0') or os.path.join(HERE, '..', '..', 'zx3d', '.tools', 'z88dk', 'bin', 'z88dk-zx0')
    if not os.path.exists(exe):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'l.bin')
        with open(src, 'wb') as f:
            f.write(binary)
        subprocess.run([exe, '-f', src], check=True, capture_output=True)
        with open(src + '.zx0', 'rb') as f:
            return f.read()


def total_rows(sizes=None):
    """[(scheme, loader bytes, ROM stage s, payload format, [total s for 8, 32, 48 KB])]."""
    import digrun
    a1 = len(digrun.build('A1')[0])
    sz = dict(SIZES, **{'A1 chain loader': a1}, **(sizes or {}))
    burst_rom = rom_stage(sz['byte-burst reader'])
    out = []

    def add(name, nbytes, fmt, extra=0.0):
        rom = rom_stage(nbytes)
        out.append((name, nbytes, rom, fmt_name(fmt), [rom + extra + payload_time(fmt, k * 1024) for k in (8, 32, 48)]))
    add('A1 chain loader', sz['A1 chain loader'], 'A1')
    packed = zx0_pack(digrun.build('A1')[0])
    if packed is not None:
        n = len(packed) + DZX0 + UNPACK_STUB
        rom = rom_stage(n, packed)
        out.append((f'A1 chain loader, ZX0-packed ({len(packed)} B + unpacker)', n, rom, 'A1',
                    [rom + payload_time('A1', k * 1024) for k in (8, 32, 48)]))
    add('A1 chains generated at start-up', sz['A1 chains generated at start-up'], 'A1')
    add('run-length NRZ, c=120, k=4', sz['run-length NRZ chain reader, c=120, k=4'], RL(120, 4))
    add('byte-burst, 144 T, 4 bits', sz['byte-burst reader'], Burst(144, 4))
    add('byte-burst, 144 T, 8 bits', sz['byte-burst reader'], Burst(144, 8))
    # two stages: the burst reader at ROM speed, the A1 loader through it, then the payload
    second = payload_time(Burst(144, 4), a1) + 0.5
    out.append(('two stages: burst reader, then A1 loader at 19.4 kbps', sz['byte-burst reader'], burst_rom, 'A1',
                [burst_rom + second + payload_time('A1', k * 1024) for k in (8, 32, 48)]))
    if packed is not None:
        second = payload_time(Burst(144, 4), len(packed)) + 0.5
        out.append(('two stages, the A1 loader ZX0-packed through the burst reader', sz['byte-burst reader'],
                    burst_rom, 'A1', [burst_rom + second + payload_time('A1', k * 1024) for k in (8, 32, 48)]))
    return out


# ---------------------------------------------------------------- tables

def worst_table(rows, names):
    """name -> {(axis, value, rate): (fails, n, worst)}."""
    out = {}
    for r in rows:
        if r['fmt'] not in names:
            continue
        k = (r['axis'], r['value'], r['rate'])
        f, n, w = out.setdefault(r['fmt'], {}).get(k, (0, 0, NONE))
        out[r['fmt']][k] = (f + (not r['ok']), n + 1, min(w, r['worst']))
    return out


def cell(x):
    f, n, w = x
    return f'**{f}/{n} fail**' if f else f'{w:.0f}'


def a1_points(rows, ref='A1'):
    """{rate: set of (axis, value)} where every load of `ref` passed."""
    out = {}
    for rate in (44100, 48000):
        keys = {(r['axis'], r['value']) for r in rows if r['fmt'] == ref and r['rate'] == rate}
        out[rate] = {k for k in keys if all(r['ok'] for r in rows if r['fmt'] == ref and r['rate'] == rate
                                            and (r['axis'], r['value']) == k)}
    return out


def summary(rows):
    """[(name, rate, kbps, fails at A1's points, worst there, worst by corner)]."""
    good = a1_points(rows)
    names = sorted({r['fmt'] for r in rows})
    out = []
    for n in names:
        base = n.split('/')[0]
        f = next((x for x in CONTROLS + RL_FORMATS + BURST_FORMATS if fmt_name(x) == base), None)
        kb = fmt_kbps(f)
        for rate in (44100, 48000):
            rs = [r for r in rows if r['fmt'] == n and r['rate'] == rate]
            at = [r for r in rs if (r['axis'], r['value']) in good[rate]]
            fails = len({(r['axis'], r['value']) for r in at if not r['ok']})
            worst = min(r['worst'] for r in at)
            corners = {}
            for c in ('base', 'mild', 'middling', 'harsh'):
                cr = [r for r in rs if (r['axis'] == 'corner' and r['value'] == c) or (c == 'base' and r['axis'] == 'base')]
                corners[c] = (sum(not r['ok'] for r in cr), len(cr), min(r['worst'] for r in cr))
            out.append((n, rate, kb, fails, worst, corners, len(good[rate])))
    return out


def report(rows, lengths=None):
    lines = []
    s = summary(rows)
    lines.append('| format | kHz | kbps | points A1 passes, failed | worst there (T) | base | mild | middling | harsh |')
    lines.append('|---|---|---|---|---|---|---|---|---|')
    for n, rate, kb, fails, worst, cor, npts in s:
        lines.append(f'| {n} | {rate / 1000:g} | {kb:.1f} | {fails}/{npts} | '
                     f'{worst:.0f} | ' + ' | '.join(cell(cor[c]) for c in ('base', 'mild', 'middling', 'harsh')) + ' |')
    lines.append('')
    # run errors by length
    for fmtn in ('RL96k8', 'RL120k8'):
        for rate in (44100, 48000):
            lines.append(f'Run errors, {fmtn} at {rate / 1000:g} kHz, 48K, seed 0: mean (min to max) T by run length')
            lines.append('')
            pts = [('base', ''), ('in_highpass_hz', 0.0), ('in_highpass_hz', 200.0), ('in_lowpass_hz', 7000.0),
                   ('offset', 0.3), ('corner', 'harsh')]
            ks = list(range(1, 9))
            lines.append('| point | ' + ' | '.join(str(k) for k in ks) + ' |')
            lines.append('|---|' + '---|' * len(ks))
            for a, v in pts:
                r = next((r for r in rows if r['fmt'] == fmtn and r['rate'] == rate and r['seed'] == 0
                          and r['machine'] == '48k' and (r['axis'], r['value']) == (a, v)), None)
                if not r or 'runs' not in r:
                    continue
                cells_ = []
                for k in ks:
                    x = r['runs'].get(str(k))
                    cells_.append(f'{x[1]:+.1f} ({x[2]:+.0f} to {x[3]:+.0f})' if x else '')
                lines.append(f'| {a} {v} | ' + ' | '.join(cells_) + ' |')
            lines.append('')
    if lengths:
        lines.append('Burst length on machine-matched tapes (sync-corrected): worst margin, T')
        lines.append('')
        pts = sorted({(r['axis'], str(r['value'])) for r in lengths}, key=str)
        lines.append('| cell | bits | machine | ' + ' | '.join(f'{a} {v}' for a, v in pts) + ' |')
        lines.append('|---|---|---|' + '---|' * len(pts))
        for c in sorted({r['c'] for r in lengths}):
            for b in LENGTH_BITS:
                for m in ('48k', 'plus3'):
                    cs = []
                    for a, v in pts:
                        rs = [r for r in lengths if r['c'] == c and r['bits'] == b and r['machine'] == m
                              and (r['axis'], str(r['value'])) == (a, v)]
                        cs.append(cell((sum(not r['ok'] for r in rs), len(rs), min(r['worst'] for r in rs))))
                    lines.append(f'| {c} | {b} | {m} | ' + ' | '.join(cs) + ' |')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--bytes', type=int, default=1024)
    ap.add_argument('--json')
    ap.add_argument('--formats', help='comma-separated names, default all')
    ap.add_argument('--report', help='instead: the write-up tables from this JSON (and its -lengths.json)')
    ap.add_argument('--lengths', help='instead: burst length on machine-matched tapes, JSON to this file')
    args = ap.parse_args(argv)
    if args.report:
        rows = json.load(open(args.report))
        ln = json.load(open(args.report.replace('.json', '-lengths.json'))) if os.path.exists(
            args.report.replace('.json', '-lengths.json')) else None
        print(report(rows, ln))
        return
    if args.lengths:
        rows = length_rows(args.seeds)
        with open(args.lengths, 'w') as f:
            json.dump(rows, f)
        return
    formats = CONTROLS + RL_FORMATS + BURST_FORMATS
    if args.formats:
        keep = args.formats.split(',')
        formats = [f for f in formats if fmt_name(f) in keep]
    rows = sweep_rows(formats, args.seeds, args.bytes)
    if args.json:
        with open(args.json, 'w') as f:
            json.dump(rows, f)
    names = sorted({r['fmt'] for r in rows})
    tab = worst_table(rows, names)
    pts = [(a, v) for a, v, _ in points()]
    print('| format | kHz | ' + ' | '.join(f'{a} {v}'.strip() for a, v in pts) + ' |')
    print('|' + '---|' * (len(pts) + 2))
    for n in names:
        for rate in (44100, 48000):
            print(f'| {n} | {rate / 1000:g} | ' + ' | '.join(cell(tab[n][(a, v, rate)]) for a, v in pts) + ' |')


if __name__ == '__main__':
    main()
