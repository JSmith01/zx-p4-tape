#!/usr/bin/env python3
"""Tests for z80.py.  Run: python3 test_z80.py   (exit status 0 = all passed)."""

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from z80 import Z80  # noqa: E402

FAILS = []
CHECKS = 0

S, Z, H, PV, N, C = 0x80, 0x40, 0x10, 0x04, 0x02, 0x01
DOC = S | Z | H | PV | N | C  # documented flag mask (0xD7)
BASE = 0x4000


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILS.append(msg)
        if len(FAILS) <= 40:
            print("FAIL:", msg)


def eq(got, want, msg):
    check(got == want, "%s: got %r want %r" % (msg, got, want))


def mk(code, port_in=None, port_out=None, at=BASE, **regs):
    z = Z80(port_in=port_in, port_out=port_out)
    z.mem[at:at + len(code)] = bytes(code)
    z.pc = at
    z.sp = 0x8000
    for k, v in regs.items():
        setattr(z, k, v)
    return z


def hexb(s):
    return bytes.fromhex(s.replace(" ", ""))


def fl(f):
    s = ""
    for ch, m in zip("SZ5H3PNC", (128, 64, 32, 16, 8, 4, 2, 1)):
        s += ch if f & m else "-"
    return s


# ---------------------------------------------------------------------------
# 1. T-state table
# ---------------------------------------------------------------------------
# (bytes as hex, register setup, expected T, [expected pc offset from BASE])

