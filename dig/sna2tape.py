#!/usr/bin/env python3
"""Make a tape from a snapshot (.sna or .z80) of a 48K, 128K, +2, +2A, +3 or Pentagon 128: a ROM-loaded
BASIC program, then the snapshot in A1 blocks, which starts the game where the snapshot left it.

    python3 dig/sna2tape.py game.z80 -o game.tzx      # or .pzx, .wav
    python3 dig/sna2tape.py game.sna -o game.tzx --rom standard

How it loads:

 1. The ROM loads a BASIC program whose REM line holds the A1 loader, packed with ZX0
    (example/remstub.asm's scheme). On a 128K or +2A/+3 it pages in the 48K ROM and bank 0; a 48K
    tape locks the paging there. It unpacks the loader to X, about 1 KB of the snapshot's own
    uncontended RAM, chosen where the snapshot's bytes pack best: $8000-$FFFF for a 48K tape, bank 2
    ($8000-$BFFF) for a 128K one.
 2. A 128K tape first loads the banks the Z80 doesn't see at the end (all but 5, 2 and the one at
    $C000), each paged in at $C000 in turn: packed with ZX0, as many to an A1 block as fit below X,
    and unpacked from there; or as they are, straight to $C000, where packing doesn't pay.
 3. The loader loads the 48K the Z80 sees around X: the part below X and the part above it, each
    packed with ZX0 if that is quicker to load and unpack, as one A1 block or two. Interrupts stay
    off from here to the end. A 128K tape then sets $1FFD's ROM bit and the snapshot's $7FFD, and
    the AY's registers where the snapshot has them.
 4. The bytes X held are in that RAM too, packed, in a place W whose own bytes pack well enough to
    leave room for them. Next to W is R: a run of one value as long as the finishing code, whose
    bytes it takes, anywhere in RAM. The finishing code in R puts X's bytes back over the loader,
    unpacks W's own bytes in place, and sets I, IM, the border and the registers.
 5. It jumps to the last 20-24 bytes, T, which fill R back with its value, take DE, BC, HL and AF
    and jump to the snapshot's PC, with EI if the snapshot had interrupts on. T sits just below the
    snapshot's SP, where the game's next pushes go, so the snapshot's stack ends where it began.

What is left of the loader afterwards: T's bytes below SP. If no run of one value outside X is long
enough for R, R goes into the screen where the fill changes the fewest pixels, counting a pixel only
where ink and paper differ, and favouring the top and bottom rows. If SP has no RAM below it, T goes
into the screen too. The report says where everything went, and how many pixels change.

Weighted pixels: a changed pixel counts 1 on the top and bottom character rows, rising to 3.75 in
the middle of the screen.

ZX0 (z88dk-zx0, $ZX0) packs everything; sjasmplus ($SJASMPLUS) assembles the code. Both default to
$TOOLS_PATH, as dig/make_show.py has them.

--target: a 128K snapshot makes a 128K tape, unless its paging is locked as a 48K has it (bank 0,
the 48K ROM): then a 48K tape, which loads on a 48K too. --target 48k takes the 48K the Z80 sees of
any 128K snapshot. A 128K tape on a 48K, or on a 128K locked in 48 BASIC, stops with 4 Out of memory
before it loads anything.

A Pentagon 128's snapshot is a 128K one: its tape loads on a Pentagon, and on a 128K, +2, +2A or +3 as
well, where a game that counts on the Pentagon's timing (no contended memory, a longer frame) may run
differently. A snapshot taken with the TR-DOS ROM paged in can't be restored, and is refused.
"""
import argparse
import concurrent.futures as cf
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'dig'), str(ROOT / 'tools'), str(ROOT / 'sim'), str(ROOT / 'example'),
                str(ROOT / 'example' / 'w87')]
import digformat                                        # noqa: E402
import digtape                                          # noqa: E402
import make_example                                     # noqa: E402
import make_show                                        # noqa: E402

PROFILE = 'A1'
RUN_AT = 0x7000             # where the REM line's code runs: below $8000, which CLEAR 32767 keeps free
DRES0 = 16                  # bytes at X's start for the low block's packed tail (ZX0's in-place delta)
XSTACK = 24                 # X's stack: dig.load and dzx0
DW = 16                     # bytes at R's start for W's packed tail
B2STACK = 12
GAP_MS = 100                # pause between A1 blocks
BANK = 16384
SCREEN, ATTRS, TOP = 0x4000, 0x5800, 0x10000


# ----------------------------------------------------------------------------- snapshots

class Snap:
    """A machine state. ram is the 48K the Z80 sees, $4000-$FFFF: on a 128K, banks 5, 2 and the one
    paged at $C000. The registers have 8-bit names; sp is the stack pointer the game runs with, after a
    .sna's PC is popped. A 128K's state also has banks (0-7), p7ffd, and p1ffd for a +2A/+3 (or None);
    ay is (its 16 registers, the one selected) where the snapshot has the AY's state. pentagon: the
    snapshot says it is a Pentagon 128's."""

    def __init__(self, ram, banks=None, p7ffd=None, p1ffd=None, ay=None, pentagon=False, **regs):
        self.ram = bytearray(ram)
        self.banks, self.p7ffd, self.p1ffd, self.ay = banks, p7ffd, p1ffd, ay
        self.pentagon = pentagon
        self.r = dict(regs)

    def __getattr__(self, k):
        try:
            return self.__dict__['r'][k]
        except KeyError:
            raise AttributeError(k) from None

    def as48(self):
        """The 48K the Z80 sees, as a 48K snapshot."""
        return Snap(self.ram, ay=self.ay, pentagon=self.pentagon, **self.r)

    def locked48(self):
        """A 128K's paging locked as a 48K has it: bank 0, the normal screen, the 48K ROM."""
        return self.banks is not None and self.p7ffd & 0x3f == 0x30


