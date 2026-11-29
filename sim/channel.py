"""A cassette deck between the mastered pulses and the Spectrum's EAR bit.

The pulses go through, in the order the signal meets them:

  motor      constant speed error, wow (slow) and flutter (fast) as speed
             modulation, white edge jitter
  tape       dropouts (the oxide loses contact: the level dips for a few ms)
  head       azimuth error, a moving average across the gap's skew in time,
             which nulls the response at 1/azimuth
  hiss       white noise added before the replay response
  replay     2nd-order Butterworth low-pass (head wear, cheap amplifier)
             and a 1st-order high-pass (AC coupling into EAR)
  mains      50 Hz hum
  EAR        a comparator: level, threshold offset, optional hysteresis

The square wave is rendered with box anti-aliasing at FS, so edge positions
survive sampling; the comparator interpolates its crossings, and the result
is a list of edge times in the machine's T-states.
"""

from dataclasses import dataclass, replace
import math
import random

TAPE_CLOCK = 3_500_000          # the T-states the pulses are mastered in
FS = 3_500_000 / 32             # simulation sample rate, 109375 Hz
CLOCK_48 = 3_500_000
CLOCK_128 = 3_546_900


@dataclass(frozen=True)
class Deck:
    speed: float = 0.0          # +0.05: tape runs 5% fast, pulses 5% shorter
    wow: float = 0.0            # peak speed deviation of the slow component
    wow_hz: float = 0.8
    flutter: float = 0.0        # peak speed deviation of the fast component
    flutter_hz: float = 22.0
    jitter_us: float = 0.0      # rms white jitter of every edge
    dropouts_per_s: float = 0.0
    dropout_depth: float = 0.15 # amplitude left at the bottom of a dropout
    dropout_ms: float = 2.0     # mean width
    azimuth_us: float = 0.0     # skew across the track; first null at 1/azimuth
    snr_db: float = 60.0        # hiss, rms after the replay filters, re signal peak
    lowpass_hz: float = 12000.0
    highpass_hz: float = 20.0
    hum: float = 0.0            # 50 Hz amplitude re signal peak
    level: float = 1.0          # signal peak at the comparator
    offset: float = 0.0         # comparator threshold, same units
    hysteresis: float = 0.0
    invert: bool = False
    clock: int = CLOCK_128

    def but(self, **changes):
        return replace(self, **changes)


# Reference decks: good is a healthy deck, worn and bad are what an 80s
# player that has done thousands of loads can be like. They were tuned so
# that the ROM loader gets a 2 KB block through worn about 9 times in 10
# and through bad about 1 time in 5: decks people still loaded games on.
GOOD = Deck(speed=0.01, wow=0.002, flutter=0.001, jitter_us=1.0, snr_db=40,
            lowpass_hz=10000, highpass_hz=30, offset=0.05)
WORN = Deck(speed=-0.04, wow=0.006, flutter=0.003, jitter_us=3.0, snr_db=26,
            lowpass_hz=5500, azimuth_us=60, highpass_hz=60, offset=0.2,
            dropouts_per_s=0.3, dropout_depth=0.3, hum=0.03)
BAD = Deck(speed=-0.08, wow=0.012, flutter=0.006, jitter_us=6.0, snr_db=20,
           lowpass_hz=3500, azimuth_us=110, highpass_hz=120, offset=0.35,
           dropouts_per_s=0.2, dropout_depth=0.25, hum=0.06)
DECKS = {'good': GOOD, 'worn': WORN, 'bad': BAD}


def warp(pulses, deck, rng):
    """Edge times in seconds of playback, after the motor's speed errors."""
    phase_w = rng.uniform(0, 2 * math.pi)
    phase_f = rng.uniform(0, 2 * math.pi)
    w = 2 * math.pi * deck.wow_hz
    f = 2 * math.pi * deck.flutter_hz
    t_rec = 0.0
    t_play = 0.0
    edges = []
    jitter = deck.jitter_us * 1e-6
    for p in pulses:
        d = p / TAPE_CLOCK
        mid = t_rec + d / 2
        s = (1 + deck.speed + deck.wow * math.sin(w * mid + phase_w)
             + deck.flutter * math.sin(f * mid + phase_f))
        t_rec += d
        t_play += d / s
        edges.append(t_play + (rng.gauss(0, jitter) if jitter else 0.0))
    return edges


def render(edges, lead, tail):
    """Box-filtered +-1 square wave that starts low, flips at every edge."""
    end = lead + edges[-1] + tail
    n = int(end * FS) + 1
    out = [0.0] * n
    level = -1.0
    t = 0.0
    for e in [lead + v for v in edges] + [end]:
        k0, k1 = int(t * FS), int(e * FS)
        if k0 == k1:
            out[k0] += level * (e - t) * FS
        else:
            out[k0] += level * ((k0 + 1) / FS - t) * FS
            for k in range(k0 + 1, k1):
                out[k] = level
            if k1 < n:
                out[k1] += level * (e - k1 / FS) * FS
        t = e
        level = -level
    return out


