#!/usr/bin/env python3
"""Tests for the contention models of z80.py (contention.py).
Run: python3 test_contention.py   (test_z80.py runs it too; exit status 0 = passed)."""

import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from z80 import Z80  # noqa: E402
import contention  # noqa: E402

FAILS = []
CHECKS = 0
ROM_PATH = os.environ.get("ZX_ROM48", os.path.join(HERE, "..", "..", "zx3d", ".tools", "zesarux", "48.rom"))


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILS.append(msg)
        if len(FAILS) <= 40:
            print("FAIL:", msg)


def eq(got, want, msg):
    check(got == want, "%s: got %r want %r" % (msg, got, want))


# ---------------------------------------------------------------------------
# an independent reference: the published tables, cycle by cycle
# ---------------------------------------------------------------------------

class Ref:
    """Straight from the definitions (no tables shared with contention.py)."""

    def __init__(self, machine, bank=0, i=0):
        s = contention.MACHINES[machine]
        self.line, self.lines, self.first, self.pat = s['line'], s['lines'], s['first'], s['pattern']
        self.frame = self.line * self.lines
        self.plus3 = machine == 'plus3'
        cb = s['banks']
        self.c000 = bank in cb
        self.i = i

    def delay(self, t):
        f = t % self.frame - self.first
        if f < 0:
            return 0
        y, x = divmod(f, self.line)
        if y >= 192 or x >= 128:
            return 0
        return self.pat[x % 8]

    def cont(self, a):
        return 0x4000 <= a < 0x8000 or (a >= 0xC000 and self.c000)

    def run(self, t, cycles):
        """cycles: (addr, n) with addr an int or 'IR'; ('IO', port) for an I/O cycle.
        n >= 3 is a memory (MREQ) cycle, n == 1 an internal one."""
        for a, n in cycles:
            if a == 'IO':
                port = n
                if self.plus3:
                    t += 4
                    continue
                hc = self.cont(port & 0xFF00)
                if port & 1:
                    if hc:
                        for _ in range(4):
                            t += self.delay(t) + 1
                    else:
                        t += 4
                else:
                    if hc:
                        t += self.delay(t)
                    t += 1
                    t += self.delay(t) + 3
                continue
            if a == 'IR':
                a = self.i << 8
            if self.cont(a) and (n >= 3 or not self.plus3):
                t += self.delay(t)
            t += n
        return t


C = 0x6000     # contended code
U = 0x9000     # uncontended code
DAT = 0x6100   # contended data
SP = 0x6200


