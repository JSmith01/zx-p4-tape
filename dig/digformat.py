"""The digital max-speed format (experiment), in Python: profiles, the pulse
list of a block, its check, and a reference reader.

A block on the tape, every length in T-states at 3.5 MHz:

  pilot       PILOT halves in pairs; both halves of pair k are
              pilot_half + 3 * (k % 13) T (the dither spreads the loader's
              sampling phase, so its offset measurement averages well)
  sync        a short half sync_a, then a half sync_b
  check       two bytes, c1 and c2 (below)
  data        the bytes, each four symbols, most significant pair first;
              symbol k (0-3) is one half of h + k * D T
  terminator  one half of term T, then silence

Halves alternate in level throughout. A byte is four halves, so every byte
starts on the same level; which level that is the loader learns from the
sync.

The check is a Fletcher-style pair of 8-bit sums: s1 += byte, s2 += s1,
both mod 256, over c1, c2 and the data. c1 and c2 are chosen so that both
sums end at zero. No other redundancy: the format is for a digital player,
which has no dropouts, and a bad load is simply reported.

Profiles A1-A8 are band-limited: the WAV places each edge between samples
(sim/digital.py), so lengths are exact T-states at any sample rate. W44 and
W48 are the whole-sample baseline: halves of 2, 3, 4 and 5 samples, read by
the same loader.
"""

from dataclasses import dataclass

CLOCK = 3_500_000
PILOT = 1024                 # pilot halves
DITHER_STEP, DITHER_N = 3, 13


@dataclass(frozen=True)
class Profile:
    name: str
    h: float                 # the shortest half
    D: float                 # the step between the four lengths
    bandlimit: bool = True   # False: whole-sample edges (the W baselines)
    rate: int = 0            # W: the sample rate the lengths are whole samples of
    pilot_half: int = 720
    sync_a: int = 360
    sync_b: int = 480

    @property
    def halves(self):
        return [self.h + k * self.D for k in range(4)]

    @property
    def term(self):
        return 2 * (self.h + 4 * self.D)

    @property
    def mean_bit_t(self):
        return (self.h + 1.5 * self.D) / 2

    @property
    def kbps(self):
        return CLOCK / self.mean_bit_t / 1000


def _whole(name, rate):
    s = CLOCK / rate
    return Profile(name, 2 * s, s, bandlimit=False, rate=rate)


PROFILES = {
    'A1': Profile('A1', 144, 72),
    'A2': Profile('A2', 144, 48),
    'A3': Profile('A3', 120, 48),
    'A4': Profile('A4', 96, 48),
    # Between A1 and A2, added after the first sweep (docs/experiments/digital-max-speed.md)
    'A5': Profile('A5', 120, 72),
    'A6': Profile('A6', 120, 64),
    'A7': Profile('A7', 144, 64),
    'A8': Profile('A8', 96, 72),
    # Slower, for a Bluetooth link (SBC) and a deck amplifier before the EAR
    # input (docs/experiments/bluetooth-deck.md)
    'BT1': Profile('BT1', 144, 128),
    'BT2': Profile('BT2', 240, 160),
    'W44': _whole('W44', 44100),
    'W48': _whole('W48', 48000),
}
DEFAULT = 'A1'


def profile(p):
    return PROFILES[p] if isinstance(p, str) else p


def fletcher(data, s1=0, s2=0):
    for b in data:
        s1 = (s1 + b) & 255
        s2 = (s2 + s1) & 255
    return s1, s2


def check_bytes(data):
    """c1, c2 such that the sums over c1, c2, data are both zero.

    After c1, c2 and n data bytes, s1 = c1 + c2 + S and
    s2 = (n + 2) c1 + (n + 1) c2 + T, with S and T the sums of the data
    alone; the determinant of that 2x2 system is -1, so there is always
    exactly one answer."""
    n = len(data)
    S, T = fletcher(data)
    A = -S & 255                       # c1 + c2
    B = -T & 255                       # (n + 2) c1 + (n + 1) c2
    c1 = (B - (n + 1) * A) & 255
    c2 = (A - c1) & 255
    assert fletcher(bytes([c1, c2]) + bytes(data)) == (0, 0)
    return c1, c2


def symbols(data):
    out = []
    for b in data:
        out += [b >> 6, b >> 4 & 3, b >> 2 & 3, b & 3]
    return out


def pilot_pulses(p, n=PILOT):
    out = []
    for k in range(n // 2):
        q = p.pilot_half + DITHER_STEP * (k % DITHER_N)
        out += [q, q]
    return out


def block_pulses(data, prof=DEFAULT, pilot=PILOT):
    """The halves of one block, in T-states (floats for the W profiles)."""
    p = profile(prof)
    if not 1 <= len(data) <= 65533:
        raise ValueError('a block holds 1 to 65533 bytes')
    body = bytes(check_bytes(data)) + bytes(data)
    lengths = p.halves
    return (pilot_pulses(p, pilot) + [p.sync_a, p.sync_b]
            + [lengths[s] for s in symbols(body)] + [p.term])


def data_start(pilot=PILOT):
    """Index of the first check half in block_pulses."""
    return pilot + 2


def duration(pulses):
    return sum(pulses) / CLOCK


def read(edges, prof=DEFAULT, clock=CLOCK, pilot=PILOT):
    """A reference reader for edge times (T at `clock`) that start at the
    tape's first edge: the nearest length for every data half, then the
    check. Returns the data or raises ValueError. For checking writers; the
    Z80 loader is dig/gen_loader.py."""
    p = profile(prof)
    k = CLOCK / clock
    halves = [(b - a) * k for a, b in zip(edges, edges[1:])]
    i = data_start(pilot)
    syms = []
    while i < len(halves):
        x = halves[i]
        if x > p.h + 3.5 * p.D:
            break
        syms.append(min(range(4), key=lambda s: abs(p.halves[s] - x)))
        i += 1
    if len(syms) % 4:
        raise ValueError('the data does not end on a byte')
    body = bytes(syms[j] << 6 | syms[j + 1] << 4 | syms[j + 2] << 2 | syms[j + 3]
                 for j in range(0, len(syms), 4))
    if len(body) < 3 or fletcher(body) != (0, 0):
        raise ValueError('check failed')
    return body[2:]