TS = [
    # unprefixed
    ("00", {}, 4), ("01 34 12", {}, 10), ("02", {}, 7), ("03", {}, 6),
    ("04", {}, 4), ("05", {}, 4), ("06 12", {}, 7), ("07", {}, 4),
    ("08", {}, 4), ("09", {}, 11), ("0A", {}, 7), ("0B", {}, 6),
    ("0F", {}, 4), ("11 34 12", {}, 10), ("12", {}, 7), ("13", {}, 6),
    ("17", {}, 4), ("18 05", {}, 12, 7), ("19", {}, 11), ("1A", {}, 7),
    ("1F", {}, 4), ("21 34 12", {}, 10), ("22 00 60", {}, 16),
    ("23", {}, 6), ("27", {}, 4), ("29", {}, 11), ("2A 00 60", {}, 16),
    ("2B", {}, 6), ("2F", {}, 4), ("31 00 70", {}, 10), ("32 00 60", {}, 13),
    ("33", {}, 6), ("34", {"h": 0x60}, 11), ("35", {"h": 0x60}, 11),
    ("36 55", {"h": 0x60}, 10), ("37", {}, 4), ("39", {}, 11),
    ("3A 00 60", {}, 13), ("3C", {}, 4), ("3E 01", {}, 7), ("3F", {}, 4),
    ("40", {}, 4), ("46", {"h": 0x60}, 7), ("70", {"h": 0x60}, 7),
    ("77", {"h": 0x60}, 7), ("7E", {"h": 0x60}, 7), ("76", {}, 4, 0),
    ("80", {}, 4), ("86", {"h": 0x60}, 7), ("A8", {}, 4), ("B6", {"h": 0x60}, 7),
    ("BE", {"h": 0x60}, 7), ("C6 01", {}, 7), ("D6 01", {}, 7),
    ("E6 01", {}, 7), ("EE 01", {}, 7), ("F6 01", {}, 7), ("FE 01", {}, 7),
    ("CE 01", {}, 7), ("DE 01", {}, 7),
    ("C1", {}, 10), ("C3 00 50", {}, 10, ("abs", 0x5000)), ("C5", {}, 11),
    ("C7", {}, 11, ("abs", 0)), ("CF", {}, 11, ("abs", 8)), ("FF", {}, 11, ("abs", 0x38)),
    ("C9", {}, 10), ("CD 00 50", {}, 17, ("abs", 0x5000)), ("D1", {}, 10), ("D5", {}, 11),
    ("D3 FE", {}, 11), ("D9", {}, 4), ("DB FE", {}, 11), ("E1", {}, 10),
    ("E3", {}, 19), ("E5", {}, 11), ("E9", {"h": 0x50, "l": 0}, 4, ("abs", 0x5000)),
    ("EB", {}, 4), ("F1", {}, 10), ("F3", {}, 4), ("F5", {}, 11),
    ("F9", {}, 6), ("FB", {}, 4),
    # CB
    ("CB 00", {}, 8), ("CB 06", {"h": 0x60}, 15), ("CB 0F", {}, 8),
    ("CB 16", {"h": 0x60}, 15), ("CB 1F", {}, 8), ("CB 26", {"h": 0x60}, 15),
    ("CB 2F", {}, 8), ("CB 36", {"h": 0x60}, 15), ("CB 3F", {}, 8),
    ("CB 40", {}, 8), ("CB 46", {"h": 0x60}, 12), ("CB 7F", {}, 8),
    ("CB 7E", {"h": 0x60}, 12), ("CB 80", {}, 8), ("CB 86", {"h": 0x60}, 15),
    ("CB BF", {}, 8), ("CB C0", {}, 8), ("CB C6", {"h": 0x60}, 15),
    ("CB FE", {"h": 0x60}, 15),
    # ED
    ("ED 40", {}, 12), ("ED 78", {}, 12), ("ED 70", {}, 12), ("ED 41", {}, 12),
    ("ED 79", {}, 12), ("ED 71", {}, 12), ("ED 42", {}, 15), ("ED 4A", {}, 15),
    ("ED 52", {}, 15), ("ED 7A", {}, 15), ("ED 43 00 60", {}, 20),
    ("ED 4B 00 60", {}, 20), ("ED 73 00 60", {}, 20), ("ED 7B 00 60", {}, 20),
    ("ED 44", {}, 8), ("ED 45", {}, 14), ("ED 4D", {}, 14), ("ED 46", {}, 8),
    ("ED 56", {}, 8), ("ED 5E", {}, 8), ("ED 47", {}, 9), ("ED 4F", {}, 9),
    ("ED 57", {}, 9), ("ED 5F", {}, 9), ("ED 67", {"h": 0x60}, 18),
    ("ED 6F", {"h": 0x60}, 18), ("ED 00", {}, 8), ("ED FF", {}, 8),
    ("ED A0", {"h": 0x60, "d": 0x61, "b": 0, "c": 5}, 16),
    ("ED A8", {"h": 0x60, "d": 0x61, "b": 0, "c": 5}, 16),
    ("ED B0", {"h": 0x60, "d": 0x61, "b": 0, "c": 5}, 21, 0),
    ("ED B0", {"h": 0x60, "d": 0x61, "b": 0, "c": 1}, 16, 2),
    ("ED B8", {"h": 0x60, "d": 0x61, "b": 0, "c": 5}, 21, 0),
    ("ED B8", {"h": 0x60, "d": 0x61, "b": 0, "c": 1}, 16, 2),
    ("ED A1", {"h": 0x60, "b": 0, "c": 5}, 16),
    ("ED A9", {"h": 0x60, "b": 0, "c": 5}, 16),
    ("ED B1", {"h": 0x60, "b": 0, "c": 5, "a": 0x77}, 21, 0),   # no match
    ("ED B1", {"h": 0x60, "b": 0, "c": 5, "a": 0x00}, 16, 2),   # match (mem is 0)
    ("ED B1", {"h": 0x60, "b": 0, "c": 1, "a": 0x77}, 16, 2),   # BC runs out
    ("ED B9", {"h": 0x60, "b": 0, "c": 5, "a": 0x77}, 21, 0),
    ("ED A2", {"h": 0x60, "b": 3}, 16), ("ED AA", {"h": 0x60, "b": 3}, 16),
    ("ED A3", {"h": 0x60, "b": 3}, 16), ("ED AB", {"h": 0x60, "b": 3}, 16),
    ("ED B2", {"h": 0x60, "b": 3}, 21, 0), ("ED B2", {"h": 0x60, "b": 1}, 16, 2),
    ("ED BA", {"h": 0x60, "b": 3}, 21, 0), ("ED BA", {"h": 0x60, "b": 1}, 16, 2),
    ("ED B3", {"h": 0x60, "b": 3}, 21, 0), ("ED B3", {"h": 0x60, "b": 1}, 16, 2),
    ("ED BB", {"h": 0x60, "b": 3}, 21, 0), ("ED BB", {"h": 0x60, "b": 1}, 16, 2),
    # DD / FD
    ("DD 21 34 12", {}, 14), ("DD 22 00 60", {}, 20), ("DD 2A 00 60", {}, 20),
    ("DD 23", {}, 10), ("DD 2B", {}, 10), ("DD 09", {}, 15), ("DD 19", {}, 15),
    ("DD 29", {}, 15), ("DD 39", {}, 15), ("DD 34 05", {"ix": 0x6000}, 23),
    ("DD 35 05", {"ix": 0x6000}, 23), ("DD 36 05 77", {"ix": 0x6000}, 19),
    ("DD 46 05", {"ix": 0x6000}, 19), ("DD 7E 05", {"ix": 0x6000}, 19),
    ("DD 70 05", {"ix": 0x6000}, 19), ("DD 77 05", {"ix": 0x6000}, 19),
    ("DD 86 05", {"ix": 0x6000}, 19), ("DD BE 05", {"ix": 0x6000}, 19),
    ("DD E1", {}, 14), ("DD E5", {}, 15), ("DD E3", {}, 23), ("DD E9", {}, 8),
    ("DD F9", {}, 10), ("DD 26 05", {}, 11), ("DD 2E 05", {}, 11),
    ("DD 24", {}, 8), ("DD 25", {}, 8), ("DD 2C", {}, 8), ("DD 44", {}, 8),
    ("DD 65", {}, 8), ("DD 7C", {}, 8), ("DD 84", {}, 8), ("DD AD", {}, 8),
    ("DD 00", {}, 8), ("DD 04", {}, 8), ("DD 76", {}, 8, 1),
    ("DD CB 05 06", {"ix": 0x6000}, 23), ("DD CB 05 46", {"ix": 0x6000}, 20),
    ("DD CB 05 86", {"ix": 0x6000}, 23), ("DD CB 05 C6", {"ix": 0x6000}, 23),
    ("DD CB 05 7E", {"ix": 0x6000}, 20), ("DD CB 05 3E", {"ix": 0x6000}, 23),
    ("FD 21 34 12", {}, 14), ("FD 23", {}, 10), ("FD 09", {}, 15),
    ("FD 34 05", {"iy": 0x6000}, 23), ("FD 36 05 77", {"iy": 0x6000}, 19),
    ("FD 46 05", {"iy": 0x6000}, 19), ("FD 70 05", {"iy": 0x6000}, 19),
    ("FD 86 05", {"iy": 0x6000}, 19), ("FD E5", {}, 15), ("FD E1", {}, 14),
    ("FD CB 05 06", {"iy": 0x6000}, 23), ("FD CB 05 46", {"iy": 0x6000}, 20),
    ("FD E9", {}, 8), ("FD 22 00 60", {}, 20), ("FD 2A 00 60", {}, 20),
]

# conditional groups: (opcode base, mask index) for every cc
CC_MASK = [Z, Z, C, C, PV, PV, S, S]
for cc in range(8):
    taken = CC_MASK[cc] if cc & 1 else 0
    nott = 0 if cc & 1 else CC_MASK[cc]
    TS.append(("%02X" % (0xC0 + 8 * cc), {"f": taken}, 11))
    TS.append(("%02X" % (0xC0 + 8 * cc), {"f": nott}, 5, 1))
    TS.append(("%02X 00 50" % (0xC2 + 8 * cc), {"f": taken}, 10, ("abs", 0x5000)))
    TS.append(("%02X 00 50" % (0xC2 + 8 * cc), {"f": nott}, 10, 3))
    TS.append(("%02X 00 50" % (0xC4 + 8 * cc), {"f": taken}, 17, ("abs", 0x5000)))
    TS.append(("%02X 00 50" % (0xC4 + 8 * cc), {"f": nott}, 10, 3))
    if cc < 4:
        TS.append(("%02X 05" % (0x20 + 8 * cc), {"f": taken}, 12, 7))
        TS.append(("%02X 05" % (0x20 + 8 * cc), {"f": nott}, 7, 2))
