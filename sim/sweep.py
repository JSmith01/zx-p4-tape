"""The library loader through the reference decks and the faults that
decided the format: right loads of a 2 KB block, with a second pass (p4.resume)
when the first fails. The ROM's LD-BYTES runs alongside for comparison.

    python3 sim/sweep.py [--seeds N] [--deck-seeds N]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
from channel import GOOD, DECKS                         # noqa: E402
import harness                                          # noqa: E402
from harness import Options                             # noqa: E402
import p4format                                         # noqa: E402
from z80 import Z80                                     # noqa: E402

LENGTH = 2048
ROM48 = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
FORMATS = {
    'ROM': None,
    'P4 570': Options(profile=570),
    'P4 570, no parity': Options(profile=570),
    'P4 855': Options(profile=855),
    'P4 570, repair': Options(profile=570, repair=1),
}
POINTS = [('speed', 0.3), ('speed', -0.3), ('wow', 0.08), ('jitter_us', 10), ('jitter_us', 12.5),
          ('jitter_us', 15), ('jitter_us', 17.5), ('jitter_us', 20), ('lowpass_hz', 1500),
          ('azimuth_us', 250), ('offset', 0.9), ('snr_db', 14), ('snr_db', 12), ('dropouts_per_s', 10)]


def rom_load(signal, payload):
    edges, first, end = signal
    cpu = Z80(port_in=harness.Ear(edges, first))
    cpu.mem[0:16384] = ROM48.read_bytes()
    cpu.ix, cpu.d, cpu.e, cpu.a, cpu.f = 0x8000, LENGTH >> 8, LENGTH & 255, 0xff, 1
    cpu.sp = 0xff00 - 2
    cpu.mem[0xff00 - 2], cpu.mem[0xff00 - 1] = 0xf0, 0xff
    cpu.pc = 0x0556                                     # LD-BYTES
    stop = cpu.run(frozenset({0xfff0}), end + 3_546_900)
    return stop is not None and bool(cpu.f & 1) and bytes(cpu.mem[0x8000:0x8000 + LENGTH]) == payload


def trial(job):
    name, label, deck, seed = job
    payload = random.Random(seed * 7919 + 1).randbytes(LENGTH)
    opt = FORMATS[name]
    if opt is None:
        block = bytes([0xff]) + payload
        check = 0
        for b in block:
            check ^= b
        pulses = p4format.rom_pulses(block + bytes([check]))
        ok = rom_load(channel.play(pulses, deck, seed=seed), payload)
        ok2 = ok or rom_load(channel.play(pulses, deck, seed=seed + 50_000), payload)
        return name, label, ok, ok2
    group = 0 if 'no parity' in name else 8
    pulses = p4format.block_pulses(payload, 0x42, group, p4format.PROFILES[str(opt.profile)])
    r = harness.load(channel.play(pulses, deck, seed=seed), LENGTH, 0x42, group, opt)
    ok = r.status == 0 and r.mem(0x6000, LENGTH) == payload
    ok2 = ok
    if not ok and r.status is not None:
        again = harness.load(channel.play(pulses, deck, seed=seed + 50_000), LENGTH, 0x42, group, opt,
                             resume_from=r)
        ok2 = again.status == 0 and again.mem(0x6000, LENGTH) == payload
    return name, label, ok, ok2


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, default=6)
    ap.add_argument('--deck-seeds', type=int, default=24)
    a = ap.parse_args()
    jobs = []
    for name in FORMATS:
        for fault, value in POINTS:
            jobs += [(name, f'{fault}={value}', GOOD.but(**{fault: value}), s) for s in range(a.seeds)]
        for deck in DECKS:
            jobs += [(name, f'deck={deck}', DECKS[deck], 1000 + s) for s in range(a.deck_seeds)]
    for opt in FORMATS.values():
        if opt:
            harness.build(opt)
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(trial, jobs, chunksize=2))
    cells = {}
    for name, label, ok, ok2 in results:
        c = cells.setdefault((label, name), [0, 0, 0])
        c[0] += ok
        c[1] += ok2
        c[2] += 1
    labels = list(dict.fromkeys(label for _, label, _, _ in results))
    print('| fault | ' + ' | '.join(FORMATS) + ' |')
    print('|---|' + '---|' * len(FORMATS))
    for label in labels:
        row = []
        for name in FORMATS:
            ok, ok2, n = cells[label, name]
            row.append(f'{ok}/{n}' + (f' ({ok2})' if ok2 != ok else ''))
        print(f'| {label} | ' + ' | '.join(row) + ' |')


if __name__ == '__main__':
    main()