def cases(pc):
    """(name, code, regs, cycles) for code at pc; contended data at DAT/SP."""
    p1, p2, p3 = pc + 1, pc + 2, pc + 3
    R = "IR"
    x5 = lambda a: [(a, 1)] * 5  # noqa: E731
    return [
        ("NOP", "00", {}, [(pc, 4)]),
        ("LD A,n", "3E 12", {}, [(pc, 4), (p1, 3)]),
        ("JR e taken", "18 05", {}, [(pc, 4), (p1, 3)] + x5(p1)),
        ("JR NZ not taken", "20 05", {"f": 0x40}, [(pc, 4), (p1, 3)]),
        ("JR Z taken", "28 05", {"f": 0x40}, [(pc, 4), (p1, 3)] + x5(p1)),
        ("DJNZ taken", "10 05", {"b": 2}, [(pc, 4), (R, 1), (p1, 3)] + x5(p1)),
        ("DJNZ not taken", "10 05", {"b": 1}, [(pc, 4), (R, 1), (p1, 3)]),
        ("INC HL", "23", {}, [(pc, 4), (R, 1), (R, 1)]),
        ("DEC BC", "0B", {}, [(pc, 4), (R, 1), (R, 1)]),
        ("ADD HL,BC", "09", {}, [(pc, 4)] + [(R, 1)] * 7),
        ("LD (HL),A", "77", {"h": 0x61}, [(pc, 4), (DAT, 3)]),
        ("LD A,(HL)", "7E", {"h": 0x61}, [(pc, 4), (DAT, 3)]),
        ("XOR (HL)", "AE", {"h": 0x61}, [(pc, 4), (DAT, 3)]),
        ("INC (HL)", "34", {"h": 0x61}, [(pc, 4), (DAT, 3), (DAT, 1), (DAT, 3)]),
        ("LD (HL),n", "36 55", {"h": 0x61}, [(pc, 4), (p1, 3), (DAT, 3)]),
        ("LD A,(BC)", "0A", {"b": 0x61, "c": 0}, [(pc, 4), (DAT, 3)]),
        ("LD A,(nn)", "3A 00 61", {}, [(pc, 4), (p1, 3), (p2, 3), (DAT, 3)]),
        ("LD (nn),A", "32 00 61", {}, [(pc, 4), (p1, 3), (p2, 3), (DAT, 3)]),
        ("LD HL,(nn)", "2A 00 61", {}, [(pc, 4), (p1, 3), (p2, 3), (DAT, 3), (DAT + 1, 3)]),
        ("LD BC,nn", "01 34 12", {}, [(pc, 4), (p1, 3), (p2, 3)]),
        ("JP nn", "C3 00 70", {}, [(pc, 4), (p1, 3), (p2, 3)]),
        ("JP P,nn", "F2 00 70", {}, [(pc, 4), (p1, 3), (p2, 3)]),
        ("PUSH BC", "C5", {}, [(pc, 4), (R, 1), (SP - 1, 3), (SP - 2, 3)]),
        ("POP BC", "C1", {}, [(pc, 4), (SP, 3), (SP + 1, 3)]),
        ("CALL nn", "CD 00 70", {}, [(pc, 4), (p1, 3), (p2, 3), (p2, 1), (SP - 1, 3), (SP - 2, 3)]),
        ("CALL Z not taken", "CC 00 70", {"f": 0}, [(pc, 4), (p1, 3), (p2, 3)]),
        ("RET", "C9", {}, [(pc, 4), (SP, 3), (SP + 1, 3)]),
        ("RET Z taken", "C8", {"f": 0x40}, [(pc, 4), (R, 1), (SP, 3), (SP + 1, 3)]),
        ("RET Z not taken", "C8", {"f": 0}, [(pc, 4), (R, 1)]),
        ("RST 38", "FF", {}, [(pc, 4), (R, 1), (SP - 1, 3), (SP - 2, 3)]),
        ("EX (SP),HL", "E3", {}, [(pc, 4), (SP, 3), (SP + 1, 3), (SP + 1, 1), (SP + 1, 3), (SP, 3),
                                  (SP, 1), (SP, 1)]),
        ("LD SP,HL", "F9", {"h": 0x62, "l": 0}, [(pc, 4), (R, 1), (R, 1)]),
        ("EXX", "D9", {}, [(pc, 4)]),
        ("RL C", "CB 11", {}, [(pc, 4), (p1, 4)]),
        ("SRL (HL)", "CB 3E", {"h": 0x61}, [(pc, 4), (p1, 4), (DAT, 3), (DAT, 1), (DAT, 3)]),
        ("BIT 0,(HL)", "CB 46", {"h": 0x61}, [(pc, 4), (p1, 4), (DAT, 3), (DAT, 1)]),
        ("LD (IX+5),L", "DD 75 05", {"ix": DAT - 5},
         [(pc, 4), (p1, 4), (p2, 3)] + x5(p2) + [(DAT, 3)]),
        ("LD B,(IX+5)", "DD 46 05", {"ix": DAT - 5},
         [(pc, 4), (p1, 4), (p2, 3)] + x5(p2) + [(DAT, 3)]),
        ("LD (IX+5),n", "DD 36 05 99", {"ix": DAT - 5},
         [(pc, 4), (p1, 4), (p2, 3), (p3, 3), (p3, 1), (p3, 1), (DAT, 3)]),
        ("INC (IY-2)", "FD 34 FE", {"iy": DAT + 2},
         [(pc, 4), (p1, 4), (p2, 3)] + x5(p2) + [(DAT, 3), (DAT, 1), (DAT, 3)]),
        ("INC IX", "DD 23", {}, [(pc, 4), (p1, 4), (R, 1), (R, 1)]),
        ("ADD IX,DE", "DD 19", {}, [(pc, 4), (p1, 4)] + [(R, 1)] * 7),
        ("PUSH IX", "DD E5", {}, [(pc, 4), (p1, 4), (R, 1), (SP - 1, 3), (SP - 2, 3)]),
        ("DD NOP (falls through)", "DD 00", {}, [(pc, 4), (p1, 4)]),
        ("RLC (IX+5)", "DD CB 05 06", {"ix": DAT - 5},
         [(pc, 4), (p1, 4), (p2, 3), (p3, 3), (p3, 1), (p3, 1), (DAT, 3), (DAT, 1), (DAT, 3)]),
        ("BIT 1,(IX+5)", "DD CB 05 4E", {"ix": DAT - 5},
         [(pc, 4), (p1, 4), (p2, 3), (p3, 3), (p3, 1), (p3, 1), (DAT, 3), (DAT, 1)]),
        ("SBC HL,DE", "ED 52", {}, [(pc, 4), (p1, 4)] + [(R, 1)] * 7),
        ("LD A,I", "ED 57", {}, [(pc, 4), (p1, 4), (R, 1)]),
        ("LD (nn),DE", "ED 53 00 61", {}, [(pc, 4), (p1, 4), (p2, 3), (pc + 3, 3), (DAT, 3), (DAT + 1, 3)]),
        ("NEG", "ED 44", {}, [(pc, 4), (p1, 4)]),
        ("RLD", "ED 6F", {"h": 0x61}, [(pc, 4), (p1, 4), (DAT, 3)] + [(DAT, 1)] * 4 + [(DAT, 3)]),
        ("LDI", "ED A0", {"h": 0x61, "d": 0x61, "e": 0x80, "b": 0, "c": 5},
         [(pc, 4), (p1, 4), (DAT, 3), (DAT + 0x80, 3), (DAT + 0x80, 1), (DAT + 0x80, 1)]),
        ("LDIR repeating", "ED B0", {"h": 0x61, "d": 0x61, "e": 0x80, "b": 0, "c": 5},
         [(pc, 4), (p1, 4), (DAT, 3), (DAT + 0x80, 3), (DAT + 0x80, 1), (DAT + 0x80, 1)]
         + x5(DAT + 0x80)),
        ("LDIR last", "ED B0", {"h": 0x61, "d": 0x61, "e": 0x80, "b": 0, "c": 1},
         [(pc, 4), (p1, 4), (DAT, 3), (DAT + 0x80, 3), (DAT + 0x80, 1), (DAT + 0x80, 1)]),
        ("LDIR to uncontended", "ED B0", {"h": 0x61, "d": 0x91, "e": 0, "b": 0, "c": 5},
         [(pc, 4), (p1, 4), (DAT, 3), (0x9100, 3), (0x9100, 1), (0x9100, 1)] + x5(0x9100)),
        ("CPIR repeating", "ED B1", {"h": 0x61, "b": 0, "c": 5, "a": 0x77},
         [(pc, 4), (p1, 4), (DAT, 3)] + x5(DAT) + x5(DAT)),
        ("IN A,(FE) A=7F", "DB FE", {"a": 0x7F}, [(pc, 4), (p1, 3), ("IO", 0x7FFE)]),
        ("IN A,(FE) A=FF", "DB FE", {"a": 0xFF}, [(pc, 4), (p1, 3), ("IO", 0xFFFE)]),
        ("IN A,(FF) A=7F", "DB FF", {"a": 0x7F}, [(pc, 4), (p1, 3), ("IO", 0x7FFF)]),
        ("IN A,(FF) A=FF", "DB FF", {"a": 0xFF}, [(pc, 4), (p1, 3), ("IO", 0xFFFF)]),
        ("OUT (FE),A", "D3 FE", {"a": 0x07}, [(pc, 4), (p1, 3), ("IO", 0x07FE)]),
        ("IN B,(C) 7FFE", "ED 40", {"b": 0x7F, "c": 0xFE}, [(pc, 4), (p1, 4), ("IO", 0x7FFE)]),
        ("IN F,(C) 40FF", "ED 70", {"b": 0x40, "c": 0xFF}, [(pc, 4), (p1, 4), ("IO", 0x40FF)]),
        ("OUT (C),A FFFE", "ED 79", {"b": 0xFF, "c": 0xFE}, [(pc, 4), (p1, 4), ("IO", 0xFFFE)]),
        ("INI", "ED A2", {"b": 0x7F, "c": 0xFE, "h": 0x61},
         [(pc, 4), (p1, 4), (R, 1), ("IO", 0x7FFE), (DAT, 3)]),
        ("INIR repeating", "ED B2", {"b": 0x7F, "c": 0xFE, "h": 0x61},
         [(pc, 4), (p1, 4), (R, 1), ("IO", 0x7FFE), (DAT, 3)] + x5(DAT)),
        ("OUTI", "ED A3", {"b": 0x80, "c": 0xFE, "h": 0x61},
         [(pc, 4), (p1, 4), (R, 1), (DAT, 3), ("IO", 0x7FFE)]),
        ("OTIR repeating", "ED B3", {"b": 0x80, "c": 0xFE, "h": 0x61},
         [(pc, 4), (p1, 4), (R, 1), (DAT, 3), ("IO", 0x7FFE)] + x5(0x7FFE)),
        ("HALT", "76", {}, [(pc, 4)]),
    ]


