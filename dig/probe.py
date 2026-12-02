#!/usr/bin/env python3
"""The probe tape: what a real Spectrum and player do to the digital format.

    python3 dig/probe.py [--out build/dig]       # probe-44k.wav, probe-48k.wav, .tzx, .pzx
    python3 dig/probe.py --asm dig/probe.asm     # the Z80 program alone

The tape is a BASIC program (one ROM block, the machine code in a REM line)
and then the probe signal: sections of a lead tone, a sync, a known
content and a terminator, with silence between them for the Spectrum to
work and print.

  tone 720     128 halves of 720 T: the mean high and low half, the offset
  tones        72 to 360 T, 128 halves each: does a pulse that short arrive,
               and how long does it arrive
  profiles     4096 halves of a pseudo-random symbol sequence in the lengths
               of A1, A7, A5, A6, A2, A8, A3 and A4: for each symbol and
               level the earliest and latest half, and from them a margin
               for the profile's loader
  A1 block     a real A1 block of 2048 pseudo-random bytes, read by the A1
               loader itself

Lengths are T-states at 3.5 MHz, as in the format. Tone pairs are dithered
by 0-21 T in 3 T steps (the mean is taken out), so the sampling phase moves
through every value.

The Z80 program times every half with a chain of samples 24 T apart, as
the loader does: after an edge it waits 72, 80 or 88 T (in turn, so the
grid moves by 8 T from half to half) and then samples every 24 T. A half
reads as m = 8 (3n + phase + 6) T, n the samples it took. It stores n for
the whole section and works on it in the silence that follows.

Resolution. One half is known to within the grid: its two edges are each
seen up to 24 T late, so a single m is the half's length plus anything
between -24 and +24 T. Means over 64 halves of each level are good to
about 1 T. The extremes keep the grid's error; the margin a profile gets
is therefore an estimate, calibrated in the model against the loader's own
margins (GRID below), and good to about +-8 T (tests/test_probe.py).

Everything here has run only in simulation.
"""

import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'sim'), os.path.join(HERE, '..', 'tools')]
import digformat                                    # noqa: E402
import digtape                                      # noqa: E402
import gen_loader                                   # noqa: E402

ORG = 0x8000
BUF = 0xC000
NS = 72                          # samples in a chain: a half over 1784 T ends the capture
TERM = 1500                      # the terminator half
TERM_MIN = 1100                  # a half this long ends a section's content
PIL_MIN = 560                    # lead halves are 560-1100 T as measured
SYN_MIN = 200                    # sync halves are 200-560 T
RUN_MIN = 16                     # lead halves in a row before a sync counts
LEAD = 256                       # lead halves before each sync
SYNC = (360, 480)
DITHER = 3                       # T a step, 8 steps
TONE_N = 256
PRBS_N = 4096
SEED = 0xACE1                    # the profiles' symbols and dither
TSEED = 0x5EED                   # the tones' dither
LSEED = 0x1D0F                   # the A1 block's bytes
LBYTES = 2048
TONES = [720, 96, 120, 144, 168, 192, 216, 240, 264, 288, 312, 336, 360]
PROFILES = ['A1', 'A7', 'A5', 'A6', 'A2', 'A8', 'A3', 'A4']
LOADER_PROFILE = 'A1'
PAUSE_TONE = 300                 # ms of silence after a tone section (the Z80 takes 0.16 s)
PAUSE_PRBS = 3000                # ms after a profile section (the Z80 takes 2.2 s)
PAUSE_START = 1500               # after the BASIC block
GRID = 18                        # T: added to the margin from the extremes (calibrated against dig/sweep.py)
YES_AT = 10                      # a margin this large or more: YES; 0 to YES_AT-1: THIN

ROW_TONE_REF = 1
ROW_TONE_HEAD = 3
ROW_PROF_HEAD = 11
ROW_LOADER = 21
HEAD_TONE = ' LEN   HI   LO   LEN   HI   LO'
HEAD_PROF = 'PROFILE KBPS MARGIN VERDICT'


# ---------------------------------------------------------------- the sequence

def lfsr_bits(seed, n):
    """n bits of a 16-bit Galois LFSR (taps $B400), as the Z80 makes them."""
    x, out = seed, []
    for _ in range(n):
        b = x & 1
        x >>= 1
        if b:
            x ^= 0xB400
        out.append(b)
    return out


def _take(bits, k):
    v = 0
    for _ in range(k):
        v = v << 1 | next(bits)
    return v


def _bits(seed):
    x = seed
    while True:
        b = x & 1
        x >>= 1
        if b:
            x ^= 0xB400
        yield b


def prbs_halves(n, seed=SEED):
    """[(symbol, dither 0-7)] for n halves: two bits, then three."""
    g = _bits(seed)
    return [(_take(g, 2), _take(g, 3)) for _ in range(n)]


def tone_dither(n, seed=TSEED):
    g = _bits(seed)
    return [_take(g, 3) for _ in range(n)]


def prbs_bytes(n, seed=LSEED):
    b = lfsr_bits(seed, 8 * n)
    return bytes(sum(b[8 * i + j] << (7 - j) for j in range(8)) for i in range(n))


# ---------------------------------------------------------------- the tape

def dithered(length, n):
    """The lead: pairs dithered in 3 T steps."""
    return [length + DITHER * ((q >> 1) & 7) for q in range(n)]


def section(content):
    """Lead, sync, content and terminator: one section's halves."""
    return dithered(720, LEAD) + list(SYNC) + list(content) + [TERM]


def tone_content(length):
    return [length + d for d in tone_dither(TONE_N)]


def prbs_content(profile):
    h = digformat.profile(profile).halves
    return [h[s] + d for s, d in prbs_halves(PRBS_N)]


def sections():
    """[(kind, index, pulses, pause ms)] in tape order, the A1 block last."""
    out = [('tone', i, section(tone_content(L)), PAUSE_TONE) for i, L in enumerate(TONES)]
    out += [('prbs', i, section(prbs_content(p)), PAUSE_PRBS) for i, p in enumerate(PROFILES)]
    out.append(('loader', 0, digformat.block_pulses(prbs_bytes(LBYTES), LOADER_PROFILE), 500))
    return out


class RawBlock:
    """A pulse list for digtape.Tape, rendered band-limited like a digital block."""

    def __init__(self, pulses):
        self.data = b''
        self.profile = digformat.profile('A1')
        self._pulses = list(pulses)

    def pulses(self):
        return self._pulses


