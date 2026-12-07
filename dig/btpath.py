#!/usr/bin/env python3
"""A1 through a Bluetooth link and a cassette deck's playback amplifier.

A reporter's +2 loads ROM-speed tapes from a phone through a Bluetooth
receiver whose output is soldered to a transistor collector on the deck's
board, but not A1. This puts the two things that path adds in front of the
player model (sim/digital.py) and the Z80 loader:

  codec   the WAV the writer makes, as a phone sends it over A2DP: encoded
          and decoded by ffmpeg (SBC at the usual bitpools, Apple's AAC as
          an iPhone sends it, aptX), mono in both channels, decoded to
          16 bits as the receiver's DAC gets it
  deck    what follows the injection point: a second-order low-pass (the
          deck's amplifier and filters, made for tape's 5-10 kHz), an extra
          coupling, and optionally the playback equaliser (3180/120 us), for
          an injection before it

The receiver's DAC and output, and the EAR comparator, are the player
model's as they are. Each point renders a 1 KB A1 block, plays it into the
loader on a 48K and a 128K, and reports the worst margin (dig/eye.py) and
the channel's error on the data halves, as dig/sweep.py does. Simulation
only: none of the deck's values are measured, and ffmpeg's SBC encoder is
not a phone's.

    python3 dig/btpath.py [--seeds 2] [--bytes 1024] [--json out.json]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'sim')]
import digformat                                        # noqa: E402
import digital                                          # noqa: E402
import digrun                                           # noqa: E402
import eye                                              # noqa: E402

# name: (ffmpeg encoder args, container extension)
CODECS = {
    'none': None,
    'sbc 328k': (['-c:a', 'sbc', '-b:a', '328k'], 'sbc'),     # bitpool 53, "high quality"
    'sbc 229k': (['-c:a', 'sbc', '-b:a', '229k'], 'sbc'),     # bitpool 35, "middle quality"
    'aac 256k': (['-c:a', 'aac_at', '-b:a', '256k'], 'm4a'),  # Apple's encoder, as an iPhone
    'aptx': (['-c:a', 'aptx'], 'aptx'),
}

# name: dict of deck stages
DECKS = {
    'wired': {},
    'lp 15k': dict(lp2=15000),
    'lp 10k': dict(lp2=10000),
    'lp 7k': dict(lp2=7000),
    'lp 5k': dict(lp2=5000),
    'hp 200': dict(hp=200),
    'eq 120us': dict(eq=True),
    'lp 10k hp 200': dict(lp2=10000, hp=200),
}


# ---------------------------------------------------------------- codec

def _write_wav(path, x, rate):
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b''.join(struct.pack('<hh', s, s) for s in (round(v * 32767) for v in x)))


def _read_wav(path):
    with wave.open(path, 'rb') as w:
        n, ch = w.getnframes(), w.getnchannels()
        raw = w.readframes(n)
    vals = struct.unpack(f'<{n * ch}h', raw)
    return [v / 32767 for v in vals[::ch]]


def codec(x, rate, name):
    """x through the named codec and back, 16-bit, left channel."""
    spec = CODECS[name]
    if spec is None:
        return list(x)
    args, ext = spec
    with tempfile.TemporaryDirectory() as tmp:
        src, enc, dec = (os.path.join(tmp, f) for f in ('in.wav', f'enc.{ext}', 'out.wav'))
        _write_wav(src, x, rate)
        q = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y']
        subprocess.run(q + ['-i', src] + args + [enc], check=True)
        raw = ['-sample_rate', str(rate)] if ext == 'aptx' else []   # raw aptX has no header
        subprocess.run(q + raw + ['-i', enc, '-c:a', 'pcm_s16le', dec], check=True)
        y = _read_wav(dec)
    return align(x, y)


def align(x, y):
    """y shifted by whole samples to line up with x (the codec's delay): the
    onset of the pilot roughly, then the best correlation around it."""
    def onset(s):
        return next(i for i, v in enumerate(s) if abs(v) > 0.2)
    guess = onset(y) - onset(x)
    a = onset(x)
    win = range(max(a - 50, 0), a + 400)
    best = max(range(guess - 24, guess + 25),
               key=lambda lag: sum(x[i] * y[i + lag] for i in win if 0 <= i + lag < len(y)))
    if best >= 0:
        out = y[best:]
    else:
        out = [0.0] * -best + y
    out = out[:len(x)]
    return out + [0.0] * (len(x) - len(out))


# ---------------------------------------------------------------- deck

def biquad(y, b, a):
    b0, b1, b2 = b
    _, a1, a2 = a
    out = [0.0] * len(y)
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(y):
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        out[i] = o
    return out


def lowpass2(y, fc, fs):
    """Second-order Butterworth low-pass, bilinear, corner pre-warped."""
    k = math.tan(math.pi * fc / fs)
    q = 1 / math.sqrt(2)
    n = 1 / (1 + k / q + k * k)
    b0 = k * k * n
    return biquad(y, (b0, 2 * b0, b0), (1, 2 * (k * k - 1) * n, (1 - k / q + k * k) * n))


def shelf(y, t1, t2, fs):
    """(1 + s t2) / (1 + s t1): the playback equaliser's lift of the bass,
    flat 1 below 1/(2 pi t1), down t2/t1 above 1/(2 pi t2). Bilinear."""
    c = 2 * fs
    b0, b1 = 1 + c * t2, 1 - c * t2
    a0, a1 = 1 + c * t1, 1 - c * t1
    out = [0.0] * len(y)
    xp = yp = 0.0
    for i, v in enumerate(y):
        yp = (b0 * v + b1 * xp - a1 * yp) / a0
        xp = v
        out[i] = yp
    return out


def deck(wave_, stages, fs):
    y = wave_
    if stages.get('eq'):
        y = shelf(y, 3180e-6, 120e-6, fs)
        g = 3180 / 120                       # the amplifier's gain puts the treble back at level
        y = [v * g for v in y]
    if stages.get('hp'):
        y = digital.highpass(y, stages['hp'], fs)
    if stages.get('lp2'):
        y = lowpass2(y, stages['lp2'], fs)
    return y


# ---------------------------------------------------------------- run

MACHINES = [('48k', digital.CLOCK_48), ('128k', digital.CLOCK_128)]


def delayed(edges, nom):
    """The nominal edges moved by the channel's delay (the deck's filters
    delay every edge alike: 80-160 T for its low-passes), measured on the
    pilot, whose halves are long enough to match without it."""
    pil = nom[200:900]
    got = eye.match(edges, pil, window=300)
    d = sorted(g - t for g, t in zip(got, pil) if g is not None)
    shift = d[len(d) // 2] if d else 0.0
    return [t + shift for t in nom]


def run_point(job):
    rate, seed, nbytes, cname, dnames, prof = job
    rng = random.Random(seed * 7919 + rate)
    data = bytes(rng.randrange(256) for _ in range(nbytes))
    pulses = digformat.block_pulses(data, prof)
    syms = digformat.symbols(bytes(digformat.check_bytes(data)) + data)
    player = digital.Player(rate=rate)
    ref = digital.Rendering(pulses, player)
    coded = codec(ref.samples, rate, cname)
    smp = digital.Samples(coded, player)
    base_wave = smp.wave
    d0 = digformat.data_start()
    out = []
    for dname in dnames:
        smp.wave = deck(base_wave, DECKS[dname], rate * digital.OVERSAMPLE)
        for mname, clock in MACHINES:
            p = player.but(clock=clock)
            sig = smp.signal(p)
            nom = delayed(sig[0], ref.nominal(p))
            ed = eye.match(sig[0], nom, window=120)
            phase = rng.randrange(70908)
            run = digrun.load(sig, 0x9000, len(data), prof, machine=mname, phase=phase, log=True)
            good = run.ok and run.mem(0x9000, len(data)) == data
            try:
                ms = eye.margins(run, ed, syms, d0, 'A')
                worst, _ = eye.summary(ms)
                bad = sum(min(e, l) < 0 for _, _, e, l in ms)
            except Exception:                     # noqa: BLE001
                worst, bad = -eye.NONE, None
            errs = [(ed[i + 1] - ed[i]) - (nom[i + 1] - nom[i]) for i in range(d0, len(nom) - 2)
                    if ed[i] is not None and ed[i + 1] is not None]
            rms = math.sqrt(sum(e * e for e in errs) / len(errs)) if errs else None
            out.append(dict(rate=rate, seed=seed, codec=cname, deck=dname, machine=mname, ok=good,
                            status=run.status, worst=worst, bad=bad, vcorr=run.vcorr,
                            err_min=min(errs) if errs else None, err_max=max(errs) if errs else None,
                            err_rms=rms, missing=sum(e is None for e in ed[d0:])))
    return out


def cell(rs):
    """Margin, or failures and the most wrong decisions in one load; then
    the error range (worst rms) of the halves that came through, and how
    many edges were lost (a short half that never crossed)."""
    fails = sum(not r['ok'] for r in rs)
    lo = min(r['err_min'] for r in rs if r['err_min'] is not None)
    hi = max(r['err_max'] for r in rs if r['err_max'] is not None)
    rms = max(r['err_rms'] for r in rs if r['err_rms'] is not None)
    err = f'{lo:+.0f}..{hi:+.0f} ({rms:.0f})'
    lost = max(r['missing'] for r in rs)
    if lost:
        err += f', {lost} lost'
    if fails:
        bads = [r['bad'] for r in rs if r['bad'] is not None]
        wrong = f', {max(bads)} wrong' if bads and not lost else ''
        return f'**{fails}/{len(rs)} fail**{wrong}; {err}'
    return f'{min(r["worst"] for r in rs):.0f} T; {err}'


def table(rows, rate):
    decks = [d for d in DECKS if any(r['deck'] == d for r in rows)]
    codecs = [c for c in CODECS if any(r['codec'] == c for r in rows)]
    lines = ['| codec | ' + ' | '.join(decks) + ' |', '|---|' + '---|' * len(decks)]
    for c in codecs:
        cells = [cell([r for r in rows if (r['rate'], r['codec'], r['deck']) == (rate, c, d)]) for d in decks]
        lines.append(f'| {c} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--bytes', type=int, default=1024)
    ap.add_argument('--rates', default='44100,48000')
    ap.add_argument('--codecs', help='comma-separated, default all')
    ap.add_argument('--decks', help='comma-separated, default all')
    ap.add_argument('--profile', default='A1', help='a profile name, or h,D in T')
    ap.add_argument('--json')
    args = ap.parse_args(argv)
    codecs = args.codecs.split(',') if args.codecs else list(CODECS)
    decks = args.decks.split(',') if args.decks else list(DECKS)
    rates = [int(r) for r in args.rates.split(',')]
    if ',' in args.profile:
        h, d = (float(v) for v in args.profile.split(','))
        prof = digformat.Profile(f'h{h:g}D{d:g}', h, d)
    else:
        prof = args.profile
    digrun.build(prof)
    js = [(r, s, args.bytes, c, decks, prof) for r in rates for c in codecs for s in range(args.seeds)]
    rows = []
    with ProcessPoolExecutor() as pool:
        for out in pool.map(run_point, js):
            rows += out
    if args.json:
        with open(args.json, 'w') as f:
            json.dump(rows, f)
    p = digformat.profile(prof)
    print(f'Profile {p.name}: halves {", ".join(f"{x:g}" for x in p.halves)} T, {p.kbps:.1f} kbps. '
          'Each cell: the worst margin over seeds and machines, or the failed loads and the most wrong '
          'decisions in one; then the data halves\' error after the channel, min..max (worst rms), '
          'and edges lost, in T.\n')
    for r in rates:
        print(f'### {r / 1000:g} kHz\n')
        print(table(rows, r))
        print()


if __name__ == '__main__':
    main()