def snap128(banks, p7ffd, p1ffd=None, ay=None, pentagon=False, **regs):
    banks = {b: bytes(banks[b]) for b in range(8)}
    if any(len(v) != 16384 for v in banks.values()):
        raise ValueError('a bank is short')
    return Snap(banks[5] + banks[2] + banks[p7ffd & 7], banks, p7ffd, p1ffd, ay, pentagon, **regs)


def _w(d, i):
    return d[i] | d[i + 1] << 8


def parse_sna(d):
    if len(d) not in (49179, 131103, 147487):
        raise ValueError('not a .sna: %d bytes' % len(d))
    regs = dict(i=d[0], l_=d[1], h_=d[2], e_=d[3], d_=d[4], c_=d[5], b_=d[6], f_=d[7], a_=d[8],
                l=d[9], h=d[10], e=d[11], d=d[12], c=d[13], b=d[14], iy=_w(d, 15), ix=_w(d, 17),
                iff2=d[19] >> 2 & 1, r=d[20], f=d[21], a=d[22], sp=_w(d, 23), im=d[25] & 3,
                border=d[26] & 7)
    regs['iff1'] = regs['iff2']
    if len(d) == 49179:
        ram = bytearray(d[27:27 + 49152])
        sp = regs['sp']
        if sp < 0x4000 or sp > 0xfffe:
            raise ValueError('.sna with SP %04x: no PC on the stack' % sp)
        regs['pc'] = _w(ram, sp - 0x4000)
        regs['sp'] = (sp + 2) & 0xffff
        return Snap(ram, **regs)
    # 128K: banks 5, 2 and the one paged, PC, $7FFD, TR-DOS, then the others from bank 0 up
    regs['pc'], p7ffd = _w(d, 49179), d[49181]
    if d[49182] & 1:
        raise ValueError("a .sna taken with the TR-DOS ROM paged in, which a tape can't page")
    banks = {5: d[27:16411], 2: d[16411:32795]}
    banks.setdefault(p7ffd & 7, d[32795:49179])
    i = 49183
    for b in (0, 1, 3, 4, 6, 7):
        if b not in banks:
            banks[b], i = d[i:i + 16384], i + 16384
    return snap128(banks, p7ffd, **regs)


def _unrle(src, n):
    out, i = bytearray(), 0
    while i < len(src) and len(out) < n:
        if src[i] == 0xed and i + 1 < len(src) and src[i + 1] == 0xed:
            out += bytes([src[i + 3]]) * src[i + 2]
            i += 4
        else:
            out.append(src[i])
            i += 1
    return bytes(out[:n])


def parse_z80(d):
    f12 = d[12] if d[12] != 255 else 1
    regs = dict(a=d[0], f=d[1], c=d[2], b=d[3], l=d[4], h=d[5], sp=_w(d, 8), i=d[10],
                r=(d[11] & 0x7f) | (f12 & 1) << 7, border=f12 >> 1 & 7, e=d[13], d=d[14], c_=d[15],
                b_=d[16], e_=d[17], d_=d[18], l_=d[19], h_=d[20], a_=d[21], f_=d[22], iy=_w(d, 23),
                ix=_w(d, 25), iff1=d[27] & 1, iff2=d[28] & 1, im=d[29] & 3)
    pc = _w(d, 6)
    if pc:                                          # version 1: 48K
        body = d[30:]
        if f12 & 0x20:
            ram = _unrle(body[:-4] if body.endswith(b'\x00\xed\xed\x00') else body, 49152)
        else:
            ram = body[:49152]
        if len(ram) != 49152:
            raise ValueError('a short version 1 .z80')
        return Snap(ram, pc=pc, **regs)
    xlen = _w(d, 30)
    regs['pc'] = _w(d, 32)
    hw = d[34]
    v3 = xlen != 23
    # version 2: 3, 4 are 128K; version 3: 4-6 128K, 7, 8 +3, 12 +2, 13 +2A; both: 9 Pentagon 128
    # (10, Scorpion 256, has other paging)
    plus3 = v3 and hw in (7, 8, 13)
    pentagon = hw == 9
    is128 = (hw in (3, 4) if not v3 else hw in (4, 5, 6, 7, 8, 12, 13)) or pentagon
    is48 = hw in (0, 1) or v3 and hw == 3
    if not is48 and not is128:
        raise ValueError('a .z80 for hardware %d, not a 48K, 128K, +2, +2A, +3 or Pentagon 128' % hw)
    ay = (list(d[39:55]), d[38] & 15) if is128 or d[37] & 4 else None
    i, pages = 32 + xlen, {}
    while i + 3 <= len(d):
        ln, pg = _w(d, i), d[i + 2]
        i += 3
        if ln == 0xffff:
            pages[pg], i = d[i:i + 16384], i + 16384
        else:
            pages[pg], i = _unrle(d[i:i + ln], 16384), i + ln
    if is48:
        ram = b''.join(pages.get(p, bytes(16384)) for p in (8, 4, 5))
        return Snap(ram, ay=ay, **regs)
    p1ffd = d[86] if plus3 and xlen >= 55 else None
    if p1ffd is not None and p1ffd & 1:
        raise ValueError("a +3 snapshot in the +3's special paging mode")
    return snap128({b: pages.get(b + 3, bytes(16384)) for b in range(8)}, d[35], p1ffd, ay, pentagon, **regs)


