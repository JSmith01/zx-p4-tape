# An independent model, used by sim/test_contention.py to cross-check contention.py.
"""Contention timing of tape sampling loops (48K / 128K), instruction-level.
Hand-coded M-cycle contention patterns for the instructions the loaders use."""
import random, math

class Machine:
    def __init__(self, model, t0=0):
        if model == '48':
            self.line, self.lines, self.first = 224, 312, 14335
        else:
            self.line, self.lines, self.first = 228, 311, 14361
        self.frame = self.line * self.lines
        self.t = t0
    def delay(self):
        f = (self.t - self.first) % self.frame
        ln, x = divmod(f, self.line)
        if ln < 192 and x < 128:
            return (6, 5, 4, 3, 2, 1, 0, 0)[x & 7]
        return 0
    def in_display(self, t=None):
        f = ((self.t if t is None else t) - self.first) % self.frame
        return f // self.line < 192
    # memory M-cycle of n T-states, address contended or not
    def m(self, n, c):
        if c:
            self.t += self.delay()
        self.t += n
    def internal(self, k, c):   # k single T-states with a (maybe contended) address on the bus
        for _ in range(k):
            if c:
                self.t += self.delay()
            self.t += 1
    def io(self, high_c):       # ULA port (bit 0 reset)
        if high_c:
            self.t += self.delay()
        self.t += 1
        self.t += self.delay()
        self.t += 3

class Code:
    """Instruction timing; pc = code contended?, sp = stack contended?"""
    def __init__(self, mach, pc, sp):
        self.k, self.pc, self.sp = mach, pc, sp
    def op4(self): self.k.m(4, self.pc)                      # inc b, rra, xor r, cp r, ld r,r ...
    def op_n(self): self.k.m(4, self.pc); self.k.m(3, self.pc)      # ld r,n / and n / or n  (7)
    def ret_cc(self, taken):
        self.k.m(5, self.pc)
        if taken: self.k.m(3, self.sp); self.k.m(3, self.sp)
    def ret(self): self.k.m(4, self.pc); self.k.m(3, self.sp); self.k.m(3, self.sp)
    def call(self):
        self.k.m(4, self.pc); self.k.m(3, self.pc); self.k.m(3, self.pc); self.k.internal(1, self.pc)
        self.k.m(3, self.sp); self.k.m(3, self.sp)
    def jr(self, taken):
        self.k.m(4, self.pc); self.k.m(3, self.pc)
        if taken: self.k.internal(5, self.pc)
    def jp(self): self.k.m(4, self.pc); self.k.m(3, self.pc); self.k.m(3, self.pc)
    def cb(self): self.k.m(4, self.pc); self.k.m(4, self.pc)        # rl r (8)
    def in_n(self, high_c):
        self.k.m(4, self.pc); self.k.m(3, self.pc); self.k.io(high_c)
        return self.k.t - 1                                   # sample instant
    def out_n(self, high_c=False):
        self.k.m(4, self.pc); self.k.m(3, self.pc); self.k.io(high_c)

