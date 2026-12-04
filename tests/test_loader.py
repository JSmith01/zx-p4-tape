"""The loader on the Z80 core: every build option, exact lengths, parity,
resume, guided rewinds, the hook, arguments, registers, other blocks, the
threshold eye, a worn deck on four Spectrum models, repair and the flywheel,
and the same with border stripes.

    python3 tests/test_loader.py            # about 3 minutes on 10 cores
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
import harness                                          # noqa: E402
from harness import Options                             # noqa: E402
import p4format                                         # noqa: E402

CLOCK = channel.CLOCK_128
ID = 0xa4


def pulses(data, group, opt, block_id=ID):
    return p4format.block_pulses(data, block_id, group, p4format.PROFILES[str(opt.profile)])


def ideal(p, clock=CLOCK):
    return channel.ideal(p, clock=clock)


def chunk_spans(data, group, opt):
    """Pulse index ranges of each chunk's frame, in tape order."""
    out, k = [], 0
    for n, (index, _) in enumerate(p4format.chunks(data, group)):
        k += (p4format.LEAD_PILOT if n == 0 else p4format.CHUNK_PILOT) + 2
        out.append((index, k, k + 261 * 8))
        k += 261 * 8
    return out


def erase(signal, p, spans, ms=30):
    """A damaged spot: lose every edge for `ms` in the middle of each pulse range."""
    edges, first, end = signal
    t = [sum(p[:i]) * CLOCK / p4format.CLOCK + 0.3 * CLOCK for i in range(len(p) + 1)]
    half = ms / 2000 * CLOCK
    bad = [((t[a] + t[b]) / 2 - half, (t[a] + t[b]) / 2 + half) for a, b in spans]
    kept = [e for e in edges if not any(lo <= e <= hi for lo, hi in bad)]
    if (len(edges) - len(kept)) % 2:                     # keep the level sequence sane
        kept = kept[:-1]
    return kept, first, end


def join(*signals, gap=1.5):
    """Play signals one after another with gap seconds of silence."""
    edges, end = [], 0.0
    first = signals[0][1]
    offset = 0.0
    for e, f, stop in signals:
        if edges and (len(edges) % 2) != (f != first):  # keep the level continuous
            pass
        edges += [x + offset for x in e]
        offset += stop + gap * CLOCK
        end = offset
    return edges, first, end


def payload(n, seed=0):
    return random.Random(n * 31 + seed).randbytes(n)


# ---------------------------------------------------------------- the checks

def clean(job):
    opt, n, group = job
    data = payload(n)
    dest = 0x5ff3                                        # odd, unaligned
    r = harness.load(ideal(pulses(data, group, opt)), n, ID, group, opt, dest=dest,
                     regs={})
    # the bytes either side must be untouched (the harness leaves memory zero)
    around = r.mem(dest - 16, 16) + r.mem(dest + n, 16)
    ok = r.status == 0 and r.carry and r.mem(dest, n) == data and around == bytes(32)
    return f'clean {opt} n={n} g={group}', ok, f'status {r.status} got {r.var("got")}/{r.var("total")}'


def eye(job):
    """Every decision on a clean tape at least `need` counts from a threshold."""
    opt, need = job
    data = payload(4096, 1)
    sig = ideal(pulses(data, 8, opt))
    cpu, sym = harness.make_cpu(sig, opt)
    cpu.sp = harness.STACK
    cpu.ix, cpu.d, cpu.e, cpu.a, cpu.c = 0x4000, 4096 >> 8, 0, ID, 8
    cpu.pc = sym['stub_load']
    stops = frozenset({sym['p4.decide'], sym['stub_load'] + 3})
    want = []
    for index, body in p4format.chunks(data, 8):
        for b in p4format.frame(ID, index, body):
            want += [b >> s & 3 for s in (6, 4, 2, 0)]
    worst = 99
    k = 0
    while cpu.run(stops, sig[2] + 4 * CLOCK) == sym['p4.decide']:
        t = [cpu.mem[sym[f'p4.t{j}'] + 1] for j in (1, 2, 3)]
        b = cpu.b
        if k < len(want):
            for j, th in enumerate(t):
                worst = min(worst, (b - th + 0.5) if want[k] > j else (th - 0.5 - b))
        k += 1
        cpu.step()
    return f'eye {opt}', worst >= need and k == len(want), f'worst {worst} decisions {k}/{len(want)}'