def one(machine, code, regs, phase, at, bank=0, i=0x00, port_in=None):
    z = Z80(machine=machine, port_in=port_in)
    z.mem[at:at + len(code)] = code
    z.pc = at
    z.sp = SP
    z.i = i
    z.bank_c000 = bank
    z.frame_offset = phase
    for k, v in regs.items():
        setattr(z, k, v)
    z.step()
    return z


def test_tables():
    """Every case at many frame phases, code contended and not, on each model."""
    bad = 0
    n = 0
    for machine in ('48k', '128k', 'plus3'):
        first = contention.MACHINES[machine]['first']
        line = contention.MACHINES[machine]['line']
        phases = list(range(first - 12, first + 20)) + [first + 120, first + 125, first + line - 3,
                                                       first + 191 * line + 126, 100, 60000]
        for at in (C, U, 0xC100):
            for i_reg in (0x00, 0x40):
                for bank in ((0, 1, 4) if at == 0xC100 else (0,)):
                    ref = Ref(machine, bank, i_reg)
                    for name, code, regs, cyc in cases(at):
                        code = bytes.fromhex(code.replace(" ", ""))
                        for ph in phases:
                            seen = []
                            z = one(machine, code, regs, ph, at, bank, i_reg,
                                    port_in=lambda p, t: seen.append(t) or 0xFF)
                            want = ref.run(ph, cyc) - ph
                            n += 1
                            if z.t != want:
                                bad += 1
                                if bad <= 10:
                                    print("FAIL: %s %s at %04X I=%02X bank %d phase %d: %d T, want %d"
                                          % (machine, name, at, i_reg, bank, ph, z.t, want))
                            if seen and seen[-1] != z.t:
                                bad += 1
                                if bad <= 10:
                                    print("FAIL: %s %s: port_in got t=%d, instruction ends at %d"
                                          % (machine, name, seen[-1], z.t))
    check(bad == 0, "contention tables: %d of %d instruction timings differ" % (bad, n))


