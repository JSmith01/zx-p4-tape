#!/usr/bin/env python3
"""Generate the Z80 loader for the digital max-speed format (experiment).

    python3 dig/gen_loader.py [--profile A1] [-o dig/digload.asm]

The data are read by chains of samples, not a counting loop. One sample is

    add a,n         ;  7 T  n: 1 where the symbol goes up by one, else 0
    in f,(c)        ; 12 T  BC = $FFFE: no key row, so the parity is the EAR level
    ret pe          ;  5 T  (ret po in a chain whose half is high); 11 T taken

so time is the position in straight-line code, 24 T a sample. The stack
holds the list of the next heads: the ret that sees the edge also enters
the next head. A byte is four halves, so there are four heads, one for each
pair of bits, and they always meet the same levels. Head 0 stores the byte,
head 1 adds it to the check, head 2 counts bytes. Two sets of heads serve
the two polarities a tape can arrive in.

The heads do their work in a fixed time and jump to one of two tails, one
for each level: jp (ix) for a high half, jp (iy) for a low one. A tail is
the samples, the same for every head, so the loader holds two chains of
samples, not sixteen. The first sample of a tail shifts A left by two bits
(add a,a twice, in place of its add a,n) and the samples add 1 where the
symbol goes up: A becomes 4 A + k, which builds the byte a pair at a time.

Every path from one IN to the next is a multiple of 8 T, so on a 48K and a
128K the ULA's I/O contention keeps the samples where they are (see
docs/experiments/digital-max-speed.md). The generator computes every path
and asserts it; tests/test_dig.py checks the result on the Z80 core.

The comparator's offset makes high halves longer and low halves shorter by
the same amount. The loader measures it on 256 pilot halves (128 left a
contended machine a step out in about 1 load in 6) and starts each tail
with a slide of NOPs: IX and IY point a few bytes into them, which delays
one level's samples by 8 T and brings the other's 8 T early. The sync_b
half is timed by the same tails, entered after a delay that puts its
edge well inside them.

Entry:  IX = destination, DE = length (1-65533)
Exit:   carry, A = 0: loaded and the check is right
        no carry, A = 1 no pilot in 16,384 halves (3 s of silence, 10 s of ROM pilot)
                      2 bad length
                      3 BREAK (SPACE) pressed while looking for the pilot
                      4 the data stopped: a half too long for a symbol
                      5 more data than the length: an edge where the end should be
                      6 the check is wrong
Interrupts are off during the load and on afterwards. It uses every
register but IY and HL', and keeps SP. All of it must run in $8000-$BFFF.
"""

import argparse
import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import digformat                                        # noqa: E402

CLOCK_48, CLOCK_128 = 3_500_000, 3_546_900
CLOCK_MID = (CLOCK_48 + CLOCK_128) / 2
SLOT = 24                         # T a sample
RET_TAKEN = 11
LEAD = 7 + 12                     # add a,n and in f,(c) before the IN's end
JUMP = 8                          # jp (ix) / jp (iy)
SHIFT = 8                         # add a,a twice: the first sample's add
MEAS_PAIRS = 128                  # 64 left the 48K and 128K a step out in 1 load in 6
LOCK = 32                         # pilot halves in a row before measuring
BUDGET = 16384                    # halves to look for a pilot in
VMAX = 5

# The counting loop for the pilot is 40 T a count. Its windows, in counts,
# for a half measured as the code below measures it (overhead included):
# pilot halves of 720-756 T give 11-15, sync_a of 360 T gives 2-4.
PILOT_MIN, PILOT_MAX = 8, 18
SYNC_MIN, SYNC_MAX = 1, 6

# The sync: the T from the IN that sees the end of sync_a (in `half`) to the
# end of the tail's first IN, less the delay loop and the slide and pad.
# 24 back to .s, 48 of checks, 33 of set-up, 28 for the count and the
# polarity, 25 to the tail (the high path; the low one is 5 T longer), 20 for
# the tail's shift and IN; the loop is 16 T a count less 5.
SYNC_FIXED = 24 + 48 + 33 + 28 + 25 + 20 - 5
HALF_LAG = 46                     # `half` sees an edge up to 40 T late, 46 contended
SYNC_EARLY = 64                   # the tail's first IN at least this before sync_b ends
SYNC_LATE = 48                    # and its fall at least this after


# ---- pads: instructions that waste exactly n T with no effect on the
# registers in use (flags are dead wherever a pad goes; R is not used)
PAD_UNITS = [('nop', 4, 1), ('cp 0', 7, 2), ('ld r,a', 9, 2), ('jp $+3', 10, 3), ('jr $+2', 12, 2)]


