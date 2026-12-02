#!/usr/bin/env python3
"""Generate the Z80 loader for the digital max-speed format (experiment).

    python3 dig/gen_loader.py [--profile A1] [-o dig/digload.asm]

The data are read by chains of samples, not a counting loop. One sample is

    add a,n         ;  7 T  n: what passing this point adds to the byte
    in f,(c)        ; 12 T  BC = $FFFE: no key row, so the parity is the EAR level
    ret pe          ;  5 T  (ret po in a chain whose half is high); 11 T taken

so time is the position in straight-line code, 24 T a sample. The stack
holds the list of the next chains: the ret that sees the edge also enters
the next chain. A byte is four halves, so there are four chains, one for
each pair of bits, and they always meet the same levels. Chain 0's head
stores the byte, chain 1's adds it to the check, chain 2's counts bytes.
Two sets of chains serve the two polarities a tape can arrive in.

Every path from one IN to the next is a multiple of 8 T, so on a 48K and a
128K the ULA's I/O contention keeps the samples where they are (see
docs/experiments/digital-max-speed.md). The generator computes every path
and asserts it; tests/test_dig.py checks the result on the Z80 core.

The comparator's offset makes high halves longer and low halves shorter by
the same amount. The loader measures it on 256 pilot halves (128 left a
contended machine a step out in about 1 load in 6) and enters each
chain through a slide of NOPs: a few bytes in delays one polarity's
samples by 8 T, the other's comes early by 8 T. The lists of chain
addresses are patched once, before the sync.

Entry:  IX = destination, DE = length (1-65533)
Exit:   carry, A = 0: loaded and the check is right
        no carry, A = 1 no pilot in 16,384 halves (3 s of silence, 10 s of ROM pilot)
                      2 bad length
                      3 BREAK (SPACE) pressed while looking for the pilot
                      4 the data stopped: a half too long for a symbol
                      5 more data than the length: an edge where the end should be
                      6 the check is wrong
Interrupts are off during the load and on afterwards. It uses every
register but IY and HL'. All of it must run in $8000-$BFFF.
"""

import argparse
import os
import sys
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import digformat                                        # noqa: E402

CLOCK_48, CLOCK_128 = 3_500_000, 3_546_900
CLOCK_MID = (CLOCK_48 + CLOCK_128) / 2
SLOT = 24                         # T a sample
RET_TAKEN = 11
LEAD = 7 + 12                     # add a,n and in f,(c) before the IN's end
MEAS_PAIRS = 128                  # 64 left the 48K and 128K a step out in 1 load in 6
LOCK = 32                         # pilot halves in a row before measuring
COUNT_T = 42                      # chain 2's byte count, on every path
BUDGET = 16384                    # halves to look for a pilot in

# The counting loop for the pilot is 40 T a count. Its windows, in counts,
# for a half measured as the code below measures it (overhead included):
# pilot halves of 720-756 T give 11-15, sync_a of 360 T gives 2-4.
PILOT_MIN, PILOT_MAX = 8, 18
SYNC_MIN, SYNC_MAX = 1, 6


def pads(n):
    """Instructions that waste exactly n T without side effects on the
    registers in use (flags are dead wherever a pad goes)."""
    best = {0: []}
    units = [('nop', 4), ('cp 0', 7), ('jp $+3', 10), ('jr $+2', 12)]
    for t in range(1, n + 1):
        for ins, c in units:
            if t - c in best and (t not in best or len(best[t - c]) + 1 < len(best[t])):
                best[t] = best[t - c] + [(ins, c)]
    if n not in best:
        raise ValueError(f'no pad of {n} T')
    return best[n]


def can_pad(n):
    try:
        pads(n)
        return True
    except ValueError:
        return False


