"""Experiment: Reed-Solomon check bytes in every P4 chunk, on the Python model
of the loader (sim/p4model.py) against the simulated decks.

Each frame (block id, index, complement, 256 data bytes, CRC: 261 bytes) is
split into I interleaved codewords, byte j going to codeword j mod I, and
each gets 2t RS check bytes (sim/rs.py). The check bytes follow the CRC on
tape, interleaved the same way. The CRC stays: it decides whether to decode
at all and guards against a wrong correction.

Readers:
  plain      the loader with the flywheel and no repair
  repair     P4_REPAIR as built: flywheel + CRC-aided repair (Z80 rule)
  rs         RS errors only
  rs+er      RS with erasures (generalised minimum distance): retry each
             codeword with its 2, 4, .. 2t least certain bytes erased, the
             certainty a Z80 notes while loading (a symbol within 57 T of a
             threshold)

It also classifies every damaged frame against the tape: symbols and bytes
wrong, and whether it looks like a slip (most symbols wrong after the
first error) or like substitutions.

    python3 sim/rsmodel.py [--seeds N] [--deck-seeds N]
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
from channel import GOOD, DECKS                         # noqa: E402
import p4format                                         # noqa: E402
import p4model as M                                     # noqa: E402
import rs                                               # noqa: E402

LENGTH = M.LENGTH
GROUP = M.GROUP
BID = M.BLOCK_ID
BASE = 261
NEAR = 57                       # T: what the Z80 notes as uncertain

# (name, t, interleave)
SCHEMES = [('none', 0, 1), ('RS t=2 x2', 2, 2), ('RS t=4 x2', 4, 2), ('RS t=8 x2', 8, 2)]


def rs_frame(frame, t, il):
    if not t:
        return bytes(frame)
    cws = [list(frame[c::il]) for c in range(il)]
    checks = [rs.encode(cw, 2 * t) for cw in cws]
    tail = bytes(checks[c][k] for k in range(2 * t) for c in range(il))
    return bytes(frame) + tail


def split(full, t, il):
    """Codewords (message bytes then checks) and, for each, the frame
    positions of its bytes."""
    out = []
    for c in range(il):
        idx = list(range(c, BASE, il)) + [BASE + k * il + c for k in range(2 * t)]
        out.append(idx)
    return out


def pulses(data, t, il):
    out = []
    prof = p4format.DEFAULT_PROFILE
    for k, (index, body) in enumerate(p4format.chunks(data, GROUP)):
        out += [prof.pilot_half] * (p4format.LEAD_PILOT if k == 0 else p4format.CHUNK_PILOT)
        out += [570, 570]
        for b in rs_frame(p4format.frame(BID, index, body), t, il):
            out += p4format.byte_pulses(b, prof)
    return out


def byte_doubt(soft, nbytes):
    """For each byte, the distance (T) of its least certain symbol if a Z80
    would have noted it, else None."""
    out = []
    for i in range(nbytes):
        d = min(soft[4 * i + k][0] for k in range(4))
        out.append(d if d < NEAR else None)
    return out


def rs_decode(full, soft, t, il, erasures):
    fixed = bytearray(full)
    doubt = byte_doubt(soft, len(full)) if erasures else None
    for idx in split(full, t, il):
        cw = [full[i] for i in idx]
        tries = [()]
        if erasures:
            noted = sorted((doubt[i], j) for j, i in enumerate(idx) if doubt[i] is not None)
            order = [j for _, j in noted]
            tries += [order[:f] for f in range(2, 2 * t + 1, 2) if f <= len(order)]
            if 0 < len(order) < 2 * t and len(order) % 2:
                tries.append(order)
        for er in tries:
            got, _ = rs.decode(cw, 2 * t, er)
            if got is not None:
                break
        else:
            return None
        for j, i in enumerate(idx):
            fixed[i] = got[j]
    return bytes(fixed)


def classify(full, truth_full):
    """(symbols wrong, bytes wrong, slip?) of a damaged frame against the tape."""
    def syms(b):
        return [(x >> s) & 3 for x in b for s in (6, 4, 2, 0)]
    a, b = syms(full), syms(truth_full)
    wrong = [i for i in range(len(a)) if a[i] != b[i]]
    nbytes = sum(x != y for x, y in zip(full, truth_full))
    slip = False
    if wrong:
        tail = len(a) - wrong[0]
        slip = tail >= 40 and len(wrong) > 0.4 * tail
    return len(wrong), nbytes, slip


def load(signal, reader, t, il, layout, truth):
    det = M.Det(signal)
    good = set()
    st = Counter()
    nbytes = BASE + 2 * t * il
    M.FRAME_BYTES = nbytes
    while True:
        p = M.lock(det)
        if p is None:
            return good, st
        frame = None
        for _ in range(4):
            origin = M.find_sync(det, p)
            if origin is None:
                break
            r = M.read_frame(det, origin, p)
            if r is None:
                st['lost in frame'] += 1
                break
            frame, soft = r
            pilotlike = [i for i in range(4) if soft[i][0] > 0.4 * M.PILOT]
            if pilotlike:
                det.pos = origin + 1 + 2 * (pilotlike[0] + 1)
                st['flywheel'] += 1
                frame = None
                continue
            break
        if frame is None:
            continue
        st['frames'] += 1
        if M.frame_ok(frame[:BASE], layout):
            good.add(frame[1])
            continue
        # a damaged frame: classify against the closest frame on the tape
        best = min(truth.values(), key=lambda tf: sum(x != y for x, y in zip(frame, tf)))
        ns, nb, slip = classify(frame, best)
        st['damaged'] += 1
        st['slip' if slip else 'subst'] += 1
        st[f'bytes {min(nb, 9)}'] += 1
        fixed = None
        if reader == 'repair':
            f, _ = M.repair(frame[:BASE], soft[:BASE * 4], layout, M.REPAIR_NEAR)
            fixed = f and f + frame[BASE:]
        elif reader in ('rs', 'rs+er'):
            fixed = rs_decode(frame, soft, t, il, reader == 'rs+er')
            if fixed is not None and not M.frame_ok(fixed[:BASE], layout):
                st['rs fooled, crc caught'] += 1
                fixed = None
        if fixed is not None:
            if truth.get(fixed[1]) != fixed:
                st['wrong'] += 1
                continue
            st['mended'] += 1
            good.add(fixed[1])


def whole(good, n, group):
    if not group:
        return all(i in good for i in range(n))
    return M.whole(good, n)


READERS = {'none': ['plain', 'repair'], 'RS': ['rs', 'rs+er']}
POINTS = [('jitter_us', 12.5), ('jitter_us', 15), ('jitter_us', 17.5), ('jitter_us', 20),
          ('snr_db', 14), ('snr_db', 12), ('dropouts_per_s', 10), ('lowpass_hz', 1500)]


def trial(job):
    label, deck, seed = job
    payload = random.Random(seed * 7919 + 1).randbytes(LENGTH)
    layout = set(p4format.layout(LENGTH, GROUP))
    n = p4format.chunk_count(LENGTH)
    out = []
    for sname, t, il in SCHEMES:
        truth = {i: rs_frame(p4format.frame(BID, i, body), t, il)
                 for i, body in p4format.chunks(payload, GROUP)}
        pl = pulses(payload, t, il)
        s1 = channel.play(pl, deck, seed=seed)
        s2 = channel.play(pl, deck, seed=seed + 50_000)
        for reader in READERS['none' if not t else 'RS']:
            g1, st1 = load(s1, reader, t, il, layout, truth)
            g2, st2 = load(s2, reader, t, il, layout, truth)
            data1 = {i for i in g1 if i < 0x80}
            out.append(dict(label=label, scheme=sname, reader=reader, lost=len(layout) - len(g1),
                            lost_data=n - len(data1), total=len(layout), n=n,
                            ok8=whole(g1, n, GROUP), ok8_2=whole(g1 | g2, n, GROUP),
                            ok0=whole(g1, n, 0), ok0_2=whole(g1 | g2, n, 0),
                            stats=st1 + st2, tape=p4format.duration(pl)))
    return out


def self_test():
    payload = random.Random(1).randbytes(LENGTH)
    layout = set(p4format.layout(LENGTH, GROUP))
    for sname, t, il in SCHEMES:
        truth = {i: rs_frame(p4format.frame(BID, i, body), t, il)
                 for i, body in p4format.chunks(payload, GROUP)}
        for reader in READERS['none' if not t else 'RS']:
            good, _ = load(channel.ideal(pulses(payload, t, il)), reader, t, il, layout, truth)
            assert good == layout, (sname, reader)
        if t:
            f = truth[3]
            bad = bytearray(f)
            for i in range(t):              # t bytes wrong in each codeword
                bad[10 + i * 2 * il] ^= 0x41
                bad[11 + i * 2 * il] ^= 0x41
            soft = [(200.0, 0)] * (len(f) * 4)
            assert rs_decode(bytes(bad), soft, t, il, False) == f


def report(results):
    cells = {}
    stats = {}
    for r in results:
        key = (r['label'], r['scheme'], r['reader'])
        c = cells.setdefault(key, Counter())
        c['n'] += 1
        for k in ('ok8', 'ok8_2', 'ok0', 'ok0_2'):
            c[k] += r[k]
        c['lost'] += r['lost']
        c['total'] += r['total']
        c['lost_data'] += r['lost_data']
        c['data'] += r['n']
        c['tape'] += r['tape']
        stats.setdefault((r['scheme'], r['reader']), Counter()).update(r['stats'])
    labels = list(dict.fromkeys(r['label'] for r in results))
    cols = list(dict.fromkeys((r['scheme'], r['reader']) for r in results))
    head = ' | '.join(f'{s}, {d}' for s, d in cols)

    def fmt(c, a, b):
        return f'{c[a]}/{c["n"]}' + (f' ({c[b]})' if c[b] != c[a] else '')

    print('### 8+1 parity: right loads (after a second pass), chunks lost on the first pass\n')
    print(f'| fault | {head} |')
    print('|---|' + '---|' * len(cols))
    for label in labels:
        row = []
        for s, d in cols:
            c = cells[label, s, d]
            row.append(f'{fmt(c, "ok8", "ok8_2")}, {100 * c["lost"] / c["total"]:.1f}%')
        print(f'| {label} | ' + ' | '.join(row) + ' |')
    print('\n### No parity: right loads (after a second pass)\n')
    print(f'| fault | {head} |')
    print('|---|' + '---|' * len(cols))
    for label in labels:
        print(f'| {label} | ' + ' | '.join(fmt(cells[label, s, d], 'ok0', 'ok0_2') for s, d in cols)
              + ' |')
    print('\n### Tape time of the 2 KB 8+1 block, s\n')
    for s, d in cols:
        c = cells[labels[0], s, d]
        print(f'- {s}: {c["tape"] / c["n"]:.2f}')
    print('\n### Damaged frames and what happened to them (all points, both passes)\n')
    keys = ['frames', 'damaged', 'subst', 'slip'] + [f'bytes {k}' for k in range(1, 10)] + \
        ['mended', 'wrong', 'rs fooled, crc caught', 'lost in frame', 'flywheel']
    print('| | ' + ' | '.join(keys) + ' |')
    print('|---|' + '---|' * len(keys))
    for (s, d), st in stats.items():
        print(f'| {s}, {d} | ' + ' | '.join(str(st[k]) for k in keys) + ' |')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, default=6)
    ap.add_argument('--deck-seeds', type=int, default=24)
    a = ap.parse_args()
    rs.self_test()
    self_test()
    jobs = []
    for fault, value in POINTS:
        jobs += [(f'{fault}={value}', GOOD.but(**{fault: value}), s) for s in range(a.seeds)]
    for deck in ('worn', 'bad'):
        jobs += [(f'deck={deck}', DECKS[deck], 1000 + s) for s in range(a.deck_seeds)]
    with ProcessPoolExecutor() as pool:
        results = [r for rs_ in pool.map(trial, jobs, chunksize=1) for r in rs_]
    report(results)


if __name__ == '__main__':
    main()
