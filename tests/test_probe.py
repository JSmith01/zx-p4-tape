#!/usr/bin/env python3
"""Tests of the probe tape (dig/probe.py) on the Z80 core.

  1. dig/probe.asm is the generator's output; the BASIC line and the
     relocator put the program at $8000 and run it.
  2. A perfect signal on the plain core: every half the probe timed agrees
     with the edges it was fed to within its 24 T grid (so every path is
     what probe.py says it is).
  3. A perfect signal on the 48K, 128K and +3, both polarities: the tone
     means and the offset agree with the edges, the Z80's figures are what
     the Python mirror of its analysis makes of the same counts, the A1
     block loads, and the screen reads as it should.
  4. Through the player model (sim/digital.py) at both sample rates on the
     48K and 128K: the offset agrees with the edges, and each profile's
     margin agrees with the loader's own margin on the same player (as
     dig/sweep.py measures it): never YES where the loader failed, never NO
     where it had 10 T to spare, and within 15 T where the loader's margin
     is from -5 to +20 T.
  5. A lost edge shows as EDGES -1 in its section and nowhere else; SPACE
     stops the probe with BREAK.
  6. The tape: the WAV's own samples, read back through the player model,
     give the same verdicts; TZX and PZX carry the sections' pulses.

All of it is simulation.

    python3 tests/test_probe.py          # a few minutes on 10 cores
    python3 tests/test_probe.py --quick  # without 4 or the WAV read-back: about 10 s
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
import digrun                                           # noqa: E402
import digtape                                          # noqa: E402
import probe                                            # noqa: E402
import sweep                                            # noqa: E402
import zxtap                                            # noqa: E402

CLOCKS = {None: digital.CLOCK_48, '48k': digital.CLOCK_48, '128k': digital.CLOCK_128,
          'plus3': digital.CLOCK_128}
RESOLUTION = 15          # T: the margin is checked to this, against one 1 KB load's worst margin,
ZONE = (-5, 20)          # where the loader's margin is in this range (where the verdict is decided;
                         # outside it a failed load's figure or a perfect one's says little)


def perfect(machine, invert=False):
    clock = CLOCKS[machine]

    def make(p):
        e, first, end = digital.ideal(p, clock)
        return e, first ^ invert, end
    return probe.signal(make, clock), list(probe.signal.parts)


# ---------------------------------------------------------------- 1

def generated_file():
    ok = (ROOT / 'dig' / 'probe.asm').read_text() == probe.build_asm()
    return 'dig/probe.asm is the generator\'s output', ok, '' if ok else 'run: python3 dig/probe.py --asm dig/probe.asm'


def basic_and_relocator():
    from z80 import Z80
    binary, sym = probe.build()
    prog = zxtap.basic_program(probe.BASIC, {1: probe.relocator(len(binary)) + binary})
    ok = prog[:2] == b'\x00\x01' and b'RANDOMIZE' not in prog      # tokenized
    line10 = prog[4 + struct.unpack('<H', prog[2:4])[0]:]
    ok = ok and line10[:2] == b'\x00\x0a'
    cpu = Z80()
    base = 0x5ccb                                       # PROG on a 48K
    cpu.mem[base:base + len(prog)] = prog
    cpu.bc = base + 5
    cpu.pc = base + 5
    cpu.sp = 0x7ff0
    stop = cpu.run(frozenset([0x8000]), 2_000_000)
    ok = ok and stop == 0x8000 and bytes(cpu.mem[0x8000:0x8000 + len(binary)]) == binary
    return 'BASIC: line 1 REM holds the program, line 10 copies it to $8000 and runs it', ok, \
        f'{len(prog)} bytes of BASIC'


# ---------------------------------------------------------------- 2

def grid():
    sig, parts = perfect(None)
    r = probe.run(sig, None, snapshots=True)
    caps = [s for s in r.snaps if len(s[1]) >= 40]
    bad = 0
    for (t0, e, first), (lvl, counts) in zip(parts, caps):
        # the probe's detections s_i = s_1 + sum of m: each true edge e_i must
        # lie in (s_i - 24, s_i] for one common offset
        c = probe.py_find_sync(counts)
        st, d, _ = probe.py_section(counts, len(e) - probe.LEAD - 4)
        if st:
            bad += 1
            continue
        k = c - (probe.LEAD + 2)                        # captured index of written half 0
        lo, hi = -1e9, 1e9
        s = 0
        for i in range(c - 2, len(counts) - 1):
            j = i - k                                   # edge j of the section ends written half j - 1
            if j >= len(e) - 1:
                break
            lo, hi = max(lo, e[j] - s), min(hi, e[j] - s + 24)
            s += probe._m(counts, i)
        bad += hi <= lo
    return 'plain core: every timed half matches its edges to the 24 T grid', bad == 0, \
        f'{len(caps)} sections, {bad} inconsistent'


# ---------------------------------------------------------------- 3

def perfect_machine(machine, invert):
    sig, parts = perfect(machine, invert)
    phase = random.Random(f'{machine} {invert}').randrange(70908)
    r = probe.run(sig, machine, phase, snapshots=True)
    py = probe.py_results(r.snaps)
    clock = CLOCKS[machine]
    worst = 0.0
    for k, (t0, e, first) in enumerate(parts[:len(probe.TONES)]):
        tr = probe.truth_tone(e, first, probe.TONES[k])
        t = r.tones[k]
        # the 128K's 4 T a display line makes the probe read short: allow 2%
        tol = 3 + (0.02 * probe.TONES[k] if machine == '128k' else 0)
        worst = max(worst, abs(t['hi'] - tr[0]) - tol, abs(t['lo'] - tr[1]) - tol)
    ok = r.returned and worst <= 0 and all(t['status'] == 0 for t in r.tones)
    ok = ok and abs(r.ofs) <= 2 and r.loader == 0
    ok = ok and [(t['hi'], t['lo']) for t in r.tones] == [(t['hi'], t['lo']) for t in py['tones']]
    ok = ok and [p['margin'] for p in r.profiles] == [p['margin'] for p in py['profiles']]
    ok = ok and r.screen == probe.screen_text(r.res())
    ok = ok and all(p['margin'] >= probe.YES_AT for p in r.profiles[:1])     # A1 on a perfect signal
    pol = 'inverted' if invert else 'as written'
    return (f'perfect signal, {machine}, {pol}: tones, offset, mirror, A1 block, screen', ok,
            f'ofs {r.ofs}, margins {[p["margin"] for p in r.profiles]}, loader {r.loader}, clock {clock}')


# ---------------------------------------------------------------- 4

POINTS = [('base', ''), ('offset', 0.3), ('in_highpass_hz', 200.0), ('level', 0.25), ('in_lowpass_hz', 7000.0),
          ('corner', 'harsh'), ('in_highpass_hz', 0.0)]
MACH = {'48k': digital.CLOCK_48, '128k': digital.CLOCK_128}


def _point(axis, value):
    return [pt for a, v, pt in sweep.points() if (a, v) == (axis, value)][0]


def loader_margins(job):
    """The loader's success and worst margin for one profile on one player,
    over two data seeds, as dig/sweep.py measures it: {machine: (ok, worst)}."""
    prof, rate, axis, value = job
    pt = _point(axis, value)
    rows = []
    for seed in range(2):
        rows += sweep.run_render((prof, rate, seed, 1024, {k: pt[k] for k in sweep.RENDER_KEYS},
                                  [(axis, value, pt)]))
    return job, {m: (all(r['ok'] for r in rows if r['machine'] == m),
                     min(r['worst'] for r in rows if r['machine'] == m)) for m in MACH}


def probe_on(job):
    rate, axis, value, mname = job
    pt = _point(axis, value)
    base = digital.Player(rate=rate, **{k: pt[k] for k in sweep.RENDER_KEYS})
    player = base.but(clock=MACH[mname], level=pt['level'], offset=pt['offset'], hysteresis=pt['hysteresis'],
                      clock_error=pt['clock_error'])
    sig = probe.signal(lambda p: digital.Rendering(p, base).signal(player), MACH[mname])
    parts = list(probe.signal.parts)
    r = probe.run(sig, mname, random.Random(str(job)).randrange(70908))
    tr = probe.truth_tone(parts[0][1], parts[0][2], 720)
    r.cpu = None                                        # it does not pickle
    return job, r, tr


def model_points():
    pjobs = [(rate, a, v, m) for rate in (44100, 48000) for a, v in POINTS for m in MACH]
    ljobs = [(p, rate, a, v) for p in probe.PROFILES for rate in (44100, 48000) for a, v in POINTS]
    with ProcessPoolExecutor() as pool:
        probes = list(pool.map(probe_on, pjobs))
        loads = {j + (m,): x for j, d in pool.map(loader_margins, ljobs) for m, x in d.items()}
    out = []
    for (rate, a, v, m), r, tr in probes:
        name = f'model {rate / 1000:g} kHz, {a} {v}, {m}'
        notes, ok = [], r.returned
        if tr and r.tones[0]['status'] == 0:
            x = (tr[0] - tr[1]) / 2
            ok = ok and abs(r.ofs - x) <= 2.5
            notes.append(f'ofs {r.ofs} (edges {x:+.1f})')
        bad = []
        for i, p in enumerate(probe.PROFILES):
            lok, lw = loads[(p, rate, a, v, m)]
            pr = r.profiles[i]
            pm = pr['margin'] if pr['status'] == 0 else None
            if pm is not None and pm >= probe.YES_AT and not lok:
                bad.append(f'{p} YES {pm} but the loader failed')
            if lok and lw >= 10 and (pm is None or pm < 0):
                bad.append(f'{p} NO {pm} but the loader had {lw:.0f}')
            if pm is not None and ZONE[0] <= lw <= ZONE[1] and abs(pm - lw) > RESOLUTION:
                bad.append(f'{p} {pm} vs {lw:.0f}')
        a1 = r.profiles[0]
        if a1['status'] == 0 and a1['margin'] >= probe.YES_AT and r.loader != 0:
            bad.append(f'A1 YES but its block gave {r.loader}')
        ok = ok and not bad
        notes.append('; '.join(bad) if bad else 'margins ' + ' '.join(
            f'{p}:{q["margin"] if q["status"] == 0 else "-"}' for p, q in zip(probe.PROFILES, r.profiles)))
        out.append((name, ok, ', '.join(notes)))
    return out


# ---------------------------------------------------------------- 5

def lost_edge():
    clock = CLOCKS['48k']
    victim = 5                                          # tone index 5: 192 T

    def make(p):
        e, first, end = digital.ideal(p, clock)
        if p[probe.LEAD + 2:-1] == probe.tone_content(probe.TONES[victim]):
            del e[probe.LEAD + 2 + 50]
        return e, first, end
    sig = probe.signal(make, clock)
    r = probe.run(sig, '48k', 999)
    others = all(t['status'] == 0 for k, t in enumerate(r.tones) if k != victim)
    ok = r.tones[victim]['status'] == 2 and r.tones[victim]['edges'] == -1 and others and r.loader == 0
    ok = ok and 'EDGES -1' in r.screen[probe.tone_place(victim)[0]]
    return 'a lost edge: EDGES -1 in its own section only', ok, r.screen[probe.tone_place(victim)[0]]


def space():
    sig, _ = perfect('48k')
    r = probe.run(sig, '48k', 0, keys=[(7, 0)])
    ok = r.returned and r.loader == 'break' and r.screen[probe.ROW_LOADER] == 'BREAK'
    return 'SPACE: BREAK, back to BASIC', ok, r.screen[probe.ROW_LOADER]


# ---------------------------------------------------------------- 6

def wav_roundtrip(rate):
    """The probe's part of the tape, as the WAV holds it, read back and played."""
    binary, _ = probe.build()
    t = probe.tape(binary)
    t.items = [it for it in t.items if it.kind != 'rom']
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'p.wav'
        t.write_wav(str(path), rate)
        r_, samples = digtape.read_wav(str(path))
    # the pause after the BASIC block, which the probe needs to clear the
    # screen; a little hysteresis, as an EAR input has, or the model's
    # comparator flickers on the last bits of the filters' tails in silence
    samples = [0.0] * int(probe.PAUSE_START / 1000 * rate) + samples
    player = digital.Player(rate=rate, clock=digital.CLOCK_48, hysteresis=0.05)
    sig = digital.Samples(samples, player).signal(player)
    r = probe.run(sig, '48k', 4321)
    ok = r.returned and r.loader == 0 and all(t['status'] == 0 for t in r.tones) \
        and all(p['status'] == 0 for p in r.profiles) and r.profiles[0]['margin'] >= probe.YES_AT
    return f'the WAV at {rate} Hz, read back through the player model', ok, \
        f'A1 {r.profiles[0]["margin"]}, ofs {r.ofs}, loader {r.loader}'