BASIC = '10 CLEAR VAL "32767": RANDOMIZE USR (VAL "5"+PEEK VAL "23635"+VAL "256"*PEEK VAL "23636")\n'


def relocator(length):
    """Position-independent: USR leaves its own address in BC. Copies the
    probe from the REM line to $8000 and runs it."""
    code = bytes([0x60, 0x69, 0x11, 17, 0, 0x19, 0x11, 0x00, 0x80, 0x01]) + struct.pack('<H', length) \
        + bytes([0xED, 0xB0, 0xC3, 0x00, 0x80])
    assert len(code) == 17
    return code


def tape(binary):
    t = digtape.Tape()
    t.rom_basic('probe', BASIC, 10, pause_ms=PAUSE_START, rem_code={1: relocator(len(binary)) + binary})
    for kind, _, pulses, pause in sections():
        if kind == 'loader':
            t.dig(prbs_bytes(LBYTES), LOADER_PROFILE, pause_ms=pause)
        else:
            it = digtape.p4tape._Item('dig', RawBlock(pulses), pause)
            it._pulses = pulses
            t.items.append(it)
    return t


# ---------------------------------------------------------------- the font

FONT = {  # 5x7, rows top to bottom
    ' ': '..... ..... ..... ..... ..... ..... .....',
    '0': '.###. #...# #..## #.#.# ##..# #...# .###.',
    '1': '..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.',
    '2': '.###. #...# ....# ...#. ..#.. .#... #####',
    '3': '##### ...#. ..#.. ...#. ....# #...# .###.',
    '4': '...#. ..##. .#.#. #..#. ##### ...#. ...#.',
    '5': '##### #.... ####. ....# ....# #...# .###.',
    '6': '..##. .#... #.... ####. #...# #...# .###.',
    '7': '##### ....# ...#. ..#.. .#... .#... .#...',
    '8': '.###. #...# #...# .###. #...# #...# .###.',
    '9': '.###. #...# #...# .#### ....# ...#. .##..',
    'A': '.###. #...# #...# ##### #...# #...# #...#',
    'B': '####. #...# #...# ####. #...# #...# ####.',
    'C': '.###. #...# #.... #.... #.... #...# .###.',
    'D': '####. #...# #...# #...# #...# #...# ####.',
    'E': '##### #.... #.... ####. #.... #.... #####',
    'F': '##### #.... #.... ####. #.... #.... #....',
    'G': '.###. #...# #.... #.### #...# #...# .####',
    'H': '#...# #...# #...# ##### #...# #...# #...#',
    'I': '.###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.',
    'J': '..### ...#. ...#. ...#. ...#. #..#. .##..',
    'K': '#...# #..#. #.#.. ##... #.#.. #..#. #...#',
    'L': '#.... #.... #.... #.... #.... #.... #####',
    'M': '#...# ##.## #.#.# #.#.# #...# #...# #...#',
    'N': '#...# #...# ##..# #.#.# #..## #...# #...#',
    'O': '.###. #...# #...# #...# #...# #...# .###.',
    'P': '####. #...# #...# ####. #.... #.... #....',
    'Q': '.###. #...# #...# #...# #.#.# #..#. .##.#',
    'R': '####. #...# #...# ####. #.#.. #..#. #...#',
    'S': '.#### #.... #.... .###. ....# ....# ####.',
    'T': '##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..',
    'U': '#...# #...# #...# #...# #...# #...# .###.',
    'V': '#...# #...# #...# #...# #...# .#.#. ..#..',
    'W': '#...# #...# #...# #.#.# #.#.# #.#.# .#.#.',
    'X': '#...# #...# .#.#. ..#.. .#.#. #...# #...#',
    'Y': '#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..',
    'Z': '##### ....# ...#. ..#.. .#... #.... #####',
    '+': '..... ..#.. ..#.. ##### ..#.. ..#.. .....',
    '-': '..... ..... ..... ##### ..... ..... .....',
    '.': '..... ..... ..... ..... ..... .##.. .##..',
    ':': '..... .##.. .##.. ..... .##.. .##.. .....',
    '(': '...#. ..#.. .#... .#... .#... ..#.. ...#.',
    ')': '.#... ..#.. ...#. ...#. ...#. ..#.. .#...',
    '/': '....# ....# ...#. ..#.. .#... #.... #....',
    ',': '..... ..... ..... ..... .##.. ..#.. .#...',
    '=': '..... ..... ##### ..... ##### ..... .....',
}
FONT = {k: v.replace(' ', '') for k, v in FONT.items()}
for _k, _v in FONT.items():
    assert len(_v) == 35, _k


def glyph(ch):
    """8 bytes: the 5x7 pattern in columns 1-5, rows 0-6."""
    rows = FONT.get(ch, FONT[' '])
    out = []
    for r in range(7):
        b = 0
        for c in range(5):
            if rows[5 * r + c] == '#':
                b |= 0x40 >> c
        out.append(b)
    return bytes(out + [0])


def font_bytes():
    return b''.join(glyph(chr(c)) for c in range(32, 91))


_DECODE = {}


def decode_screen(mem):
    """The 24 rows of text on the screen, as the probe's font prints them."""
    if not _DECODE:
        for c in range(32, 91):
            _DECODE.setdefault(glyph(chr(c)), chr(c) if chr(c) in FONT else ' ')
    rows = []
    for r in range(24):
        line = ''
        for col in range(32):
            base = 0x4000 | (r & 0x18) << 8 | (r & 7) << 5 | col
            cell = bytes(mem[base + 256 * y] for y in range(8))
            line += _DECODE.get(cell, '?')
        rows.append(line.rstrip())
    return rows


# ---------------------------------------------------------------- what it prints

TITLE = 'DIGITAL TAPE PROBE 1'


def tone_place(i):
    """(row, col) of tone i's entry (i >= 1)."""
    return ROW_TONE_HEAD + 1 + (i - 1) % 6, 0 if i <= 6 else 16


def snum(v, width, plus=True):
    s = (f'{v:+d}' if plus else f'{v:d}')
    return s.rjust(width)


def status_text(status, edges):
    return {1: 'NO SYNC', 2: f'EDGES {edges:+d}', 3: 'NO END'}[status]


def verdict(margin):
    return 'YES' if margin >= YES_AT else 'THIN' if margin >= 0 else 'NO'