def dropouts(x, deck, rng):
    if not deck.dropouts_per_s:
        return
    t = 0.0
    total = len(x) / FS
    while True:
        t += rng.expovariate(deck.dropouts_per_s)
        if t >= total:
            return
        width = rng.expovariate(1 / deck.dropout_ms) * 1e-3 + 0.2e-3
        lo, hi = int((t - width) * FS), int((t + width) * FS)
        for k in range(max(lo, 0), min(hi, len(x))):
            # raised cosine dip, depth at the centre
            g = 0.5 + 0.5 * math.cos(math.pi * (k / FS - t) / width)
            x[k] *= 1 - (1 - deck.dropout_depth) * g


def moving_average(x, width_s):
    w = width_s * FS
    if w < 1:
        return x
    n = int(w)
    frac = w - n                 # the last tap gets the fractional weight
    out = [0.0] * len(x)
    acc = 0.0
    for k, v in enumerate(x):
        acc += v
        if k >= n:
            acc -= x[k - n]
        tail = x[k - n] if k >= n else 0.0
        out[k] = (acc + frac * tail) / w
    return out


def biquad_lowpass(fc):
    k = math.tan(math.pi * fc / FS)
    q = 1 / math.sqrt(2)
    norm = 1 / (1 + k / q + k * k)
    b0 = k * k * norm
    return b0, 2 * b0, b0, 2 * (k * k - 1) * norm, (1 - k / q + k * k) * norm


def lowpass(x, fc):
    b0, b1, b2, a1, a2 = biquad_lowpass(fc)
    x1 = x2 = y1 = y2 = 0.0
    out = [0.0] * len(x)
    for k, v in enumerate(x):
        y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, y
        out[k] = y
    return out


def highpass(x, fc):
    a = 1 / (1 + 2 * math.pi * fc / FS)
    out = [0.0] * len(x)
    prev_x = prev_y = 0.0
    for k, v in enumerate(x):
        prev_y = a * (prev_y + v - prev_x)
        prev_x = v
        out[k] = prev_y
    return out


def replay(x, deck):
    if deck.lowpass_hz:
        x = lowpass(x, deck.lowpass_hz)
    if deck.highpass_hz:
        x = highpass(x, deck.highpass_hz)
    return x


_noise_gain = {}


def noise_gain(deck):
    """rms out of the azimuth + replay filters for unit white noise in."""
    key = (deck.azimuth_us, deck.lowpass_hz, deck.highpass_hz)
    if key not in _noise_gain:
        rng = random.Random(0)
        x = [rng.gauss(0, 1) for _ in range(40000)]
        y = replay(x, deck)[2000:]
        _noise_gain[key] = math.sqrt(sum(v * v for v in y) / len(y))
    return _noise_gain[key]


def comparator(x, deck, lead):
    """Edge times in machine T-states, and the level before the first one."""
    thr = deck.offset
    h = deck.hysteresis / 2
    sign = -1.0 if deck.invert else 1.0
    gain = deck.level * sign
    hum = deck.hum * deck.level
    w = 2 * math.pi * 50 / FS
    to_t = deck.clock / FS
    y_prev = gain * x[0]
    high = y_prev > thr
    first = high
    edges = []
    for k in range(1, len(x)):
        y = gain * x[k] + (hum * math.sin(w * k) if hum else 0.0)
        if high:
            limit = thr - h
            if y < limit:
                frac = (y_prev - limit) / (y_prev - y)
                edges.append((k - 0.5 + frac) * to_t)
                high = False
        else:
            limit = thr + h
            if y > limit:
                frac = (limit - y_prev) / (y - y_prev)
                edges.append((k - 0.5 + frac) * to_t)
                high = True
        y_prev = y
    return edges, first


def play(pulses, deck, seed=0, lead=0.3, tail=0.6):
    """The EAR signal for a pulse list: (edge T-states, initial level, end T)."""
    rng = random.Random(seed)
    times = warp(pulses, deck, rng)
    x = render(times, lead, tail)
    dropouts(x, deck, rng)
    if deck.azimuth_us:
        x = moving_average(x, deck.azimuth_us * 1e-6)
    if deck.snr_db < 100:
        sigma = 10 ** (-deck.snr_db / 20) / noise_gain(deck)
        g = rng.gauss
        x = [v + g(0, sigma) for v in x]
    x = replay(x, deck)
    edges, first = comparator(x, deck, lead)
    return edges, first, len(x) / FS * deck.clock


def ideal(pulses, clock=CLOCK_48, lead=0.3):
    """Edges with no deck at all: the TZX as an emulator would play it."""
    t = lead * clock
    edges = []
    scale = clock / TAPE_CLOCK
    for p in pulses:
        t += p * scale
        edges.append(t)
    return edges, False, t + 0.6 * clock