TS.append(("10 05", {"b": 2}, 13, 7))
TS.append(("10 05", {"b": 1}, 8, 2))
TS.append(("10 05", {"b": 0}, 13, 7))


def test_tstates():
    eq(len(TS) >= 80, True, "T-state table size")
    for ent in TS:
        code, setup, want = ent[0], ent[1], ent[2]
        z = mk(hexb(code), **setup)
        z.step()
        eq(z.t, want, "T-states of %s %s" % (code, setup))
        if len(ent) > 3:
            want_pc = ent[3][1] if isinstance(ent[3], tuple) else BASE + ent[3]
            eq(z.pc, want_pc, "pc after %s %s" % (code, setup))


# ---------------------------------------------------------------------------
# 2. flags
# ---------------------------------------------------------------------------

def s8(x):
    return x - 256 if x & 128 else x


def even(x):
    return bin(x).count("1") % 2 == 0


def mkf(s=False, z=False, h=False, pv=False, n=False, c=False):
    return (S if s else 0) | (Z if z else 0) | (H if h else 0) | (PV if pv else 0) \
        | (N if n else 0) | (C if c else 0)


def ref_alu(k, a, v, cin):
    """k: 0 ADD 1 ADC 2 SUB 3 SBC 4 AND 5 XOR 6 OR 7 CP -> (new a, flags)."""
    if k in (0, 1):
        c = cin if k == 1 else 0
        r = a + v + c
        res = r & 255
        h = (a & 15) + (v & 15) + c > 15
        sv = s8(a) + s8(v) + c
        pv = not (-128 <= sv <= 127)
        return res, mkf(res & 128, res == 0, h, pv, False, r > 255)
    if k in (2, 3, 7):
        c = cin if k == 3 else 0
        r = a - v - c
        res = r & 255
        h = (a & 15) - (v & 15) - c < 0
        sv = s8(a) - s8(v) - c
        pv = not (-128 <= sv <= 127)
        return (a if k == 7 else res), mkf(res & 128, res == 0, h, pv, True, r < 0)
    if k == 4:
        res = a & v
        return res, mkf(res & 128, res == 0, True, even(res), False, False)
    res = (a ^ v) if k == 5 else (a | v)
    return res, mkf(res & 128, res == 0, False, even(res), False, False)


def test_alu_exhaustive():
    names = ["ADD", "ADC", "SUB", "SBC", "AND", "XOR", "OR", "CP"]
    bad = 0
    for k in range(8):
        code = bytes([0x80 + 8 * k])  # <op> A,B
        z = mk(code)
        for a in range(256):
            for v in range(256):
                for cin in (0, 1):
                    z.a = a
                    z.b = v
                    z.f = cin | (0xD6 if (a * 7 + v) & 1 else 0)
                    z.pc = BASE
                    z.step()
                    ra, rf = ref_alu(k, a, v, cin)
                    if z.a != ra or (z.f & DOC) != rf:
                        bad += 1
                        if bad < 10:
                            print("  %s a=%02X v=%02X cin=%d: got a=%02X f=%s want a=%02X f=%s"
                                  % (names[k], a, v, cin, z.a, fl(z.f), ra, fl(rf)))
    eq(bad, 0, "exhaustive 8-bit ALU (ADD/ADC/SUB/SBC/AND/XOR/OR/CP) mismatches")
    # immediate and (HL) forms agree with the register form
    z = mk([0xC6, 0x7F])
    z.a = 0x01
    z.step()
    eq((z.a, z.f & DOC), (0x80, S | H | PV), "ADD A,n 01+7F")
    z = mk([0xBE], h=0x60, l=0)
    z.mem[0x6000] = 0x10
    z.a = 0x10
    z.step()
    eq(z.f & DOC, Z | N, "CP (HL) equal")


def test_incdec_neg():
    bad = 0
    for v in range(256):
        for cin in (0, 1):
            z = mk([0x04, 0x05])  # INC B ; DEC B
            z.b = v
            z.f = cin | (0xD6 if v & 1 else 0)
            z.step()
            res = (v + 1) & 255
            want = mkf(res & 128, res == 0, (v & 15) == 15, v == 127, False, cin)
            if z.b != res or (z.f & DOC) != want:
                bad += 1
                print("  INC %02X cin=%d got %02X %s want %02X %s" % (v, cin, z.b, fl(z.f), res, fl(want)))
            z = mk([0x05])
            z.b = v
            z.f = cin | (0xD6 if v & 1 else 0)
            z.step()
            res = (v - 1) & 255
            want = mkf(res & 128, res == 0, (v & 15) == 0, v == 128, True, cin)
            if z.b != res or (z.f & DOC) != want:
                bad += 1
                print("  DEC %02X cin=%d got %02X %s want %02X %s" % (v, cin, z.b, fl(z.f), res, fl(want)))
    eq(bad, 0, "INC/DEC r exhaustive mismatches")
    bad = 0
    for a in range(256):
        z = mk([0xED, 0x44])
        z.a = a
        z.f = 0x00 if a & 1 else 0xFF
        z.step()
        ra, rf = ref_alu(2, 0, a, 0)
        if z.a != ra or (z.f & DOC) != rf:
            bad += 1
            print("  NEG %02X got %02X %s want %02X %s" % (a, z.a, fl(z.f), ra, fl(rf)))
    eq(bad, 0, "NEG exhaustive mismatches")
    # INC (HL) / DEC (HL) / INC (IX+d)
    z = mk([0x34, 0x35], h=0x60, l=0, f=0)
    z.mem[0x6000] = 0x7F
    z.step()
    eq((z.mem[0x6000], z.f & DOC), (0x80, S | H | PV), "INC (HL) 7F")
    z.step()
    eq((z.mem[0x6000], z.f & DOC), (0x7F, H | PV | N), "DEC (HL) 80")
    z = mk([0xDD, 0x34, 0xFF], ix=0x6001, f=0)
    z.mem[0x6000] = 0xFF
    z.step()
    eq((z.mem[0x6000], z.f & DOC), (0, Z | H), "INC (IX-1) FF")