class Tone:
    """Square wave: edges at t0 + k*half (level flips at each)."""
    def __init__(self, t0, half):
        self.t0, self.half = t0, half
    def level(self, t):
        return int((t - self.t0) // self.half) & 1

# ---------------------------------------------------------------- ROM LD-BYTES bit loop
def rom_edge1(c, sig, st, port_c):
    """LD-EDGE-1. st = [B, level_expected]; returns False on timeout."""
    c.op_n()                         # ld a,$16
    for i in range(22):
        c.op4(); c.jr(i < 21)        # dec a ; jr nz
    c.op4()                          # and a
    while True:
        c.op4()                      # inc b
        st[0] = (st[0] + 1) & 255
        if st[0] == 0:
            c.ret_cc(True); return False
        c.ret_cc(False)
        c.op_n()                     # ld a,$7f
        ts = c.in_n(port_c)
        lv = sig.level(ts)
        c.op4(); c.ret_cc(False); c.op4(); c.op_n()   # rra ; ret nc ; xor c ; and $20
        if lv == st[1]:
            c.jr(True); continue
        c.jr(False)
        st[1] = lv
        c.op4(); c.op4(); c.op4(); c.op_n(); c.op_n(); c.out_n(); c.op4(); c.ret()
        return True

def rom_bits(model, pc, sp, port_c, period, nbits, t0):
    """Feed a steady tone of the given period; return list of (frame pos of bit start, B-$B0)."""
    k = Machine(model, t0)
    c = Code(k, pc, sp)
    sig = Tone(t0 + 37.3, period / 2)
    st = [0xB0, sig.level(k.t)]
    out = []
    # get in step: one edge pair first
    rom_edge1(c, sig, st, port_c); rom_edge1(c, sig, st, port_c)
    st[0] = 0xB0
    for _ in range(nbits):
        tstart = k.t
        c.jp()                       # jp nc,ld_8_bits
        c.call()                     # call ld_edge_2
        c.call()                     # call ld_edge_1
        if not rom_edge1(c, sig, st, port_c): break
        c.ret_cc(False)
        if not rom_edge1(c, sig, st, port_c): break
        c.ret_cc(False)              # ret nc
        c.op_n(); c.op4(); c.cb()    # ld a,$cb ; cp b ; rl l
        out.append((tstart, st[0] - 0xB0, k.t))
        c.op_n()                     # ld b,$b0
        st[0] = 0xB0
    return out, k

def rom_threshold(model, pc, sp, port_c, label):
    k0 = Machine(model)
    res = {}
    for region in ('border', 'display', 'any'):
        res[region] = [None, None]   # highest P read as 0, lowest P read as 1
    rng = random.Random(1)
    for P in range(2300, 3400, 6):
        for rep in range(3):
            t0 = rng.randrange(k0.frame)
            out, k = rom_bits(model, pc, sp, port_c, P + rng.random(), 220, t0)
            for ts, n, te in out:
                d0, d1 = k.in_display(ts), k.in_display(te)
                reg = 'display' if (d0 and d1) else 'border' if (not d0 and not d1) else None
                one = n >= 28
                for r in (reg, 'any'):
                    if r is None: continue
                    if one:
                        if res[r][1] is None or P < res[r][1]: res[r][1] = P
                    else:
                        if res[r][0] is None or P > res[r][0]: res[r][0] = P
    print(f'{label:58s}', ' '.join(f'{r}: 1 from {res[r][1]}, 0 up to {res[r][0]} |' for r in res))
    return res

def loop_time(model, pc, port_c, kind):
    """Average T per pass of a bare sampling loop, in display lines and overall."""
    k = Machine(model, 0)
    c = Code(k, pc, False)
    n_disp = t_disp = 0
    n_all = 0
    passes = []
    tstart = k.t
    while k.t < tstart + 20 * k.frame:
        t0 = k.t
        if kind == 'rom59':
            c.op4(); c.ret_cc(False); c.op_n(); c.in_n(port_c); c.op4(); c.ret_cc(False); c.op4(); c.op_n(); c.jr(True)
        elif kind == 'jp38':
            c.op4(); c.ret_cc(False); c.in_n(port_c); c.op4(); c.op4(); c.jp()
        elif kind == 'jp34':
            c.op4(); c.ret_cc(False); c.in_n(port_c); c.op4(); c.jp()
        elif kind == 'par31':     # inc b ; ret z ; in f,(c) ; jp pe  (in f,(c): pc:4,pc+1:4,IO)
            c.op4(); c.ret_cc(False); k.m(4, c.pc); k.m(4, c.pc); k.io(port_c); c.jp()
        dt = k.t - t0
        n_all += 1
        if k.in_display(t0) and k.in_display(k.t):
            n_disp += 1; t_disp += dt
            passes.append(dt)
    return (k.t - tstart) / n_all, t_disp / n_disp, min(passes), max(passes)

if __name__ == '__main__':
    print('Bare loop: mean T per pass over the frame / in display lines / min,max pass in display lines')
    for model in ('48', '128'):
        for kind in ('rom59', 'jp38', 'jp34', 'par31'):
            for pc in (False, True):
                for port_c in (False, True):
                    a, d, lo, hi = loop_time(model, pc, port_c, kind)
                    print(f'{model:4s}{kind:6s} code {"cont  " if pc else "uncont"} port-high {"cont  " if port_c else "uncont"}: frame {a:6.2f}  display {d:6.2f}  [{lo},{hi}]')
    print()
    print('ROM LD-BYTES per-bit threshold (period in machine T): lowest period ever read as 1, highest ever read as 0')
    rom_threshold('48', False, False, True,  '48K, ROM in ROM, port $7FFE (contended high byte)')
    rom_threshold('48', False, False, False, '48K, uncontended copy, port $FFFE')
    rom_threshold('128', False, False, False, '128K, copy in uncontended RAM, port $FFFE, bank even at C000')
    rom_threshold('128', False, False, True,  '128K, copy in uncontended RAM, port $FFFE, contended bank at C000')
    rom_threshold('128', True, True, False,  '128K, kernel copy at $5E00 (code+stack contended), $FFFE N')
    rom_threshold('128', True, True, True,   '128K, kernel copy at $5E00, contended bank at C000')
