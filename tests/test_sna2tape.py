#!/usr/bin/env python3
"""dig/sna2tape.py's tapes end to end on the Z80 core: boot the 48K ROM, type LOAD "", play the TZX's
pulses, and stop where the loader jumps to the snapshot's PC. There, every register must be the
snapshot's, and all of RAM but T (the bytes just below SP the loader leaves behind) and, where the
plan says so, R's place in the screen.

The snapshots are made up here, each to send the planner a different way:

  roomy      zeros in the upper RAM, interrupts on (IM 1): R in a run, W inside it
  tight      no run of one value long enough for R outside the screen, IM 2, interrupts off: R in
             the attributes
  full       code everywhere and a busy screen: R goes into the screen and changes pixels
  noise      random bytes but 1 KB of zeros: nothing packs, so both blocks load as they are
  lownoise   random bytes up to $C000 but 2 KB of zeros at $8000, code above: only the high
             block is packed
  sna        roomy, written as a .sna and read back, SP at the top of RAM (T just below $10000)

On a 48K, a 128K and a +3 (the 128K takes the $1FFD write as $7FFD), from the TZX's pulses; then
'roomy' from a 44.1 kHz WAV through the player model (sim/digital.py), and with 2 ms of silence in its
A1 block, which must stop the loader at its HALT with interrupts off.

Files given on the command line are run on a 48K instead, as found (for real games, kept out of the
repository).

    python3 tests/test_sna2tape.py [snapshot ...]      # about a minute on 10 cores
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig'), str(ROOT / 'tools'), str(ROOT / 'tests'),
                str(ROOT / 'example'), str(ROOT / 'example' / 'w87')]

import digital                                          # noqa: E402
import digtape                                          # noqa: E402
import harness                                          # noqa: E402
import make_show                                        # noqa: E402
import sna2tape                                         # noqa: E402
import test_example as tx                               # noqa: E402

CLOCKS = {'48k': digital.CLOCK_48, '128k': digital.CLOCK_128, 'plus3': digital.CLOCK_128}
KINDS = ('roomy', 'tight', 'full', 'noise', 'lownoise', 'sna')
REGS = ('a', 'f', 'b', 'c', 'd', 'e', 'h', 'l', 'a_', 'f_', 'b_', 'c_', 'd_', 'e_', 'h_', 'l_',
        'ix', 'iy', 'sp', 'pc', 'i', 'r', 'im', 'iff1')


def regs(rnd, **kw):
    r = {k: rnd.randrange(256) for k in ('a', 'f', 'b', 'c', 'd', 'e', 'h', 'l', 'a_', 'f_', 'b_', 'c_',
                                         'd_', 'e_', 'h_', 'l_', 'i', 'r')}
    r.update(ix=rnd.randrange(65536), iy=0x5c3a, im=1, iff1=1, iff2=1, border=rnd.randrange(8))
    r.update(kw)
    return r


def screen(rnd, busy):
    """A screen: text-like pixels on rows 2-21 in white on blue; the top and bottom two rows blank
    in one colour, or (busy) pixels everywhere in contrasting colours."""
    scr = bytearray(6912)
    for a in range(6144):
        y = (a >> 5 & 0xc0) | (a >> 8 & 7) | (a >> 2 & 0x38)
        if busy or 16 <= y < 176:
            scr[a] = rnd.choice((0, 0x3c, 0x42, 0x7e, 0x18, rnd.randrange(256)))
    for k in range(768):
        scr[6144 + k] = 0o17 if busy or 2 <= k // 32 < 22 else 0o55
    if busy:
        for k in range(768):
            scr[6144 + k] = rnd.choice((0o17, 0o71, 0o12, 0o160))
    return scr


def code_like(rnd, n):
    """Bytes that pack a little, as code and tables do: no runs of one value."""
    out, ops = bytearray(), [bytes(rnd.randrange(256) for _ in range(rnd.randrange(2, 6))) for _ in range(300)]
    while len(out) < n:
        out += rnd.choice(ops) if rnd.random() < 0.6 else bytes([rnd.randrange(256)])
    for i in range(1, n):                       # break runs
        if out[i] == out[i - 1]:
            out[i] ^= 0x55
    return out[:n]


def synthetic(kind):
    rnd = random.Random(kind)
    ram = bytearray(49152)
    if kind in ('roomy', 'sna'):
        ram[:6912] = screen(rnd, False)
        ram[0x1b00:0x6000] = code_like(rnd, 0x6000 - 0x1b00)
        ram[0xa000:] = code_like(rnd, 0x2000)   # $E000-$FFFF; $A000-$DFFF zeros
        r = regs(rnd, sp=0 if kind == 'sna' else 0x6000 + 0x4000, pc=0x8123)
    elif kind == 'tight':
        ram[:6912] = screen(rnd, False)
        ram[0x1b00:] = code_like(rnd, 49152 - 0x1b00)
        r = regs(rnd, sp=0xbe00, pc=0x9a00, im=2, iff1=0, iff2=0, i=0x80)
    elif kind == 'noise':
        ram[:] = bytes(rnd.randrange(256) for _ in range(49152))
        ram[0x5000:0x5480] = bytes(0x480)       # $9000-$947F
        r = regs(rnd, sp=0xc000, pc=0x9000, im=1, iff1=1, iff2=0)
    elif kind == 'lownoise':
        ram[:0x8000] = bytes(rnd.randrange(256) for _ in range(0x8000))
        ram[0x8000:] = code_like(rnd, 0x4000)
        ram[0x4000:0x4800] = bytes(0x800)       # $8000-$87FF, for X and R
        r = regs(rnd, sp=0xfe00, pc=0xd000)
    else:                                       # full
        ram[:6912] = screen(rnd, True)
        ram[0x1b00:] = code_like(rnd, 49152 - 0x1b00)
        r = regs(rnd, sp=0x7f00, pc=0x6000)
    return sna2tape.Snap(ram, **r)


def run(job):
    try:
        return check(job)
    except Exception as e:                      # noqa: BLE001 - one job's failure, reported
        return f'{Path(job[0]).name}, {job[1]}, {job[2]}', False, f'{type(e).__name__}: {e}'.strip()


def check(job):
    kind, machine, how = job
    with tempfile.TemporaryDirectory() as tmp:
        if kind in KINDS:
            snap = synthetic(kind)
            if kind == 'sna':
                sna2tape.write_sna(snap, Path(tmp) / 's.sna')
                snap = sna2tape.load(Path(tmp) / 's.sna')
        else:
            snap = sna2tape.load(kind)
        p = sna2tape.make(snap, quick=True, log=lambda *a: None)
        tape = sna2tape.tape_of(p, 'test')
        clock = CLOCKS[machine]
        if how == 'wav':
            tape.write_wav(Path(tmp) / 't.wav', 44100)
            rate, x = digtape.read_wav(Path(tmp) / 't.wav')
            edges, first, end = digital.Samples(x, digital.Player(rate=rate, clock=clock)).signal()
        else:
            edges, first, end = digital.ideal(make_show.tape_pulses(tape), clock=clock)
    if how == 'dropout':                        # 2 ms of silence in the middle of the first A1 block
        b = tape.map()[0]
        mid = (b['start'] + b['end']) / 2 * clock
        gap = [e for e in edges if mid <= e < mid + 0.002 * clock]
        edges = [e for e in edges if e not in gap[:len(gap) // 2 * 2]]
    name = (f'{Path(kind).name}, {machine}, {how}: R {p.r_where}'
            + (f' ({p.damage:.0f} px)' if p.damage else '') + f', {p.mode}')
    cpu = tx.booted(machine)
    if cpu is None:
        return name, False, 'the ROM did not boot'
    for key in tx.KEYS:
        cpu.mem[tx.LAST_K] = key
        cpu.mem[tx.FLAGS] |= 0x20
        cpu.run(frozenset(), cpu.t + 1)
        if key != tx.KEYS[-1] and cpu.run(frozenset({tx.WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'the editor did not take the keys'
    t0 = cpu.t
    cpu.port_in = harness.Ear([e + t0 for e in edges], first)
    jp = p.t0 + p.t_n - 11                      # T's JP PC
    limit = t0 + int(end) + 5 * clock
    if how == 'dropout':
        border = []
        cpu.port_out = lambda port, v, t: border.append(v & 7) if not port & 1 else None
        stop = cpu.run(frozenset({jp, tx.MAIN_4}), limit)
        ok = (stop is None and cpu.mem[cpu.pc] == 0x76 and p.x0 <= cpu.pc < p.x1 and not cpu.iff1
              and border[-1:] == [2])
        return name, ok, f'PC {cpu.pc:04x}, border {border[-1:]}' + (
            ', the HALT after a failed block' if ok else '')
    while True:
        stop = cpu.run(frozenset({jp, tx.MAIN_4}), limit)
        if stop == jp and cpu.mem[jp] == 0xc3 and cpu.t > t0 + end * 0.5:
            break
        if stop != jp:
            return name, False, f'stopped at {stop}, PC {cpu.pc:04x}, {(cpu.t - t0) / clock:.1f} s'
        cpu.run(frozenset(), cpu.t + 1)        # T's address ran early, in another stage: go on
    cpu.run(frozenset(), cpu.t + 1)            # the JP
    secs = (cpu.t - t0) / clock
    got = {k: getattr(cpu, k) for k in REGS}
    got.update(iff1=int(cpu.iff1))
    want = {k: snap.r[k] for k in REGS}
    want['sp'] = snap.sp
    bad = [f'{k} {got[k]:x} not {want[k]:x}' for k in REGS if got[k] != want[k]]
    left = set(range(p.t0, p.t0 + p.t_n))
    if p.damage:
        left |= set(range(p.r0, p.r0 + p.nr))
    diff = [a for a in range(0x4000, 0x10000) if cpu.mem[a] != snap.ram[a - 0x4000] and a not in left]
    if diff:
        bad.append(f'{len(diff)} bytes differ, first at {diff[0]:04x}')
    if machine != '48k' and getattr(cpu, 'bank_c000', 0) != 0:
        bad.append(f'bank {cpu.bank_c000} at $C000')
    return name, not bad, f'{secs:.1f} s' + ('' if not bad else ': ' + '; '.join(bad))


def main():
    files = sys.argv[1:]
    if files:
        jobs = [(f, '48k', 'tzx') for f in files]
    else:
        jobs = [(k, m, 'tzx') for k in KINDS for m in ('48k', '128k', 'plus3')]
        jobs += [('roomy', '48k', 'wav'), ('roomy', '128k', 'wav'), ('roomy', '48k', 'dropout')]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    print(f'{len(results) - failed}/{len(results)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
