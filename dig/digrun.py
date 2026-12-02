"""Assemble the digital loader and run it on the Z80 core against an EAR
signal: edge times in the machine's T-states, as sim/digital.py and
sim/channel.py give them.

The test program puts the loader at ORG ($8000), a stub that calls
dig.load and halts, and nothing else.
"""

from dataclasses import dataclass, field
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'dig')]

from z80 import Z80                                     # noqa: E402
import gen_loader                                       # noqa: E402

ORG = 0x8000
STACK = 0xbf00


def sjasmplus():
    env = os.environ.get('SJASMPLUS')
    if env:
        return env
    for parent in ROOT.parents:
        cand = parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'
        if cand.exists():
            return str(cand)
    raise RuntimeError('sjasmplus not found: set SJASMPLUS')


def assemble(source, org=ORG, extra=''):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 't.asm'
        src.write_text(f'    org ${org:04x}\n' + source + extra)
        run = subprocess.run([sjasmplus(), '--nologo', '--msg=war', f'--raw={tmp}/t.bin',
                              f'--sym={tmp}/t.sym', str(src)], capture_output=True, text=True)
        if run.returncode or 'error' in run.stdout.lower():
            raise RuntimeError(run.stdout + run.stderr)
        binary = (Path(tmp) / 't.bin').read_bytes()
        sym = {}
        for line in (Path(tmp) / 't.sym').read_text().splitlines():
            m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
            if m:
                sym[m.group(1)] = int(m.group(2), 16)
    return binary, sym


_built = {}


def build(profile='A3', **kw):
    key = (profile, tuple(sorted(kw.items())))
    if key not in _built:
        text, meta = gen_loader.build_asm(profile, **kw)
        stub = '\nstub:\n    call dig.load\n    halt\n'
        binary, sym = assemble(text, extra=stub)
        if ORG + len(binary) > 0xc000:
            raise RuntimeError('the loader runs past $BFFF')
        _built[key] = binary, sym, meta, text
    return _built[key]


class Ear:
    """port_in: bit 6 of an even port follows the edge list; keys held down
    pull their bits low on the rows their port selects. Logs every read of
    an even port as (t, level) when `log` is a list."""

    def __init__(self, edges, first, keys=(), log=None):
        self.edges, self.first, self.i = edges, 1 if first else 0, 0
        self.keys = keys                    # [(row 0-7, bit 0-4)]
        self.log = log

    def __call__(self, port, t):
        if port & 1:
            return 0xff
        edges, i, n = self.edges, self.i, len(self.edges)
        while i < n and edges[i] <= t:
            i += 1
        self.i = i
        level = self.first ^ (i & 1)
        v = 0xbf | level << 6
        for row, bit in self.keys:
            if not port >> (8 + row) & 1:
                v &= ~(1 << bit)
        if self.log is not None:
            self.log.append((t, level))
        return v


@dataclass
class Run:
    status: int             # A on return, or None if it never returned
    carry: bool
    cpu: object
    sym: dict
    meta: dict
    log: list = field(default_factory=list)

    @property
    def ok(self):
        return self.carry and self.status == 0

    def mem(self, addr, n):
        return bytes(self.cpu.mem[addr:addr + n])

    def var(self, name, size=1):
        a = self.sym['dig.' + name]
        v = self.cpu.mem[a] | (self.cpu.mem[a + 1] << 8 if size == 2 else 0)
        return v - 256 if size == 1 and v > 127 else v

    @property
    def vcorr(self):
        return self.var('vcorr')


def load(signal, dest, length, profile='A3', machine=None, phase=0, keys=(), log=False,
         extra_seconds=1.0, mem=None, bank=None, **kw):
    """Call dig.load with IX = dest, DE = length on the edge list `signal`
    = (edges, first level, end T)."""
    binary, sym, meta, _ = build(profile, **kw)
    edges, first, end = signal
    lg = [] if log else None
    ear = Ear(edges, first, keys, lg)
    cpu = Z80(port_in=ear, machine=machine) if machine else Z80(port_in=ear)
    if machine:
        cpu.frame_offset = phase
        if bank is not None:
            cpu.bank_c000 = bank
    if mem is not None:
        cpu.mem[:] = mem
    cpu.mem[ORG:ORG + len(binary)] = binary
    cpu.sp = STACK
    cpu.ix = dest
    cpu.d, cpu.e = length >> 8, length & 0xff
    cpu.iy = 0x5c3a
    cpu.pc = sym['stub']
    stop = cpu.run(frozenset([sym['stub'] + 3]), int(end + extra_seconds * 3_546_900))
    if stop is None:
        return Run(None, False, cpu, sym, meta, lg or [])
    return Run(cpu.a, bool(cpu.f & 1), cpu, sym, meta, lg or [])
