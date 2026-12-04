#!/usr/bin/env python3
"""Room for a snapshot loader: how much of a game's memory an A1 loader could borrow.

The idea: a loader on the Spectrum takes a game's snapshot from a digital source with the A1 loader,
puts the machine in the snapshot's state and jumps to the game, leaving as little of itself behind as
it can. While it loads, the A1 loader (828 bytes, plus a few for the snapshot's registers) must sit in
memory that no model contends, and that memory belongs to the game too. So it needs a place whose
bytes it can give back afterwards:

  hole    a run of one byte value: fill it back with LDIR (a few bytes of code).
  rle     a window a trivial RLE packs: the loader sits in the bytes it frees, and the window is
          unpacked over the loader at the end (about 20 bytes of unpacker).
  zx0     the same with ZX0 (about 70 bytes of unpacker, in place, backwards).

Uncontended means $8000-$FFFF for a 48K image, and banks 0 and 2 for a 128K image (banks 4 and 6 are
uncontended only on the 128K and +2, banks 1 and 3 only on the +2A and +3).

Each snapshot is reported as JSON, one line each, and `--summary` turns those lines into tables.

    python3 dig/snasurvey.py DIR_OR_FILES... > survey.jsonl
    python3 dig/snasurvey.py --summary survey.jsonl
"""
import argparse, io, json, os, re, subprocess, sys, tempfile, zipfile, zlib
from concurrent.futures import ProcessPoolExecutor

ZX0 = os.environ.get('ZX0', 'z88dk-zx0')
NEED = 1024           # the loader with its snapshot code and stack, rounded up
WINDOW = 1536         # the user's "1.5 KB of easily compressible memory"


# --- snapshots ---------------------------------------------------------------------------

def parse_sna(d):
    if len(d) == 49179:
        ram = d[27:]
        sp = d[23] | d[24] << 8
        pc = ram[sp - 0x4000] | ram[(sp + 1 - 0x4000) & 0xbfff] << 8 if sp >= 0x4000 else None
        return dict(model='48', ram48=bytes(ram), sp=sp, pc=pc)
    if len(d) in (131103, 147487):
        sp = d[23] | d[24] << 8
        pc = d[49179] | d[49180] << 8
        p7ffd = d[49181]
        paged = p7ffd & 7
        banks = {5: d[27:27 + 16384], 2: d[27 + 16384:27 + 32768], paged: d[27 + 32768:27 + 49152]}
        off = 49183
        for b in (0, 1, 2, 3, 4, 5, 6, 7):
            if b in banks:
                continue
            banks[b] = d[off:off + 16384]
            off += 16384
        return dict(model='128', banks={k: bytes(v) for k, v in banks.items()}, sp=sp, pc=pc, p7ffd=p7ffd)
    raise ValueError('not a SNA: %d bytes' % len(d))


def z80_unpack(src, n=None):
    out = bytearray()
    i = 0
    while i < len(src) and (n is None or len(out) < n):
        if src[i] == 0xED and i + 1 < len(src) and src[i + 1] == 0xED:
            out += bytes([src[i + 3]]) * src[i + 2]
            i += 4
        else:
            out.append(src[i])
            i += 1
    return bytes(out)


def parse_z80(d):
    pc = d[6] | d[7] << 8
    sp = d[8] | d[9] << 8
    flags = d[12] if d[12] != 255 else 1
    if pc:                                    # version 1: 48K
        body = d[30:]
        if flags & 0x20:
            if body.endswith(b'\x00\xed\xed\x00'):
                body = body[:-4]
            ram = z80_unpack(body, 49152)
        else:
            ram = body[:49152]
        if len(ram) != 49152:
            raise ValueError('short v1 RAM')
        return dict(model='48', ram48=ram, sp=sp, pc=pc)
    xlen = d[30] | d[31] << 8
    pc = d[32] | d[33] << 8
    hw = d[34]
    v3 = xlen != 23
    is128 = (hw in (3, 4) if not v3 else hw in (4, 5, 6, 7, 8, 9, 10, 12, 13))
    if d[37] & 0x80 and hw in (0, 1, 2, 3) and not is128:
        pass                                  # 16K: still a 48K memory map
    i = 32 + xlen
    pages = {}
    while i + 3 <= len(d):
        ln = d[i] | d[i + 1] << 8
        pg = d[i + 2]
        i += 3
        if ln == 0xffff:
            pages[pg] = d[i:i + 16384]
            i += 16384
        else:
            pages[pg] = z80_unpack(d[i:i + ln], 16384)
            i += ln
    if is128:
        banks = {b: pages.get(b + 3, bytes(16384)) for b in range(8)}
        return dict(model='128', banks=banks, sp=sp, pc=pc, p7ffd=d[35], hw=hw)
    ram = pages.get(8, bytes(16384)) + pages.get(4, bytes(16384)) + pages.get(5, bytes(16384))
    return dict(model='48', ram48=ram, sp=sp, pc=pc, hw=hw)