def test_known_values():
    """A few timings written out by hand from the tables."""
    nop = b"\x00"
    eq(one('48k', nop, {}, 14335, C).t, 10, "48K NOP in contended RAM at T 14335: 4+6")
    eq(one('48k', nop, {}, 14336, C).t, 9, "48K NOP at T 14336: 4+5")
    eq(one('48k', nop, {}, 14341, C).t, 4, "48K NOP at T 14341 (delay 0)")
    eq(one('48k', nop, {}, 14334, C).t, 4, "48K NOP at T 14334 (before the screen)")
    eq(one('48k', nop, {}, 14335 + 128, C).t, 4, "48K NOP at the right border")
    eq(one('48k', nop, {}, 14335 + 224, C).t, 10, "48K NOP at line 1")
    eq(one('48k', nop, {}, 14335 + 192 * 224, C).t, 4, "48K NOP below the screen")
    eq(one('48k', nop, {}, 14335, U).t, 4, "48K NOP in uncontended RAM")
    eq(one('128k', nop, {}, 14361, C).t, 10, "128K NOP at T 14361")
    eq(one('128k', nop, {}, 14360, C).t, 4, "128K NOP at T 14360")
    eq(one('plus3', nop, {}, 14365, C).t, 5, "+3 NOP at T 14365: 4+1")
    eq(one('plus3', nop, {}, 14367, C).t, 11, "+3 NOP at T 14367: 4+7")
    eq(one('pentagon', nop, {}, 14335, C).t, 4, "Pentagon NOP")
    # frame_offset wraps
    eq(one('48k', nop, {}, 14335 + 69888 * 3, C).t, 10, "frame_offset modulo the frame")
    z = Z80(machine='48k')
    z.mem[C] = 0
    z.pc = C
    z.t = 14335 + 69888
    z.step()
    eq(z.t, 14335 + 69888 + 10, "t itself sets the phase too")
    # JR e taken in contended RAM at T 14335:
    #   pc:4 at 14335 (+6) -> 14345; pc+1:3 at 14345 (+4) -> 14352;
    #   pc+1:1 x5 at 14352 (+5) 14358 (+0) 14359 (+6) 14366 (+0) 14367 (+6) -> 14374
    eq(one('48k', bytes.fromhex("18 05"), {}, 14335, C).t, 14374 - 14335, "48K JR taken at T 14335")
    eq(one('48k', bytes.fromhex("18 05"), {}, 14335, U).t, 12, "48K JR taken, uncontended")
    # +3: only the two MREQ cycles wait: pc:4 at 14365 (+1) -> 14370; pc+1:3 at 14370 (+4)
    #   -> 14377; 5 internal T-states without contention -> 14382
    eq(one('plus3', bytes.fromhex("18 05"), {}, 14365, C).t, 14382 - 14365,
       "+3 JR taken: internal T-states not contended")
    # ...and INC HL with I = $40: 48K waits on the two IR cycles, +3 does not
    #   pc:4 uncontended -> 14345; ir:1 at 14345 (+4) -> 14350; ir:1 at 14350 (+0) -> 14351
    eq(one('48k', b"\x23", {}, 14335 + 6, U, i=0x40).t, 10, "48K INC HL, I=$40: ir:1 x2 contended")
    eq(one('plus3', b"\x23", {}, 14365 + 1, U, i=0x40).t, 6, "+3 INC HL, I=$40: not contended")
    # IN A,(n) from uncontended code, I/O cycle starting at T 14335 (phase 14328 at the IN):
    #   N:1,C:3     (A=$FF, port $FFFE): 1 T at 14335, then +5 at 14336 -> 7+1+5+3 = 16
    #   N:4         (A=$FF, port $FFFF): 11
    #   C:1,C:3     (A=$7F, port $7FFE): +6, 1 T, +0 (14342), 3 T -> 7+6+1+0+3 = 17
    #   C:1 x4      (A=$7F, port $7FFF): +6 1, +0 1, +6 1, +0 1 -> 7+16 = 23
    for a, n, want, what in ((0xFF, 0xFE, 16, "N:1,C:3"), (0xFF, 0xFF, 11, "N:4"),
                             (0x7F, 0xFE, 17, "C:1,C:3"), (0x7F, 0xFF, 23, "C:1 x4")):
        seen = []
        z = one('48k', bytes([0xDB, n]), {"a": a}, 14328, U,
                port_in=lambda p, t: seen.append((p, t)) or 0xFF)
        eq(z.t, want, "48K IN A,($%02X) A=$%02X (%s)" % (n, a, what))
        eq(seen, [((a << 8) | n, want)], "port_in sees the port and the contended end of the IN")
        z = one('plus3', bytes([0xDB, n]), {"a": a}, 14365 - 7, U, port_in=lambda p, t: 0xFF)
        eq(z.t, 11, "+3 IN A,($%02X) A=$%02X: no I/O contention" % (n, a))
    # 128K: port $FFFE is contended (high byte) when an odd bank is at $C000
    z = one('128k', bytes([0xDB, 0xFE]), {"a": 0xFF}, 14361 - 7, U, bank=1)
    eq(z.t, 7 + 6 + 1 + 0 + 3, "128K IN A,($FE) A=$FF with bank 1 at $C000: C:1,C:3")
    z = one('128k', bytes([0xDB, 0xFE]), {"a": 0xFF}, 14361 - 7, U, bank=2)
    eq(z.t, 7 + 1 + 5 + 3, "128K IN A,($FE) A=$FF with bank 2 at $C000: N:1,C:3")
    # LDIR in contended RAM: 3 bytes $6100 -> $6200, code at $6000, starting at T 14335
    z = Z80(machine='48k')
    z.mem[C:C + 2] = b"\xED\xB0"
    z.pc, z.hl, z.de, z.bc = C, 0x6100, 0x6200, 3
    z.frame_offset = 14335
    z.run(frozenset([C + 2]), 10 ** 6)
    ref = Ref('48k')
    t = 14335
    for k in range(3):
        cyc = [(C, 4), (C + 1, 4), (0x6100 + k, 3), (0x6200 + k, 3), (0x6200 + k, 1), (0x6200 + k, 1)]
        if k < 2:
            cyc += [(0x6200 + k, 1)] * 5
        t = ref.run(t, cyc)
    eq(z.t, t - 14335, "48K LDIR of 3 bytes in contended RAM")
    check(z.t > 21 + 21 + 16, "LDIR in contended RAM is slower than nominal")
    eq(bytes(z.mem[0x6200:0x6203]), bytes(z.mem[0x6100:0x6103]), "LDIR copied")