def screen_text(res):
    """The screen the probe prints for results `res` (as run() reads them),
    row by row, trailing spaces dropped."""
    rows = [[' '] * 32 for _ in range(24)]

    def put(r, c, s):
        for k, ch in enumerate(s):
            if c + k < 32:
                rows[r][c + k] = ch
    put(0, 0, TITLE)
    put(ROW_TONE_HEAD, 0, HEAD_TONE)
    put(ROW_PROF_HEAD, 0, HEAD_PROF)
    for i, p in enumerate(PROFILES):
        put(ROW_PROF_HEAD + 1 + i, 1, p)
        put(ROW_PROF_HEAD + 1 + i, 8, f'{digformat.profile(p).kbps:.1f}')
    put(ROW_TONE_REF, 0, 'TONE 720')
    for i, t in enumerate(res['tones']):
        if t is None:
            continue
        if i == 0:
            if t['status']:
                put(ROW_TONE_REF, 10, status_text(t['status'], t['edges']))
            else:
                put(ROW_TONE_REF, 10, 'HI' + snum(t['hi'], 4) + ' LO' + snum(t['lo'], 4)
                    + ' OFS' + snum(res['ofs'], 4))
            continue
        r, c = tone_place(i)
        put(r, c, snum(TONES[i], 4, False))
        if t['status']:
            put(r, c + 5, status_text(t['status'], t['edges']))
        else:
            put(r, c + 5, snum(t['hi'], 4))
            put(r, c + 10, snum(t['lo'], 4))
    for i, p in enumerate(res['profiles']):
        if p is None:
            continue
        r = ROW_PROF_HEAD + 1 + i
        if p['status']:
            put(r, 14, status_text(p['status'], p['edges']))
            put(r, 24, 'NO')
        else:
            put(r, 14, snum(p['margin'], 4))
            put(r, 20, verdict(p['margin']))
    lo = res['loader']
    if lo == 'break':
        put(ROW_LOADER, 0, 'BREAK')
    elif lo is None:
        put(ROW_LOADER, 0, 'WAITING FOR THE PROBE SIGNAL')
    elif lo == 0:
        put(ROW_LOADER, 0, f'{LOADER_PROFILE} LOADER: OK, {LBYTES} BYTES')
    elif lo == 9:
        put(ROW_LOADER, 0, f'{LOADER_PROFILE} LOADER: WRONG BYTES')
    else:
        put(ROW_LOADER, 0, f'{LOADER_PROFILE} LOADER: ERROR {lo}')
    return [''.join(r).rstrip() for r in rows]


# ---------------------------------------------------------------- the profile constants

def profile_consts(name, grid=GRID):
    """NOM, EL, UL (words) and V for the probe's margin: see the margin
    routine in the template."""
    g = gen_loader.Generator(name)
    p = digformat.profile(name)
    nom = [round(L * g.scale) for L in p.halves]
    th = list(g.theta) + [g.fall_at - gen_loader.SLOT / 2]
    el = [9000] + [round(nom[s] + grid - th[s - 1] - 24) for s in (1, 2, 3)]
    ul = [round(th[s] - nom[s] + grid) for s in range(4)]
    return nom, el, ul, g.V


# ---------------------------------------------------------------- running it on the Z80 core

_built = {}


def build():
    """(binary, symbols) of the probe at $8000."""
    if 'b' not in _built:
        import digrun
        binary, sym = digrun.assemble(build_asm(), org=ORG)
        if ORG + len(binary) > 0xC000:
            raise RuntimeError('the probe runs past $BFFF')
        _built['b'] = binary, sym
    return _built['b']


def signal(make, clock):
    """The whole probe signal as one edge list (edges, first level, end):
    make(pulses) gives one section's (edges, first, end), each starting
    from silence; the tape's pauses go between them. Where a section starts
    on the other level from the one the last ended on, an edge goes in the
    middle of the silence (a player's silence has no level of its own)."""
    edges, t, level, first0 = [], 0.0, None, None
    parts = []
    for kind, _, pulses, pause in sections():
        e, first, end = make(pulses)
        if level is None:
            level = first0 = first
        elif first != level:
            edges.append(t - 0.02 * clock)
        parts.append((t, e, first))
        edges += [t + x for x in e]
        level = first ^ (len(e) & 1)
        t += end + pause / 1000 * clock
    signal.parts = parts
    return edges, first0, t


def truth_tone(e, first, length):
    """The written tone section's content halves as the EAR saw them: the
    mean error of each level against length + dither, or None if the
    section did not come through with every edge."""
    n_lead = LEAD + 2
    if len(e) != LEAD + 2 + TONE_N + 2:
        return None
    d = tone_dither(TONE_N)
    out = {0: [], 1: []}
    for q in range(TONE_N):
        j = n_lead + q
        lvl = first ^ ((j + 1) & 1)
        out[lvl].append(e[j + 1] - e[j] - length - d[q])
    return sum(out[1]) / len(out[1]), sum(out[0]) / len(out[0])


class Result:
    def __init__(self, cpu, sym, snaps, stop):
        self.cpu, self.sym, self.snaps, self.returned = cpu, sym, snaps, stop is not None
        m = cpu.mem

        def w(a):
            v = m[a] | m[a + 1] << 8
            return v - 65536 if v & 0x8000 else v
        self.tones = []
        for i in range(len(TONES)):
            a = sym['probe.res_tone'] + 8 * i
            self.tones.append(dict(status=m[a], hi=w(a + 2), lo=w(a + 4), edges=w(a + 6)))
        self.profiles = []
        for i in range(len(PROFILES)):
            a = sym['probe.res_prof'] + 8 * i
            self.profiles.append(dict(status=m[a], margin=w(a + 2), edges=w(a + 6)))
        ls = m[sym['probe.lstatus']]
        self.loader = None if ls == 0xff else 'break' if ls == 10 else ls
        self.ofs = w(sym['probe.ofs'])
        self.vraw = w(sym['probe.vraw'])
        self.screen = decode_screen(m)

    def res(self):
        return dict(tones=self.tones, profiles=self.profiles, loader=self.loader, ofs=self.ofs)