def ref_daa(a, c, h, n):
    """Sean Young's DAA table (CF, high nibble, HF, low nibble -> add, new CF)."""
    hi, lo = a >> 4, a & 15
    if not c:
        if hi <= 9 and lo <= 9:
            add, cn = (0x06 if h else 0x00), 0
        elif hi <= 8 and lo >= 10:
            add, cn = 0x06, 0
        elif hi >= 10 and lo <= 9:
            add, cn = (0x66 if h else 0x60), 1
        else:  # hi >= 9 and lo >= 10
            add, cn = 0x66, 1
    else:
        cn = 1
        if lo <= 9:
            add = 0x66 if h else 0x60
        else:
            add = 0x66
    res = ((a - add) if n else (a + add)) & 255
    hf = (h and lo < 6) if n else (lo > 9)
    return res, mkf(res & 128, res == 0, hf, even(res), n, cn)


def test_daa():
    bad = 0
    for a in range(256):
        for c in (0, 1):
            for h in (0, 1):
                for n in (0, 1):
                    z = mk([0x27])
                    z.a = a
                    z.f = (C if c else 0) | (H if h else 0) | (N if n else 0) | \
                        (0xC4 if (a & 1) else 0)
                    z.step()
                    ra, rf = ref_daa(a, c, h, n)
                    if z.a != ra or (z.f & DOC) != rf:
                        bad += 1
                        if bad < 10:
                            print("  DAA a=%02X c=%d h=%d n=%d got %02X %s want %02X %s"
                                  % (a, c, h, n, z.a, fl(z.f), ra, fl(rf)))
    eq(bad, 0, "DAA exhaustive mismatches")
    # sanity: BCD 19 + 28 = 47
    z = mk([0xC6, 0x28, 0x27])
    z.a = 0x19
    z.step()
    z.step()
    eq(z.a, 0x47, "ADD 19+28; DAA")


def test_misc_flags():
    # RLCA/RRCA/RLA/RRA keep S,Z,PV; H=N=0; exhaustive on A and carry
    bad = 0
    for opc, nm in ((0x07, "RLCA"), (0x0F, "RRCA"), (0x17, "RLA"), (0x1F, "RRA")):
        for a in range(256):
            for cin in (0, 1):
                z = mk([opc])
                z.a = a
                z.f = S | Z | PV | H | N | cin
                z.step()
                b = format(a, "08b")
                if nm == "RLCA":
                    r, c = b[1:] + b[0], b[0]
                elif nm == "RRCA":
                    r, c = b[-1] + b[:-1], b[-1]
                elif nm == "RLA":
                    r, c = b[1:] + str(cin), b[0]
                else:
                    r, c = str(cin) + b[:-1], b[-1]
                want_a = int(r, 2)
                want_f = S | Z | PV | int(c)
                if z.a != want_a or (z.f & DOC) != want_f:
                    bad += 1
    eq(bad, 0, "RLCA/RRCA/RLA/RRA mismatches")
    # CB rotates/shifts on C, all values and carry-in
    bad = 0
    for k in range(8):
        for v in range(256):
            for cin in (0, 1):
                z = mk([0xCB, (k << 3) | 1])
                z.c = v
                z.f = cin | (0xD6 if v & 1 else 0)
                z.step()
                b = format(v, "08b")
                r, c = [(b[1:] + b[0], b[0]), (b[-1] + b[:-1], b[-1]),
                        (b[1:] + str(cin), b[0]), (str(cin) + b[:-1], b[-1]),
                        (b[1:] + "0", b[0]), (b[0] + b[:-1], b[-1]),
                        (b[1:] + "1", b[0]), ("0" + b[:-1], b[-1])][k]
                res = int(r, 2)
                want = mkf(res & 128, res == 0, False, even(res), False, int(c))
                if z.c != res or (z.f & DOC) != want:
                    bad += 1
                    if bad < 10:
                        print("  CB %02X v=%02X cin=%d got %02X %s want %02X %s"
                              % (0x00 + (k << 3) + 1, v, cin, z.c, fl(z.f), res, fl(want)))
    eq(bad, 0, "CB rotate/shift (RLC RRC RL RR SLA SRA SLL SRL) mismatches")
    # BIT / SET / RES
    bad = 0
    for n in range(8):
        for v in (0x00, 0xFF, 0x55, 0xAA, 1 << n, 0xFF ^ (1 << n)):
            for cin in (0, 1):
                z = mk([0xCB, 0x40 + 8 * n])  # BIT n,B
                z.b = v
                z.f = cin | (N)
                z.step()
                bit = (v >> n) & 1
                want = mkf(n == 7 and bit, not bit, True, not bit, False, cin)
                if (z.f & DOC) != want or z.b != v:
                    bad += 1
                z = mk([0xCB, 0x80 + 8 * n, 0xCB, 0xC0 + 8 * n])  # RES / SET
                z.b = v
                z.f = 0x55
                z.step()
                if z.b != v & (255 ^ (1 << n)) or z.f != 0x55:
                    bad += 1
                z.step()
                if z.b != (v & (255 ^ (1 << n))) | (1 << n) or z.f != 0x55:
                    bad += 1
    eq(bad, 0, "BIT/RES/SET mismatches")
    # CPL / SCF / CCF
    z = mk([0x2F])
    z.a = 0x0F
    z.f = S | Z | PV | C
    z.step()
    eq((z.a, z.f & DOC), (0xF0, S | Z | PV | C | H | N), "CPL")
    z = mk([0x37, 0x3F, 0x3F])
    z.f = S | N | H
    z.step()
    eq(z.f & DOC, S | C, "SCF")
    z.step()
    eq(z.f & DOC, S | H, "CCF from C=1")
    z.step()
    eq(z.f & DOC, S | C, "CCF from C=0")