def test_paging():
    def out(machine, port, val, bank=0):
        z = Z80(machine=machine)
        z.mem[U:U + 3] = bytes([0xED, 0x79, 0x00])   # OUT (C),A
        z.pc, z.bc, z.a = U, port, val
        z.bank_c000 = bank
        z.step()
        return z
    z = out('128k', 0x7FFD, 0x01)
    eq(z.bank_c000, 1, "128K OUT ($7FFD),1 pages bank 1")
    check(z.contended(0xC000) and z.contended(0x4000) and not z.contended(0x8000), "bank 1 contended")
    z = out('128k', 0x7FFD, 0x12)
    eq((z.bank_c000, z.contended(0xC000)), (2, False), "128K bank 2 (ROM bit ignored)")
    z = out('128k', 0xFFFD, 0x03, bank=0)
    eq(z.bank_c000, 0, "128K $FFFD (A15=1) is not the paging port")
    z = out('128k', 0x1FFD, 0x03, bank=0)
    eq(z.bank_c000, 3, "128K decodes $1FFD as $7FFD (A15=0, A1=0)")
    z = out('plus3', 0x1FFD, 0x07)
    eq(z.bank_c000, 0, "+3 ignores $1FFD")
    z = out('plus3', 0x7FFD, 0x04)
    eq((z.bank_c000, z.contended(0xC000)), (4, True), "+3 bank 4 contended")
    z = out('plus3', 0x7FFD, 0x03)
    eq((z.bank_c000, z.contended(0xC000)), (3, False), "+3 bank 3 not contended")
    # lock
    z = Z80(machine='128k')
    z.mem[U:U + 6] = bytes([0xED, 0x79, 0x3E, 0x06, 0xED, 0x79])  # OUT (C),A ; LD A,6 ; OUT (C),A
    z.pc, z.bc, z.a = U, 0x7FFD, 0x23
    z.step()
    z.step()
    z.step()
    eq((z.bank_c000, z.paging_locked), (3, True), "128K paging lock")
    # OUT (n),A pages too, and the timing then follows the bank
    z = Z80(machine='128k')
    z.mem[U:U + 4] = bytes([0x3E, 0x7F, 0xD3, 0xFD])  # LD A,$7F ; OUT ($FD),A
    z.pc = U
    z.step()
    z.a = 0x05
    z.step()
    eq(z.bank_c000, 5, "128K OUT ($FD),A with A=5 pages bank 5")
    z.mem[0xC000] = 0
    z.pc = 0xC000
    z.t = 0
    z.frame_offset = 14361
    z.step()
    eq(z.t, 10, "NOP at $C000 with bank 5: contended")
    z.bank_c000 = 6
    z.pc, z.t = 0xC000, 0
    z.step()
    eq(z.t, 4, "set bank_c000 = 6 directly: uncontended")
    z = Z80(machine='48k')
    z.bank_c000 = 1
    check(not z.contended(0xC000), "48K: $C000 never contended")