def run(sig, machine=None, phase=0, snapshots=False, keys=()):
    """Run the probe as RANDOMIZE USR would, on the edge list `sig`."""
    import digrun
    from z80 import Z80
    binary, sym = build()
    edges, first, end = sig
    ear = digrun.Ear(edges, first, keys)
    cpu = Z80(port_in=ear, machine=machine) if machine else Z80(port_in=ear)
    if machine:
        cpu.frame_offset = phase
    cpu.mem[ORG:ORG + len(binary)] = binary
    ret = 0x7f00
    cpu.mem[ret] = 0x76
    cpu.sp = 0x7ff0
    cpu.mem[0x7ff0], cpu.mem[0x7ff1] = ret & 255, ret >> 8
    cpu.iy = 0x5c3a
    cpu.h_, cpu.l_ = 0x27, 0x58
    cpu.pc = ORG
    snaps = []
    stops = frozenset([ret] + ([sym['probe.captured']] if snapshots else []))
    limit = int(end + 2 * 3_546_900)
    while True:
        stop = cpu.run(stops, limit)
        if stop is None or stop == ret:
            break
        a = cpu.mem
        endp = a[sym['probe.capend']] | a[sym['probe.capend'] + 1] << 8
        snaps.append((a[sym['probe.firstlvl']], bytes(a[BUF:endp])))
        cpu.run(frozenset([ret, sym['probe.captured'] + 3, sym['probe.brk_exit']]), limit)
    return Result(cpu, sym, snaps, stop)


# ---------------------------------------------------------------- the Z80 program

def _strz(label, s):
    return f'{label}: db "{s}",0'


def build_asm():
    """The probe's source (module probe) with the A1 loader (module dig)."""
    secs = []
    for i, L in enumerate(TONES):
        r, c = (ROW_TONE_REF, 0) if i == 0 else tone_place(i)
        secs.append(f'    db 1,{i}\n    dw {L},{TONE_N}\n    db {r},{c}')
    for i, p in enumerate(PROFILES):
        secs.append(f'    db 2,{i}\n    dw 0,{PRBS_N}\n    db {ROW_PROF_HEAD + 1 + i},0')
    secs.append(f'    db 3,0\n    dw 0,{LBYTES}\n    db {ROW_LOADER},0')
    secs.append('    db 0,0,0,0,0,0,0,0')
    profs, ptrs = [], []
    for i, p in enumerate(PROFILES):
        nom, el, ul, V = profile_consts(p)
        ptrs.append(f'prof{i}')
        profs.append(f'prof{i}:\n    db {V}\n    dw {",".join(map(str, nom))}\n'
                     f'    dw {",".join(map(str, el))}\n    dw {",".join(map(str, ul))}')
    statics = [(0, 0, TITLE), (ROW_TONE_HEAD, 0, HEAD_TONE),
               (ROW_PROF_HEAD, 0, HEAD_PROF), (ROW_TONE_REF, 0, 'TONE 720'),
               (ROW_LOADER, 0, 'WAITING FOR THE PROBE SIGNAL')]
    for i, p in enumerate(PROFILES):
        statics.append((ROW_PROF_HEAD + 1 + i, 1, p))
        statics.append((ROW_PROF_HEAD + 1 + i, 8, f'{digformat.profile(p).kbps:.1f}'))
    st = []
    for k, (r, c, s) in enumerate(statics):
        st.append(f'    db {r},{c},"{s}",0')
    st.append('    db $ff')
    fb = font_bytes()
    font = '\n'.join('    db ' + ','.join(f'${b:02x}' for b in fb[i:i + 16]) for i in range(0, len(fb), 16))
    chain = '\n'.join(['    add a,1\n    in f,(c)\n    ret {cc}'] * NS)
    text = TEMPLATE
    for k, v in dict(NS=NS, BUF=f'${BUF:04x}', TERM_MIN=TERM_MIN, PIL_MIN=PIL_MIN, SYN_MIN=SYN_MIN,
                     RUN_MIN=RUN_MIN, SEED=f'${SEED:04x}', LSEED=f'${LSEED:04x}', TSEED=f'${TSEED:04x}', LBYTES=LBYTES,
                     SECTIONS='\n'.join(secs), PROFS='\n'.join(profs), PTRS=','.join(ptrs),
                     STATICS='\n'.join(st), FONT=font, YES_AT=YES_AT, NTONES=len(TONES),
                     NPROFS=len(PROFILES), CHAIN_HI=chain.replace('{cc}', 'po'),
                     CHAIN_LO=chain.replace('{cc}', 'pe'), LNAME=LOADER_PROFILE,
                     ROW_LOADER=ROW_LOADER).items():
        text = text.replace('@' + k + '@', str(v))
    assert '@' not in text.replace('"@', '')
    loader, _ = gen_loader.build_asm(LOADER_PROFILE)
    return HEADER + text + '\n' + loader


HEADER = '''; The probe tape's Z80 program, written by dig/probe.py: do not edit.
; Entry at the first byte; returns to BASIC. Runs in $8000-$BFFF, captures
; into $C000-$FFFF. See dig/probe.py and docs/experiments/digital-max-speed.md.
'''