def worn(job):
    machine, seed, border = job
    opt = Options(border=border)
    data = payload(4096, seed)
    deck = channel.WORN.but(clock=channel.CLOCK_48 if machine in ('48k', 'pentagon') else CLOCK)
    sig = channel.play(pulses(data, 8, opt), deck, seed=seed)
    r = harness.load(sig, 4096, ID, 8, opt, dest=0x4000, machine=machine,
                     phase=random.Random(seed).randrange(70908))
    ok = r.status == 0 and r.mem(0x4000, 4096) == data
    return f'worn deck on {machine} seed {seed}{", stripes" if border else ""}', ok, \
        f'status {r.status} fixed {r.var("fixed")}'


def stripes():
    """P4_LOAD_BORDER: an OUT on every edge, MIC and the speaker bit clear,
    red and cyan in the pilot, blue and yellow in the data, a symbol's edges
    flipping the colour. Off, the loader sends nothing."""
    data = payload(1000, 16)
    out = []
    for border in (1, 0):
        opt = Options(border=border)
        outs = []
        r = harness.load(ideal(pulses(data, 0, opt)), 1000, ID, 0, opt,
                         port_out=lambda port, v, t: outs.append((port, v)) if not port & 1 else None)
        out.append((r.status, outs))
    (status, outs), (status0, outs0) = out
    v = [x for _, x in outs]
    pilot = {2, 5}
    data_runs, run = [], 0                      # OUTs in each stretch of data colours
    for a, b in zip(v, v[1:] + [None]):
        if a & 7 not in pilot:
            run += 1
            if b is None or b & 7 in pilot:
                data_runs.append(run)
                run = 0
    chunks = len(list(p4format.chunks(data, 0)))
    ok = (status == 0 and status0 == 0 and not outs0
          and all(x & 0x18 == 0 for x in v)                                  # MIC and speaker clear
          and {x & 7 for x in v} == {1, 2, 5, 6}
          and len(data_runs) == chunks and all(n == 261 * 8 for n in data_runs)  # every data edge
          and all((a ^ b) & 7 == 7 for a, b in zip(v, v[1:])
                  if (a & 7 in pilot) == (b & 7 in pilot)))                  # each edge flips
    return 'border stripes: pilot red/cyan, data blue/yellow, MIC clear', ok, \
        f'status {status}/{status0} OUTs {len(v)} (off: {len(outs0)}) colours {sorted({x & 7 for x in v})} ' \
        f'data runs {data_runs}'


def parity_one():
    opt = Options()
    data = payload(3000, 2)
    p = pulses(data, 4, opt)
    spans = [s for s in chunk_spans(data, 4, opt) if s[0] == 5]          # data chunk 5
    r = harness.load(erase(ideal(p), p, [s[1:] for s in spans]), 3000, ID, 4, opt)
    ok = r.status == 0 and r.mem(0x6000, 3000) == data and r.var('fixed') == 1
    return 'parity rebuilds one lost chunk', ok, f'status {r.status} fixed {r.var("fixed")}'


def parity_last():
    """The last, short chunk lost: rebuilt from parity to its exact length."""
    opt = Options()
    data = payload(2600, 3)                                              # chunk 10 holds 40 bytes
    p = pulses(data, 4, opt)
    spans = [s for s in chunk_spans(data, 4, opt) if s[0] == 10]
    r = harness.load(erase(ideal(p), p, [s[1:] for s in spans]), 2600, ID, 4, opt, dest=0x6010)
    ok = (r.status == 0 and r.mem(0x6010, 2600) == data and r.var('fixed') == 1
          and r.mem(0x6010 + 2600, 32) == bytes(32))
    return 'parity rebuilds the short last chunk exactly', ok, f'status {r.status}'