def load(path):
    d = Path(path).read_bytes()
    return parse_sna(d) if str(path).lower().endswith('.sna') else parse_z80(d)


def for_target(snap, target='auto'):
    """The snapshot for a 48K tape or a 128K one. auto: 128K for a 128K snapshot, unless its paging
    is locked as a 48K's (then the tape loads on a 48K too)."""
    if snap.banks is None:
        if target == '128k':
            raise ValueError('a 48K snapshot: it makes a 48K tape, which loads on a 128K too')
        return snap
    if target == '48k' or target == 'auto' and snap.locked48():
        return snap.as48()
    return snap


def write_sna(s, path):
    """A .sna of the state (for tests): a 48K's PC pushed below SP; a 128K's after the third bank."""
    r = s.r
    sp = s.sp if s.banks else (s.sp - 2) & 0xffff
    h = bytes([r['i'], r['l_'], r['h_'], r['e_'], r['d_'], r['c_'], r['b_'], r['f_'], r['a_'],
               r['l'], r['h'], r['e'], r['d'], r['c'], r['b'], r['iy'] & 255, r['iy'] >> 8,
               r['ix'] & 255, r['ix'] >> 8, r['iff2'] << 2, r['r'], r['f'], r['a'], sp & 255, sp >> 8,
               r['im'], r['border']])
    if s.banks:
        p = s.p7ffd & 7
        body = (s.banks[5] + s.banks[2] + s.banks[p] + bytes([s.pc & 255, s.pc >> 8, s.p7ffd, 0])
                + b''.join(s.banks[b] for b in (0, 1, 3, 4, 6, 7) if b != p))
    else:
        body = bytearray(s.ram)
        body[sp - 0x4000:sp - 0x4000 + 2] = bytes([s.pc & 255, s.pc >> 8])
    Path(path).write_bytes(h + body)


# ----------------------------------------------------------------------------- tools

_zx0_cache = {}