TEMPLATE = r'''
    module probe

BUF      equ @BUF@
TERMMIN  equ @TERM_MIN@
PILMIN   equ @PIL_MIN@
SYNMIN   equ @SYN_MIN@
RUNMIN   equ @RUN_MIN@

; ---------------------------------------------------------------- entry
start:
    di
    push iy
    exx
    push hl
    exx
    ld (savesp),sp
    ld sp,stack_top
    call cls
    ld hl,statics
.st:
    ld a,(hl)
    cp $ff
    jr z,.go
    ld d,a
    inc hl
    ld e,(hl)
    inc hl
    call print_at
    inc hl
    jr .st
.go:
    ld hl,sections
sec_loop:
    ld a,(hl)
    or a
    jp z,finish
    ld (secptr),hl
    cp 1
    jp z,do_tone
    cp 2
    jp z,do_prbs
    jp do_loader
sec_next:
    ld hl,(secptr)
    ld de,8
    add hl,de
    jr sec_loop

finish:
    ld sp,(savesp)
    exx
    pop hl
    exx
    pop iy
    ei
    ld bc,0
    ret

brk_exit:
    ld sp,stack_top
    ld a,10
    ld (lstatus),a
    ld de,@ROW_LOADER@*256
    ld hl,s_break
    call print_at
    jr finish

; ---------------------------------------------------------------- capture
; Waits for a change of level, then times every half until one takes NS
; samples (silence). Count n of half i at BUF+i; half 0 is not timed.
; Half i (i >= 1) was started by a handler of phase i mod 3, and lasted
; 8 * (3n + phase + 6) T from the IN that saw its first edge to the IN
; that saw its last. Carry: BREAK.
capture:
    ld (savesp2),sp
    ld bc,$fffe
    in a,(c)
    and $40
    ld e,a
.w:
    ld a,$7f
    in a,($fe)
    rra
    jr nc,.brk
    in a,(c)
    and $40
    cp e
    jr z,.w
    ld hl,BUF
    or a
    jr z,.low
    ld a,1
    ld (firstlvl),a
    ld sp,wlo1
    xor a
    jp chain_hi
.low:
    ld (firstlvl),a
    ld sp,whi1
    jp chain_lo
.brk:
    scf
    ret

cap_end:
    ld sp,(savesp2)
    ld (capend),hl
    or a
    ret

; Handlers: 72 + 8k T from the IN that saw the edge to the next IN
; (12 in, 11 ret, 7 + 6 + 10 + 7, 8k, 12 jr, 7 add).
start_hi0:
    ld (hl),a
    inc hl
    ld sp,wlo1
    ld a,0
    jr chain_hi
start_hi1:
    ld (hl),a
    inc hl
    ld sp,wlo2
    ld a,0
    nop
    nop
    jr chain_hi
start_hi2:
    ld (hl),a
    inc hl
    ld sp,wlo0
    ld a,0
    nop
    nop
    nop
    nop
    jr chain_hi
chain_hi:                       ; level high: wait for low
@CHAIN_HI@
    jp cap_end

start_lo0:
    ld (hl),a
    inc hl
    ld sp,whi1
    ld a,0
    jr chain_lo
start_lo1:
    ld (hl),a
    inc hl
    ld sp,whi2
    ld a,0
    nop
    nop
    jr chain_lo
start_lo2:
    ld (hl),a
    inc hl
    ld sp,whi0
    ld a,0
    nop
    nop
    nop
    nop
    jr chain_lo
chain_lo:                       ; level low: wait for high
@CHAIN_LO@
    jp cap_end

wlo0: dw start_lo0
wlo1: dw start_lo1
wlo2: dw start_lo2
whi0: dw start_hi0
whi1: dw start_hi1
whi2: dw start_hi2

; ---------------------------------------------------------------- one section
; Capture, find the sync and the terminator. status: 0 fine, 1 no sync,
; 2 the terminator came `edges` halves late (+) or early (-), 3 no end.
capture_sec:
    call capture
captured:
    jp c,brk_exit
    ld hl,(capend)
    ld de,BUF
    or a
    sbc hl,de
    ld de,40
    call cmp_hl_de
    jr c,capture_sec            ; a few edges in the silence
    call find_sync
    ld a,1
    jr c,.st
    call check_end
.st:
    ld (status),a
    ret

; HL < DE unsigned: carry. HL kept.
cmp_hl_de:
    or a
    sbc hl,de
    add hl,de
    ret

; it_ptr, it_ph, it_lvl for half HL
seek:
    push hl
    ld de,BUF
    add hl,de
    ld (it_ptr),hl
    pop hl
    ld a,l
    and 1
    ld b,a
    ld a,(firstlvl)
    xor b
    ld (it_lvl),a
    ld a,h
    add a,l
    adc a,0
.m3:
    cp 3
    jr c,.m3e
    sub 3
    jr .m3
.m3e:
    ld (it_ph),a
    ret

; HL = the length of the current half, T
cur_m:
    ld hl,(it_ptr)
    ld l,(hl)
    ld h,0
    ld d,h
    ld e,l
    add hl,hl
    add hl,de
    ld a,(it_ph)
    add a,6
    ld e,a
    ld d,0
    add hl,de
    add hl,hl
    add hl,hl
    add hl,hl
    ret

advance:
    ld hl,(it_ptr)
    inc hl
    ld (it_ptr),hl
    ld a,(it_lvl)
    xor 1
    ld (it_lvl),a
    ld a,(it_ph)
    inc a
    cp 3
    jr c,.s
    xor a
.s:
    ld (it_ph),a
    ret

; carry: the current half is the last one captured (or past it)
at_end:
    ld hl,(it_ptr)
    inc hl
    ld de,(capend)
    call cmp_hl_de
    ccf
    ret

find_sync:
    ld hl,1
    call seek
    xor a
    ld (run),a
.lp:
    call at_end
    ret c
    call cur_m
    ld de,PILMIN
    call cmp_hl_de
    jr c,.short
    ld de,TERMMIN
    call cmp_hl_de
    jr nc,.reset
    ld a,(run)
    inc a
    jr z,.nx
    ld (run),a
    jr .nx
.short:
    ld de,SYNMIN
    call cmp_hl_de
    jr c,.reset
    ld a,(run)
    cp RUNMIN
    jr c,.reset
    call advance
    call cur_m
    ld de,SYNMIN
    call cmp_hl_de
    jr c,.reset
    ld de,PILMIN
    call cmp_hl_de
    jr nc,.reset
    call at_end
    ret c
    call advance
    ld hl,(it_ptr)
    ld de,BUF
    or a
    sbc hl,de
    ld (cstart),hl
    or a
    ret
.reset:
    xor a
    ld (run),a
.nx:
    call advance
    jr .lp

check_end:
    ld hl,(cstart)
    call seek
.lp:
    ld hl,(it_ptr)
    ld de,(capend)
    call cmp_hl_de
    ld a,3
    ret nc
    call cur_m
    ld de,TERMMIN
    call cmp_hl_de
    jr nc,.found
    call advance
    jr .lp
.found:
    ld hl,(it_ptr)
    ld de,BUF
    or a
    sbc hl,de
    ld de,(cstart)
    or a
    sbc hl,de
    ld ix,(secptr)
    ld e,(ix+4)
    ld d,(ix+5)
    or a
    sbc hl,de
    ld (edges),hl
    ld a,h
    or l
    ret z
    ld a,2
    ret

; ---------------------------------------------------------------- tones
do_tone:
    call capture_sec
    ld ix,(secptr)
    ld a,(status)
    or a
    jp nz,tone_out
    ld hl,0
    ld (sum_hi),hl
    ld (sum_lo),hl
    ld hl,@TSEED@
    ld (lfsr),hl
    ld hl,(cstart)
    call seek
    ld bc,0
.lp:
    push bc
    ld c,3
    call bits
    push af
    call cur_m
    pop af
    ld e,a
    ld d,0
    or a
    sbc hl,de
    ld ix,(secptr)
    ld e,(ix+2)
    ld d,(ix+3)
    or a
    sbc hl,de                   ; the error, T
    ld de,255                   ; clamp to -255..255
    bit 7,h
    jr nz,.neg
    call cmp_hl_de
    jr c,.ok
    ex de,hl
    jr .ok
.neg:
    ld de,-255
    call cmp_hl_de
    jr nc,.ok
    ex de,hl
.ok:
    ex de,hl
    ld a,(it_lvl)
    or a
    jr z,.lo
    ld hl,(sum_hi)
    add hl,de
    ld (sum_hi),hl
    jr .nx
.lo:
    ld hl,(sum_lo)
    add hl,de
    ld (sum_lo),hl
.nx:
    call advance
    pop bc
    inc bc
    ld ix,(secptr)
    ld a,c
    cp (ix+4)
    jr nz,.lp
    ld a,b
    cp (ix+5)
    jr nz,.lp
    ld hl,(sum_hi)
    ld de,64
    add hl,de
    ld b,7
    call asr_hl
    ld (t_hi),hl
    ld hl,(sum_lo)
    ld de,64
    add hl,de
    ld b,7
    call asr_hl
    ld (t_lo),hl
    ld ix,(secptr)
    ld a,(ix+1)
    or a
    jr nz,tone_out
    ld hl,(sum_hi)              ; the reference tone: the offset
    ld de,(sum_lo)
    or a
    sbc hl,de
    push hl
    ld de,128
    add hl,de
    ld b,8
    call asr_hl
    ld (ofs),hl
    pop hl
    ld de,1024
    add hl,de
    ld b,11
    call asr_hl
    ld (vraw),hl
tone_out:
    ld ix,(secptr)              ; results: status, 0, hi, lo, edges
    ld l,(ix+1)
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,res_tone
    add hl,de
    ld a,(status)
    ld (hl),a
    inc hl
    inc hl
    ld de,(t_hi)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(t_lo)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(edges)
    ld (hl),e
    inc hl
    ld (hl),d
    ld d,(ix+6)
    ld e,(ix+7)
    ld a,(ix+1)
    or a
    jr z,.ref
    push de
    call set_at
    ld l,(ix+2)
    ld h,(ix+3)
    ld bc,$0400
    call putnum
    pop de
    ld a,e
    add a,5
    ld e,a
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,(t_hi)
    ld bc,$0401
    call putnum
    ld hl,(t_lo)
    ld bc,$0501
    call putnum
    jp sec_next
.bad:
    call put_status
    jp sec_next
.ref:
    ld e,10
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,s_hi
    call puts
    ld hl,(t_hi)
    ld bc,$0401
    call putnum
    ld hl,s_lo
    call puts
    ld hl,(t_lo)
    ld bc,$0401
    call putnum
    ld hl,s_ofs
    call puts
    ld hl,(ofs)
    ld bc,$0401
    call putnum
    jp sec_next

; HL >>= B, arithmetic
asr_hl:
    sra h
    rr l
    djnz asr_hl
    ret

; ---------------------------------------------------------------- profiles
do_prbs:
    call capture_sec
    ld ix,(secptr)
    ld l,(ix+1)
    ld h,0
    add hl,hl
    ld de,prof_ptrs
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (pptr),hl
    ld a,(status)
    or a
    jp nz,prof_out
    ld hl,mm                    ; 8 classes: min, max
    ld b,8
.init:
    ld (hl),$0f                 ; 9999
    inc hl
    ld (hl),$27
    inc hl
    ld (hl),$f1                 ; -9999
    inc hl
    ld (hl),$d8
    inc hl
    djnz .init
    ld hl,@SEED@
    ld (lfsr),hl
    ld hl,(cstart)
    call seek
    ld ix,(secptr)
    ld c,(ix+4)
    ld b,(ix+5)
.lp:
    push bc
    ld c,2
    call bits
    ld (sym),a
    ld c,3
    call bits
    ld (dith),a
    call cur_m
    ld a,(dith)
    ld e,a
    ld d,0
    or a
    sbc hl,de
    push hl
    ld a,(sym)
    add a,a
    ld e,a
    ld d,0
    ld hl,(pptr)
    inc hl                      ; NOM
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    or a
    sbc hl,de
    ex de,hl                    ; DE = error
    ld a,(it_lvl)
    add a,a
    add a,a
    ld hl,sym
    add a,(hl)
    add a,a
    add a,a
    ld l,a
    ld h,0
    ld bc,mm
    add hl,bc
    ld c,(hl)
    inc hl
    ld b,(hl)
    push hl
    ld h,d
    ld l,e
    or a
    sbc hl,bc
    pop hl
    jp p,.nomin
    dec hl
    ld (hl),e
    inc hl
    ld (hl),d
.nomin:
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    push hl
    ld h,d
    ld l,e
    or a
    sbc hl,bc
    pop hl
    jp m,.nomax
    jr z,.nomax
    dec hl
    ld (hl),e
    inc hl
    ld (hl),d
.nomax:
    call advance
    pop bc
    dec bc
    ld a,b
    or c
    jr nz,.lp
    call margin
prof_out:
    ld ix,(secptr)              ; results: status, 0, margin, edges
    ld l,(ix+1)
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,res_prof
    add hl,de
    ld a,(status)
    ld (hl),a
    inc hl
    inc hl
    ld de,(marg)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(edges)
    ld (hl),e
    inc hl
    ld (hl),d
    ld d,(ix+6)
    ld e,14
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,(marg)
    ld bc,$0401
    call putnum
    ld ix,(secptr)
    ld d,(ix+6)
    ld e,20
    call set_at
    ld hl,s_no
    ld a,(marg+1)
    bit 7,a
    jr nz,.v
    ld hl,(marg)
    ld de,@YES_AT@
    call cmp_hl_de
    ld hl,s_thin
    jr c,.v
    ld hl,s_yes
.v:
    call puts
    jp sec_next
.bad:
    call put_status
    ld ix,(secptr)
    ld d,(ix+6)
    ld e,24
    call set_at
    ld hl,s_no
    call puts
    jp sec_next

; The margin of the current profile from the classes' extremes: as the
; loader corrects the offset (v from the reference tone, within +-V), each
; extreme moved by -8v (high halves) or +8v (low); then the earliest half
; of symbol s against the threshold below it (EL), the latest against the
; one above (UL). marg = the smallest.
margin:
    ld hl,(pptr)
    ld b,(hl)                   ; V
    ld a,(vraw+1)
    bit 7,a
    ld a,(vraw)
    jr nz,.neg
    or a
    jp m,.big                   ; 128 or more
    cp b
    jr c,.vok
.big:
    ld a,b
    jr .vok
.neg:
    or a
    jp p,.small                 ; -129 or less
    neg
    cp b
    jr c,.negok
.small:
    ld a,b
.negok:
    neg
.vok:
    ld l,a
    ld h,0
    bit 7,a
    jr z,.p
    dec h
.p:
    add hl,hl
    add hl,hl
    add hl,hl
    ld (corr),hl
    ld hl,9999
    ld (marg),hl
    ld c,0
.cl:
    push bc
    ld a,c
    add a,a
    add a,a
    ld l,a
    ld h,0
    ld de,mm
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                      ; HL = max, DE = min
    push hl
    or a
    sbc hl,de
    pop hl
    jp m,.skip                  ; no halves of this class
    push hl
    ld hl,(corr)
    ld a,c
    cp 4
    jr nc,.hi
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
.hi:
    ld b,h
    ld c,l
    pop hl
    or a
    sbc hl,bc
    ld (emax),hl
    ex de,hl
    or a
    sbc hl,bc
    ld (emin),hl
    pop bc
    push bc
    ld a,c
    and 3
    add a,a
    ld e,a
    ld d,0
    ld hl,(pptr)
    add hl,de
    push hl
    ld de,9                     ; EL
    add hl,de
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld hl,(emin)
    add hl,bc
    call upd_marg
    pop hl
    ld de,17                    ; UL
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld bc,(emax)
    or a
    sbc hl,bc
    call upd_marg
.skip:
    pop bc
    inc c
    ld a,c
    cp 8
    jr nz,.cl
    ret

upd_marg:
    ld de,(marg)
    push hl
    or a
    sbc hl,de
    pop hl
    ret p
    ld (marg),hl
    ret

; A = the next C bits of the LFSR, first bit highest
bits:
    ld hl,(lfsr)
    ld b,0
.l:
    call lstep
    rl b
    dec c
    jr nz,.l
    ld (lfsr),hl
    ld a,b
    ret

lstep:
    srl h
    rr l
    ret nc
    ld a,h
    xor $b4
    ld h,a
    scf
    ret

; ---------------------------------------------------------------- the A1 block
do_loader:
    ld ix,BUF
    ld de,@LBYTES@
    call dig.load
    di
    jr nc,.done
    ld hl,@LSEED@
    ld (lfsr),hl
    ld ix,BUF
    ld de,@LBYTES@
.v:
    push de
    ld c,8
    call bits
    pop de
    cp (ix+0)
    ld a,9
    jr nz,.done
    inc ix
    dec de
    ld a,d
    or e
    jr nz,.v
    xor a
.done:
    ld (lstatus),a
    ld de,@ROW_LOADER@*256
    call set_at
    ld hl,s_ldr
    call puts
    ld a,(lstatus)
    or a
    jr nz,.e
    ld hl,s_ok
    call puts
    jr .pad
.e:
    cp 9
    jr nz,.code
    ld hl,s_wrong
    call puts
    jr .pad
.code:
    ld hl,s_err
    call puts
    ld a,(lstatus)
    ld l,a
    ld h,0
    ld bc,$0000
    call putnum
.pad:
    ld a,(cur)
    and 31
    jp z,sec_next
    ld a,' '
    call putc
    jr .pad

; ---------------------------------------------------------------- printing
cls:
    ld hl,$4000
    ld de,$4001
    ld bc,$17ff
    ld (hl),0
    ldir
    ld hl,$5800
    ld de,$5801
    ld bc,$02ff
    ld (hl),$38
    ldir
    ret

; D = row, E = column
set_at:
    ld a,d
    and $18
    or $40
    ld b,a
    ld a,d
    and 7
    rrca
    rrca
    rrca
    or e
    ld c,a
    ld (cur),bc
    ret

print_at:
    push hl
    call set_at
    pop hl
puts:
    ld a,(hl)
    or a
    ret z
    call putc
    inc hl
    jr puts

putc:
    push hl
    push de
    push bc
    sub 32
    cp 59
    jr c,.ok
    xor a
.ok:
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,font
    add hl,de
    ld de,(cur)
    ld b,8
.l:
    ld a,(hl)
    ld (de),a
    inc hl
    inc d
    djnz .l
    ld hl,(cur)
    inc l
    ld (cur),hl
    pop bc
    pop de
    pop hl
    ret

; HL signed, right-aligned in B columns, C bit 0: a + on positive numbers
putnum:
    push ix
    xor a
    ld (nsign),a
    bit 7,h
    jr z,.pos
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
    ld a,'-'
    ld (nsign),a
    jr .dig
.pos:
    bit 0,c
    jr z,.dig
    ld a,'+'
    ld (nsign),a
.dig:
    push bc
    ld ix,numbuf
    ld de,0
    ld bc,10000
    call .dg
    ld bc,1000
    call .dg
    ld bc,100
    call .dg
    ld bc,10
    call .dg
    ld a,l
    add a,'0'
    ld (ix+0),a
    inc e
    pop bc
    ld a,(nsign)
    or a
    ld a,e
    jr z,.ns
    inc a
.ns:
    ld c,a
    ld a,b
    sub c
    jr c,.np
    jr z,.np
    ld b,a
.pad:
    ld a,' '
    call putc
    djnz .pad
.np:
    ld a,(nsign)
    or a
    call nz,putc
    ld b,e
    ld hl,numbuf
.pd:
    ld a,(hl)
    call putc
    inc hl
    djnz .pd
    pop ix
    ret
.dg:
    ld a,'0'-1
.dl:
    inc a
    or a
    sbc hl,bc
    jr nc,.dl
    add hl,bc
    cp '0'
    jr nz,.put
    bit 0,d
    ret z
.put:
    ld (ix+0),a
    inc ix
    inc e
    ld d,1
    ret

put_status:
    ld a,(status)
    ld hl,s_nosync
    cp 1
    jp z,puts
    ld hl,s_noend
    cp 3
    jp z,puts
    ld hl,s_edges
    call puts
    ld hl,(edges)
    ld bc,$0001
    jp putnum

; ---------------------------------------------------------------- data
s_hi: db "HI",0
s_lo: db " LO",0
s_ofs: db " OFS",0
s_yes: db "YES",0
s_thin: db "THIN",0
s_no: db "NO",0
s_nosync: db "NO SYNC",0
s_noend: db "NO END",0
s_edges: db "EDGES ",0
s_break: db "BREAK                           ",0
s_ldr: db "@LNAME@ LOADER: ",0
s_ok: db "OK, @LBYTES@ BYTES",0
s_wrong: db "WRONG BYTES",0
s_err: db "ERROR ",0

statics:
@STATICS@

sections:                       ; type, index, length, count, row, column
@SECTIONS@

prof_ptrs: dw @PTRS@
@PROFS@

font:
@FONT@

; results, for the screen and for tests
res_tone: ds 8 * @NTONES@      ; status, 0, hi, lo, edges
res_prof: ds 8 * @NPROFS@      ; status, 0, margin, edges
lstatus: db $ff                 ; the A1 block: 0 fine, 1-6 the loader's code, 9 wrong bytes, 10 BREAK
ofs: dw 0
vraw: dw 0

savesp: dw 0
savesp2: dw 0
secptr: dw 0
capend: dw 0
firstlvl: db 0
status: db 0
edges: dw 0
cstart: dw 0
run: db 0
it_ptr: dw 0
it_ph: db 0
it_lvl: db 0
sum_hi: dw 0
sum_lo: dw 0
t_hi: dw 0
t_lo: dw 0
pptr: dw 0
lfsr: dw 0
sym: db 0
dith: db 0
corr: dw 0
marg: dw 0
emin: dw 0
emax: dw 0
cur: dw 0
nsign: db 0
numbuf: ds 6
mm: ds 32
    ds 128
stack_top:
    endmodule
'''