def load(path):
    """Every snapshot in a file: a .sna, a .z80, or a zip of them."""
    data = open(path, 'rb').read()
    items = []
    if data[:2] == b'PK':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.lower().endswith(('.sna', '.z80')):
                    items.append((n, z.read(n)))
                    break                     # one snapshot a game: side A, or the first
    else:
        items.append((os.path.basename(path), data))
    out = []
    for n, d in items:
        try:
            s = parse_sna(d) if n.lower().endswith('.sna') else parse_z80(d)
        except Exception as e:                # a broken file: report it, go on
            s = dict(error=str(e))
        s['name'] = n
        s['format'] = n.lower()[-3:]
        out.append(s)
    return out


# --- measures ----------------------------------------------------------------------------

def ceil(a, b):
    return -(-a // b)


RUN = re.compile(rb'(.)\1{2,}', re.S)


def longest_run(mem):
    best = (0, 0, 0)
    for m in re.finditer(rb'(.)\1{63,}', mem, re.S):
        if m.end() - m.start() > best[0]:
            best = (m.end() - m.start(), m.start(), mem[m.start()])
    return best                               # length, offset, value


def rle_size(w):
    """A 20-byte-unpacker RLE: c < 128 copies c+1 bytes, c >= 128 repeats the next byte c-125 times."""
    size = 0
    pos = 0
    for m in RUN.finditer(w):
        gap = m.start() - pos
        if gap:
            size += gap + -(-gap // 128)
        n = m.end() - m.start()
        size += 2 * -(-n // 130)
        pos = m.end()
    gap = len(w) - pos
    if gap:
        size += gap + -(-gap // 128)
    return size


def rle_best_any(mem):
    """The window (any length) whose RLE frees the most bytes: a maximum subarray over the runs."""
    segs = []
    pos = 0
    for m in RUN.finditer(mem):
        if m.start() > pos:
            g = m.start() - pos
            segs.append((pos, m.start(), -ceil(g, 128)))
        n = m.end() - m.start()
        segs.append((m.start(), m.end(), n - 2 * ceil(n, 130)))
        pos = m.end()
    if pos < len(mem):
        g = len(mem) - pos
        segs.append((pos, len(mem), -ceil(g, 128)))
    best, cur, start, bs, be = 0, 0, 0, 0, 0
    for i, (a, b, s) in enumerate(segs):
        if cur <= 0:
            cur, start = s, a
        else:
            cur += s
        if cur > best:
            best, bs, be = cur, start, b
    return best, bs, be


def zx0_size(w, quick=False):
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, 'w.bin')
        open(src, 'wb').write(w)
        subprocess.run([ZX0, '-f', '-b'] + (['-q'] if quick else []) + [src, src + '.zx0'], capture_output=True, check=True)
        return os.path.getsize(src + '.zx0')


def deflate_size(w):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return len(c.compress(w) + c.flush())


def best_window(mem, L, step):
    """Best fixed-length window: RLE exactly at every step, ZX0 on the best candidates."""
    if len(mem) < L:
        return None
    starts = range(0, len(mem) - L + 1, step)
    rle = max(((L - rle_size(mem[s:s + L]), s) for s in starts))
    proxy = sorted(((L - deflate_size(mem[s:s + L]), s) for s in starts), reverse=True)
    cand = []
    for _, s in proxy:
        if all(abs(s - c) >= L // 2 for c in cand):
            cand.append(s)
        if len(cand) == 3:
            break
    if rle[1] not in cand:
        cand.append(rle[1])
    zx = max(((L - zx0_size(mem[s:s + L]), s) for s in cand))
    return dict(rle=rle[0], rle_at=rle[1], zx0=zx[0], zx0_at=zx[1])


def regions(s, anywhere):
    """(name, base address, bytes): all RAM, or only what no model contends."""
    if s['model'] == '48':
        r = s['ram48']
        return [('ram', 0x4000, r)] if anywhere else [('ram', 0x8000, r[16384:])]
    b = s['banks']
    base = {5: 0x4000, 2: 0x8000}
    return [('bank%d' % k, base.get(k, 0xc000), b[k]) for k in range(8) if anywhere or k in (0, 2)]


def where(name, base, off):
    return '$%04X' % (base + off) if name == 'ram' else '%s:$%04X' % (name, base + off)


def measure(s):
    out = dict(name=s['name'], format=s['format'], model=s['model'], pc=s.get('pc'), sp=s.get('sp'))
    # the last few bytes (move back, fill or unpack, registers, RET to the snapshot's PC) can sit
    # just below the snapshot's SP, where the game's next push or interrupt overwrites them
    out['stub_below_sp'] = s.get('sp') is not None and (0x4000 + 64 <= s['sp'] or s['sp'] == 0)
    if s['model'] == '128':
        out['p7ffd'] = s.get('p7ffd')
        out['empty_banks'] = [k for k, m in sorted(s['banks'].items()) if m.count(m[:1]) == len(m)]
    for key, anywhere in (('any', True), ('unc', False)):
        regs = regions(s, anywhere)
        # hole: the longest run of one value
        hole = max(((longest_run(m) + (n, base)) for n, base, m in regs), key=lambda x: x[0])
        out['hole_' + key] = hole[0]
        if hole[0]:
            out['hole_%s_at' % key] = where(hole[3], hole[4], hole[1])
            out['hole_%s_value' % key] = hole[2]
        # the best window of a given size, and the best RLE window of any size
        sizes = ((WINDOW, 32), (2048, 64), (4096, 128)) if anywhere else ((WINDOW, 32),)
        for L, step in sizes:
            best = None
            for n, base, m in regs:
                r = best_window(m, L, step)
                if r and (best is None or max(r['rle'], r['zx0']) > max(best['rle'], best['zx0'])):
                    best = dict(rle=r['rle'], zx0=r['zx0'], rle_at=where(n, base, r['rle_at']),
                                zx0_at=where(n, base, r['zx0_at']))
            out['w%d_%s' % (L, key)] = best
        rb = max(((rle_best_any(m), n, base) for n, base, m in regs), key=lambda x: x[0][0])
        out['rle_%s' % key] = rb[0][0]
        out['rle_%s_window' % key] = [where(rb[1], rb[2], rb[0][1]), rb[0][2] - rb[0][1]]
    # all RAM packed in one piece a region (quick ZX0: a lower bound on what it frees)
    regs = regions(s, True)
    out['zx0_all_ram'] = sum(len(m) - zx0_size(m, quick=True) for _, _, m in regs)
    return out


def one(path):
    res = []
    for s in load(path):
        if 'error' in s:
            res.append(dict(file=os.path.basename(path), name=s['name'], error=s['error']))
            continue
        r = measure(s)
        r['file'] = os.path.basename(path)
        res.append(r)
    return res


# --- summary -----------------------------------------------------------------------------

def summary(lines, meta=None):
    rows = [json.loads(l) for l in lines if l.strip()]
    rows = [r for r in rows if 'error' not in r]
    def pct(n, d):
        return '%d (%d%%)' % (n, round(100 * n / d)) if d else '0'
    groups = [('all', rows), ('48K images', [r for r in rows if r['model'] == '48']),
              ('128K images', [r for r in rows if r['model'] == '128'])]
    if meta:
        groups.insert(1, ('.sna files', [r for r in rows if r['format'] == 'sna']))
        groups.insert(2, ('.z80 files', [r for r in rows if r['format'] == 'z80']))
    print('| test | ' + ' | '.join('%s (%d)' % (g, len(rs)) for g, rs in groups) + ' |')
    print('|---|' + '---|' * len(groups))
    def ok(r, k, L=WINDOW):
        w = r['w%d_%s' % (L, k)]
        return max(w['rle'], w['zx0']) >= NEED
    tests = [
        ('**anywhere in RAM**', None),
        ('A. one-value hole >= 1 KB', lambda r: r['hole_any'] >= NEED),
        ('B. 1.5 KB window, RLE frees >= 1 KB', lambda r: r['w1536_any']['rle'] >= NEED),
        ('B. 1.5 KB window, ZX0 frees >= 1 KB', lambda r: r['w1536_any']['zx0'] >= NEED),
        ('**A or B**', lambda r: r['hole_any'] >= NEED or ok(r, 'any')),
        ('C. 2 KB window, ZX0 frees >= 1 KB', lambda r: r['w2048_any']['zx0'] >= NEED),
        ('C. 4 KB window, ZX0 frees >= 1 KB', lambda r: r['w4096_any']['zx0'] >= NEED),
        ('C. RLE window of any length frees >= 1 KB', lambda r: r['rle_any'] >= NEED),
        ('D. ZX0 of all RAM frees >= 1 KB', lambda r: r['zx0_all_ram'] >= NEED),
        ('none of A-D', lambda r: not (r['hole_any'] >= NEED or r['rle_any'] >= NEED
                                      or r['w4096_any']['zx0'] >= NEED or r['zx0_all_ram'] >= NEED)),
        ('**uncontended only, for comparison**', None),
        ('A. one-value hole >= 1 KB', lambda r: r['hole_unc'] >= NEED),
        ('A or B', lambda r: r['hole_unc'] >= NEED or ok(r, 'unc')),
        ('**the final stub**', None),
        ('room for it below the snapshot\'s SP', lambda r: r['stub_below_sp']),
    ]
    for name, f in tests:
        if f is None:
            print('| %s |' % name + ' |' * len(groups))
            continue
        print('| %s | ' % name + ' | '.join(pct(sum(1 for r in rs if f(r)), len(rs)) for _, rs in groups) + ' |')
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--summary', action='store_true', help='summarise JSON lines instead')
    ap.add_argument('-j', type=int, default=os.cpu_count())
    a = ap.parse_args()
    if a.summary:
        for p in a.paths:
            summary(open(p).readlines(), meta=True)
        return
    files = []
    for p in a.paths:
        if os.path.isdir(p):
            files += sorted(os.path.join(p, f) for f in os.listdir(p))
        else:
            files.append(p)
    with ProcessPoolExecutor(a.j) as ex:
        for res in ex.map(one, files):
            for r in res:
                print(json.dumps(r), flush=True)


if __name__ == '__main__':
    main()
