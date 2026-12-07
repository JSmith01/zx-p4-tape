#!/usr/bin/env python3
"""dig/sna2tape.py's tapes end to end on the Z80 core: boot the 48K ROM, type LOAD "", play the TZX's
pulses, and stop where the loader jumps to the snapshot's PC. There, every register must be the
snapshot's, and all of RAM but T (the bytes just below SP the loader leaves behind) and, where the
plan says so, R's place in the screen. On a 128K that is all eight banks, and $7FFD, $1FFD's ROM bit
and the AY's registers must be the snapshot's too.

The core's memory is flat: paging only moves its contention. Banks here: an OUT to $7FFD, as the
machine decodes it, swaps $C000-$FFFF with the bank's own copy (bank 5 or 2 there is a copy of its own
address, enough for these tapes, which never write it through $C000).

The snapshots are made up here, each to send the planner a different way:

  roomy      zeros in the upper RAM, interrupts on (IM 1): R in a run, W inside it
  tight      no run of one value long enough for R outside the screen, IM 2, interrupts off: R in
             the attributes
  full       code everywhere and a busy screen: R goes into the screen and changes pixels
  noise      random bytes but 1 KB of zeros: nothing packs, so both blocks load as they are
  lownoise   random bytes up to $C000 but 2 KB of zeros at $8000, code above: only the high
             block is packed
  sna        roomy, written as a .sna and read back, SP at the top of RAM (T just below $10000)
  b128       128K, bank 4 at $C000, the AY in use: banks of code, zeros and noise (which loads as it
             is), several blocks of packed banks
  shadow     128K .sna (written and read back): bank 7 at $C000 and on screen, the 128K ROM,
             locked, IM 2, interrupts off
  bank5      128K with bank 5 at $C000 and SP there: T goes at bank 5's own address
  lock48     128K locked as a 48K: a 48K tape, which loads on a 48K too
  pent       a Pentagon 128's, as a .z80 (hardware 9) and read back: bank 3 at $C000, the AY

The 48K snapshots on a 48K, a 128K, a +3 and a Pentagon (the 128K and the Pentagon take the $1FFD
write as $7FFD), the 128K ones on a 128K, a +3 and a Pentagon, from the TZX's pulses. The Pentagon
here is the core with no contention and its frame, decoding $7FFD as a 128K does. Then 'roomy' and 'b128' from a 44.1 kHz WAV through the
player model (sim/digital.py); 'roomy' with 2 ms of silence in its A1 block, which must stop the loader
at its HALT with interrupts off and a red border; and 'b128' on a 48K, which must stop with
4 Out of memory.

Files given on the command line are run as found (for real games, kept out of the repository), on a
128K if the tape is for one, else on a 48K, or on --machine (48k, 128k, plus3 or pentagon); with --target as
sna2tape.py takes it.

--exe names dig/sna2tape.c's program: each job's tape (TZX, or the WAV) must then be the same bytes
from it as from sna2tape.py, given the same file. The snapshots made up here reach it as a version 3
.z80, which holds the AY and $1FFD too ('sna' and 'shadow' as their .sna).

    python3 tests/test_sna2tape.py [--machine plus3] [--target 48k] [--exe build/sna2tape] [snapshot ...]
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import subprocess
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

CLOCKS = {'48k': digital.CLOCK_48, '128k': digital.CLOCK_128, 'plus3': digital.CLOCK_128,
          'pentagon': digital.CLOCK_48}
KINDS48 = ('roomy', 'tight', 'full', 'noise', 'lownoise', 'sna')
KINDS128 = ('b128', 'shadow', 'bank5', 'pent', 'lock48')
KINDS = KINDS48 + KINDS128
BANK = 16384
OUT_OF_MEMORY = 3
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
    if kind in KINDS128:
        return synthetic128(kind, rnd)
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


def synthetic128(kind, rnd):
    banks = {b: bytearray(BANK) for b in range(8)}
    banks[5][:6912] = screen(rnd, False)
    banks[5][0x1b00:0x3000] = code_like(rnd, 0x3000 - 0x1b00)
    banks[2][:0x2800] = code_like(rnd, 0x2800)           # $A800-$BFFF zeros
    banks[0][:] = code_like(rnd, BANK)
    banks[3][:] = bytes(rnd.randrange(256) for _ in range(BANK))
    banks[4][:0x3000] = code_like(rnd, 0x3000)
    banks[6][0x2000:0x2400] = code_like(rnd, 0x400)
    banks[7][:6912] = screen(rnd, True)
    banks[7][6912:] = code_like(rnd, BANK - 6912)
    ay = None
    if kind == 'b128':
        p7ffd, r = 0x14, regs(rnd, sp=0xff00, pc=0xc100)
        ay = ([rnd.randrange(256) for _ in range(16)], 7)
    elif kind == 'shadow':
        p7ffd, r = 0x2f, regs(rnd, sp=0x9000, pc=0xd000, im=2, iff1=0, iff2=0, i=0xfe)
    elif kind == 'bank5':
        p7ffd, r = 0x15, regs(rnd, sp=0xf000, pc=0xc200)  # SP in bank 5, seen at $C000
    elif kind == 'pent':
        p7ffd, r = 0x13, regs(rnd, sp=0xbf00, pc=0xc180, iff1=0, iff2=0)
        ay = ([rnd.randrange(256) for _ in range(16)], 14)
        return sna2tape.snap128(banks, p7ffd, ay=ay, pentagon=True, **r)
    else:                                       # lock48
        p7ffd, r = 0x30, regs(rnd, sp=0xff00, pc=0xc100)
        banks[0][0x2000:0x3000] = bytes(0x1000)
    return sna2tape.snap128(banks, p7ffd, ay=ay, **r)


def write_z80(s, path):
    """A version 3 .z80 of the state, every page as it is: 48K (hardware 0), 128K (4), +3 (7) or
    Pentagon 128 (9)."""
    r = s.r
    h = bytearray(87 if s.p1ffd is not None else 86)
    h[0:6] = bytes([r['a'], r['f'], r['c'], r['b'], r['l'], r['h']])
    h[8:13] = bytes([s.sp & 255, s.sp >> 8, r['i'], r['r'] & 0x7f, r['r'] >> 7 | r['border'] << 1])
    h[13:30] = bytes([r['e'], r['d'], r['c_'], r['b_'], r['e_'], r['d_'], r['l_'], r['h_'], r['a_'], r['f_'],
                      r['iy'] & 255, r['iy'] >> 8, r['ix'] & 255, r['ix'] >> 8, r['iff1'], r['iff2'], r['im']])
    hw = 0 if not s.banks else 9 if s.pentagon else 4 if s.p1ffd is None else 7
    h[30:35] = bytes([len(h) - 32, 0, s.pc & 255, s.pc >> 8, hw])
    h[35] = s.p7ffd if s.banks else 0
    if s.ay:
        h[37] = 4
        h[38], h[39:55] = s.ay[1], bytes(s.ay[0])
    if s.p1ffd is not None:
        h[86] = s.p1ffd
    pages = ({b + 3: s.banks[b] for b in range(8)} if s.banks else
             {8: s.ram[:BANK], 4: s.ram[BANK:2 * BANK], 5: s.ram[2 * BANK:]})
    Path(path).write_bytes(bytes(h) + b''.join(b'\xff\xff' + bytes([pg]) + bytes(d) for pg, d in pages.items()))


def same_from_exe(exe, path, target, how, want):
    """The program's tape of the snapshot file, against sna2tape.py's bytes: None if the same."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / ('t.wav' if how == 'wav' else 't.tzx')
        r = subprocess.run([exe, str(path), '-o', str(out), '--quick', '--name', 'test', '--target', target],
                           capture_output=True, text=True)
        if r.returncode:
            return f'{exe} failed: {r.stderr.strip()}'
        got = out.read_bytes()
    if got != want:
        k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        return f'{exe}: its tape differs from byte {k} ({len(got)} bytes, not {len(want)})'
    return None