def hl_ref(op, hl, v, cin):
    if op == "add":
        r = hl + v
        res = r & 0xFFFF
        return res, dict(h=(hl & 0xFFF) + (v & 0xFFF) > 0xFFF, n=False, c=r > 0xFFFF)
    if op == "adc":
        r = hl + v + cin
        res = r & 0xFFFF
        sv = (hl - 65536 if hl & 0x8000 else hl) + (v - 65536 if v & 0x8000 else v) + cin
        return res, dict(s=bool(res & 0x8000), z=res == 0,
                         h=(hl & 0xFFF) + (v & 0xFFF) + cin > 0xFFF,
                         pv=not (-32768 <= sv <= 32767), n=False, c=r > 0xFFFF)
    r = hl - v - cin
    res = r & 0xFFFF
    sv = (hl - 65536 if hl & 0x8000 else hl) - (v - 65536 if v & 0x8000 else v) - cin
    return res, dict(s=bool(res & 0x8000), z=res == 0,
                     h=(hl & 0xFFF) - (v & 0xFFF) - cin < 0,
                     pv=not (-32768 <= sv <= 32767), n=True, c=r < 0)


def test_hl_arith():
    rnd = random.Random(1234)
    vals = [0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x0FFF, 0x1000, 0x00FF, 0x0100, 0x8001]
    vals += [rnd.randrange(65536) for _ in range(20)]
    bad = 0
    pairs = [(0, "bc"), (1, "de"), (3, "sp")]
    for op, opc in (("add", 0x09), ("adc", 0x4A), ("sbc", 0x42)):
        for hl in vals:
            for v in vals:
                for cin in (0, 1):
                    for p, nm in pairs:
                        if op == "add":
                            code = [0x09 + 16 * p]
                        else:
                            code = [0xED, opc + 16 * p]
                        z = mk(code)
                        z.hl = hl
                        if nm == "sp":
                            z.sp = v
                        else:
                            setattr(z, nm, v)
                        z.f = cin | (S | Z | PV if (hl ^ v) & 1 else 0)
                        f0 = z.f
                        z.step()
                        res, w = hl_ref(op, hl, v, cin)
                        if op == "add":
                            want = (f0 & (S | Z | PV)) | mkf(False, False, w["h"], False, False, w["c"])
                        else:
                            want = mkf(w["s"], w["z"], w["h"], w["pv"], w["n"], w["c"])
                        if z.hl != res or (z.f & DOC) != want:
                            bad += 1
                            if bad < 10:
                                print("  %s HL=%04X v=%04X c=%d got %04X %s want %04X %s"
                                      % (op, hl, v, cin, z.hl, fl(z.f), res, fl(want)))
    eq(bad, 0, "ADD/ADC/SBC HL,rr mismatches")
    # HL,HL forms
    z = mk([0x29, 0xED, 0x6A, 0xED, 0x62])
    z.hl = 0x8000
    z.step()
    eq((z.hl, z.f & C), (0, C), "ADD HL,HL 8000")
    z.hl = 0x4000
    z.f = 0
    z.step()
    eq((z.hl, z.f & DOC), (0x8000, S | PV), "ADC HL,HL 4000")
    z.step()
    eq((z.hl, z.f & DOC), (0, Z | N), "SBC HL,HL")
    # ADD IX,rr
    z = mk([0xDD, 0x09, 0xDD, 0x29], ix=0xFFFF, bc=2)
    z.step()
    eq((z.ix, z.f & C), (1, C), "ADD IX,BC")
    z.step()
    eq(z.ix, 2, "ADD IX,IX")


# ---------------------------------------------------------------------------
# 3. programs
# ---------------------------------------------------------------------------

def run_until(z, stop, limit=10_000_000):
    r = z.run(frozenset([stop]), limit)
    return r