def zx0(data, quick=False):
    """(packed bytes, delta): forward, for dzx0_standard."""
    key = (hashlib.sha1(data).digest(), quick)
    if key not in _zx0_cache:
        with tempfile.TemporaryDirectory() as t:
            src, dst = Path(t) / 'in', Path(t) / 'out'
            src.write_bytes(data)
            args = [make_show.ZX0, '-f'] + (['-q'] if quick else [])
            r = subprocess.run(args + [str(src), str(dst)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(r.stdout + r.stderr)
            delta = int(r.stdout.rsplit('(delta ', 1)[1].split(')')[0])
            _zx0_cache[key] = dst.read_bytes(), delta
    return _zx0_cache[key]


def deflate(data):
    return len(zlib.compress(bytes(data), 9))


def asm(text, tmp, name):
    """Assemble text (with dig/ and example/zx0 on the include path): the bytes."""
    src, out = Path(tmp) / (name + '.asm'), Path(tmp) / (name + '.bin')
    src.write_text(text)
    make_show.asm(f'-I{tmp}', f'-I{ROOT / "dig"}', f'-I{ROOT / "example" / "zx0"}',
                  f'--raw={out}', src)
    return out.read_bytes()


def patched_digload(tmp):
    """digload.asm without its EI on the way out: the snapshot's interrupts stay off until T."""
    src = (ROOT / 'dig' / 'digload.asm').read_text()
    old = '    ld iy,(saveiy)\n    ei\n    ret\n'
    if src.count(old) != 1:
        raise RuntimeError("digload.asm's exit is not as expected")
    (Path(tmp) / 'digload_di.asm').write_text(src.replace(old, '    ld iy,(saveiy)\n    ret\n'))


def block_t(data):
    return sum(digformat.block_pulses(bytes(data), digformat.profile(PROFILE), digformat.PILOT))


# ----------------------------------------------------------------------------- generated code

def x_code(xcode, x1, ops, b2):
    """The loader's driver, then dig.load and dzx0. ops, in order: ('load', addr, len),
    ('unpack', src, dst), ('copy', src, dst, n), ('page', $7FFD's value), ('page1ffd', value),
    ('ay', 16 registers, the one selected)."""
    s = [f'    org ${xcode:04x}', 'drv:', '    di', f'    ld sp,${x1 & 0xffff:04x}']
    for k, op in enumerate(ops):
        if op[0] == 'load':
            s += [f'    ld ix,${op[1]:04x}', f'    ld de,{op[2]}', '    call dig.load', '    jp nc,fail']
        elif op[0] == 'unpack':
            s += [f'    ld hl,${op[1]:04x}', f'    ld de,${op[2]:04x}', '    call dzx0_standard']
        elif op[0] == 'copy':
            s += [f'    ld hl,${op[1]:04x}', f'    ld de,${op[2]:04x}', f'    ld bc,{op[3]}', '    ldir']
        elif op[0] in ('page', 'page1ffd'):
            s += ['    ld bc,$7ffd' if op[0] == 'page' else '    ld bc,$1ffd', f'    ld a,{op[1]}',
                  '    out (c),a']
        elif op[0] == 'ay':                     # registers 0-15 from the table, then the selection
            s += [f'    ld hl,ay{k}', '    xor a', f'ay{k}_next:', '    ld bc,$fffd', '    out (c),a',
                  '    ld b,$c0', '    outi', '    inc a', '    cp 16', f'    jr c,ay{k}_next',
                  '    ld b,$ff', f'    ld a,{op[2]}', '    out (c),a', f'    jr ay{k}_end',
                  f'ay{k}: db ' + ','.join(map(str, op[1])), f'ay{k}_end:']
        else:
            raise ValueError(op)
    s += [f'    jp ${b2:04x}',
          'fail:', '    ld a,2', '    out ($fe),a', '    halt',      # interrupts are off: it stops here
          '    INCLUDE "digload_di.asm"']
    if any(op[0] == 'unpack' for op in ops):
        s += ['    INCLUDE "dzx0_standard.asm"']
    s += ['code_end:']
    return '\n'.join(s) + '\n'


def b2_code(at, snap, x0, w0, wz_at, r0, nr, fill, t0, r_value):
    """The finishing code in R: X's bytes back, W's unpacked in place, the registers but DE, BC, HL
    and AF, then R's fill set up for T's LDIR."""
    g = snap.r
    return '\n'.join([
        f'    org ${at:04x}',
        '    ld sp,stack_top & $ffff',
        f'    ld hl,${w0:04x}', f'    ld de,${x0:04x}', '    call dzx0_standard',
        f'    ld hl,${wz_at:04x}', f'    ld de,${w0:04x}', '    call dzx0_standard',
        f'    ld a,{g["i"]}', '    ld i,a', f'    im {g["im"]}',
        '    ld sp,afp', '    pop af', "    ex af,af'",
        f'    ld bc,${g["b_"] << 8 | g["c_"]:04x}',
        f'    ld de,${g["d_"] << 8 | g["e_"]:04x}', f'    ld hl,${g["h_"] << 8 | g["l_"]:04x}', '    exx',
        f'    ld ix,${g["ix"]:04x}', f'    ld iy,${g["iy"]:04x}',
        f'    ld a,{g["border"]}', '    out ($fe),a',
        f'    ld hl,${r0:04x}', f'    ld de,${(r0 + 1) & 0xffff:04x}', f'    ld bc,{nr - 1}',
        f'    ld (hl),{fill}',
        f'    ld a,{r_value}', '    ld r,a',
        f'    jp ${t0:04x}',
        f'afp: db {g["f_"]},{g["a_"]}',
        '    INCLUDE "dzx0_standard.asm"',
        f'    ds {B2STACK}', 'stack_top:', 'b2_end:']) + '\n'


def t_code(snap, t0):
    """T: LDIR (R's fill), DE BC HL AF from its own tail, SP, EI if on, JP PC. Its tail ends at SP
    when T is just below it; elsewhere it sets SP after."""
    g = snap.r
    sp = snap.sp
    at_sp = (t0 + t_len(snap, True)) & 0xffff == sp
    n = t_len(snap, at_sp)
    vals = n - 8
    code = bytearray(b'\xed\xb0') + bytes([0x31, (t0 + vals) & 255, (t0 + vals) >> 8 & 255])
    code += b'\xd1\xc1\xe1\xf1'
    if not at_sp:
        code += bytes([0x31, sp & 255, sp >> 8])
    if g['iff1']:
        code += b'\xfb'
    code += bytes([0xc3, g['pc'] & 255, g['pc'] >> 8])
    code += bytes([g['e'], g['d'], g['c'], g['b'], g['l'], g['h'], g['f'], g['a']])
    assert len(code) == n
    m1 = 1 + 4 + (0 if at_sp else 1) + g['iff1'] + 1          # ld sp, the pops, ld sp, ei, jp
    return bytes(code), m1


def t_len(snap, at_sp):
    return 2 + 3 + 4 + (0 if at_sp else 3) + snap.iff1 + 3 + 8


def stub_code(xcode, packed, m128):
    if m128:
        paging = """\
    di
    ld bc,$1ffd                     ; +2A/+3: the 48K ROM (bit 2); a 128K takes it as $7ffd
    ld a,4
    out (c),a
    ld b,$7f                        ; the 48K ROM, bank 0, the normal screen; not locked
    ld a,$10
    out (c),a
    ld hl,$c000                     ; a 128K: bank 1's $C000 is not bank 0's
    ld (hl),a
    inc a
    out (c),a
    ld (hl),a
    dec a
    out (c),a
    cp (hl)
    jr z,is128
    ei                              ; a 48K, or a 128K locked in 48 BASIC: 4 Out of memory
    rst 8
    db 3
is128:"""
    else:
        paging = """\
    di
    ld bc,$1ffd                     ; +2A/+3: the 48K ROM (bit 2); a 128K takes it as $7ffd
    ld a,4
    out (c),a
    ld b,$7f                        ; the 48K ROM, bank 0, the normal screen; locked
    ld a,$30
    out (c),a"""
    return f"""\
    org 0
stub:
    ld hl,payload - stub
    add hl,bc                       ; BC: the address USR called
    ld de,${RUN_AT:04x}
    ld bc,payload_end - payload
    ldir
    jp ${RUN_AT:04x}
payload:
    DISP ${RUN_AT:04x}
{paging}
    ld hl,packed
    ld de,${xcode:04x}
    {'push de' if packed else 'ld bc,code_len'}
    {'INCLUDE "dzx0_standard.asm"' if packed else 'ldir'}
    {'' if packed else f'jp ${xcode:04x}'}
packed:
    INCBIN "xcode.bin"
code_len equ $ - packed
run_end:
    ENT
payload_end:
    ASSERT run_end <= $7f00
"""


# ----------------------------------------------------------------------------- the screen

def _cell(a):
    """(pixel row, column) of a bitmap byte."""
    o = a - SCREEN
    y = (o >> 5 & 0xc0) | (o >> 8 & 7) | (o >> 2 & 0x38)
    return y, o & 31


def _weight(row):
    """Damage counts more towards the middle of the screen."""
    return 1 + min(row, 23 - row) / 4


def damage(ram, a, v):
    """Visible pixels changed when the byte at a becomes v, weighted by row."""
    o = ram[a - SCREEN]
    if o == v:
        return 0
    if a < ATTRS:
        y, x = _cell(a)
        at = ram[ATTRS - SCREEN + (y >> 3) * 32 + x]
        if at & 7 == at >> 3 & 7:
            return 0
        return bin(o ^ v).count('1') * _weight(y >> 3)
    if a >= 0x5b00:
        return 0
    row, x = divmod(a - ATTRS, 32)

    def colours(at):
        br = at >> 6 & 1
        return (at & 7 | br << 3), (at >> 3 & 7 | br << 3)
    (i0, p0), (i1, p1) = colours(o), colours(v)
    n = 0
    for k in range(8):
        b = ram[(row & 0x18 | k) << 8 | (row & 7) << 5 | x]
        ones = bin(b).count('1')
        n += (ones if i0 != i1 else 0) + (8 - ones if p0 != p1 else 0)
    return n * _weight(row)


def best_screen_spot(ram, n, avoid):
    """The n bytes of the screen ($4000-$5AFF) whose fill with one value changes the fewest pixels:
    (damage, start, value)."""
    best, cache = None, {}

    def dmg(a, v):
        if (a, v) not in cache:
            cache[a, v] = damage(ram, a, v)
        return cache[a, v]
    for a in range(SCREEN, 0x5b00 - n + 1):
        if any(lo < a + n and a < hi for lo, hi in avoid):
            continue
        seg = ram[a - SCREEN:a - SCREEN + n]
        d, v = min((sum(dmg(a + k, v) for k in range(n) if seg[k] != v), v)
                   for v in {max(set(seg), key=seg.count), 0, 255})
        if best is None or d < best[0]:
            best = (d, a, v)
            if d == 0:
                break
    return best


# ----------------------------------------------------------------------------- the plan

class Plan:
    pass


def runs(ram, n, avoid):
    """Runs of one value at least n long, outside avoid: [(start, end, value)], longest first."""
    out, i, N = [], 0, len(ram)
    while i < N:
        j = i
        while j < N and ram[j] == ram[i]:
            j += 1
        a, b = i + SCREEN, j + SCREEN
        # cut the run where it meets an avoided range
        pieces = [(a, b)]
        for lo, hi in avoid:
            pieces = [p for x, y in pieces for p in ((x, min(y, lo)), (max(x, hi), y)) if p[1] - p[0] > 0]
        out += [(x, y, ram[i]) for x, y in pieces if y - x >= n]
        i = j
    return sorted(out, key=lambda r: r[0] - r[1])


def fit_w(ram, r0, xz_len, lo_bound):
    """The shortest W = [w0, r0) whose packed bytes, ending e bytes into R (at least ZX0's delta, at
    most DW), leave room for X's packed bytes at its start: (w0, wz, e) or None."""
    w = xz_len + 8
    for _ in range(24):
        w0 = r0 - w
        if w0 < lo_bound:
            return None
        wz, delta = zx0(bytes(ram[w0 - SCREEN:r0 - SCREEN]))
        e = max(delta, xz_len + len(wz) - w)
        if e <= DW:
            return w0, wz, e
        w = max(w + 16, xz_len + len(wz) - DW + 16)
    return None


def unpack_t(n, z):
    """T-states dzx0_standard takes to unpack z bytes to n, measured on the core from contended RAM."""
    return 21 * n + 100 * z


def driver_max(snap, tmp):
    """The driver's largest size for the snapshot: the code's sizes do not depend on addresses."""
    ops = []
    if snap.banks:
        ops += [('load', 1, 1), ('page', 0), ('unpack', 1, 1)] * 6 + [('page', 0)]
    ops += [('load', 1, 1), ('load', 1, 1), ('unpack', 1, 1), ('copy', 1, 1, 1), ('unpack', 1, 1)]
    if snap.banks:
        ops += [('page1ffd', 0), ('page', 0)]
    if snap.ay:
        ops += [('ay', [0] * 16, 0)]
    return len(asm(x_code(0x8000, 0x8400, ops, 0x4000), tmp, 'x'))


def plan(snap, quick=False, log=print):
    """Place X, W, R and T, make the image to load, and choose the blocks."""
    ram = snap.ram
    p = Plan()
    p.snap = snap
    m128 = snap.banks is not None
    pb = snap.p7ffd & 7 if m128 else 0
    # the top of the RAM to load as the 48K view: on a 128K with bank 5 or 2 at $C000, that bank is
    # loaded at its own address, and the view stops at $C000
    top = 0xc000 if m128 and pb in (2, 5) else TOP
    xtop = 0xc000 if m128 else TOP          # X: uncontended on every model, and never paged out
    with tempfile.TemporaryDirectory() as tmp:
        patched_digload(tmp)
        p.drv_max = driver_max(snap, tmp)
        p.b2_len = len(asm(b2_code(0x6000, snap, 0x8000, 0x5000, 0x5100, 0x6000, 100, 0, 0x7000, 0),
                           tmp, 'b2'))

    # T: just below SP if there is RAM there
    sp = snap.sp or TOP
    n = t_len(snap, True)
    if SCREEN + n <= sp <= top:
        p.t0, p.t_where = sp - n, 'below SP'
    elif sp > top and sp - n - (0x8000 if pb == 5 else 0x4000) >= SCREEN:
        n = t_len(snap, False)                  # the same bytes of bank 5 or 2, at their own address
        p.t0 = sp - n - (0x8000 if pb == 5 else 0x4000)
        p.t_where = f'below SP, in bank {pb} at its own address'
    else:
        # the screen, where n bytes of anything would show least: every bit changed, at worst
        n = t_len(snap, False)
        worst = [damage(ram, a, ram[a - SCREEN] ^ 0xff) for a in range(SCREEN, 0x5b00)]
        p.t0 = SCREEN + min(range(0x1b00 - n + 1), key=lambda k: sum(worst[k:k + n]))
        p.t_where = f'in the screen, as SP {snap.sp:04x} has no RAM below it'
    p.t_n = t_len(snap, p.t0 + n == sp)
    T = (p.t0, p.t0 + p.t_n)
    if T[0] <= snap.pc < T[1]:
        raise RuntimeError('the snapshot\'s PC is in the bytes below its SP')

    dres = DRES0
    for _ in range(4):
        nx = dres + p.drv_max + XSTACK
        # X: the uncontended window of that size whose bytes pack best, clear of T
        cands = [a for a in list(range(0x8000, xtop - nx + 1, 32)) + [xtop - nx]
                 if not (a < T[1] and T[0] < a + nx)]
        cands.sort(key=lambda a: deflate(ram[a - SCREEN:a - SCREEN + nx]))
        x0 = min(cands[:4], key=lambda a: len(zx0(bytes(ram[a - SCREEN:a - SCREEN + nx]))[0]))
        x1 = x0 + nx
        xz = zx0(bytes(ram[x0 - SCREEN:x1 - SCREEN]))[0]
        X = (x0, x1)

        # R, with W before it: a run of one value, else the screen
        nr = DW + p.b2_len
        found = None

        def bound(r0):
            return max([SCREEN] + [hi for lo, hi in (X, T) if hi <= r0])
        for a, b, v in runs(ram[:top - SCREEN], nr, [X, T])[:16]:
            fw = fit_w(ram, b - nr, len(xz), bound(b - nr))
            if fw:
                found = (0, b - nr, v, fw, 'in a run of %d bytes of %d' % (b - a, v))
                break
        avoid = [X, T]
        while not found:
            spot = best_screen_spot(ram, nr, avoid)
            if spot is None:
                raise RuntimeError("no room for the finishing code and X's bytes")
            d, r0, v = spot
            fw = fit_w(ram, r0, len(xz), bound(r0))
            if fw:
                found = (d, r0, v, fw, 'in the screen' + (', where the fill changes no pixel' if d == 0
                                                          else ''))
            avoid.append((r0, r0 + nr))
        p.damage, r0, p.fill, (w0, wz, dw), p.r_where = found
        nr = dw + p.b2_len                      # R as long as W's tail turned out to need
        if p.damage:
            p.damage = sum(damage(ram, a, p.fill) for a in range(r0, r0 + nr))
        p.x0, p.x1, p.dres, p.xz, p.r0, p.nr, p.w0, p.wz = x0, x1, dres, xz, r0, nr, w0, wz
        p.wz_at, p.b2_at = r0 + dw - len(wz), r0 + dw

        # the image to load: W holds X's bytes and its own, packed; R the finishing code; T its end
        tc, m1 = t_code(snap, p.t0)
        if p.t_where.startswith('in the screen'):
            p.t_damage = sum(damage(ram, p.t0 + k, v) for k, v in enumerate(tc))
        b2_at = p.b2_at
        after = 1 + 2 * (nr - 1) + m1           # M1s after LD R,A: JP T, the LDIR's, T's own
        rv = snap.r['r'] & 0x80 | (snap.r['r'] - after) & 0x7f
        with tempfile.TemporaryDirectory() as tmp:
            b2 = asm(b2_code(b2_at, snap, x0, w0, p.wz_at, r0, nr, p.fill, p.t0, rv), tmp, 'b2')
        assert len(b2) == p.b2_len and len(tc) == p.t_n
        L = bytearray(ram)

        def img(a, data):
            L[a - SCREEN:a - SCREEN + len(data)] = data
        img(w0, bytes(p.wz_at - w0))
        img(w0, xz)
        img(p.wz_at, wz)
        img(b2_at, b2)
        img(p.t0, tc)
        p.L = L

        lo, hi = bytes(L[:x0 - SCREEN]), bytes(L[x1 - SCREEN:top - SCREEN])
        with cf.ThreadPoolExecutor(2) as ex:
            fl = ex.submit(zx0, lo, quick)
            fh = ex.submit(zx0, hi, quick) if hi else None
            lo_z, dlo = fl.result()
            hi_z = fh.result()[0] if fh else b''
        if dlo <= dres:
            break
        dres = dlo
        log(f'the low block needs {dlo} bytes past its end: planning again')
    else:
        raise RuntimeError('the plan did not settle')
    p.lo, p.hi = lo, hi

    # the view's blocks: packed or not, whichever loads and unpacks sooner
    end = x0 + dres
    opts = [('as is', [(SCREEN, lo)] + ([(x1, hi)] if hi else []), [], 0)]
    if len(lo_z) + len(hi_z) <= end - SCREEN:       # one block: [hi_z | lo_z], ending at x0 + DRES
        a = end - len(lo_z) - len(hi_z)
        opts.append(('both packed, one block', [(a, hi_z + lo_z)],
                     ([('unpack', a, x1)] if hi else []) + [('unpack', a + len(hi_z), SCREEN)],
                     unpack_t(len(lo), len(lo_z)) + unpack_t(len(hi), len(hi_z))))
    if hi:
        opts.append(('low packed, high as is', [(end - len(lo_z), lo_z), (x1, hi)],
                     [('unpack', end - len(lo_z), SCREEN)], unpack_t(len(lo), len(lo_z))))
        # the high block packed in place at the top: its last k bytes (ZX0's delta) can't be
        # unpacked there, so they come in the low block and are copied up after
        hz, k = pack_top(hi, quick)
        up = [('unpack', top - len(hz), x1)]
        a = end - len(lo_z) - k
        if a >= SCREEN:
            opts.append(('both packed, two blocks', [(a, hi[len(hi) - k:] + lo_z), (top - len(hz), hz)],
                         up + ([('copy', a, top - k, k)] if k else []) + [('unpack', a + k, SCREEN)],
                         unpack_t(len(lo), len(lo_z)) + unpack_t(len(hi), len(hz))))
        if k <= dres:
            opts.append(('high packed, low as is', [(SCREEN, lo + hi[len(hi) - k:]), (top - len(hz), hz)],
                         up + ([('copy', x0, top - k, k)] if k else []), unpack_t(len(hi), len(hz))))

    def cost(o):
        return sum(block_t(d) for _, d in o[1]) + GAP_MS * 3500 * (len(o[1]) - 1) + o[3]
    p.options = [(o[0], cost(o) / 3.5e6) for o in opts]
    p.mode, view_blocks, view_steps, _ = min(opts, key=cost)

    # a 128K's other banks first, each paged in at $C000: packed ones staged below X, as many to a
    # block as fit, and unpacked from there; the rest straight to $C000
    p.blocks, p.ops, p.pauses, p.banks_out = [], [], [], []
    if m128:
        extra = [b for b in (0, 1, 3, 4, 6, 7) if b != pb]
        with cf.ThreadPoolExecutor(len(extra)) as ex:
            packed = dict(zip(extra, ex.map(lambda b: zx0(snap.banks[b], quick)[0], extra)))
        group, size = [], 0

        def flush():
            if group:
                blob = b''.join(packed[b] for b in group)
                p.blocks.append((SCREEN, blob))
                p.ops.append(('load', SCREEN, len(blob)))
                at, ms = SCREEN, 0
                for b in group:
                    p.ops += [('page', 0x10 | b), ('unpack', at, 0xc000)]
                    at += len(packed[b])
                    ms += unpack_t(BANK, len(packed[b])) / 3500
                p.pauses.append(GAP_MS + int(ms * 1.2))
                group.clear()
        for b in extra:
            z = packed[b]
            if block_t(z) + unpack_t(BANK, len(z)) < block_t(snap.banks[b]):
                if size + len(z) > x0 - SCREEN:
                    flush()
                    size = 0
                group.append(b)
                size += len(z)
                p.banks_out.append(f'{b}: {len(z)} packed')
            else:
                p.ops += [('page', 0x10 | b), ('load', 0xc000, BANK)]
                p.blocks.append((0xc000, snap.banks[b]))
                p.pauses.append(GAP_MS)
                p.banks_out.append(f'{b}: as is')
        flush()
        p.ops.append(('page', 0x10 | (pb if pb not in (2, 5) else 0)))
    p.ops += [('load', a, len(d)) for a, d in view_blocks] + view_steps
    p.blocks += view_blocks
    p.pauses += [GAP_MS] * len(view_blocks)
    if m128:
        # the snapshot's paging: $1FFD's ROM bit (a 128K's ROM 1 is a +3's ROM 3), then $7FFD
        rom = snap.p1ffd & 4 if snap.p1ffd is not None else (snap.p7ffd >> 2 & 4)
        p.ops += [('page1ffd', rom), ('page', snap.p7ffd)]
    if snap.ay:
        p.ops.append(('ay', snap.ay[0], snap.ay[1]))
    return p


def pack_top(hi, quick):
    """hi packed to unpack in place, all but its last k bytes: (packed, k)."""
    k = 0
    while True:
        z, d = zx0(hi[:len(hi) - k], quick)
        if d <= k:
            return z, k
        k = d


def build(p):
    """The loader for a plan: p.stub, the REM line's code."""
    with tempfile.TemporaryDirectory() as tmp:
        patched_digload(tmp)
        xcode = p.x0 + p.dres
        drv = asm(x_code(xcode, p.x1, p.ops, p.b2_at), tmp, 'x')
        assert len(drv) <= p.drv_max
        packed, _ = zx0(drv)
        use_zx0 = len(packed) + 68 + 4 < len(drv)
        (Path(tmp) / 'xcode.bin').write_bytes(packed if use_zx0 else drv)
        p.stub = asm(stub_code(xcode, use_zx0, p.snap.banks is not None), tmp, 'stub')
    p.drv_len, p.drv_packed = len(drv), len(packed) if use_zx0 else None
    return p


def make(snap, quick=False, log=print):
    """Plan and build: the Plan, with its stub and blocks."""
    return build(plan(snap, quick, log))


def tape_of(p, name, layout='fast'):
    lay = make_show.LAYOUTS[layout]
    tape = digtape.Tape(lay.rom)
    tape.rom_basic(name[:10], make_example.BASIC, autostart=2, pause_ms=lay.basic, rem_code={1: p.stub},
                   header_pause_ms=lay.header)
    for k, ((_, d), ms) in enumerate(zip(p.blocks, p.pauses)):
        tape.dig(d, PROFILE, lay.end if k == len(p.blocks) - 1 else ms)
    return tape


def report(p, tape):
    s = p.snap
    secs = sum(make_show.tape_pulses(tape)) / 3_500_000
    rom = tape.map()[0]['start']
    lines = [
        f'snapshot: {"128K" if s.banks else "48K"}{" of a Pentagon" if s.pentagon else ""}, PC {s.pc:04x}, SP {s.sp:04x}, IM {s.im}, '
        f'interrupts {"on" if s.iff1 else "off"}'
        + (f', $7FFD {s.p7ffd:02x}' if s.banks else '') + (f', $1FFD {s.p1ffd:02x}' if s.p1ffd is not None else '')
        + (', AY' if s.ay else ''),
        f'loader X: {p.x0:04x}-{p.x1 - 1:04x} ({p.x1 - p.x0} bytes; its own bytes pack to {len(p.xz)})',
        f'  code {p.drv_len} bytes, ' + (f'{p.drv_packed} packed in the REM line' if p.drv_packed
                                         else 'as is in the REM line') + f' ({len(p.stub)} with the stub)',
        f'W: {p.w0:04x}-{p.r0 - 1:04x} ({p.r0 - p.w0} bytes, packed to {len(p.wz)}, X\'s bytes with them)',
        f'R: {p.r0:04x}-{p.r0 + p.nr - 1:04x} ({p.nr} bytes), {p.r_where}; filled with {p.fill}',
        f'T: {p.t0:04x}-{p.t0 + p.t_n - 1:04x} ({p.t_n} bytes, {p.t_where}): left behind',
        f'blocks: ' + ', '.join(f'{len(d)} bytes at {a:04x}' for a, d in p.blocks),
        f'  the 48K the Z80 sees: {p.mode}',
        '  (estimates: ' + ', '.join(f'{m} {t:.1f} s' for m, t in p.options) + ')',
    ] + ([f'  banks first: ' + ', '.join(p.banks_out)] if p.banks_out else []) + [
        f'tape: {secs:.1f} s (ROM stage {rom:.1f} s)',
    ]
    if s.iff1 != s.iff2:
        lines.append('note: IFF2 differs from IFF1 in the snapshot; it starts with both '
                     + ('on' if s.iff1 else 'off'))
    if s.pentagon:
        lines.append("note: a Pentagon's snapshot: a game that counts on its timing may run differently "
                     'on a 128K, +2, +2A or +3')
    if p.damage:
        lines.append(f'note: the fill of R changes {p.damage:.0f} weighted pixels of the screen')
    if getattr(p, 't_damage', 0):
        lines.append(f'note: T changes {p.t_damage:.0f} weighted pixels of the screen')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('snapshot', help='.sna or .z80: 48K, 128K, +2, +2A, +3 or Pentagon 128')
    ap.add_argument('-o', '--out', required=True, help='the tape: .tzx, .pzx or .wav')
    ap.add_argument('--rom', choices=list(make_show.LAYOUTS), default='fast',
                    help="the ROM stage: 'fast' (the default: F10 timing, short pauses) or 'standard'")
    ap.add_argument('--name', help='the program name on the tape (default: from the file name)')
    ap.add_argument('--rate', type=int, default=44100, help='for a .wav (default %(default)s)')
    ap.add_argument('--quick', action='store_true', help="ZX0's quick mode: a little bigger, much sooner")
    ap.add_argument('--target', choices=('auto', '48k', '128k'), default='auto',
                    help="the tape's machine: auto (the default) makes a 128K snapshot's tape for a 128K, "
                         "unless its paging is locked as a 48K's; 48k takes the 48K the Z80 sees")
    a = ap.parse_args()
    try:
        snap = for_target(load(a.snapshot), a.target)
        p = make(snap, a.quick)
    except (ValueError, RuntimeError) as e:
        sys.exit(f'{a.snapshot}: {e}')
    name = a.name or Path(a.snapshot).stem
    tape = tape_of(p, name, a.rom)
    out = Path(a.out)
    ext = out.suffix.lower()
    if ext == '.tzx':
        tape.write_tzx(out)
    elif ext == '.pzx':
        tape.write_pzx(out)
    elif ext == '.wav':
        tape.write_wav(out, a.rate)
    else:
        sys.exit('the output must be .tzx, .pzx or .wav')
    print(f'{out}:')
    print(report(p, tape))


if __name__ == '__main__':
    main()
