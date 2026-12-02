"""The Z80 Reed-Solomon decoder (sim/rsdec.asm) against sim/rs.py, on the
T-state-exact core, with its timing.

    python3 sim/test_rsdec.py [--cases N]
"""

import argparse
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim')]

from harness import SJASMPLUS                           # noqa: E402
from z80 import Z80                                     # noqa: E402
import rs                                               # noqa: E402

RS_EXP, RS_W, RS_CW, RS_ERP, RS_MT, STACK = 0x9000, 0x9200, 0x9300, 0x9400, 0xa000, 0xbe00


def build(tables=0):
    src = f'''
RS_TABLES equ {tables}
RS_MT equ ${RS_MT:04x}
RS_EXP equ ${RS_EXP:04x}
RS_W equ ${RS_W:04x}
RS_CW equ ${RS_CW:04x}
RS_ERP equ ${RS_ERP:04x}
    org $8000
stub_init:
    call rs.init
    halt
stub_dec:
    call rs.decode
    halt
code_start:
    INCLUDE "{ROOT}/sim/rsdec.asm"
code_end:
'''
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / 't.asm'
        p.write_text(src)
        run = subprocess.run([str(SJASMPLUS), '--nologo', '--msg=war', f'--raw={tmp}/t.bin',
                              f'--sym={tmp}/t.sym', str(p)], capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(run.stdout + run.stderr)
        binary = (Path(tmp) / 't.bin').read_bytes()
        sym = {}
        for line in (Path(tmp) / 't.sym').read_text().splitlines():
            m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
            if m:
                sym[m.group(1)] = int(m.group(2), 16)
    return binary, sym


class Dec:
    def __init__(self, tables=0):
        self.tables = tables
        binary, self.sym = build(tables)
        self.size = self.sym['code_end'] - self.sym['code_start']
        mem = bytearray(65536)
        mem[0x8000:0x8000 + len(binary)] = binary
        self.cpu = Z80(mem)
        self.init_t = self.call('stub_init')
        for i in range(256):
            assert mem[RS_EXP + i] == rs.EXP[i], i
            if i:
                assert mem[RS_EXP + 256 + i] == rs.LOG[i], i
            for j in range(1, tables + 1):
                assert mem[RS_MT + 256 * (j - 1) + i] == rs.mul(i, rs.EXP[j]), (j, i)

    def call(self, label):
        cpu = self.cpu
        cpu.pc = self.sym[label]
        cpu.sp = STACK
        cpu.halted = False
        t0 = cpu.t
        stop = self.sym[label] + 3
        assert cpu.run({stop}, cpu.t + 50_000_000) == stop, label
        return cpu.t - t0

    def decode(self, cw, nsym, erasures=()):
        mem, s = self.cpu.mem, self.sym
        mem[RS_CW:RS_CW + len(cw)] = bytes(cw)
        mem[s['rs.n']] = len(cw)
        mem[s['rs.ns']] = nsym
        mem[s['rs.nf']] = len(erasures)
        mem[RS_ERP:RS_ERP + len(erasures)] = bytes(erasures)
        t = self.call('stub_dec')
        ok = not (self.cpu.f & 1)
        return (list(mem[RS_CW:RS_CW + len(cw)]) if ok else None), t


def check(dec, cases):
    rng = random.Random(7)
    agree = miscorrect = 0
    for case in range(cases):
        nsym = rng.choice([4, 8, 8, 16])
        n = rng.choice([nsym + 2, 131 + nsym, 131 + nsym, 255])
        k = n - nsym
        msg = [rng.randrange(256) for _ in range(k)]
        cw = msg + rs.encode(msg, nsym)
        f = rng.randrange(0, nsym + 1) if rng.random() < 0.4 else 0
        e = rng.randrange(0, (nsym - f) // 2 + 2)      # sometimes one too many
        e = min(e, n - f)
        where = rng.sample(range(n), e + f)
        bad = list(cw)
        for p in where[:e]:
            bad[p] ^= rng.randrange(1, 256)
        er = sorted(where[e:])
        for p in er[:len(er) // 2]:                   # half the erasures really wrong
            bad[p] ^= rng.randrange(1, 256)
        got, _ = dec.decode(bad, nsym, er)
        ref, _ = rs.decode(bad, nsym, er)
        if 2 * e + f <= nsym:
            assert got == cw, (dec.tables, case, n, nsym, e, f)
        if ref is not None and ref == cw:
            assert got == cw, (dec.tables, case, n, nsym, e, f, 'ref mended it')
        if got is not None and got != cw:
            miscorrect += 1
        agree += (got is None) == (ref is None)
    print(f'  {cases} cases: every case within 2e + f <= 2t mended; {agree} agree with the '
          f'reference on success; {miscorrect} wrong codewords past capacity')


def timing(dec):
    """T-states for one P4 codeword (131 frame bytes + 2t), worst of 5."""
    rng = random.Random(11)
    for nsym in (4, 8, 16):
        n = 131 + nsym
        msg = [rng.randrange(256) for _ in range(131)]
        cw = msg + rs.encode(msg, nsym)
        rows = []
        for e, f in [(0, 0), (1, 0), (nsym // 4, 0), (nsym // 2, 0), (0, nsym), (nsym // 4, nsym // 2)]:
            ts = []
            for _ in range(5):
                where = rng.sample(range(n), e + f)
                bad = list(cw)
                for p in where:
                    bad[p] ^= rng.randrange(1, 256)
                got, t = dec.decode(bad, nsym, sorted(where[e:]))
                assert got == cw
                ts.append(t)
            rows.append((e, f, max(ts)))
        print(f'  2t={nsym}: ' + ', '.join(f'{e} err + {f} eras: {t:,}' for e, f, t in rows))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cases', type=int, default=600)
    a = ap.parse_args()
    for tables in (0, 7, 15):
        dec = Dec(tables)
        print(f'RS_TABLES = {tables}: code {dec.size} bytes, tables {512 + 256 * tables} bytes, '
              f'work 241 bytes; tables built in {dec.init_t:,} T')
        check(dec, a.cases)
        timing(dec)


if __name__ == '__main__':
    main()