class Paging:
    """port_out: $7FFD (as the machine decodes it) pages a bank's own copy in at $C000, and locks;
    $1FFD on a +3 and the AY's registers are kept."""

    def __init__(self, cpu, machine):
        self.cpu, self.machine = cpu, machine
        self.banks = {b: bytearray(BANK) for b in range(8)}
        self.cur, self.locked, self.p7ffd, self.p1ffd = 0, False, None, None
        self.ay, self.sel = [None] * 16, None
        self.border = []

    def __call__(self, port, v, t):
        m = self.machine
        if not port & 1:
            self.border.append(v & 7)
        is7ffd = (m in ('128k', 'pentagon') and port & 0x8002 == 0) or (m == 'plus3' and port & 0xc002 == 0x4000)
        if is7ffd and not self.locked:
            self.page(v & 7)
            self.p7ffd, self.locked = v, bool(v & 0x20)
        if m == 'plus3' and port & 0xf002 == 0x1000:
            self.p1ffd = v
        if m != '48k' and port & 0xc002 == 0xc000:
            self.sel = v & 15
        elif m != '48k' and port & 0xc002 == 0x8000 and self.sel is not None:
            self.ay[self.sel] = v

    def page(self, b):
        mem = self.cpu.mem
        if self.cur not in (2, 5):
            self.banks[self.cur][:] = mem[0xc000:]
        mem[0xc000:] = mem[0x4000:0x8000] if b == 5 else mem[0x8000:0xc000] if b == 2 else self.banks[b]
        self.cur = b

    def bank(self, b):
        mem = self.cpu.mem
        if b in (5, 2):
            return mem[0x4000:0x8000] if b == 5 else mem[0x8000:0xc000]
        return mem[0xc000:] if b == self.cur else self.banks[b]


