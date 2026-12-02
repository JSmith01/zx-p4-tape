#!/usr/bin/env python3
"""The margin of the digital loader through the player model, swept.

For every profile and sample rate, from a base player (sim/digital.py's
defaults: output coupling 5 Hz, EAR coupling 50 Hz, no input low-pass,
level 1, no offset or hysteresis), one parameter at a time, and a few
corners that combine them. Each point renders a 1 KB block (precompensated
for the A profiles, whole samples for W44/W48), plays it into the Z80
loader on a 48K at 3.5 MHz and a 128K at 3.5469 MHz at random frame
phases, and records whether it loaded and the smallest margin at any
decision (dig/eye.py), and the channel's own timing error on the data
halves. Simulation only: none of the analog values are measured.

    python3 dig/sweep.py [--seeds 2] [--bytes 1024] [--json out.json]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'sim')]
import digformat                                        # noqa: E402
import digital                                          # noqa: E402
import digrun                                           # noqa: E402
import eye                                              # noqa: E402

BASE = dict(out_highpass_hz=5.0, in_highpass_hz=50.0, in_lowpass_hz=0.0, level=1.0, offset=0.0,
            hysteresis=0.0, clock_error=0.0)
AXES = [
    ('offset', [0.0, 0.1, 0.2, 0.3, 0.5]),
    ('hysteresis', [0.1, 0.2, 0.4]),
    ('level', [0.25, 0.5, 2.0]),               # with offset 0.1 and hysteresis 0.1
    ('in_highpass_hz', [0.0, 20.0, 100.0, 200.0, 400.0]),
    ('in_lowpass_hz', [30000.0, 20000.0, 15000.0, 10000.0, 7000.0]),
    ('clock_error', [-0.01, -0.005, 0.005, 0.01]),
]
CORNERS = {
    'mild': dict(offset=0.1, hysteresis=0.05, in_highpass_hz=20.0, in_lowpass_hz=30000.0),
    'middling': dict(offset=0.2, hysteresis=0.1, in_highpass_hz=50.0, in_lowpass_hz=20000.0),
    'harsh': dict(offset=0.3, hysteresis=0.2, in_highpass_hz=100.0, in_lowpass_hz=15000.0),
}
RENDER_KEYS = ('out_highpass_hz', 'in_highpass_hz', 'in_lowpass_hz')
COMBOS = [(p, r) for p in ('A1', 'A7', 'A5', 'A8', 'A6', 'A2', 'A3', 'A4') for r in (44100, 48000)] + [
    ('W44', 44100), ('W48', 48000)]
MACHINES = [('48k', digital.CLOCK_48), ('128k', digital.CLOCK_128)]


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
        p = dict(BASE)
        p.update(c)
        out.append(('corner', name, p))
    return out


def run_render(job):
    """All the points that share one rendering: one profile, rate, seed and set of filters."""
    prof, rate, seed, nbytes, render, pts = job
    p = digformat.profile(prof)
    rng = random.Random(seed * 7919 + rate)
    data = bytes(rng.randrange(256) for _ in range(nbytes))
    pulses = digformat.block_pulses(data, prof)
    syms = digformat.symbols(bytes(digformat.check_bytes(data)) + data)
    base = digital.Player(rate=rate, bandlimit=p.bandlimit, **render)
    r = digital.Rendering(pulses, base)
    d0 = digformat.data_start()
    out = []
    for axis, value, pt in pts:
        for mname, clock in MACHINES:
            player = base.but(clock=clock, level=pt['level'], offset=pt['offset'],
                              hysteresis=pt['hysteresis'], clock_error=pt['clock_error'])
            sig = r.signal(player)
            nom = r.nominal(player)
            ed = eye.match(sig[0], nom, window=120)
            phase = rng.randrange(70908)
            run = digrun.load(sig, 0x9000, len(data), prof, machine=mname, phase=phase, log=True)
            good = run.ok and run.mem(0x9000, len(data)) == data
            try:
                ms = eye.margins(run, ed, syms, d0, 'A')
                worst, per = eye.summary(ms)
            except Exception:                     # noqa: BLE001
                worst, per = -eye.NONE, {}
            errs = [(ed[i + 1] - ed[i]) - (nom[i + 1] - nom[i]) for i in range(d0, len(nom) - 2)
                    if ed[i] is not None and ed[i + 1] is not None]
            # the offset the pilot should see: high halves longer by x
            pil = [(ed[i + 1] - ed[i]) - (nom[i + 1] - nom[i]) for i in range(200, d0 - 4)
                   if ed[i] is not None and ed[i + 1] is not None]
            hi = [x for i, x in enumerate(pil) if i % 2 == 0]
            lo = [x for i, x in enumerate(pil) if i % 2 == 1]
            pilot_x = (sum(hi) / len(hi) - sum(lo) / len(lo)) / 2 if hi and lo else 0.0
            data_hi = [x for i, x in enumerate(errs) if i % 2 == 0]
            data_lo = [x for i, x in enumerate(errs) if i % 2 == 1]
            data_x = (sum(data_hi) / len(data_hi) - sum(data_lo) / len(data_lo)) / 2 if data_hi else 0.0
            out.append(dict(profile=prof, rate=rate, seed=seed, axis=axis, value=value, machine=mname,
                            ok=good, status=run.status, worst=worst, v=run.vcorr,
                            chan_min=min(errs) if errs else None, chan_max=max(errs) if errs else None,
                            pilot_x=pilot_x, data_x=data_x, missing=sum(e is None for e in ed[d0:])))
    return out


def jobs(seeds, nbytes):
    pts = points()
    groups = {}
    for axis, value, pt in pts:
        key = tuple(pt[k] for k in RENDER_KEYS)
        groups.setdefault(key, []).append((axis, value, pt))
    out = []
    for prof, rate in COMBOS:
        for seed in range(seeds):
            for key, grp in groups.items():
                out.append((prof, rate, seed, nbytes, dict(zip(RENDER_KEYS, key)), grp))
    return out


def table(rows):
    """Markdown: one row per profile/rate, one column per point: the worst
    margin over seeds and machines, '-' where a load failed."""
    pts = [(a, v) for a, v, _ in points()]
    combos = sorted({(r['profile'], r['rate']) for r in rows}, key=lambda c: COMBOS.index(c))
    head = ['profile', 'kHz', 'kbps'] + [f'{a} {v}' if a != 'base' else 'base' for a, v in pts]
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for prof, rate in combos:
        cells = [prof, f'{rate / 1000:g}', f'{digformat.profile(prof).kbps:.1f}']
        for a, v in pts:
            rs = [r for r in rows if (r['profile'], r['rate'], r['axis'], r['value']) == (prof, rate, a, v)]
            fails = sum(not r['ok'] for r in rs)
            w = min(r['worst'] for r in rs)
            cells.append(f'{w:.0f}' if not fails else f'**{fails}/{len(rs)} fail**')
        lines.append('| ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--bytes', type=int, default=1024)
    ap.add_argument('--json')
    ap.add_argument('--profiles', help='comma-separated, default all')
    args = ap.parse_args(argv)
    if args.profiles:
        keep = args.profiles.split(',')
        COMBOS[:] = [c for c in COMBOS if c[0] in keep]
    for prof, _ in COMBOS:
        digrun.build(prof)
    js = jobs(args.seeds, args.bytes)
    rows = []
    with ProcessPoolExecutor() as pool:
        for out in pool.map(run_render, js):
            rows += out
    if args.json:
        with open(args.json, 'w') as f:
            json.dump(rows, f)
    print(table(rows))


if __name__ == '__main__':
    main()
