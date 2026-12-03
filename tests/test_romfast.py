#!/usr/bin/env python3
"""The fast ROM stage (dig/romfast.py): ROM blocks that the 48K ROM's
LD-BYTES still loads, written closer to its limits for a digital player.

  - 'standard' is exactly p4format.rom_pulses;
  - every timing loads a header and a data block on the 48K, 128K and +3;
  - F10's margin, on ideal edges and through the player at 44.1 and 48 kHz;
  - where the cliffs are: the pilot LD-BYTES needs, and the bits' margins;
  - the TZX carries the timing in its turbo blocks.

All of it is simulation, on the Z80 core with the 48K ROM.

    python3 tests/test_romfast.py       # about 30 s on 10 cores
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig'), str(ROOT / 'tools')]

import digital                                          # noqa: E402
import digtape                                          # noqa: E402
import p4format                                         # noqa: E402
import romfast                                          # noqa: E402

MACHINES = list(romfast.MACHINES)


def payload(seed, n=256):
    return random.Random(seed).randbytes(n)


def ideal(pulses, machine):
    return digital.ideal(pulses + [2168] * 4, clock=romfast.MACHINES[machine])


def check_standard():
    blocks = [romfast.tap_block(payload(1, 17), 0x00), romfast.tap_block(payload(2))]
    ok = all(romfast.block_pulses(b, 'standard') == p4format.rom_pulses(b) for b in blocks)
    return 'standard is p4format.rom_pulses', ok, ''


def check_loads(job):
    name, machine, flag = job
    data = payload(3, 17 if flag == 0 else 256)
    blk = romfast.tap_block(data, flag)
    ok = romfast.rom_load(ideal(romfast.block_pulses(blk, name), machine), data, flag, machine)
    t = romfast.timing(name)
    secs = sum(romfast.block_pulses(blk, name)) / romfast.CLOCK
    return (f'{name} {"header" if flag == 0 else "data"} on {machine} '
            f'({t.pilot_count(flag)} pilot halves, {secs:.2f} s)'), ok, ''


def check_margin(job):
    rate, axis, pt, machine, lo, hi = job
    data = payload(4, 128)
    player = None if rate is None else digital.Player(rate=rate, clock=romfast.MACHINES[machine], **pt)
    ch = romfast.Channel('F10', romfast.tap_block(data), player)
    s = romfast.margin('F10', data, ch.signal, machine, phase=12345)
    m = None if s is None else (1 - s) * 100
    where = 'ideal edges' if rate is None else f'{rate / 1000:g} kHz, {axis}'
    return (f'F10 margin {lo}-{hi}%, {where}, {machine}', m is not None and lo <= m <= hi,
            'did not load' if m is None else f'{m:.1f}%')


def check_pilot(job):
    seconds, machine, should = job
    data = payload(5, 32)
    blk = romfast.tap_block(data)
    t = romfast.timing('F10')
    pulses = romfast.block_pulses(blk, t, pilot=romfast._halves(seconds, t.pilot))
    ok = romfast.rom_load(ideal(pulses, machine), data, 0xff, machine)
    return f'a {seconds} s pilot {"loads" if should else "does not load"} on {machine}', ok == should, ''


def check_tzx():
    tape = digtape.Tape('F10')
    tape.rom_basic('t', '10 REM\n', 10, pause_ms=300, header_pause_ms=0)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 't.tzx'
        tape.write_tzx(path)
        raw = path.read_bytes()
    t = romfast.TIMINGS['F10']
    i, got = 10, []
    while i < len(raw):
        assert raw[i] == 0x11, f'block {raw[i]:#x}'
        fields = struct.unpack('<HHHHHHBH', raw[i + 1:i + 16])
        n = int.from_bytes(raw[i + 16:i + 19], 'little')
        got.append((fields, raw[i + 19:i + 19 + n]))
        i += 19 + n
    want = [((t.pilot, t.sync1, t.sync2, t.zero, t.one, t.header_pilot, 8, 0), tape.items[0].payload),
            ((t.pilot, t.sync1, t.sync2, t.zero, t.one, t.data_pilot, 8, 300), tape.items[1].payload)]
    return 'TZX turbo blocks carry F10 and the pauses', got == want, ''


def run(job):
    kind, arg = job
    return {'loads': check_loads, 'margin': check_margin, 'pilot': check_pilot}[kind](arg)


def main():
    jobs = [('loads', (n, m, f)) for n in romfast.TIMINGS for m in MACHINES for f in (0x00, 0xff)]
    # F10 sits 10% above the bits' cliff on ideal edges (the 0.5% bisection
    # step, and the machines' clocks, give 9.5 to 12%), and the player model
    # moves it by about 1%. A 1% slow machine takes most of that.
    base = dict(romfast.BASE)
    harsh = dict(base, **romfast.CORNERS['harsh'])
    for m in MACHINES:
        jobs.append(('margin', (None, '', {}, m, 9.5, 12.5)))
    for rate in (44100, 48000):
        for m in ('48k', '128k'):
            jobs.append(('margin', (rate, 'base', base, m, 9.0, 12.5)))
            jobs.append(('margin', (rate, 'harsh', harsh, m, 9.0, 12.5)))
        jobs.append(('margin', (rate, 'offset 0.5', dict(base, offset=0.5), '48k', 9.0, 12.5)))
        jobs.append(('margin', (rate, 'clock -1%', dict(base, clock_error=-0.01), '48k', 8.0, 12.5)))
    # LD-BYTES waits 1 s from the first edge, then counts 256 periods (0.32 s)
    for m in ('48k', '128k'):
        jobs += [('pilot', (1.2, m, False)), ('pilot', (1.35, m, True)), ('pilot', (1.6, m, True))]
    with ProcessPoolExecutor() as pool:
        results = [check_standard(), check_tzx()] + list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + (f'  {detail}' if detail else ''))
    print(f'{len(results) - failed}/{len(results)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