def _pad_table(limit=400):
    best = {0: (0, [])}
    for t in range(1, limit + 1):
        for ins, c, b in PAD_UNITS:
            if t - c in best:
                cand = (best[t - c][0] + b, best[t - c][1] + [(ins, c)])
                if t not in best or (cand[0], len(cand[1])) < (best[t][0], len(best[t][1])):
                    best[t] = cand
    return best


_PADS = _pad_table()


def pads(n):
    """[(asm, T)] wasting exactly n T in the fewest bytes."""
    if n not in _PADS:
        raise ValueError(f'no pad of {n} T')
    return _PADS[n][1]


def can_pad(n):
    return n in _PADS


@dataclass
class Head:
    name: str
    pos: int                      # 0-3: which pair of bits
    high: bool                    # the level of the half its tail times
    paths: list                   # [(label or None, [(asm, T)], T spent before the label)]
    store: bool = False

    def times(self):
        return [pre + sum(t for _, t in body) for _, body, pre in self.paths]


def vcalc():
    """Z80 for v = round(5 S / (2 MEAS_PAIRS)), S in HL, v to A: a count is
    40 T, so the high halves are 40 S / (2 MEAS_PAIRS) T longer than the low
    ones, which is 8v T of offset each way."""
    head = ('; ---- v = round(5 * S / %d): high halves are 8v T longer than they should be\n'
            '    ld d,h\n    ld e,l\n    add hl,hl\n    add hl,hl\n    add hl,de\n' % (2 * MEAS_PAIRS))
    if MEAS_PAIRS == 64:
        return head + '    ld de,64\n    add hl,de\n    ld a,l\n    rla\n    ld a,h\n    rla\n'
    if MEAS_PAIRS == 128:
        return head + '    ld de,128\n    add hl,de\n    ld a,h\n'
    raise ValueError('MEAS_PAIRS must be 64 or 128')