def test_zero_contention_suite():
    """The whole semantic and T-state suite of test_z80.py on the contended handlers
    with an all-zero delay pattern: same results as the plain core."""
    import importlib
    tz = importlib.import_module("test_z80")
    tests = [tz.test_tstates, tz.test_alu_exhaustive, tz.test_incdec_neg, tz.test_daa,
             tz.test_misc_flags, tz.test_hl_arith, tz.test_programs, tz.test_edge_loop_59t,
             tz.test_rom_boot]
    orig = tz.Z80
    try:
        for spec in ({'pattern': (0,) * 8, 'name': 'zero48'},
                     {'pattern': (0,) * 8, 'internal': False, 'io': False, 'page': (0xC002, 0x4000),
                      'banks': (4, 5, 6, 7), 'name': 'zero+3'}):
            tz.Z80 = lambda memory=None, port_in=None, port_out=None, _s=spec: orig(
                memory, port_in, port_out, machine=_s)
            n0 = len(tz.FAILS)
            out = sys.stdout
            sys.stdout = open(os.devnull, "w")
            try:
                for t in tests:
                    t()
            finally:
                sys.stdout.close()
                sys.stdout = out
            check(len(tz.FAILS) == n0, "test_z80 suite on %s: %d failures %s"
                  % (spec['name'], len(tz.FAILS) - n0, tz.FAILS[n0:n0 + 3]))
    finally:
        tz.Z80 = orig


# ---------------------------------------------------------------------------
# cross-check with analysis/cont.py (an independent instruction-level model)
# ---------------------------------------------------------------------------

def _cont():
    sys.path.insert(0, os.path.join(HERE, "analysis"))
    import cont
    return cont


LOOPS = {
    # kind: (code builder(org, port_contended) -> bytes, regs(port_contended), port value, counter)
    'rom59': (lambda org, pc_: bytes([0x04, 0xC8, 0x3E, 0x7F if pc_ else 0xBF, 0xDB, 0xFE, 0x1F, 0xD0,
                                      0xA9, 0xE6, 0x20, 0x28, 0xF3]),
              lambda pc_: {"c": 0x20}, lambda pc_: 0xFF, "b"),
    'jp38': (lambda org, pc_: bytes([0x04, 0xC8, 0xDB, 0xFE, 0xAB, 0x87, 0xF2, org & 255, org >> 8]),
             lambda pc_: {"e": 0x00 if pc_ else 0x20, "a": 0x7E if pc_ else 0x3E}, lambda pc_: 0xBF, "b"),
    'jp34': (lambda org, pc_: bytes([0x04, 0xC8, 0xDB, 0xFE, 0x87, 0xF2, org & 255, org >> 8]),
             lambda pc_: {"a": 0x7E if pc_ else 0x3E}, lambda pc_: 0xBF if pc_ else 0x1F, "b"),
    'par31': (lambda org, pc_: bytes([0x14, 0xC8, 0xED, 0x70, 0xEA, org & 255, org >> 8]),
              lambda pc_: {"b": 0x7F if pc_ else 0xBF, "c": 0xFE}, lambda pc_: 0xFF, "d"),
}