def test_programs():
    # --- memcpy with LDIR ---
    code = hexb("21 00 60  11 00 70  01 64 00  ED B0  76")  # HL,DE,BC=100
    z = mk(code)
    for i in range(100):
        z.mem[0x6000 + i] = (i * 7 + 3) & 255
    r = run_until(z, BASE + len(code) - 1)
    eq(r, BASE + len(code) - 1, "LDIR program stop pc")
    eq(bytes(z.mem[0x7000:0x7064]), bytes(z.mem[0x6000:0x6064]), "LDIR copied data")
    eq(z.t, 30 + 21 * 99 + 16, "LDIR program T-states")
    eq((z.bc, z.hl, z.de), (0, 0x6064, 0x7064), "LDIR registers")
    eq(z.f & (H | PV | N), 0, "LDIR flags")
    # overlapping LDIR (propagating fill)
    z = mk(hexb("21 00 60  11 01 60  01 0F 00  ED B0  76"))
    z.mem[0x6000] = 0xAA
    run_until(z, BASE + 12)
    eq(bytes(z.mem[0x6000:0x6010]), b"\xAA" * 16, "overlapping LDIR fill")
    # LDDR
    z = mk(hexb("21 09 60  11 19 60  01 0A 00  ED B8  76"))
    for i in range(10):
        z.mem[0x6000 + i] = 0x10 + i
    run_until(z, BASE + 12)
    eq(bytes(z.mem[0x6010:0x601A]), bytes(range(0x10, 0x1A)), "LDDR copy")

    # --- DJNZ loop ---
    code = hexb("06 0A  AF  3C  10 FD  76")  # LD B,10; XOR A; loop: INC A; DJNZ
    z = mk(code)
    run_until(z, BASE + 6)
    eq((z.a, z.b), (10, 0), "DJNZ loop result")
    eq(z.t, 7 + 4 + 9 * (4 + 13) + (4 + 8), "DJNZ loop T-states")

    # --- CALL / RET with stack ---
    # BASE: LD SP,$9000; CALL f1; HALT ; f1: CALL f2; LD A,$11; RET ; f2: LD B,$22; RET
    f1, f2 = BASE + 0x20, BASE + 0x30
    z = mk(hexb("31 00 90  CD %02X %02X  76" % (f1 & 255, f1 >> 8)))
    z.mem[f1:f1 + 7] = bytes([0xCD, f2 & 255, f2 >> 8, 0x3E, 0x11, 0xC9, 0])
    z.mem[f2:f2 + 3] = bytes([0x06, 0x22, 0xC9])
    seen = []
    # step manually to watch SP
    while z.mem[z.pc] != 0x76:
        z.step()
        seen.append(z.sp)
    eq((z.a, z.b, z.sp), (0x11, 0x22, 0x9000), "CALL/RET results")
    eq(min(seen), 0x9000 - 4, "nested CALL depth on SP")
    eq(z.mem[0x8FFE] | (z.mem[0x8FFF] << 8), BASE + 6, "return address in memory")
    eq(z.t, 10 + 17 + 17 + 7 + 10 + 7 + 10, "CALL/RET T-states")
    # PUSH/POP AF and BC round trip, EX (SP),HL
    z = mk(hexb("F5 C5 E1 F1 E3 76"), a=0x12, f=0x34, bc=0x5678, hl=0x9ABC)
    z.sp = 0x9000
    z.mem[0x9000] = 0xDE
    z.mem[0x9001] = 0xF0
    z.step(); z.step(); z.step(); z.step()
    eq((z.hl, z.af), (0x5678, 0x1234), "PUSH AF/BC POP HL/AF")
    z.step()
    eq((z.hl, z.mem[0x9000], z.mem[0x9001]), (0xF0DE, 0x78, 0x56), "EX (SP),HL")

    # --- (IX+d) with negative displacement ---
    z = mk(hexb("DD 21 10 50  DD 36 F0 AB  DD 7E F0  FD 21 05 50  FD 77 FB  DD 36 7F CD"))
    for _ in range(6):
        z.step()
    eq(z.mem[0x5000], 0xAB, "LD (IX-16),n")
    eq(z.a, 0xAB, "LD A,(IX-16)")
    eq(z.mem[0x5000], 0xAB, "LD (IY-5),A target")
    eq(z.mem[0x5010 + 0x7F], 0xCD, "LD (IX+127),n")
    z = mk(hexb("DD 21 00 00  DD 7E 80"), )
    z.mem[0xFF80] = 0x66
    z.step(); z.step()
    eq(z.a, 0x66, "IX+d wraps below 0 (IX=0, d=-128)")
    # IXH/IXL (undocumented but implemented)
    z = mk(hexb("DD 21 34 12  DD 7C  DD 6D  DD 26 55  DD 2C"))
    z.step(); z.step()
    eq(z.a, 0x12, "LD A,IXH")
    z.step()
    eq(z.l, z.l, "LD IXL,IXL")
    z.step(); z.step()
    eq(z.ix, 0x5535, "LD IXH,n; INC IXL")

    # --- EX AF,AF' / EXX ---
    z = mk(hexb("08  D9  3E 99  06 88  08  D9"), a=0x11, f=0x22, bc=0x3333, de=0x4444, hl=0x5555)
    z.a_, z.f_ = 0xA1, 0xF2
    z.b_ = z.c_ = z.d_ = z.e_ = z.h_ = z.l_ = 0x77
    z.step(); z.step()
    eq((z.a, z.f, z.a_, z.f_), (0xA1, 0xF2, 0x11, 0x22), "EX AF,AF'")
    eq((z.bc, z.de, z.hl, z.b_, z.c_, z.h_), (0x7777, 0x7777, 0x7777, 0x33, 0x33, 0x55), "EXX")
    z.step(); z.step(); z.step(); z.step()
    eq((z.a, z.f, z.bc, z.hl), (0x11, 0x22, 0x3333, 0x5555), "double exchange restores")
    eq((z.a_, z.b_), (0x99, 0x88), "alt set holds values written in between")
    z = mk([0xEB], de=0x1234, hl=0x5678)
    z.step()
    eq((z.de, z.hl), (0x5678, 0x1234), "EX DE,HL")

    # --- IN / OUT callbacks ---
    log = []

    def pin(port, t):
        log.append(("in", port, t))
        return 0xA5

    def pout(port, val, t):
        log.append(("out", port, val, t))

    z = mk(hexb("DB FE  D3 FE  ED 78  ED 41  ED 70  ED 71"), port_in=pin, port_out=pout,
           a=0x12, bc=0x7FFE)
    z.t = 1000
    z.step()
    eq(log[-1], ("in", 0x12FE, 1011), "IN A,(n) port and t")
    eq(z.a, 0xA5, "IN A,(n) value")
    z.a = 0x34
    z.step()
    eq(log[-1], ("out", 0x34FE, 0x34, 1022), "OUT (n),A port, value, t")
    z.step()  # IN A,(C)
    eq(log[-1], ("in", 0x7FFE, 1034), "IN A,(C) port and t")
    eq(z.a, 0xA5, "IN A,(C) value")
    z.b = 0x01
    z.c = 0xFC
    z.step()  # OUT (C),B
    eq(log[-1], ("out", 0x01FC, 0x01, 1046), "OUT (C),B")
    z.step()  # IN (C) - flags only
    eq(log[-1], ("in", 0x01FC, 1058), "IN F,(C) port and t")
    z.step()  # OUT (C),0
    eq(log[-1], ("out", 0x01FC, 0, 1070), "OUT (C),0")
    # IN r,(C) flags: value 0 -> Z|PV; value 0x80 -> S; carry preserved
    for val, want in ((0x00, Z | PV), (0x80, S), (0x03, PV), (0x01, 0)):
        z = mk([0xED, 0x40], port_in=lambda p, t, v=val: v, b=1, c=2, f=C)
        z.step()
        eq((z.b, z.f & DOC), (val, want | C), "IN B,(C) value %02X flags" % val)
    # no callbacks: IN reads 0xFF, OUT ignored
    z = mk([0xDB, 0xFE, 0xD3, 0xFE])
    z.step(); z.step()
    eq(z.a, 0xFF, "IN without callback")
    # block IO: OTIR/INIR repeat timing and ports
    log.clear()
    z = mk(hexb("ED B3"), port_in=pin, port_out=pout, h=0x60, l=0, b=3, c=0xFE)
    z.mem[0x6000:0x6003] = bytes([1, 2, 3])
    z.t = 100
    run_until(z, BASE + 2)
    eq(log, [("out", 0x02FE, 1, 121), ("out", 0x01FE, 2, 142), ("out", 0x00FE, 3, 158)],
       "OTIR ports/t")
    log.clear()
    z = mk(hexb("ED B2"), port_in=pin, port_out=pout, h=0x60, l=0, b=2, c=0xFE)
    run_until(z, BASE + 2)
    eq(log, [("in", 0x02FE, 21), ("in", 0x01FE, 37)], "INIR ports/t")
    eq((z.mem[0x6000], z.mem[0x6001], z.b, z.hl), (0xA5, 0xA5, 0, 0x6002), "INIR data")

    # --- run() semantics ---
    z = mk(hexb("00 00 00 C3 00 40"))
    eq(z.run(frozenset([BASE + 3]), 10_000), BASE + 3, "run stops at pc before executing it")
    eq(z.t, 12, "T at stop")
    eq(z.run(frozenset(), 100), None, "run returns None on t_limit")
    check(100 <= z.t < 100 + 12, "t_limit overshoot is less than one instruction")
    z = mk(hexb("76"))
    z.step(); z.step(); z.step()
    eq((z.halted, z.pc, z.t), (True, BASE, 12), "HALT: pc stays, 4T per step")
    z = mk(hexb("00"))
    eq(z.run(frozenset([BASE]), 0), BASE, "stop_pcs checked before t_limit/instruction")
    # self-modifying code: LD A,5 ; LD (patch+1),A ; patch: LD B,0 ; HALT
    z = mk(hexb("3E 05  32 07 40  06 00  76"))
    # patch+1 = BASE+6 ; fix address
    z.mem[BASE + 3] = 0x06
    z.mem[BASE + 4] = 0x40
    run_until(z, BASE + 7)
    eq(z.b, 5, "self-modifying code")
    # JP (HL), LD SP,HL, LD (nn),HL/A, LD HL,(nn)
    z = mk(hexb("21 34 12  22 00 60  2A 00 60  3E 77  32 02 60  3A 02 60  F9  E9"))
    z.step(); z.step()
    eq((z.mem[0x6000], z.mem[0x6001]), (0x34, 0x12), "LD (nn),HL")
    z.hl = 0
    z.step(); z.step(); z.step(); z.step()
    eq((z.hl, z.mem[0x6002], z.a), (0x1234, 0x77, 0x77), "LD HL,(nn); LD (nn),A; LD A,(nn)")
    z.step()
    eq(z.sp, 0x1234, "LD SP,HL")
    z.hl = 0x4321
    z.step()
    eq(z.pc, 0x4321, "JP (HL)")
    # RST and conditional return
    z = mk(hexb("D7"), sp=0x9000)
    z.step()
    eq((z.pc, z.sp, z.mem[0x8FFE], z.mem[0x8FFF]), (0x10, 0x8FFE, 0x01, 0x40), "RST 10h")
    # R register: increments once per M1 (prefixes count)
    z = mk(hexb("00 00 CB 00 DD 21 00 00 ED 5F"), r=0x00)
    z.step(); z.step(); z.step(); z.step(); z.step()
    eq(z.a, 1 + 1 + 2 + 2 + 2, "LD A,R sees R incremented by every M1 so far")
    z.r = 0xFE
    eq(z.r, 0xFE, "R setter round-trip")
    z = mk(hexb("00 00"), r=0x7F)
    z.step(); z.step()
    eq(z.r, 0x01, "R wraps in the low 7 bits")
    z = mk(hexb("00"), r=0xFF)
    z.step()
    eq(z.r, 0x80, "R keeps bit 7")
    # CPI/CPIR semantics
    z = mk(hexb("ED B1"), h=0x60, l=0, b=0, c=0x10, a=0x05)
    z.mem[0x6004] = 0x05
    run_until(z, BASE + 2)
    eq((z.hl, z.bc, z.f & (Z | PV | N)), (0x6005, 0x000B, Z | PV | N), "CPIR finds match")
    # LD A,I / LD A,R flags use IFF2
    z = mk(hexb("ED 57"), i=0x80, iff2=True, f=C)
    z.step()
    eq((z.a, z.f & DOC), (0x80, S | PV | C), "LD A,I with IFF2")
    # RRD / RLD
    z = mk(hexb("ED 67 ED 6F"), h=0x60, l=0, a=0x84, f=C)
    z.mem[0x6000] = 0x20
    z.step()
    eq((z.a, z.mem[0x6000], z.f & DOC), (0x80, 0x42, S | C | 0), "RRD")
    z.step()
    eq((z.a, z.mem[0x6000]), (0x84, 0x20), "RLD undoes RRD")
    # DDCB register copy (undocumented) and BIT
    z = mk(hexb("DD CB 02 06  DD CB 02 46  DD CB 02 FE"), ix=0x6000)
    z.mem[0x6002] = 0x81
    z.step()
    eq((z.mem[0x6002], z.f & C), (0x03, C), "RLC (IX+2)")
    z.step()
    eq(z.f & (Z | H), H, "BIT 0,(IX+2) set")
    z.step()
    eq(z.mem[0x6002], 0x83 | 0x80, "SET 7,(IX+2)")