def parity_two_then_resume():
    opt = Options()
    data = payload(3000, 4)
    p = pulses(data, 4, opt)
    spans = [s[1:] for s in chunk_spans(data, 4, opt) if s[0] in (4, 6)]  # same group
    first = harness.load(erase(ideal(p), p, spans), 3000, ID, 4, opt)
    again = harness.load(ideal(p), 3000, ID, 4, opt, resume_from=first)
    ok = (first.status == 1 and not first.carry and again.status == 0
          and again.mem(0x6000, 3000) == data)
    return 'two lost in a group fail, a second pass resumes', ok, f'{first.status} then {again.status}'


def guided_rewind():
    opt = Options(guided=1, parity=0)
    data = payload(3000, 5)
    p = pulses(data, 0, opt)
    spans = [s[1:] for s in chunk_spans(data, 0, opt) if s[0] == 2]
    tape = join(erase(ideal(p), p, spans), ideal(p))
    r = harness.load(tape, 3000, ID, 0, opt)
    ok = r.status == 0 and r.mem(0x6000, 3000) == data and 1 in r.hints_seen
    return 'guided: asks to rewind, then finishes on the next pass', ok, \
        f'status {r.status} hook events {sorted(set(r.hook_events))}'


def guided_parity_no_rewind():
    opt = Options(guided=1)
    data = payload(3000, 6)
    p = pulses(data, 4, opt)
    spans = [s[1:] for s in chunk_spans(data, 4, opt) if s[0] == 1]
    r = harness.load(erase(ideal(p), p, spans), 3000, ID, 4, opt)
    ok = r.status == 0 and r.mem(0x6000, 3000) == data and not r.hints_seen & {1, 3}
    return 'guided with parity: one loss needs no rewind', ok, f'status {r.status}'


def guided_big(job):
    """32 KB guided, chunks back to back: the evaluation must fit in a pilot."""
    group, damage, *rest = job
    opt = Options(guided=1, parity=1, repair=rest[0] if rest else 0)
    data = payload(32768, group)
    p = pulses(data, group, opt)
    sig = ideal(p)
    if damage:                                   # lose chunk 70, then play the tape again
        spans = [s[1:] for s in chunk_spans(data, group, opt) if s[0] == 70]
        sig = join(erase(sig, p, spans), sig)
    r = harness.load(sig, 32768, ID, group, opt, dest=0x0000)   # the simulated RAM is flat
    asked = bool(r.hints_seen & {1, 3})
    ok = r.status == 0 and r.mem(0, 32768) == data and asked == (damage and not group)
    return f'guided 32 KB, group {group}, damage {damage}, repair {opt.repair}', ok, \
        f'status {r.status} got {r.var("got")}/{r.var("total")} hints {sorted(r.hints_seen)}'


def args():
    opt = Options()
    sig = ideal(pulses(payload(10), 0, opt))
    results = []
    for n, group, o in ((0, 0, opt), (32769, 0, opt), (3000, 128, opt), (3000, 4, Options(parity=0)),
                        (256 * 40, 1, opt)):                             # 40 groups > 16
        r = harness.load(sig, n, ID, group, o, extra_seconds=0.5)
        results.append(r.status == 2 and not r.carry)
    return 'bad arguments return 2', all(results), str(results)


def registers():
    opt = Options()
    data = payload(300)
    regs = {'iy': 0x5c3a, 'h_': 0x27, 'l_': 0x58, 'b_': 0x12, 'c_': 0x34, 'd_': 0x56, 'e_': 0x78,
            'a_': 0x9a, 'f_': 0xbc, 'iff1': 1, 'iff2': 1}
    r = harness.load(ideal(pulses(data, 0, opt)), 300, ID, 0, opt, dest=0x7000, regs=regs)
    c = r.cpu
    kept = (c.ix == 0x7000 and c.iy == 0x5c3a and (c.h_, c.l_, c.b_, c.c_, c.d_, c.e_, c.a_, c.f_)
            == (0x27, 0x58, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc) and c.iff1 == 1)
    return 'keeps IX, IY, the alternate set and interrupts on', r.status == 0 and kept, \
        f'ix {c.ix:04x} iy {c.iy:04x} hl\' {c.h_:02x}{c.l_:02x} iff1 {c.iff1}'