@dataclass
class Chain:
    name: str
    pos: int                      # 0-3: which pair of bits; -1: the sync
    high: bool                    # the level of the half it times
    work: list                    # [(asm, T)] the head, after the slide
    work_t: int
    samples: list = field(default_factory=list)    # [(time, c)] after the detecting IN
    fall: str = ''
    store_at: int = None          # T of the store's write cycle into the head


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
        self.earliest = h - 30                     # samples before this are not needed
        if V is None:
            ok = [v for v in (1, 2, 3, 4, 5) if self.fits(v)]
            V = max(ok) if ok else 1                 # A4: chain 2 then samples late
        self.V = V

    @staticmethod
    def round8(x):
        return int(8 * round(x / 8))

    # ---- the heads
    def heads(self, s):
        """(name, pos, high, work) of every chain of set s ('A': position 0 high)."""
        hi0 = s == 'A'
        L = lambda n: f'{n}_{s}'                    # noqa: E731
        store = [('ld (hl),a', 7)]
        c0 = lambda sp, mid: [(f'ld sp,{sp}', 10), ('nop', 4)] + mid + [("ex af,af'", 4), ('xor a', 4)]  # noqa: E731
        out = [
            (L('hentry'), 0, hi0, [(f'ld sp,{L("lista")}', 10), ("ex af,af'", 4), ('xor a', 4)]),
            (L('hs1'), 0, hi0, c0(L('listb'), store + [('inc hl', 6)])),
            (L('hs2'), 0, hi0, c0(L('list'), store + [(f'{L("dest")}: ld hl,0', 10)])),
            (L('h'), 0, hi0, c0(L('list'), store + [('inc hl', 6)])),
            (L('hf'), 0, hi0, c0(L('fin') + '+4', store + [('inc hl', 6)])),
            (L('c1'), 1, not hi0, [("ex af,af'", 4), ('exx', 4), ('add a,e', 4), ('ld e,a', 4),
                                   ('add a,d', 4), ('ld d,a', 4), ('exx', 4), ("ex af,af'", 4)]),
            (L('c2'), 2, hi0, 'count'),
            (L('c3'), 3, not hi0, []),
        ]
        return out

    def work_t(self, work):
        return COUNT_T if work == 'count' else sum(t for _, t in work)

    def fits(self, V):
        """Every chain can place its earliest wanted sample with a slide of 4V NOPs."""
        return all(self.first_sample(self.work_t(work), V) is not None
                   for s in 'AB' for _, _, _, work in self.heads(s))

    def first_sample(self, work_t, V, strict=True):
        """The first sample's time, on the theta_1 - 24m grid. It should be
        no later than h - 4, so that an edge of symbol 0 is seen within 24 T
        and the next half's decision has no extra lag. None if the head is
        too long for that (strict), or else the earliest the head allows."""
        t1 = self.theta[0]
        need = RET_TAKEN + 8 * V + work_t + LEAD     # with no pad
        cands = sorted(t for t in (t1 - SLOT * m for m in range(8)) if t >= need and can_pad(t - need))
        good = [t for t in cands if t <= self.hm - 4]
        if good:
            return max(good)
        if strict or not cands:
            return None
        return cands[0]

    def samples(self, first):
        """[(time, c)]: from `first` to theta_1 with c = 0, then each region
        backwards from its theta in 24 T steps, then c = 3 to the fall."""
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
    def emit_chain(self, a, name, pos, high, work, s):
        V = self.V
        wt = self.work_t(work)
        first = self.first_sample(wt, V, strict=False)
        if first is None:
            raise ValueError(f'{name}: head of {wt} T does not fit before theta_1 = {self.theta[0]}')
        late = first > self.hm - 4
        smp = self.samples(first)
        shift = 6 - 2 * pos
        ret = 'ret po' if high else 'ret pe'
        a.append(f'{name}:')
        a += ['    nop'] * (4 * V)
        t = RET_TAKEN + 8 * V                      # time at the head, nominal slide
        store_at = None
        if work == 'count':
            L = name
            # 42 T on each of three paths: most bytes, every 256th, the last.
            a += ['    dec e', f'    jr nz,{L}_n', '    dec d', f'    jp nz,{L}_p',
                  f'    ld sp,fin_{s}', '    cp 0', f'{L}_s:']
            t += COUNT_T
            tail = [f'{L}_n:', '    jr $+2', '    nop', f'    jp {L}_s',
                    f'{L}_p:', '    cp 0', f'    jp {L}_s']
        else:
            tail = []
            for ins, c in work:
                if ins.startswith('ld (hl)'):
                    store_at = t + 4                # the write cycle starts after M1
                if ':' in ins:
                    lab, ins = ins.split(':', 1)
                    a.append(f'{lab}:')
                a.append(f'    {ins.strip()}')
                t += c
        if store_at is not None:
            # The ULA's contention cycle of the detecting IN starts 3 T before
            # its end (time 0); a store 8k T after it meets the same phase,
            # which the IN has locked to a phase with no delay.
            assert (store_at + 3) % 8 == 0, f'{name}: store at {store_at}'
        prev = t
        for i, (ts, c) in enumerate(smp):
            gap = ts - LEAD - prev
            for ins, _ in pads(gap):
                a.append(f'    {ins}')
            n = (1 << shift) if (i > 0 and c != smp[i - 1][1]) else 0
            a += [f'    add a,{n}', '    in f,(c)', f'    {ret}']
            prev = ts + 5
        fall = 'finish' if name.startswith('hf') else 'err_short'
        a.append(f'    jp {fall}')
        a += tail
        for ts, _ in smp:
            assert ts % 8 == 0
        ch = Chain(name, pos, high, work, wt, smp, fall, store_at)
        ch.late = late
        return ch

    def emit_sync(self, a, s):
        """The sync chain: 24 T samples across sync_b, then back to the search."""
        p = self.p
        name = f'sync_{s}'
        high = s == 'B'                              # sync_b's level: opposite to position 0
        ret = 'ret po' if high else 'ret pe'
        n = int((p.sync_b * self.scale + 200) / SLOT) + 1
        a.append(f'{name}:')
        for _ in range(n):
            a += ['    add a,0', '    in f,(c)', f'    {ret}']
        a += ['    ld sp,(savesp)', '    jp search']
        return n

    def generate(self):
        p, V = self.p, self.V
        a = []
        o = a.append
        o(f'; Digital max-speed loader, profile {p.name}: halves {", ".join(f"{x:g}" for x in p.halves)} T')
        o(f'; Generated by dig/gen_loader.py; do not edit. Thresholds for a {self.clock_ref / 1e6:.4f} MHz clock.')
        o(f'; theta (last sample of each symbol): {self.theta}; offset correction +-{8 * V} T in 8 T steps.')
        o('')
        o('    MODULE dig')
        o('')
        o('code_start:')
        o(TEMPLATE_HEAD.format(PMIN=PILOT_MIN, PMAX=PILOT_MAX, SMIN=SYNC_MIN, SMAX=SYNC_MAX,
                               LOCK=LOCK, MEAS=2 * MEAS_PAIRS, V=V, VCALC=vcalc()))
        # Patching the lists: DE = o_hi, then o_lo.
        chains = {}
        heads = {s: self.heads(s) for s in 'AB'}
        entries = []         # (list label + offset, chain name, high)
        for s in 'AB':
            names = {nm.split('_')[0]: (nm, hi) for nm, _, hi, _ in heads[s]}
            for lst, seq in ((f'lista_{s}', ['c1', 'c2', 'c3', 'hs1']), (f'listb_{s}', ['c1', 'c2', 'c3', 'hs2']),
                             (f'list_{s}', ['c1', 'c2', 'c3', 'h']), (f'fin_{s}', ['c3', 'hf']),
                             (f'start_{s}', ['hentry'])):
                for i, k in enumerate(seq):
                    nm, hi = names[k]
                    entries.append((f'{lst}+{2 * i}', nm, hi))
        for want_hi in (True, False):
            o(f'    ld de,(o_{"hi" if want_hi else "lo"})')
            for at, nm, hi in entries:
                if hi == want_hi:
                    o(f'    ld hl,{nm}')
                    o('    add hl,de')
                    o(f'    ld ({at}),hl')
        o(TEMPLATE_SYNC)
        for s in 'AB':
            o(f'; ---- set {s}: position 0 is {"high" if s == "A" else "low"}')
            for name, pos, high, work in heads[s]:
                ch = self.emit_chain(a, name, pos, high, work, s)
                chains[name] = ch
            self.emit_sync(a, s)
        o(TEMPLATE_TAIL)
        for s in 'AB':
            o(f'start_{s}: dw 0')
            o(f'lista_{s}: dw 0,0,0,0')
            o(f'listb_{s}: dw 0,0,0,0')
            o(f'list_{s}: dw 0,0,0,0')
            o(f'fin_{s}: dw 0,0,err_long')
        o('code_end:')
        o('    ENDMODULE')
        self.chains = chains
        return '\n'.join(a) + '\n'

    def meta(self):
        """What the tests and the sweep need to know about the chains."""
        return {
            'profile': self.p.name, 'V': self.V, 'theta': self.theta, 'fall_at': self.fall_at,
            'chains': {n: {'pos': c.pos, 'high': c.high, 'samples': c.samples, 'work': c.work_t,
                           'late': c.late}
                       for n, c in self.chains.items()},
        }