def loop_time_core(model, code_cont, port_cont, kind):
    """cont.loop_time, but by running the real loop on the core."""
    machine = '48k' if model == '48' else '128k'
    org = 0x6000 if code_cont else 0x9000
    build, regs, val, counter = LOOPS[kind]
    code = build(org, port_cont)
    z = Z80(machine=machine, port_in=lambda p, t, v=val(port_cont): v)
    z.mem[org:org + len(code)] = code
    z.pc = org
    for k, v in regs(port_cont).items():
        setattr(z, k, v)
    s = contention.MACHINES[machine]
    first, line, frame = s['first'], s['line'], z.frame

    def in_display(t):
        return ((t - first) % frame) // line < 192
    stop = frozenset([org])
    n_all = n_disp = t_disp = 0
    passes = []
    end = 20 * frame
    while z.t < end:
        setattr(z, counter, 1)
        t0 = z.t
        z.step()
        z.run(stop, 1 << 60)
        dt = z.t - t0
        n_all += 1
        if in_display(t0) and in_display(z.t):
            n_disp += 1
            t_disp += dt
            passes.append(dt)
    return z.t / n_all, t_disp / n_disp, min(passes), max(passes)


def test_cross_loops(report):
    cont = _cont()
    bad = 0
    for model in ('48', '128'):
        for kind in ('rom59', 'jp38', 'jp34', 'par31'):
            for code_c in (False, True):
                for port_c in (False, True):
                    a = cont.loop_time(model, code_c, port_c, kind)
                    b = loop_time_core(model, code_c, port_c, kind)
                    same = (abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9 and a[2:] == b[2:])
                    bad += not same
                    report.append("%-4s %-6s code %-6s port-high %-6s cont.py %6.2f %6.2f [%d,%d]   "
                                  "core %6.2f %6.2f [%d,%d]  %s"
                                  % (model, kind, "cont" if code_c else "uncont",
                                     "cont" if port_c else "uncont", a[0], a[1], a[2], a[3],
                                     b[0], b[1], b[2], b[3], "same" if same else "DIFFERENT"))
    check(bad == 0, "bare loop times: %d of 32 configurations differ from cont.py" % bad)


def rom_bits_core(rom, model, code_c, sp_c, port_c, period, nbits, t0, bank=0):
    """cont.rom_bits, but running the real LD-8-BITS / LD-EDGE code of the 48K ROM."""
    cont = _cont()
    machine = '48k' if model == '48' else '128k'
    mem = bytearray(65536)
    mem[0:16384] = rom
    base = 0x05CA
    if code_c:   # relocate $05CA-$0604 to $5E00 and fix the three absolute addresses
        base = 0x5E00
        blk = bytearray(rom[0x05CA:0x0605])
        for off in (0x05CA, 0x05D5, 0x05E3):
            o = off - 0x05CA
            tgt = blk[o + 1] | (blk[o + 2] << 8)
            assert blk[o] in (0xCD, 0xD2) and 0x05CA <= tgt < 0x0605
            tgt += base - 0x05CA
            blk[o + 1], blk[o + 2] = tgt & 255, tgt >> 8
        mem[base:base + len(blk)] = blk
    reloc = lambda a: a - 0x05CA + base  # noqa: E731
    assert mem[reloc(0x05EF)] == 0x3E and mem[reloc(0x05F0)] == 0x7F
    if not port_c:
        mem[reloc(0x05F0)] = 0xFF if model == '128' else 0xBF
    sig = cont.Tone(t0 + 37.3, period / 2)
    z = Z80(mem, port_in=lambda p, t: 0xBF | (sig.level(t - 1) << 6), machine=machine)
    z.bank_c000 = bank
    stack = 0x5EF0 if sp_c else 0x9F00
    SENT = 0xFFF0

    def call(pc):
        z.sp = stack - 2
        z.mem[stack - 2], z.mem[stack - 1] = SENT & 255, SENT >> 8
        z.pc = pc
        return z.run(frozenset([SENT]), z.t + 10 ** 7)
    z.t = t0
    z.b = 0xB0
    z.c = 0x20 * sig.level(t0)
    call(reloc(0x05E7))
    call(reloc(0x05E7))
    z.b = 0xB0
    z.f &= 0xFE
    z.sp = stack - 2
    z.mem[stack - 2], z.mem[stack - 1] = SENT & 255, SENT >> 8
    z.pc = reloc(0x05D5)
    stops = frozenset([SENT, reloc(0x05D3)])
    out = []
    for _ in range(nbits):
        if z.run(stops, z.t + 10 ** 7) != reloc(0x05D3):
            break
        out.append((z.b - 0xB0, z.t))
        z.l = 0
        z.step()
    return out