# ---------------------------------------------------------------- the analysis, in Python

def _s16(v):
    v &= 0xFFFF
    return v - 65536 if v & 0x8000 else v


def _m(counts, i):
    return 8 * (3 * counts[i] + i % 3 + 6)


def py_find_sync(counts):
    n, i, run = len(counts), 1, 0
    while True:
        if i + 1 >= n:
            return None
        m = _m(counts, i)
        if m >= PIL_MIN:
            if m >= TERM_MIN:
                run = 0
            else:
                run = min(run + 1, 255)
            i += 1
            continue
        if m < SYN_MIN or run < RUN_MIN:
            run = 0
            i += 1
            continue
        i += 1
        mb = _m(counts, i)
        if mb < SYN_MIN or mb >= PIL_MIN:
            run = 0
            i += 1
            continue
        if i + 1 >= n:
            return None
        return i + 1


def py_section(counts, n_content):
    """(status, edges, content start) as capture_sec leaves them."""
    c = py_find_sync(counts)
    if c is None:
        return 1, None, None
    i = c
    while i < len(counts):
        if _m(counts, i) >= TERM_MIN:
            d = i - c - n_content
            return (2 if d else 0), d, c
        i += 1
    return 3, None, c


def py_tone(firstlvl, counts, length):
    """(status, edges, hi, lo, diff) for a tone section."""
    st, d, c = py_section(counts, TONE_N)
    if st:
        return st, d, None, None, None
    dith = tone_dither(TONE_N)
    sums = {0: 0, 1: 0}
    for q in range(TONE_N):
        i = c + q
        e = max(-255, min(255, _m(counts, i) - dith[q] - length))
        lvl = firstlvl ^ (i & 1)
        sums[lvl] = _s16(sums[lvl] + e)
    diff = _s16(sums[1] - sums[0])
    return 0, d, _s16(sums[1] + 64) >> 7, _s16(sums[0] + 64) >> 7, diff