class Generator:
    def __init__(self, prof=digformat.DEFAULT, clock_ref=CLOCK_MID, V=None):
        self.p = digformat.profile(prof)
        self.scale = clock_ref / digformat.CLOCK
        self.clock_ref = clock_ref
        h, D = self.p.h * self.scale, self.p.D * self.scale
        self.hm, self.Dm = h, D
        # theta_k: the last sample that still decides k-1. A sample at
        # theta_k sees an edge that came up to 24 T before it (the lag of the
        # previous detection), so the boundary in true lengths runs from
        # theta_k to theta_k + 24: centre it on the midpoint between symbols.
        self.theta = [self.round8(h + (k - 0.5) * D - SLOT / 2) for k in (1, 2, 3)]
        self.fall_at = h + 3.5 * D + SLOT / 2      # longer than this: not a symbol
        self.V, self.first, self.W, self.Pt = self.choose(V)
        self.late = self.first > self.hm - 4

    @staticmethod
    def round8(x):
        return int(8 * round(x / 8))

    # ---- the heads
    def heads(self, s):
        """The heads of set s ('A': position 0 high)."""
        hi0 = s == 'A'
        zero = [("ex af,af'", 4), ('xor a', 4)]      # the byte to A' for the check, A = 0
        store = [('inc hl', 6), ('ld (hl),a', 7)]
        one = lambda body: [(None, body, 0)]         # noqa: E731
        L = f'c2_{s}'
        return [
            # start is followed by lista, lista by listb, listb by list
            Head(f'hentry_{s}', 0, hi0, one([(f'ld sp,lista_{s}', 10), ('xor a', 4)])),
            Head(f'hs1_{s}', 0, hi0, one(zero)),
            Head(f'hs2_{s}', 0, hi0, one([('ld hl,(destm1)', 16)] + zero)),
            Head(f'h_{s}', 0, hi0, one(store + [(f'ld sp,list_{s}', 10)] + zero), store=True),
            Head(f'hf_{s}', 0, hi0, one(store + zero), store=True),
            Head(f'c1_{s}', 1, not hi0, one([("ex af,af'", 4), ('exx', 4), ('add a,e', 4), ('ld e,a', 4),
                                              ('add a,d', 4), ('ld d,a', 4), ('exx', 4), ("ex af,af'", 4)])),
            # 32 T on the last byte, 27 on every 256th, 16 on the others
            Head(L, 2, hi0, [(None, [('dec e', 4), (f'jr nz,{L}_n', 7), ('dec d', 4), (f'jr nz,{L}_p', 7),
                                     (f'ld sp,fin_{s}', 10)], 0),
                             (f'{L}_n', [], 16), (f'{L}_p', [], 27)]),
            Head(f'c3_{s}', 3, not hi0, one([])),
        ]

    def all_heads(self):
        return [hd for s in 'AB' for hd in self.heads(s)]

    def fits(self, V, first):
        """(W, Pt) for slide V and first sample `first`, or None: every head
        path padded to W T, then the jump, the slide, Pt T of pad, the shift
        and the first IN."""
        B = first - (RET_TAKEN + JUMP + SHIFT + 12) - 8 * V
        times = [t for hd in self.heads('A') for t in hd.times()]
        for W in range(max(times), B + 1):
            if can_pad(B - W) and all(can_pad(W - t) for t in times):
                return W, B - W
        return None

    def choose(self, V=None):
        """The widest slide (V up to 5) whose first sample is no later than
        h - 4, so that an edge of symbol 0 is seen within 24 T and the next
        half's decision has no extra lag; failing that, the earliest late one."""
        t1 = self.theta[0]
        grid = [t1 - SLOT * m for m in range(8) if t1 - SLOT * m > 0]
        on_time = [t for t in grid if t <= self.hm - 4]
        late = sorted(t for t in grid if t > self.hm - 4)
        Vs = [V] if V is not None else list(range(VMAX, 0, -1))
        for v in Vs:
            for first in on_time:
                got = self.fits(v, first)
                if got:
                    return (v, first) + got
        for first in late:
            for v in Vs:
                got = self.fits(v, first)
                if got:
                    return (v, first) + got
        raise ValueError(f'{self.p.name}: no slide fits')

    def samples(self, first=None):
        """[(time, c)]: from `first` to theta_1 with c = 0, then each region
        backwards from its theta in 24 T steps, then c = 3 to the fall."""
        first = self.first if first is None else first
        th = self.theta
        out = [(t, 0) for t in range(first, th[0] + 1, SLOT)]
        assert out[-1][0] == th[0], 'theta_1 is not on the first sample grid'
        for k in (1, 2):
            reg = []
            t = th[k]
            while t >= th[k - 1] + SLOT:
                reg.append((t, k))
                t -= SLOT
            out += reversed(reg)
        t = th[2] + SLOT
        while True:
            out.append((t, 3))
            if t >= self.fall_at:
                break
            t += SLOT
        return out

    # ---- emitting
    def emit_head(self, a, hd):
        jump = 'jp (ix)' if hd.high else 'jp (iy)'
        a.append(f'{hd.name}:')
        for label, body, pre in hd.paths:
            if label:
                a.append(f'{label}:')
            t = RET_TAKEN + pre
            for ins, c in body:
                if ins.startswith('ld (hl)'):
                    # The ULA's contention cycle of the detecting IN starts 3 T
                    # before its end (time 0); a store 8k T after it meets the
                    # same phase, which the IN has locked to a phase with no delay.
                    assert (t + 4 + 3) % 8 == 0, f'{hd.name}: store at {t + 4}'
                a.append(f'    {ins}')
                t += c
            for ins, _ in pads(RET_TAKEN + self.W - t):
                a.append(f'    {ins}')
            a.append(f'    {jump}')

    def emit_tail(self, a, high):
        V = self.V
        smp = self.samples()
        ret = 'ret po' if high else 'ret pe'
        a.append(f'tail_{"hi" if high else "lo"}:')
        a += ['    nop'] * (4 * V)
        # time at the slide's end with the nominal slide, from the detecting IN
        t = RET_TAKEN + self.W + JUMP + 8 * V
        for ins, _ in pads(self.Pt):
            a.append(f'    {ins}')
        t += self.Pt
        a += ['    add a,a', '    add a,a', '    in f,(c)', f'    {ret}']
        assert t + SHIFT + 12 == smp[0][0], (t, smp[0])
        prev = smp[0][0] + 5
        for i, (ts, c) in enumerate(smp[1:], 1):
            for ins, _ in pads(ts - LEAD - prev):
                a.append(f'    {ins}')
            n = 1 if c != smp[i - 1][1] else 0
            a += [f'    add a,{n}', '    in f,(c)', f'    {ret}']
            prev = ts + 5
        a.append('    jp fall')
        for ts, _ in smp:
            assert ts % 8 == 0

    def sync_delay(self):
        """Counts of the delay loop before sync_b is timed: the tail's first
        IN at least SYNC_EARLY T before the earliest end of sync_b, and its
        last at least SYNC_LATE T after the latest."""
        sb = self.p.sync_b * self.scale
        base = SYNC_FIXED + 8 * self.V + self.Pt
        n = int((sb - SYNC_EARLY - HALF_LAG - base) // 16)
        assert n >= 1, f'{self.p.name}: no room for the sync delay'
        smp = self.samples()
        last = base + 16 * n + smp[-1][0] - smp[0][0]
        assert last >= sb + SYNC_LATE, f'{self.p.name}: the sync window ends {last - sb:.0f} T after sync_b'
        return n

    def generate(self):
        p, V = self.p, self.V
        a = []
        o = a.append
        o(f'; Digital max-speed loader, profile {p.name}: halves {", ".join(f"{x:g}" for x in p.halves)} T')
        o(f'; Generated by dig/gen_loader.py; do not edit. Thresholds for a {self.clock_ref / 1e6:.4f} MHz clock.')
        o(f'; theta (last sample of each symbol): {self.theta}; offset correction +-{8 * V} T in 8 T steps.')
        o(f'; Heads of {self.W} T, the first sample at {self.first} T.')
        o('')
        o('    MODULE dig')
        o('')
        o('code_start:')
        o(TEMPLATE_HEAD.format(PMIN=PILOT_MIN, PMAX=PILOT_MAX, SMIN=SYNC_MIN, SMAX=SYNC_MAX,
                               LOCK=LOCK, MEAS=2 * MEAS_PAIRS, V=V, VCALC=vcalc(),
                               DELAY=self.sync_delay()))
        for s in 'AB':
            o(f'; ---- set {s}: position 0 is {"high" if s == "A" else "low"}')
            for hd in self.heads(s):
                self.emit_head(a, hd)
        o('; ---- the tails: the slide, then the samples')
        self.emit_tail(a, True)
        self.emit_tail(a, False)
        o(TEMPLATE_TAIL)
        o('; ---- the lists of heads: the sync starts at start_A or start_B')
        o('starts:')
        o('start_A: dw hentry_A')
        o('start_B: dw hentry_B')
        for s in 'AB':
            o(f'lista_{s}: dw c1_{s},c2_{s},c3_{s},hs1_{s}')
            o(f'listb_{s}: dw c1_{s},c2_{s},c3_{s},hs2_{s}')
            o(f'list_{s}: dw c1_{s},c2_{s},c3_{s},h_{s}')
            o(f'fin_{s}: dw c3_{s},hf_{s},err_long')
        o('code_end:')
        o('    ENDMODULE')
        return '\n'.join(a) + '\n'

    def meta(self):
        """What the tests and the sweep need to know about the chains: each
        head with the samples of the tail it runs into."""
        smp = self.samples()
        return {
            'profile': self.p.name, 'V': self.V, 'theta': self.theta, 'fall_at': self.fall_at,
            'chains': {hd.name: {'pos': hd.pos, 'high': hd.high, 'samples': smp, 'work': self.W,
                                 'late': self.late}
                       for hd in self.all_heads()},
        }


TEMPLATE_HEAD = r'''
; ---- entry
load:
    di
    ld (savesp),sp
    ld (saveiy),iy
    ld a,d
    or e
    jr z,.bad
    ld hl,65533
    or a
    sbc hl,de
    jr nc,.len_ok
.bad:
    ld a,2
    jp fail
.len_ok:
    dec ix
    ld (destm1),ix              ; the store goes up first
    ex de,hl
    inc hl
    inc hl                      ; the check's two bytes come first
    ld a,l
    ld (count),a                ; E: low byte (0: 256), D: pages
    dec hl
    inc h
    ld a,h
    ld (count+1),a
    ld hl,BUDGET
    ld (budget),hl
    ld bc,$fffe                 ; no key row: the parity of the port is EAR

; ---- find LOCK pilot halves in a row
search:
    ld a,{LOCK}
    ld (runs),a
.half:
    ld a,$7f
    in a,($fe)
    rra
    ld a,3
    jp nc,fail                  ; BREAK
    call spend
    ld bc,$fffe
    call half
    ld a,d
    cp {PMIN}
    jr c,search
    cp {PMAX}+1
    jr nc,search
    ld hl,runs
    dec (hl)
    jr nz,.half

; ---- measure: sum of high counts minus low counts over {MEAS} halves.
; Both kinds take the same T-states from one edge to the next count.
    ld hl,0
    ld a,{MEAS} & 255
    ld (runs),a
.m:
    call half
    ld e,d
    ld d,0
    jp nc,.mlo
    add hl,de
    jr .mchk
.mlo:
    or a
    sbc hl,de
    nop
.mchk:
    ld a,e
    cp {PMIN}
    jp c,search
    cp {PMAX}+1
    jp nc,search
    ld a,(runs)
    dec a
    ld (runs),a
    jp nz,.m

{VCALC}    bit 7,a
    jr nz,.neg
    cp {V}+1
    jr c,.vok
    ld a,{V}
    jr .vok
.neg:
    cp -{V}
    jr nc,.vok
    ld a,-{V}
.vok:
    ld (vcorr),a
    add a,a                     ; 2v: bytes of slide to skip less (high) or more (low)
    ld e,a
    ld b,0
    ld a,{V}*2
    sub e
    ld c,a
    ld ix,tail_hi
    add ix,bc
    ld a,{V}*2
    add a,e
    ld c,a
    ld iy,tail_lo
    add iy,bc

; ---- wait for sync_a, a half of about half a pilot half
    ld bc,$fffe
    call half                   ; the rest of the half we are in
.s:
    call spend
    call half
    rl e                        ; E bit 0: that half was high
    ld a,d
    cp SYNC_MIN
    jp c,search
    cp SYNC_MAX+1
    jr c,.sync
    cp PILOT_MIN
    jp c,search
    cp PILOT_MAX+1
    jp nc,search
    jr .s
.sync:
    xor a
    ex af,af'                   ; A' = 0: nothing to add for the first byte
    exx
    ld de,0                     ; the check's two sums
    exx
    ld a,{DELAY}
.delay:
    dec a
    jr nz,.delay                ; sync_b's end well inside the tail
    bit 0,e
    ld de,(count)
    jr z,.sync_lo
    ld sp,start_A               ; sync_a high: position 0 is high
    jp (iy)                     ; and sync_b is low
.sync_lo:
    ld sp,start_B
    jp (ix)

; ---- one more half against the budget: none left, fail with 1
spend:
    ld hl,(budget)
    dec hl
    ld (budget),hl
    ld a,h
    or l
    ret nz
    ld a,1
    jp fail

; ---- count until the level changes, 40 T a count.
; D = count (0: no edge in 256 counts), carry: the half was high.
half:
    ld d,0
    in f,(c)
    jp po,.lo
.hi:
    inc d
    jp z,.out
    nop
    in f,(c)
    jp pe,.hi
    scf
    ret
.lo:
    inc d
    jp z,.out
    nop
    in f,(c)
    jp po,.lo
    or a
    ret
.out:
    ld d,0
    ret
'''

TEMPLATE_TAIL = r'''
; ---- a tail fell off its end: no edge in time for any symbol
fall:
    ld hl,-(starts+4) & $ffff   ; still timing sync_b: look for the pilot again
    add hl,sp
    jr nc,.sync
    pop hl                      ; hf's tail is followed by err_long: the end
    ld de,-err_long & $ffff
    add hl,de
    ld a,h
    or l
    ld a,4                      ; the data stopped
    jr nz,fail
; ---- the end: no edge where the terminator is, so the length is right
    ex af,af'                   ; the last byte still has to go into the check
    exx
    add a,e
    ld e,a
    add a,d
    or e                        ; s2 + s1 and s1 both zero?
    exx
    ld a,6
    jr nz,fail
    xor a
    scf
    jr exit
.sync:
    ld sp,(savesp)
    jp search
err_long:
    ld a,5
fail:
    or a
exit:
    ld sp,(savesp)
    ld iy,(saveiy)
    ei
    ret

savesp: dw 0
saveiy: dw 0
budget: dw 0
count: dw 0
destm1: dw 0
runs: db 0
vcorr: db 0
'''


def build_asm(prof=digformat.DEFAULT, **kw):
    g = Generator(prof, **kw)
    text = g.generate()
    text = text.replace('SYNC_MIN', str(SYNC_MIN)).replace('SYNC_MAX', str(SYNC_MAX))
    text = text.replace('PILOT_MIN', str(PILOT_MIN)).replace('PILOT_MAX', str(PILOT_MAX))
    text = text.replace('BUDGET', str(BUDGET))
    return text, g.meta()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--profile', default=digformat.DEFAULT)
    ap.add_argument('-o', '--output', default=None)
    args = ap.parse_args(argv)
    text, meta = build_asm(args.profile)
    if args.output:
        with open(args.output, 'w') as f:
            f.write(text)
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