def emulator_files():
    binary, _ = probe.build()
    t = probe.tape(binary)
    secs = probe.sections()
    with tempfile.TemporaryDirectory() as tmp:
        t.write_tzx(str(Path(tmp) / 'p.tzx'))
        t.write_pzx(str(Path(tmp) / 'p.pzx'))
        tzx = (Path(tmp) / 'p.tzx').read_bytes()
        pzx = (Path(tmp) / 'p.pzx').read_bytes()
    pulses = []
    i = 10
    while i < len(tzx):
        bid = tzx[i]
        if bid == 0x13:
            n = tzx[i + 1]
            pulses += struct.unpack(f'<{n}H', tzx[i + 2:i + 2 + 2 * n])
            i += 2 + 2 * n
        elif bid == 0x11:
            n = int.from_bytes(tzx[i + 16:i + 19], 'little')
            i += 19 + n
        elif bid == 0x20:
            i += 3
        else:
            return 'TZX and PZX', False, f'block {bid:#x}'
    want = [int(round(p)) for _, _, ps, _ in secs for p in ps]
    ok = pulses == want and pzx[:4] == b'PZXT'
    return 'TZX and PZX: the sections\' pulses, ROM block first', ok, f'{len(pulses)} pulses'


# ---------------------------------------------------------------- run

def single(fn, *a):
    try:
        r = fn(*a)
        return r if isinstance(r, list) else [r]
    except Exception as e:                              # noqa: BLE001
        import traceback
        return [(f'{fn.__name__}{a}', False, traceback.format_exc(limit=3))]


def main():
    quick = '--quick' in sys.argv[1:]
    probe.build()
    jobs = [(generated_file,), (basic_and_relocator,), (grid,), (lost_edge,), (space,), (emulator_files,)]
    for m in ('48k', '128k', 'plus3'):
        for inv in (False, True):
            jobs.append((perfect_machine, m, inv))
    for rate in () if quick else (44100, 48000):
        jobs.append((wav_roundtrip, rate))
    with ProcessPoolExecutor() as pool:
        futures = [pool.submit(single, *j) for j in jobs]
        results = [x for f in futures for x in f.result()]
    if not quick:
        results += model_points()
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + str(detail))
    print(f'{len(results) - failed}/{len(results)} passed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