def hook_abort():
    opt = Options(abort_after=2)
    data = payload(3000)
    r = harness.load(ideal(pulses(data, 0, opt)), 3000, ID, 0, opt)
    return 'the hook can stop the load', r.status == 3 and r.var('got') == 2, f'status {r.status}'


def other_block():
    opt = Options()
    a, b = payload(1000, 7), payload(1000, 8)
    tape = join(ideal(pulses(a, 0, opt, 0xa5)), ideal(pulses(b, 0, opt, ID)))
    r = harness.load(tape, 1000, ID, 0, opt)
    ok = (r.status == 0 and r.mem(0x6000, 1000) == b and 3 in r.hook_events
          and r.var('seen_id') == ID and r.var('seen_index') == 3)
    return 'skips another block id, telling the hook', ok, \
        f'status {r.status} events {sorted(set(r.hook_events))} seen {r.var("seen_id"):02x}/{r.var("seen_index")}'


def misread(p, data, group, opt, index, symbols):
    """Misread symbols of a chunk by a hair: lengthen both halves of each by
    155 T, so the period lands 25 T past the threshold above (a symbol 3 is
    shortened instead). Whether it reads wrong then depends on the phase of
    the loader's 38 T sampling; if it does, it is within the 1.5 counts that
    repair notes. `symbols` are numbers within the frame (0 = the block id's
    top two bits)."""
    q = list(p)
    span = [s for s in chunk_spans(data, group, opt) if s[0] == index][0]
    for j in symbols:
        k = span[1] + 2 * j
        d = -155 if q[k] == p4format.PROFILES[str(opt.profile)].halves[3] else 155
        q[k] += d
        q[k + 1] += d
    return q


PHASES = range(0, 40, 5)                # T added to the first pulse: the sampling phase


def phased(q, n, group, opt, **kw):
    """Load the tape at every sampling phase."""
    out = []
    for shift in PHASES:
        t = list(q)
        t[0] += shift
        out.append(harness.load(ideal(t), n, ID, group, opt, **kw))
    return out


def failed(r):
    """Chunks that failed their CRC and were remembered for repair."""
    return r.cpu.mem[r.sym['p4.nrecs']]


def repair_two():
    """Two chunks of one group misread: parity rebuilds one at most. Repair
    mends what parity can't."""
    data = payload(3000, 9)
    opt = Options(repair=1)
    p = pulses(data, 4, opt)
    q = misread(misread(p, data, 4, opt, 1, [400, 700]), data, 4, opt, 2, [900, 1001])
    runs = phased(q, 3000, 4, opt)
    plain = phased(q, 3000, 4, Options())
    ok = (all(r.status == 0 and r.mem(0x6000, 3000) == data for r in runs)
          and any(r.var('repaired') >= 1 and r.var('fixed') == 1 for r in runs)
          and any(r.status == 1 for r in plain))
    return 'repair and parity mend two misread chunks of a group', ok, \
        f'repaired {[r.var("repaired") for r in runs]} fixed {[r.var("fixed") for r in runs]} ' \
        f'plain {[r.status for r in plain]}'


def repair_guard():
    """One misread chunk in a group: parity rebuilds it, repair leaves it."""
    opt = Options(repair=1)
    data = payload(3000, 10)
    p = pulses(data, 4, opt)
    runs = \
        phased(misread(p, data, 4, opt, 5, [300, 600]), 3000, 4, opt)
    ok = (all(r.status == 0 and r.mem(0x6000, 3000) == data and r.var('repaired') == 0 for r in runs)
          and any(r.var('fixed') == 1 for r in runs))
    return 'repair leaves to parity what parity can do', ok, \
        f'fixed {[r.var("fixed") for r in runs]} repaired {[r.var("repaired") for r in runs]}'