TEMPLATE_HEAD = r'''
; ---- entry
load:
    di
    ld (savesp),sp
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
    ld (dest_A+1),ix
    ld (dest_B+1),ix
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
    ld hl,(budget)
    dec hl
    ld (budget),hl
    ld a,h
    or l
    ld a,1
    jp z,fail                   ; no pilot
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
    ld a,{V}*2
    sub e
    ld (o_hi),a
    ld a,{V}*2
    add a,e
    ld (o_lo),a
    xor a
    ld (o_hi+1),a
    ld (o_lo+1),a
'''

TEMPLATE_SYNC = r'''
; ---- lists patched: wait for sync_a, a half of about half a pilot half
    ld bc,$fffe
    call half                   ; the rest of the half we are in
.s:
    ld hl,(budget)
    dec hl
    ld (budget),hl
    ld a,h
    or l
    ld a,1
    jp z,fail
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
    ld hl,scratch               ; the check bytes land here
    bit 0,e
    ld de,(count)
    jr z,.sync_lo
    ld sp,start_A               ; sync_a high: position 0 is high
    xor a
    jp sync_A
.sync_lo:
    ld sp,start_B
    xor a
    jp sync_B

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
; ---- the end
finish:                         ; no edge where the terminator is: the length is right
    ld sp,(savesp)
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
    ei
    ret
err_short:
    ld a,4
    jr fail
err_long:
    ld a,5
fail:
    ld sp,(savesp)
    or a
    ei
    ret

savesp: dw 0
budget: dw 0
count: dw 0
runs: db 0
vcorr: db 0
o_hi: dw 0
o_lo: dw 0
scratch: ds 2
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