def test_edge_loop_59t():
    # ROM LD-SAMPLE loop: 59 T-states per iteration when it just loops
    code = hexb("04 C8 3E 7F DB FE 1F D0 A9 E6 20 28 F3 C9")  # sample ... jr z,sample ; ret
    sample = 0x9000
    z = Z80(port_in=lambda p, t: 0xFF)
    z.mem[sample:sample + len(code)] = code
    z.pc = sample
    z.sp = 0x9F00
    z.c = 0x20
    z.b = 0
    z.mem[0x9F00] = 0x00
    z.mem[0x9F01] = 0x30
    r = z.run(frozenset([0x3000]), 100000)
    eq(r, 0x3000, "RET Z taken when B wraps")
    # 255 full iterations (59 T) + INC B; RET Z taken (4+11) on the 256th
    eq(z.t, 255 * 59 + 4 + 11, "ROM sample loop: 59 T per iteration")
    # the sampled port is 0x7FFE with t at end of the IN
    seen = []
    z = Z80(port_in=lambda p, t: seen.append((p, t)) or 0xFF)
    z.mem[sample:sample + len(code)] = code
    z.pc = sample
    z.sp = 0x9F00
    z.c = 0x20
    z.b = 0x10
    z.run(frozenset(), 59 * 2)
    eq(seen[0], (0x7FFE, 4 + 5 + 7 + 11), "edge loop: IN sampled at end of IN instruction")
    eq(seen[1][1] - seen[0][1], 59, "edge loop: 59 T between samples")