def repair_edges(border=0):
    """No parity: a misread in the short last chunk's data, one in a CRC byte,
    and two in one chunk. The padding is known to be zero."""
    opt = Options(repair=1, parity=0, border=border)
    data = payload(2600, 11)                     # chunk 10 holds 40 bytes
    p = pulses(data, 0, opt)
    q = misread(p, data, 0, opt, 10, [4 * (3 + 20)])              # data byte 20
    q = misread(q, data, 0, opt, 3, [4 * 259 + 1])                # CRC high byte
    q = misread(q, data, 0, opt, 7, [4 * (3 + 100) + 2, 4 * (3 + 150) + 1])  # two in one chunk
    runs = phased(q, 2600, 0, opt, dest=0x6010)
    ok = (all(r.status == 0 and r.mem(0x6010, 2600) == data and r.mem(0x6010 + 2600, 32) == bytes(32)
              and r.var('repaired') == failed(r) for r in runs)
          and max(r.var('repaired') for r in runs) == 3)
    return 'repair: the short last chunk, a CRC byte, two in a chunk' + (', stripes' if border else ''), ok, \
        f'repaired {[r.var("repaired") for r in runs]}'


def repair_edges_stripes():
    """As repair_edges, with border stripes: their dead time must leave the
    sampling phase as it was (tools/gen_timing.py)."""
    return repair_edges(border=1)


def repair_padding():
    """A misread in the last chunk's padding: zero is known, so the chunk is
    mended though no candidate is tried there."""
    opt = Options(repair=1, parity=0)
    data = payload(2600, 15)                     # chunk 10: 40 bytes, then padding
    p = pulses(data, 0, opt)
    q = misread(p, data, 0, opt, 10, [4 * (3 + 100), 4 * (3 + 20) + 1])
    runs = phased(q, 2600, 0, opt, dest=0x6010)
    ok = (all(r.status == 0 and r.mem(0x6010, 2600) == data and r.mem(0x6010 + 2600, 32) == bytes(32)
              for r in runs)
          and any(r.var('repaired') == 1 for r in runs))
    return 'repair: a misread in the padding', ok, f'repaired {[r.var("repaired") for r in runs]}'


def repair_too_far():
    """A clear misread, a whole step off, is not tried: the chunk is lost."""
    opt = Options(repair=1, parity=0)
    data = payload(1000, 12)
    p = pulses(data, 0, opt)
    q = list(p)
    span = [s for s in chunk_spans(data, 0, opt) if s[0] == 1][0]
    k = next(i for i in range(span[1] + 40, span[2], 2) if q[i] == 570)
    q[k] += 285
    q[k + 1] += 285
    r = harness.load(ideal(q), 1000, ID, 0, opt)
    ok = r.status == 1 and r.var('repaired') == 0
    return 'repair: a confident misread is not guessed at', ok, f'status {r.status} repaired {r.var("repaired")}'


def flywheel(border=0):
    """A hiss glitch in a chunk pilot, after calibration, fakes a sync."""
    data = payload(2048, 13)
    out = []
    for rep in (0, 1):
        opt = Options(repair=rep, border=border)
        p = pulses(data, 0, opt)
        span = [s for s in chunk_spans(data, 0, opt) if s[0] == 3][0]
        at = span[1] - 2 - 12                    # 12 pilot halves before the sync
        q = list(p)
        q[at:at + 1] = [300, 300, q[at] - 600]
        r = harness.load(ideal(q), 2048, ID, 0, opt)
        out.append(r.status)
    return 'flywheel: a false sync in the pilot costs nothing' + (', stripes' if border else ''), \
        out == [1, 0], str(out)


def flywheel_stripes():
    return flywheel(border=1)


def guided_repair(job):
    """Guided: misreads that parity can't cover. Without repair the loader
    asks for a rewind and finishes on the second copy of the tape; with it,
    it mends them in the pilot and asks for nothing."""
    parity = job
    group = 4 if parity else 0
    data = payload(3000, 14)
    out = []
    for rep in (0, 1):
        opt = Options(guided=1, parity=parity, repair=rep)
        p = pulses(data, group, opt)
        q = misread(p, data, group, opt, 1, [400, 700])
        if parity:
            q = misread(q, data, group, opt, 2, [4 * (3 + 150) + 1, 4 * (3 + 50)])
        runs = []
        for shift in PHASES:
            t = list(q)
            t[0] += shift
            runs.append(harness.load(join(ideal(t), ideal(p)), 3000, ID, group, opt))
        out.append(runs)
    plain, mended = out
    ok = (all(r.status == 0 and r.mem(0x6000, 3000) == data for r in plain + mended)
          and any(1 in r.hints_seen for r in plain)
          and all(1 not in r.hints_seen for r in mended if r.var('repaired') == failed(r))
          and any(r.var('repaired') >= 1 and 1 not in r.hints_seen for r in mended))
    return f'guided with repair, parity {parity}: mends instead of asking to rewind', ok, \
        f'plain rewinds {[1 in r.hints_seen for r in plain]} repaired {[r.var("repaired") for r in mended]} ' \
        f'rewinds {[1 in r.hints_seen for r in mended]}'


