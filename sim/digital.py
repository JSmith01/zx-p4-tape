"""A digital player between a pulse list and the Spectrum's EAR bit.

The cassette model is channel.py; this one is for a CD or a lossless file
played at 44.1 or 48 kHz. The signal meets, in order:

  writer     the pulse list rendered band-limited to 16-bit samples: every
             edge is a windowed-sinc step, so an edge can sit anywhere
             between two samples (render(); dig/digtape.py writes the same
             samples to a WAV)
  player     sample clock error, the DAC's reconstruction filter (a
             windowed sinc at the Nyquist frequency, 4x oversampled here),
             the output's AC coupling
  Spectrum   the EAR input's AC coupling, an optional low-pass, the signal
             level, polarity, and a comparator with an offset and
             hysteresis
  machine    its clock: edge times come out in the machine's T-states

None of the analog values are measured on a real Spectrum or player: they
are parameters with stated defaults, and every result built on them is a
simulation. Level, offset and hysteresis are in units of the written
square wave's peak (the 'level' scales the signal, offset and hysteresis
stay where they are), as in channel.py.

The comparator works on the 4x oversampled waveform and places each
crossing by cubic interpolation, to well under a T-state.
"""

from dataclasses import dataclass, replace
import math

TAPE_CLOCK = 3_500_000          # the T-states pulse lengths are written in
CLOCK_48 = 3_500_000
CLOCK_128 = 3_546_900
OVERSAMPLE = 4


def _bessel_i0(x):
    s, t, k = 1.0, 1.0, 1
    while t > 1e-12 * s:
        t *= (x / (2 * k)) ** 2
        s += t
        k += 1
    return s


def _kaiser(x, half, beta):
    """Kaiser window at x in [-half, half]."""
    r = x / half
    if abs(r) >= 1:
        return 0.0
    return _bessel_i0(beta * math.sqrt(1 - r * r)) / _bessel_i0(beta)


def _sinc_lp(x, fc):
    """Ideal low-pass impulse response, cutoff fc (cycles a sample), at x samples."""
    if x == 0:
        return 2 * fc
    return math.sin(2 * math.pi * fc * x) / (math.pi * x)


# ---------------------------------------------------------------- writer

WRITER_CUTOFF = 0.45            # of the sample rate: where the step's spectrum is half
WRITER_HALF = 24                # samples each side of an edge
WRITER_BETA = 7.0
STEP_RES = 256                  # table points a sample


_step_tables = {}


def step_table(cutoff=WRITER_CUTOFF, half=WRITER_HALF, beta=WRITER_BETA):
    """The band-limited unit step, sampled every 1/STEP_RES sample from -half
    to +half: the running integral of a Kaiser-windowed sinc, scaled to end at 1."""
    key = (cutoff, half, beta)
    if key not in _step_tables:
        n = 2 * half * STEP_RES
        dx = 1 / STEP_RES
        acc, out = 0.0, [0.0]
        prev = _sinc_lp(-half, cutoff) * _kaiser(-half, half, beta)
        for i in range(1, n + 1):
            x = -half + i * dx
            v = _sinc_lp(x, cutoff) * _kaiser(x, half, beta)
            acc += (prev + v) * dx / 2
            out.append(acc)
            prev = v
        out = [v / acc for v in out]
        _step_tables[key] = out
    return _step_tables[key]


def _impulse_table(cutoff=WRITER_CUTOFF, half=WRITER_HALF, beta=WRITER_BETA):
    """The step's slope (a sample's worth of rise per sample), on the step table's points."""
    key = ('h', cutoff, half, beta)
    if key not in _step_tables:
        st = step_table(cutoff, half, beta)
        res = STEP_RES
        _step_tables[key] = [0.0] + [(st[i + 1] - st[i - 1]) * res / 2 for i in range(1, len(st) - 1)] + [0.0]
    return _step_tables[key]


