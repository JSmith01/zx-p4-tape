#!/usr/bin/env python3
"""The digital max-speed loader (dig/) on the Z80 core.

  1. dig/digload.asm is what dig/gen_loader.py writes for the default profile.
  2. Paths: on a core with no contention, every IN after the sync is where
     the generator put it: each sample 8k T after the one before, every
     chain's samples at its listed times from the IN that saw the last edge,
     moved by exactly 8v T for the offset correction. Every profile.
  3. Contention: the same on the 48K at random frame phases, once its first
     IN in the display has locked to a free slot; on the 128K every
     difference is one of the line's 4 T slips; on the +3 there are none.
  4. Loads on the 48K, 128K and +3 at random frame phases, every profile,
     at the machine's clock; a load into screen memory; both polarities;
     every key but SPACE held down; SPACE stops the pilot search.
  5. The offset measurement: high halves x T long and low halves x T short
     give v = round(x / 8), within the slide's range; a perfect pilot gives
     v = 0 on a contended machine at nearly every frame phase.
  6. Damage: a wrong symbol, a lost edge, an extra edge, a tape that stops,
     a tape with more or fewer bytes than asked for. Each fails with its
     code and none returns carry with wrong bytes; then random damage.
  7. Arguments, no pilot, registers kept.
  8. The writer: WAV at 44.1 and 48 kHz through the player model, TZX and
     PZX pulses, and the Python reference reader.

All of it is simulation.

    python3 tests/test_dig.py            # a few seconds on 10 cores
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig'), str(ROOT / 'tools')]

import digformat                                        # noqa: E402
import digital                                          # noqa: E402
import digrun                                           # noqa: E402
import digtape                                          # noqa: E402
import eye                                              # noqa: E402
import gen_loader                                       # noqa: E402

PROFILES = sorted(digformat.PROFILES)
DEF = digformat.DEFAULT                  # the machine, key, damage and argument tests use it
CLOCKS = {None: digital.CLOCK_48, '48k': digital.CLOCK_48, '128k': digital.CLOCK_128,
          'plus3': digital.CLOCK_128}
D0 = digformat.data_start()


def payload(n, seed=1):
    rng = random.Random(seed)
    return bytes(rng.randrange(256) for _ in range(n))


def ideal(pulses, machine=None, first=False):
    e, f, end = digital.ideal(pulses, clock=CLOCKS[machine])
    return e, first, end


def body_symbols(data):
    return digformat.symbols(bytes(digformat.check_bytes(data)) + data)


# ---------------------------------------------------------------- 1

def generated_file():
    text, _ = gen_loader.build_asm(digformat.DEFAULT)
    ok = (ROOT / 'dig' / 'digload.asm').read_text() == text
    return 'dig/digload.asm is the generator\'s output', ok, '' if ok else 'run: python3 dig/gen_loader.py -o dig/digload.asm'


# ---------------------------------------------------------------- 2, 3

def chain_names(set_name, n_symbols):
    out = []
    for i in range(n_symbols):
        pos, rnd = i % 4, i // 4
        if pos == 0:
            out.append(('hentry', 'hs1', 'hs2')[rnd] + '_' + set_name if rnd < 3 else 'h_' + set_name)
        else:
            out.append(f'c{pos}_{set_name}')
    return out


def path_check(run, edges, syms, set_name):
    """Compare every IN after the sync edge with the chains' listed times.
    Returns (number of INs checked, [(index, expected, actual, step)]): the
    times from the IN that saw the last edge, and by how much this IN moved
    against the one before it (0 for the first sample of a chain)."""
    meta = run.meta
    v = run.vcorr
    log_t = [t for t, _ in run.log]
    import bisect
    names = chain_names(set_name, len(syms))
    k = bisect.bisect_left(log_t, edges[D0])          # the IN that saw sync_b's edge
    bad, n = [], 0
    for i, name in enumerate(names):
        ch = meta['chains'][name]
        shift = 8 * v if ch['high'] else -8 * v
        m = bisect.bisect_left(log_t, edges[D0 + i + 1])
        before = 0
        for j in range(k + 1, m + 1):
            want = ch['samples'][j - k - 1][0] + shift
            got = log_t[j] - log_t[k]
            n += 1
            if got != want:
                bad.append((j, want, got, got - want - before))
            before = got - want
        k = m
    return n, bad


def paths(profile, x):
    data = payload(200, 7)
    pulses = digformat.block_pulses(data, profile)
    pulses = skew(pulses, x)
    r = digrun.load(ideal(pulses), 0x9000, len(data), profile, log=True)
    n, bad = path_check(r, ideal(pulses)[0], body_symbols(data), 'A')
    gaps = [b[0] - a[0] for a, b in zip(r.log, r.log[1:])]
    ok = r.ok and n > 800 and not bad and r.mem(0x9000, len(data)) == data
    return (f'paths {profile}, offset {x:+d} T: every IN where the generator put it', ok,
            f'{n} INs, v {r.vcorr}, {len(bad)} off {bad[:3]}, gaps mod 8: {sorted({g % 8 for g in gaps[-n:]})}')


def contention(machine, profile, seed):
    rng = random.Random(seed)
    data = payload(600, seed)
    pulses = digformat.block_pulses(data, profile)
    phase = rng.randrange(70908)
    r = digrun.load(ideal(pulses, machine), 0xc000, len(data), profile, machine=machine, phase=phase,
                    log=True, bank=0)
    n, bad = path_check(r, ideal(pulses, machine)[0], body_symbols(data), 'A')
    steps = [b[3] for b in bad if b[3]]
    locks = [x for x in steps if x != 4]
    if machine == '48k':
        # one lock at the first IN in the display, then nothing
        good = len(steps) <= 1 and all(0 < x <= 6 for x in steps)
    elif machine == '128k':
        # a 4 T slip in each display line (228 T a line is 4 T past a
        # multiple of 8), and the first lock
        good = len(locks) <= 1 and all(0 < x <= 6 for x in locks)
    else:
        good = not bad
    slips = len(steps)
    ok = r.ok and r.mem(0xc000, len(data)) == data and good
    return (f'contention {machine} {profile}: the INs keep their places', ok,
            f'phase {phase}, {n} INs, {slips} moved {bad[:3]}')


# ---------------------------------------------------------------- 4

def loads(machine, profile, seed):
    rng = random.Random(seed)
    n = rng.choice([1, 2, 255, 256, 257, 1000])
    data = payload(n, seed)
    phase = rng.randrange(70908)
    r = digrun.load(ideal(digformat.block_pulses(data, profile), machine), 0x8c00, n, profile,
                    machine=machine, phase=phase)
    return (f'load {machine} {profile} {n} bytes', r.ok and r.mem(0x8c00, n) == data,
            f'phase {phase} status {r.status}')


def screen(machine, seed):
    rng = random.Random(seed)
    data = payload(6912, seed)
    phase = rng.randrange(70908)
    pulses = digformat.block_pulses(data, DEF)
    r = digrun.load(ideal(pulses, machine), 0x4000, len(data), DEF, machine=machine, phase=phase,
                    log=True)
    ms = eye.margins(r, ideal(pulses, machine)[0], body_symbols(data), D0, 'A')
    w, _ = eye.summary(ms)
    return (f'screen {machine}: 6912 bytes into $4000', r.ok and r.mem(0x4000, 6912) == data,
            f'phase {phase}, status {r.status}, worst margin {w:.1f} T')


def polarity(profile):
    data = payload(500, 3)
    pulses = digformat.block_pulses(data, profile)
    out = []
    for first in (False, True):
        r = digrun.load(ideal(pulses, '48k', first), 0x9000, len(data), profile, machine='48k',
                        phase=1234, log=True)
        n, bad = path_check(r, ideal(pulses)[0], body_symbols(data), 'B' if first else 'A')
        out.append(r.ok and r.mem(0x9000, len(data)) == data and n > 0
                   and len([b for b in bad if b[3]]) <= 1)
    return f'polarity {profile}: both, each through its own set of chains', all(out), str(out)


def keys():
    data = payload(400, 4)
    pulses = digformat.block_pulses(data, DEF)
    held = [(row, bit) for row in range(8) for bit in range(5) if (row, bit) != (7, 0)]
    r = digrun.load(ideal(pulses, '48k'), 0x9000, len(data), DEF, machine='48k', keys=held)
    r2 = digrun.load(ideal(pulses, '48k'), 0x9000, len(data), DEF, machine='48k', keys=[(7, 0)])
    ok = r.ok and r.mem(0x9000, len(data)) == data and r2.status == 3 and not r2.carry
    return 'keys: 39 held, still loads; SPACE stops it (3)', ok, f'{r.status} {r2.status}'


# ---------------------------------------------------------------- 5

def skew(pulses, x):
    """High halves x T longer, low halves x T shorter: what a comparator offset does."""
    return [p + x if i % 2 == 0 else p - x for i, p in enumerate(pulses)]


def offset(profile, x):
    data = payload(300, 5)
    pulses = skew(digformat.block_pulses(data, profile), x)
    r = digrun.load(ideal(pulses), 0x9000, len(data), profile)
    V = r.meta['V']
    want = max(-V, min(V, int(round(x / 8))))
    ok = r.vcorr == want or (abs(x / 8 - round(x / 8)) > 0.4 and abs(r.vcorr - x / 8) <= 0.6)
    loaded = r.ok and r.mem(0x9000, len(data)) == data
    if abs(x) <= 8 * V:
        ok = ok and loaded
    return f'offset {profile} {x:+d} T: v = {want}', ok, f'v {r.vcorr}, status {r.status}'


def offset_contended(machine):
    """A perfect pilot at 40 frame phases: contention moves the counts, and
    the measurement must still find no offset in nearly every load (with 64
    pairs it was a step out in about 1 load in 6)."""
    data = payload(16, 7)
    pulses = digformat.block_pulses(data, DEF)
    vs = [digrun.load(ideal(pulses, machine), 0x9000, len(data), DEF, machine=machine,
                      phase=ph).vcorr for ph in range(0, 70908, 70908 // 40)][:40]
    off = sum(v != 0 for v in vs)
    return f'offset {machine}: a perfect pilot reads v = 0 at 38 of 40 phases or more', off <= 2, \
        f'{off} out by a step'


# ---------------------------------------------------------------- 6

def damaged():
    data = payload(400, 6)
    p = digformat.block_pulses(data, DEF)
    n = len(data)
    i = D0 + 2 * 4 + 4 * 150 + 1                 # a half in the middle of byte 150
    cases = []
    q = list(p)
    q[i] = p[i] + 48 if p[i] < 264 else p[i] - 48
    cases.append(('wrong symbol', q, n, {6}))
    q = list(p)
    q[i:i + 2] = [p[i] + p[i + 1]]
    cases.append(('lost edge', q, n, {4, 5, 6}))
    q = list(p)
    q[i:i + 1] = [p[i] - 120, 120] if p[i] > 240 else [p[i] + 0, 120]
    cases.append(('extra edge', q, n, {4, 5, 6}))
    cases.append(('stops', p[:i], n, {4}))
    cases.append(('5 bytes more', digformat.block_pulses(data + b'12345', DEF), n, {5}))
    cases.append(('5 bytes fewer', digformat.block_pulses(data[:-5], DEF), n, {4}))
    out, ok = [], True
    for name, q, length, codes in cases:
        mem = bytearray(65536)
        r = digrun.load(ideal(q), 0x9000, length, DEF, mem=mem)
        good = r.status in codes and not r.carry and not any(r.cpu.mem[0x9000 + length:0x9000 + length + 16])
        ok &= good
        out.append(f'{name}: {r.status}')
    return 'damage: each fails with its code, never past the length', ok, ', '.join(out)


def random_damage(seed):
    rng = random.Random(seed)
    data = payload(300, seed)
    p = digformat.block_pulses(data, DEF)
    bad = 0
    for _ in range(12):
        q = list(p)
        i = rng.randrange(D0, len(q) - 1)
        kind = rng.randrange(3)
        if kind == 0:
            q[i] += rng.choice([-1, 1]) * rng.choice([48, 96, 30])
        elif kind == 1:
            q[i:i + 2] = [q[i] + q[i + 1]]
        else:
            s = rng.uniform(0.2, 0.8)
            q[i:i + 1] = [q[i] * s, q[i] * (1 - s)]
        r = digrun.load(ideal(q), 0x9000, len(data), DEF)
        same = r.mem(0x9000, len(data)) == data
        if r.carry and not same:
            bad += 1
    return f'random damage {seed}: never carry with wrong bytes', bad == 0, f'{bad} silent'


# ---------------------------------------------------------------- 7

def args_and_quiet():
    data = payload(10)
    p = digformat.block_pulses(data, DEF)
    r0 = digrun.load(ideal(p), 0x9000, 0, DEF)
    r1 = digrun.load(ideal(p), 0x9000, 65534, DEF)
    rom = [2168] * 20000
    r2 = digrun.load(ideal(rom), 0x9000, 10, DEF, extra_seconds=0.5)
    ok = (r0.status, r1.status, r2.status) == (2, 2, 1) and not (r0.carry or r1.carry or r2.carry)
    return 'length 0 and 65534: 2; ROM pilot only: 1', ok, f'{r0.status} {r1.status} {r2.status}'


def registers():
    data = payload(100)
    p = digformat.block_pulses(data, DEF)
    binary, sym, meta, _ = digrun.build(DEF)
    from z80 import Z80
    cpu = Z80(port_in=digrun.Ear(*ideal(p)[:2]))
    cpu.mem[digrun.ORG:digrun.ORG + len(binary)] = binary
    cpu.sp, cpu.ix, cpu.iy = digrun.STACK, 0x9000, 0x5c3a
    cpu.h_, cpu.l_ = 0x27, 0x58
    cpu.d, cpu.e = 0, len(data)
    cpu.pc = sym['stub']
    cpu.run(frozenset([sym['stub'] + 3]), ideal(p)[2] + 1_000_000)
    ok = (cpu.a == 0 and cpu.f & 1 and cpu.iy == 0x5c3a and (cpu.h_, cpu.l_) == (0x27, 0x58)
          and cpu.iff1 and cpu.sp == digrun.STACK)
    return 'keeps IY, HL\' and SP, interrupts back on', ok, f'iy {cpu.iy:04x} hl\' {cpu.h_:02x}{cpu.l_:02x}'


# ---------------------------------------------------------------- 8

def writer(rate, machine):
    data = payload(700, 8)
    tape = digtape.Tape()
    tape.dig(data, 'A1')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 't.wav'
        tape.write_wav(path, rate)
        r, x = digtape.read_wav(path)
    sig = digital.Samples(x, digital.Player(rate=r, clock=CLOCKS[machine])).signal()
    run = digrun.load(sig, 0x9000, len(data), 'A1', machine=machine, phase=5000)
    return (f'writer WAV {rate} Hz, A1, player model, {machine}', run.ok and run.mem(0x9000, len(data)) == data,
            f'status {run.status}')


def emulator_files():
    data = payload(300, 9)
    tape = digtape.Tape()
    tape.rom_code('x', 0x8000, b'\x00' * 10)
    tape.dig(data, 'A3', pause_ms=500)
    want = [int(round(v)) for v in digformat.block_pulses(data, 'A3')]
    with tempfile.TemporaryDirectory() as tmp:
        tape.write_tzx(Path(tmp) / 't.tzx')
        tape.write_pzx(Path(tmp) / 't.pzx')
        tzx = (Path(tmp) / 't.tzx').read_bytes()
        pzx = (Path(tmp) / 't.pzx').read_bytes()
    got, i = [], 10
    while i < len(tzx):
        bid = tzx[i]
        if bid == 0x11:
            n = int.from_bytes(tzx[i + 16:i + 19], 'little')
            i += 19 + n
        elif bid == 0x13:
            n = tzx[i + 1]
            got += list(struct.unpack(f'<{n}H', tzx[i + 2:i + 2 + 2 * n]))
            i += 2 + 2 * n
        elif bid == 0x20:
            i += 3
        else:
            return 'TZX and PZX carry the pulses', False, f'block {bid:02x}'
    puls, i = [], 0
    while i < len(pzx):
        tag, n = pzx[i:i + 4], struct.unpack('<I', pzx[i + 4:i + 8])[0]
        if tag == b'PULS':
            w = struct.unpack(f'<{n // 2}H', pzx[i + 8:i + 8 + n])
            out, j = [], 0
            while j < len(w):
                cnt = 1
                if w[j] & 0x8000:
                    cnt = w[j] & 0x7fff
                    j += 1
                d = w[j]
                if d & 0x8000:
                    d = (d & 0x7fff) << 16 | w[j + 1]
                    j += 1
                j += 1
                out += [d] * cnt
            puls.append(out)
        i += 8 + n
    dig = puls[-1]                               # the digital block comes last
    dig = dig[1:] if dig[0] == 0 else dig
    edges = [0]
    for v in want:
        edges.append(edges[-1] + v)
    ok = got == want and dig == want and digformat.read(edges, 'A3') == data
    return 'TZX and PZX carry the pulses; the reference reader reads them', ok, \
        f'tzx {len(got)} pzx {len(dig)} of {len(want)}'


def single(fn, *a):
    return fn(*a)


def main():
    jobs = [(generated_file,), (keys,), (damaged,), (args_and_quiet,), (registers,), (emulator_files,)]
    for p in PROFILES:
        jobs.append((paths, p, 0))
        jobs.append((polarity, p))
    for x in (-21, -12, -5, 3, 9, 17, 26):
        jobs.append((paths, 'A3', x))
        jobs.append((offset, 'A3', x))
    for x in (-30, 30):
        jobs.append((offset, 'A1', x))
    for m in ('48k', '128k', 'plus3'):
        jobs.append((offset_contended, m))
    for m in ('48k', '128k', 'plus3'):
        for p in PROFILES:
            jobs.append((contention, m, p, len(jobs)))
            for seed in range(2):
                jobs.append((loads, m, p, 100 * seed + len(jobs)))
        jobs.append((screen, m, 11))
    for seed in range(6):
        jobs.append((random_damage, seed))
    for rate in (44100, 48000):
        for m in ('48k', '128k'):
            jobs.append((writer, rate, m))
    for p in PROFILES:
        digrun.build(p)
    failed = 0
    with ProcessPoolExecutor() as pool:
        futures = [pool.submit(single, *j) for j in jobs]
        for f in futures:
            name, ok, detail = f.result()
            failed += not ok
            print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    print(f'{len(jobs) - failed}/{len(jobs)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