def py_prbs(firstlvl, counts, profile, vraw):
    """(status, edges, margin) for a profile section."""
    st, d, c = py_section(counts, PRBS_N)
    if st:
        return st, d, None
    nom, el, ul, V = profile_consts(profile)
    mn, mx = [9999] * 8, [-9999] * 8
    for q, (s, dith) in enumerate(prbs_halves(PRBS_N)):
        i = c + q
        e = _m(counts, i) - dith - nom[s]
        k = (firstlvl ^ (i & 1)) * 4 + s
        mn[k], mx[k] = min(mn[k], e), max(mx[k], e)
    v = max(-V, min(V, vraw))
    corr = 8 * v
    marg = 9999
    for k in range(8):
        if mx[k] < mn[k]:
            continue
        t = corr if k >= 4 else -corr
        s = k & 3
        marg = min(marg, mn[k] - t + el[s], ul[s] - (mx[k] - t))
    return 0, d, marg


def py_results(snaps):
    """What the probe should have found, from the counts it captured
    (run(..., snapshots=True)): {'tones': [...], 'profiles': [...], 'ofs'}."""
    caps = [s for s in snaps if len(s[1]) >= 40]
    tones, profs, vraw, ofs = [], [], 0, 0
    for k, L in enumerate(TONES):
        st, d, hi, lo, diff = py_tone(caps[k][0], caps[k][1], L)
        tones.append(dict(status=st, edges=d, hi=hi, lo=lo))
        if k == 0 and not st:
            ofs = _s16(diff + 128) >> 8
            vraw = _s16(diff + 1024) >> 11
    for k, p in enumerate(PROFILES):
        st, d, marg = py_prbs(caps[len(TONES) + k][0], caps[len(TONES) + k][1], p, vraw)
        profs.append(dict(status=st, edges=d, margin=marg))
    return dict(tones=tones, profiles=profs, ofs=ofs, vraw=vraw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', help='directory for probe-44k.wav, probe-48k.wav, probe.tzx and probe.pzx')
    ap.add_argument('--asm', help='write the Z80 source here')
    args = ap.parse_args(argv)
    if args.asm:
        with open(args.asm, 'w') as f:
            f.write(build_asm())
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        binary, _ = build()
        t = tape(binary)
        for rate, name in ((44100, 'probe-44k.wav'), (48000, 'probe-48k.wav')):
            t.write_wav(os.path.join(args.out, name), rate)
        t.write_tzx(os.path.join(args.out, 'probe.tzx'))
        t.write_pzx(os.path.join(args.out, 'probe.pzx'))
        print(f'{args.out}: probe-44k.wav, probe-48k.wav, probe.tzx, probe.pzx; '
              f'{t.duration():.1f} s, the program {len(binary)} bytes')


if __name__ == '__main__':
    main()