def test_cross_rom(report):
    if not os.path.exists(ROM_PATH):
        report.append("(48.rom not found: ROM bit cross-check skipped)")
        return
    rom = open(ROM_PATH, "rb").read()
    cont = _cont()
    configs = [  # (model, code, stack, port high contended, bank at $C000, label)
        ('48', False, False, True, 0, "48K, ROM in ROM, port $7FFE"),
        ('48', False, False, False, 0, "48K, uncontended code, port $BFFE"),
        ('128', False, False, False, 0, "128K, uncontended code and stack, port $FFFE"),
        ('128', False, True, False, 0, "128K, uncontended code, stack at $5Exx"),
        ('128', False, True, True, 1, "128K, same, $FFFE with bank 1 at $C000"),
        ('128', True, True, False, 0, "128K, code and stack at $5E00"),
        ('48', True, True, True, 0, "48K, code and stack at $5E00, port $7FFE"),
    ]
    rng = random.Random(7)
    bad = 0
    for model, code_c, sp_c, port_c, bank, label in configs:
        nb = nd = 0
        for P in (1733, 2480, 2540, 2600, 3466, 3700):
            t0 = rng.randrange(70000)
            p = P + rng.random()
            ref, k = cont.rom_bits(model, code_c, sp_c, port_c or bank == 1, p, 120, t0)
            got = rom_bits_core(rom, model, code_c, sp_c, port_c, p, 120, t0, bank)
            want = [(n, te) for ts, n, te in ref]
            nb += len(want)
            if got != want:
                nd += 1
                i = next((j for j, (x, y) in enumerate(zip(got, want)) if x != y), min(len(got), len(want)))
                report.append("  %s P=%d: first difference at bit %d: core %r, cont.py %r"
                              % (label, P, i, got[i:i + 1], want[i:i + 1]))
        bad += nd
        report.append("%-50s %4d bits, B counts and end times %s" % (label, nb, "identical" if nd == 0 else
                                                                      "DIFFER in %d of 6 tones" % nd))
    check(bad == 0, "ROM LD-8-BITS per-bit cross-check with cont.rom_bits: %d tones differ" % bad)


# ---------------------------------------------------------------------------

def perf(report):
    sample = bytes.fromhex("04 C8 3E 7F DB FE 1F D0 A9 E6 20 28 F3 C9")
    drv = bytes.fromhex("0E 20 06 00 CD 00 90 C3 02 40")
    for machine, org in ((None, 0x9000), ('48k', 0x9000), ('48k', 0x6000), ('128k', 0x9000),
                         ('plus3', 0x6000), ('pentagon', 0x9000)):
        z = Z80(port_in=lambda p, t: 0xFF, machine=machine)
        s = sample
        z.mem[org:org + len(s)] = s
        d = bytearray(drv)
        d[5], d[6] = org & 255, org >> 8
        d[9] = 0x80
        z.mem[0x8000:0x8000 + len(d)] = d
        z.pc, z.sp = 0x8000, 0xA000
        rc0 = z.rc
        t0 = time.perf_counter()
        z.run(frozenset(), 59 * 300_000)
        dt = time.perf_counter() - t0
        ins = z.rc - rc0
        report.append("ROM edge loop, machine %-8s code at $%04X: %.2f M instr/s"
                      % (machine, org, ins / dt / 1e6))
    mix = bytes.fromhex("21 00 60  06 00  7E  86  77  23  80  A8  CB 07  3C  10 F4  C3 00 40")
    for machine in (None, '48k'):
        z = Z80(machine=machine)
        z.mem[0x4000:0x4000 + len(mix)] = mix
        z.pc = 0x4000
        rc0 = z.rc
        t0 = time.perf_counter()
        z.run(frozenset(), 3_000_000)
        dt = time.perf_counter() - t0
        report.append("ALU/memory/CB mix in contended RAM, machine %-5s: %.2f M instr/s"
                      % (machine, (z.rc - rc0) / dt / 1e6))


def main(verbose=True):
    report = []
    tests = [test_known_values, test_paging, test_tables, test_zero_contention_suite,
             lambda: test_cross_loops(report), lambda: test_cross_rom(report)]
    names = ["test_known_values", "test_paging", "test_tables", "test_zero_contention_suite",
             "test_cross_loops", "test_cross_rom"]
    for name, t in zip(names, tests):
        n0, c0 = len(FAILS), CHECKS
        t0 = time.perf_counter()
        t()
        print("%-28s %s  (%d checks, %.1fs)" % (name, "ok" if len(FAILS) == n0 else "FAILED",
                                               CHECKS - c0, time.perf_counter() - t0))
    if verbose:
        perf(report)
        print("\n".join(report))
    if FAILS:
        print("\n%d CONTENTION FAILURES" % len(FAILS))
        return 1
    print("\nall %d contention checks passed" % CHECKS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