def run(job):
    try:
        return check(*job)
    except Exception as e:                      # noqa: BLE001 - one job's failure, reported
        return f'{Path(job[0]).name}, {job[1]}, {job[2]}', False, f'{type(e).__name__}: {e}'.strip()


def check(kind, machine, how, target, exe=None):
    with tempfile.TemporaryDirectory() as tmp:
        path = kind
        if kind in KINDS:
            snap = synthetic(kind)
            path = Path(tmp) / ('s.sna' if kind in ('sna', 'shadow') else 's.z80')
            if kind in ('sna', 'shadow'):
                sna2tape.write_sna(snap, path)
                snap = sna2tape.load(path)
            elif exe or kind == 'pent':
                write_z80(snap, path)
                snap = sna2tape.load(path)
                assert snap.pentagon == (kind == 'pent')
        else:
            snap = sna2tape.load(kind)
        snap = sna2tape.for_target(snap, target)
        if machine is None:
            machine = '128k' if snap.banks else '48k'
        p = sna2tape.make(snap, quick=True, log=lambda *a: None)
        tape = sna2tape.tape_of(p, 'test')
        clock = CLOCKS[machine]
        mine = Path(tmp) / ('t.wav' if how == 'wav' else 't.tzx')
        if how == 'wav':
            tape.write_wav(mine, 44100)
            rate, x = digtape.read_wav(mine)
            edges, first, end = digital.Samples(x, digital.Player(rate=rate, clock=clock)).signal()
        else:
            edges, first, end = digital.ideal(make_show.tape_pulses(tape), clock=clock)
            if exe:
                tape.write_tzx(mine)
        differs = exe and same_from_exe(exe, path, target, how, mine.read_bytes())
    if how == 'dropout':                        # 2 ms of silence in the middle of the first A1 block
        b = tape.map()[0]
        mid = (b['start'] + b['end']) / 2 * clock
        gap = [e for e in edges if mid <= e < mid + 0.002 * clock]
        edges = [e for e in edges if e not in gap[:len(gap) // 2 * 2]]
    name = (f'{Path(kind).name}, {machine}, {how}: {"128K" if snap.banks else "48K"}, R {p.r_where}'
            + (f' ({p.damage:.0f} px)' if p.damage else '') + f', {len(p.blocks)} blocks, {p.mode}')
    if differs:
        return name, False, differs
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
    cpu.port_out = paging = Paging(cpu, machine)
    jp = p.t0 + p.t_n - 11                      # T's JP PC
    limit = t0 + int(end) + 5 * clock
    if how == 'dropout':
        stop = cpu.run(frozenset({jp, tx.MAIN_4}), limit)
        ok = (stop is None and cpu.mem[cpu.pc] == 0x76 and p.x0 <= cpu.pc < p.x1 and not cpu.iff1
              and paging.border[-1:] == [2])
        return name, ok, f'PC {cpu.pc:04x}, border {paging.border[-1:]}' + (
            ', the HALT after a failed block' if ok else '')
    if how == 'no128':
        stop = cpu.run(frozenset({jp, tx.MAIN_4}), limit)
        ok = stop == tx.MAIN_4 and cpu.mem[tx.ERR_NR] == OUT_OF_MEMORY
        return name, ok, f'stopped at {stop}, report {cpu.mem[tx.ERR_NR]}' + (
            ': 4 Out of memory' if ok else '')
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
    if snap.banks:
        pb = snap.p7ffd & 7
        where = {5: 0x4000, 2: 0x8000, pb: 0xc000} if pb not in (2, 5) else {5: 0x4000, 2: 0x8000}
        for b in range(8):
            base = where.get(b)
            diff = [k for k in range(BANK) if paging.bank(b)[k] != snap.banks[b][k]
                    and (base is None or base + k not in left)]
            if diff:
                bad.append(f'bank {b}: {len(diff)} bytes differ, first at {diff[0]:04x}')
        if paging.p7ffd != snap.p7ffd or paging.cur != pb:
            bad.append(f'$7FFD {paging.p7ffd}, bank {paging.cur} at $C000')
        rom = snap.p1ffd & 4 if snap.p1ffd is not None else snap.p7ffd >> 2 & 4
        if machine == 'plus3' and paging.p1ffd != rom:
            bad.append(f'$1FFD {paging.p1ffd}')
    else:
        diff = [a for a in range(0x4000, 0x10000) if cpu.mem[a] != snap.ram[a - 0x4000] and a not in left]
        if diff:
            bad.append(f'{len(diff)} bytes differ, first at {diff[0]:04x}')
        if machine != '48k' and (paging.cur != 0 or not paging.locked):
            bad.append(f'bank {paging.cur} at $C000, {"" if paging.locked else "not "}locked')
    if snap.ay and machine != '48k' and (paging.ay != list(snap.ay[0]) or paging.sel != snap.ay[1]):
        bad.append(f'AY {paging.ay}, {paging.sel}')
    return name, not bad, f'{secs:.1f} s' + ('' if not bad else ': ' + '; '.join(bad))


def main():
    args, opt = sys.argv[1:], {'--target': 'auto', '--machine': None, '--exe': None}
    while args[:1] and args[0] in opt:
        opt[args[0]], args = args[1], args[2:]
    exe = opt['--exe'] and str(Path(opt['--exe']).resolve())
    if args:
        jobs = [(f, opt['--machine'], 'tzx', opt['--target']) for f in args]
    else:
        jobs = [(k, m, 'tzx', 'auto') for k in KINDS48 + ('lock48',) for m in ('48k', '128k', 'plus3', 'pentagon')]
        jobs += [(k, m, 'tzx', 'auto') for k in KINDS128[:-1] for m in ('128k', 'plus3', 'pentagon')]
        jobs += [('roomy', '48k', 'wav', 'auto'), ('roomy', '128k', 'wav', 'auto'),
                 ('b128', '128k', 'wav', 'auto'), ('roomy', '48k', 'dropout', 'auto'),
                 ('b128', '48k', 'no128', 'auto')]
    jobs = [j + (exe,) for j in jobs]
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