def precompensate(pos, levels, rounds=6):
    """Move the edges between two non-zero levels so that the band-limited
    wave crosses the middle of the two levels exactly where pos says.

    Each band-limited step rings, so a short pulse between long ones comes
    out with its crossings moved (by up to 20 T at 44.1 kHz for 120 T
    pulses). The writer knows its own wave, so it can take that out: a few
    rounds of Newton steps, each edge on its own. Returns the new positions."""
    st, ht = step_table(), _impulse_table()
    half, res = WRITER_HALF, STEP_RES
    last = len(st) - 1
    target = list(pos)
    p = list(pos)
    n = len(p)
    d = [levels[i + 1] - levels[i] for i in range(n)]
    for _ in range(rounds):
        worst = 0.0
        newp = list(p)
        lo = 0
        for i in range(1, n - 1):
            a, b = levels[i], levels[i + 1]
            if not a or not b:
                continue
            t = target[i]
            while p[lo] < t - half:
                lo += 1
            y = levels[lo] - (a + b) / 2
            dy = 0.0
            j = lo
            while j < n and p[j] < t + half:
                u = (t - p[j] + half) * res
                iu = int(u)
                if iu >= last:
                    y += d[j]
                else:
                    f = u - iu
                    y += d[j] * (st[iu] + (st[iu + 1] - st[iu]) * f)
                    dy += d[j] * (ht[iu] + (ht[iu + 1] - ht[iu]) * f)
                j += 1
            if dy:
                err = -y / dy                    # the crossing is this far after the target
                newp[i] = p[i] - err
                worst = max(worst, abs(err))
        p = newp
        if worst < 1e-4:
            break
    return p


def edge_times(pulses, rate, clock=TAPE_CLOCK, lead=0.0):
    """Edge positions in samples: before pulse 0 and after each pulse."""
    k = rate / clock
    t = lead * rate
    out = [t]
    for p in pulses:
        t += p * k
        out.append(t)
    return out


def render(pulses, rate=44100, amplitude=0.5, clock=TAPE_CLOCK, lead=0.05, tail=0.05,
           bandlimit=True, quantize=16, precomp=True):
    """Samples (floats in [-1, 1], quantized to `quantize` bits unless 0) of a
    pulse list: silence, then pulse 0 high, pulse 1 low, ..., then silence.
    Every level change is a band-limited step at its exact time. With
    bandlimit False the edges snap to the nearest sample boundary instead
    (a plain square wave of whole samples, as most tape-to-WAV tools write).
    With precomp the band-limited edges are moved so that the wave crosses
    zero at the written times (precompensate())."""
    pos = edge_times(pulses, rate, clock, lead)
    n = int(pos[-1] + tail * rate) + 1
    x = [0.0] * n
    # Levels: 0, +a, -a, ..., then 0 after the last pulse.
    levels = [0.0] + [amplitude if i % 2 == 0 else -amplitude for i in range(len(pulses))] + [0.0]
    if bandlimit and precomp:
        pos = precompensate(pos, levels)
    if not bandlimit:
        for i in range(len(pos)):
            a = int(round(pos[i]))
            b = int(round(pos[i + 1])) if i + 1 < len(pos) else n
            v = levels[i + 1]
            for k in range(max(a, 0), min(b, n)):
                x[k] = v
    else:
        table = step_table()
        half, res = WRITER_HALF, STEP_RES
        # The staircase: each sample takes the level after the last edge at or before it.
        j = 0
        cur = 0.0
        for k in range(n):
            while j < len(pos) and pos[j] <= k:
                j += 1
                cur = levels[j]
            x[k] = cur
        # Then each edge's residual: band-limited step minus hard step.
        last = len(table) - 1
        for i, p in enumerate(pos):
            d = levels[i + 1] - levels[i]
            if not d:
                continue
            k0 = max(int(math.floor(p - half)) + 1, 0)
            k1 = min(int(math.ceil(p + half)), n)
            for k in range(k0, k1):
                u = (k - p + half) * res
                iu = int(u)
                if iu >= last:
                    s = 1.0
                else:
                    f = u - iu
                    s = table[iu] + (table[iu + 1] - table[iu]) * f
                x[k] += d * (s - (1.0 if k >= p else 0.0))
    if quantize:
        q = (1 << (quantize - 1)) - 1
        clipped = 0
        for k, v in enumerate(x):
            r = round(v * q)
            if r > q:
                r, clipped = q, clipped + 1
            elif r < -q:
                r, clipped = -q, clipped + 1
            x[k] = r / q
        if clipped:
            raise ValueError(f'{clipped} samples clipped: lower the amplitude')
    return x