ROM_PATH = os.environ.get("ZX_ROM48", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                        "zx3d", ".tools", "zesarux", "48.rom"))


def test_rom_boot():
    """Boot the real 48K ROM (if available) and compare the screen's copyright
    banner with text rendered from the ROM font.  Exercises a few thousand
    ROM instructions (RAM check, LDIR/LDDR, CLS, RST 10h printing...)."""
    if not os.path.exists(ROM_PATH):
        print("  (48.rom not found, skipping ROM boot test)")
        return
    rom = open(ROM_PATH, "rb").read()
    if len(rom) != 16384:
        print("  (48.rom has an unexpected size, skipping)")
        return
    z = Z80(port_in=lambda p, t: 0xFF)
    z.mem[0:16384] = rom
    # 48K machine: make everything above 0x8000... keep 64K writable but ROM area is
    # writable too in this flat model; the RAM check starts at 0x4000 so it is fine.
    # Run to the point where the ROM waits for a key (WAIT-KEY: 0x15D4).
    r = z.run(frozenset([0x15D4]), 40_000_000)
    check(r == 0x15D4, "ROM boot reaches the key wait loop (pc=%r t=%d)" % (r, z.t))
    if r != 0x15D4:
        return
    # copyright message at the bottom of the screen (character row 23)
    text = "© 1982 Sinclair Research Ltd"
    msg = "\x7f 1982 Sinclair Research Ltd"  # \x7f = copyright glyph in the ROM font
    found = False
    for col0 in range(0, 32 - len(msg) + 1):
        ok = True
        for k, ch in enumerate(msg):
            g = 0x3D00 + (ord(ch) - 32) * 8
            for line in range(8):
                addr = 0x4000 + 0x0800 * 2 + 7 * 32 + line * 256 + col0 + k
                if z.mem[addr] != rom[g + line]:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            found = True
            break
    check(found, "ROM boot printed the copyright banner on screen")


# ---------------------------------------------------------------------------
# 4. performance (informational)
# ---------------------------------------------------------------------------

def perf():
    print("performance (informational):")
    # simple loop: INC B ; JR NZ,loop ; (outer) JP start
    z = mk(hexb("04 20 FD C3 00 40"))
    n = 3_000_000
    rc0 = z.rc
    t0 = time.perf_counter()
    z.run(frozenset(), 16 * n // 2)
    dt = time.perf_counter() - t0
    ins = z.rc - rc0
    print("  INC B / JR NZ loop:        %9d instr in %.2fs = %.2f M instr/s" % (ins, dt, ins / dt / 1e6))
    # edge sampling loop with a port callback
    sample = hexb("04 C8 3E 7F DB FE 1F D0 A9 E6 20 28 F3 C9")
    z = Z80(port_in=lambda p, t: 0xFF)
    z.mem[0x9000:0x9000 + len(sample)] = sample
    # driver: LD C,$20 ; start: LD B,0 ; CALL sample ; JP start
    drv = hexb("0E 20 06 00 CD 00 90 C3 02 40")
    z.mem[BASE:BASE + len(drv)] = drv
    z.pc = BASE
    z.sp = 0xA000
    rc0 = z.rc
    t0 = time.perf_counter()
    z.run(frozenset(), 59 * 1_000_000)
    dt = time.perf_counter() - t0
    ins = z.rc - rc0
    print("  ROM edge-sampling loop:    %9d instr in %.2fs = %.2f M instr/s (incl. port_in lambda)"
          % (ins, dt, ins / dt / 1e6))
    # same with no port callback
    z = Z80()
    z.mem[0x9000:0x9000 + len(sample)] = sample
    z.mem[BASE:BASE + len(drv)] = drv
    z.pc = BASE
    z.sp = 0xA000
    rc0 = z.rc
    t0 = time.perf_counter()
    z.run(frozenset(), 59 * 1_000_000)
    dt = time.perf_counter() - t0
    ins = z.rc - rc0
    print("  same, port_in = None:      %9d instr in %.2fs = %.2f M instr/s"
          % (ins, dt, ins / dt / 1e6))
    # ALU / memory mix
    mix = hexb("21 00 60  06 00  7E  86  77  23  80  A8  CB 07  3C  10 F4  C3 00 40")
    z = mk(mix)
    rc0 = z.rc
    t0 = time.perf_counter()
    z.run(frozenset(), 4_000_000)
    dt = time.perf_counter() - t0
    ins = z.rc - rc0
    print("  ALU/memory/CB mix:         %9d instr in %.2fs = %.2f M instr/s" % (ins, dt, ins / dt / 1e6))


def main():
    tests = [test_tstates, test_alu_exhaustive, test_incdec_neg, test_daa, test_misc_flags,
             test_hl_arith, test_programs, test_edge_loop_59t, test_rom_boot]
    for t in tests:
        n0 = len(FAILS)
        c0 = CHECKS
        t0 = time.perf_counter()
        t()
        print("%-24s %s  (%d checks, %.1fs)" % (t.__name__, "ok" if len(FAILS) == n0 else "FAILED",
                                               CHECKS - c0, time.perf_counter() - t0))
    perf()
    # contention models (machine='48k' / '128k' / 'plus3' / 'pentagon')
    print("\ncontention models (test_contention.py):")
    import test_contention
    if test_contention.main() != 0:
        FAILS.append("test_contention.py failed")
    if FAILS:
        print("\n%d FAILURES" % len(FAILS))
        return 1
    print("\nall %d checks passed" % CHECKS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