def repair_registers():
    opt = Options(repair=1)
    data = payload(300)
    regs = {'iy': 0x5c3a, 'h_': 0x27, 'l_': 0x58, 'b_': 0x12, 'c_': 0x34, 'd_': 0x56, 'e_': 0x78,
            'a_': 0x9a, 'f_': 0xbc, 'iff1': 1, 'iff2': 1}
    r = harness.load(ideal(pulses(data, 0, opt)), 300, ID, 0, opt, dest=0x7000, regs=regs)
    c = r.cpu
    kept = (c.ix == 0x7000 and c.iy == 0x5c3a and (c.h_, c.l_, c.b_, c.c_, c.d_, c.e_, c.a_, c.f_)
            == (0x27, 0x58, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc) and c.iff1 == 1)
    return 'repair build keeps IX, IY, the alternate set', r.status == 0 and kept, \
        f'ix {c.ix:04x} iy {c.iy:04x}'


def single(fn):
    return fn()


def main():
    jobs = []
    for profile in (570, 855, 427):
        for track in (0, 1):
            for parity in (0, 1):
                for guided in (0, 1):
                    opt = Options(profile=profile, track=track, parity=parity, guided=guided)
                    for n in (1, 257, 3000):
                        for g in ((0, 3) if parity else (0,)):
                            jobs.append((clean, (opt, n, g)))
                    if track:                           # repair needs tracking
                        opt = Options(profile=profile, track=1, parity=parity, guided=guided, repair=1)
                        for n in (1, 257, 3000):
                            for g in ((0, 3) if parity else (0,)):
                                jobs.append((clean, (opt, n, g)))
    for profile in (570, 855, 427):                     # border stripes: a few clean loads
        for opt in (Options(profile=profile, border=1), Options(profile=profile, track=0, border=1),
                    Options(profile=profile, parity=0, repair=1, border=1)):
            for n, g in ((1, 0), (3000, 3 if opt.parity else 0)):
                jobs.append((clean, (opt, n, g)))
    for border in (0, 1):
        for profile in (570, 855, 427):
            for track in (0, 1):
                jobs.append((eye, (Options(profile=profile, track=track, border=border), 4)))
            jobs.append((eye, (Options(profile=profile, repair=1, border=border), 4)))
    for machine in ('48k', '128k', 'plus3', 'pentagon'):
        for seed in range(2):
            jobs.append((worn, (machine, seed, 0)))
        jobs.append((worn, (machine, 0, 1)))
    for job in ((0, True), (8, False), (8, False, 1)):   # about 5 minutes each
        jobs.append((guided_big, job))
    for parity in (0, 1):
        jobs.append((guided_repair, parity))
    for fn in (parity_one, parity_last, parity_two_then_resume, guided_rewind, guided_parity_no_rewind,
               args, registers, hook_abort, other_block, repair_two, repair_guard, repair_edges,
               repair_padding, repair_too_far, flywheel, repair_registers, stripes, repair_edges_stripes,
               flywheel_stripes):
        jobs.append((single, fn))
    for opt in {j[1][0] for j in jobs if j[0] is clean}:
        harness.build(opt)
    with ProcessPoolExecutor() as pool:
        futures = [pool.submit(fn, arg) for fn, arg in jobs]
        failed = 0
        for f in futures:
            name, ok, detail = f.result()
            if not ok:
                failed += 1
            if not ok or fn_verbose(name):
                print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    print(f'{len(jobs) - failed}/{len(jobs)} passed')
    sys.exit(1 if failed else 0)


def fn_verbose(name):
    return not name.startswith('clean')


if __name__ == '__main__':
    main()