# ---------------------------------------------------------------- player and Spectrum

@dataclass(frozen=True)
class Player:
    rate: int = 44100
    bits: int = 16
    bandlimit: bool = True          # False: whole-sample edges (the baseline)
    precomp: bool = True            # the writer moves edges to cancel its own ringing
    amplitude: float = 0.5          # written square, of full scale (short pulses peak near 1.9x)
    rate_error: float = 0.0         # +1e-4: the player's clock runs 100 ppm fast
    out_highpass_hz: float = 5.0    # player output coupling (unmeasured)
    in_highpass_hz: float = 50.0    # EAR input coupling (unmeasured)
    in_lowpass_hz: float = 0.0      # EAR input low-pass, first order; 0 = none (unmeasured)
    level: float = 1.0              # signal peak at the comparator, re the written peak
    offset: float = 0.0             # comparator threshold, same units
    hysteresis: float = 0.0         # total width, same units
    invert: bool = False
    clock: int = CLOCK_48           # the machine's clock
    clock_error: float = 0.0        # +0.001: the machine runs 0.1% fast

    def but(self, **changes):
        return replace(self, **changes)


DAC_HALF = 32
DAC_BETA = 8.0
_dac_phases = {}


def dac_phases(m=OVERSAMPLE, half=DAC_HALF, beta=DAC_BETA):
    """Polyphase taps of the DAC's interpolator: phase p (1..m-1) gives the
    waveform at n + p/m from x[n-half+1 .. n+half]. A Nyquist filter, so the
    samples themselves pass unchanged."""
    key = (m, half, beta)
    if key not in _dac_phases:
        out = {}
        for p in range(1, m):
            frac = p / m
            taps = [_sinc_lp(frac - j, 0.5) * _kaiser(frac - j, half, beta)
                    for j in range(-half + 1, half + 1)]
            s = sum(taps)
            out[p] = [t / s for t in taps]
        _dac_phases[key] = out
    return _dac_phases[key]


def reconstruct(x, m=OVERSAMPLE):
    """The DAC's output, m points a sample."""
    phases = dac_phases(m)
    half = DAC_HALF
    pad = [0.0] * half
    xp = pad + list(x) + pad
    n = len(x)
    y = [0.0] * (n * m)
    y[0::m] = x
    for p, taps in phases.items():
        rt = taps                          # x[n-half+1+i] * taps[i]
        col = [0.0] * n
        for k in range(n):
            w = xp[k + 1:k + 1 + 2 * half]
            col[k] = sum(map(float.__mul__, rt, w))
        y[p::m] = col
    return y


def highpass(y, fc, fs):
    """First-order RC high-pass, bilinear with the corner pre-warped."""
    if not fc:
        return y
    k = math.tan(math.pi * fc / fs)
    b0 = 1 / (1 + k)
    a1 = (k - 1) / (1 + k)
    out = [0.0] * len(y)
    xp = yp = 0.0
    for i, v in enumerate(y):
        yp = b0 * (v - xp) - a1 * yp
        xp = v
        out[i] = yp
    return out


def lowpass(y, fc, fs):
    """First-order RC low-pass, bilinear with the corner pre-warped."""
    if not fc:
        return y
    k = math.tan(math.pi * fc / fs)
    b0 = k / (1 + k)
    a1 = (k - 1) / (1 + k)
    out = [0.0] * len(y)
    xp = yp = 0.0
    for i, v in enumerate(y):
        yp = b0 * (v + xp) - a1 * yp
        xp = v
        out[i] = yp
    return out


def analog(x, player):
    """The waveform at the comparator's input, OVERSAMPLE points a sample."""
    fs = player.rate * OVERSAMPLE
    y = reconstruct(x)
    y = highpass(y, player.out_highpass_hz, fs)
    y = highpass(y, player.in_highpass_hz, fs)
    y = lowpass(y, player.in_lowpass_hz, fs)
    return y


def _cubic_root(y0, y1, y2, y3, thr):
    """Where the cubic through (-1,y0) (0,y1) (1,y2) (2,y3) crosses thr in [0,1]."""
    a = (-y0 + 3 * y1 - 3 * y2 + y3) / 6
    b = (y0 - 2 * y1 + y2) / 2
    c = (-2 * y0 - 3 * y1 + 6 * y2 - y3) / 6
    d = y1 - thr
    if d == 0:
        return 0.0
    lo, hi = 0.0, 1.0
    flo = d
    for _ in range(30):
        mid = (lo + hi) / 2
        f = ((a * mid + b) * mid + c) * mid + d
        if (f > 0) == (flo > 0):
            lo, flo = mid, f
        else:
            hi = mid
    return (lo + hi) / 2


def comparator(y, player):
    """Edge times (in OVERSAMPLE-rate points) and the level before the first."""
    g = player.level / player.amplitude * (-1.0 if player.invert else 1.0)
    up = player.offset + player.hysteresis / 2
    down = player.offset - player.hysteresis / 2
    high = g * y[0] > player.offset
    first = high
    edges = []
    n = len(y)
    for k in range(1, n):
        v = g * y[k]
        if high:
            if v < down:
                y0 = g * y[k - 2] if k >= 2 else g * y[k - 1]
                y3 = g * y[k + 1] if k + 1 < n else v
                edges.append(k - 1 + _cubic_root(y0, g * y[k - 1], v, y3, down))
                high = False
        elif v > up:
            y0 = g * y[k - 2] if k >= 2 else g * y[k - 1]
            y3 = g * y[k + 1] if k + 1 < n else v
            edges.append(k - 1 + _cubic_root(y0, g * y[k - 1], v, y3, up))
            high = True
    return edges, first


def to_tstates(points, player, lead=0.0):
    """Oversampled positions to the machine's T-states, with clock errors."""
    sample_s = 1 / (player.rate * (1 + player.rate_error) * OVERSAMPLE)
    k = sample_s * player.clock * (1 + player.clock_error)
    return [p * k for p in points]


class Rendering:
    """The samples and the comparator's input for one pulse list and one
    player, kept so that level, offset, hysteresis, polarity and clocks can
    be swept without rendering again."""

    def __init__(self, pulses, player=Player(), lead=0.05, tail=0.05):
        self.player, self.pulses = player, list(pulses)
        self.samples = render(pulses, player.rate, player.amplitude, lead=lead, tail=tail,
                              bandlimit=player.bandlimit, quantize=player.bits,
                              precomp=player.precomp)
        self.wave = analog(self.samples, player)
        self.lead = lead

    def signal(self, player=None):
        """(edge T-states, level before the first edge, end T) as harness.Ear takes."""
        p = player or self.player
        for f in ('rate', 'bits', 'bandlimit', 'precomp', 'amplitude', 'out_highpass_hz', 'in_highpass_hz',
                  'in_lowpass_hz'):
            if getattr(p, f) != getattr(self.player, f):
                raise ValueError(f'{f} needs a new Rendering')
        pts, first = comparator(self.wave, p)
        edges = to_tstates(pts, p)
        end = to_tstates([len(self.wave)], p)[0]
        return edges, first, end

    def nominal(self, player=None):
        """Where the written edges are, in the same T-states (no filters)."""
        p = player or self.player
        return to_tstates([v * OVERSAMPLE for v in edge_times(self.pulses, p.rate, lead=self.lead)], p)


class Samples(Rendering):
    """A Rendering of samples read from a file (a WAV the writer made)."""

    def __init__(self, samples, player=Player()):
        self.player, self.pulses, self.lead = player, None, 0.0
        self.samples = list(samples)
        self.wave = analog(self.samples, player)


def play(pulses, player=Player(), lead=0.05, tail=0.05):
    """The EAR signal for a pulse list: (edge T-states, initial level, end T)."""
    return Rendering(pulses, player, lead, tail).signal()


def ideal(pulses, clock=CLOCK_48, lead=0.05):
    """Edges with no channel at all: the pulse list at the machine's clock."""
    t = lead * clock
    edges = [t]
    scale = clock / TAPE_CLOCK
    for p in pulses:
        t += p * scale
        edges.append(t)
    return edges, False, t + 0.05 * clock
