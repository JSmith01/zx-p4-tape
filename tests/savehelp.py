"""Assemble src/p4save.asm into a small harness and run p4.save in sim/z80.py.

    prog = build(profile=570, parity=True)      # assembled once per config
    run = run_save(prog, data, block_id, group, machine=None)
    run.edges      T-state of every OUT to $FE (each one must flip MIC)
    run.carry      carry on return
    run.t          T-states of the whole call
"""

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'sim'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from z80 import Z80  # noqa: E402

SJASMPLUS = os.environ.get(
    'SJASMPLUS', os.path.join(os.path.dirname(ROOT), 'zx3d', '.tools', 'sjasmplus', 'sjasmplus'))
ORG = 0x8000
PARITY_BUF = 0xB000
STACK = 0xBFF0
SRC = 0x9001                    # unaligned source, uncontended


@dataclass
class Program:
    image: bytes
    sym: dict
    config: dict

    @property
    def code_size(self):
        """Bytes from p4.save to the end of p4.vars."""
        return self.sym['p4.vars'] + 14 - self.sym['p4.save']


def build(profile=570, parity=True, border=0, extra=''):
    lines = ['        ORG $%04X' % ORG,
             'P4_PROFILE EQU %d' % profile,
             'P4_SAVE_BORDER EQU %d' % border]
    if parity:
        lines.append('P4_SAVE_PARITY EQU $%04X' % PARITY_BUF)
    lines += [extra,
              'stub:   call p4.save',
              'stop:   jr stop',
              '        INCLUDE "%s"' % os.path.join(ROOT, 'src', 'p4save.asm')]
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, 'h.asm')
        with open(src, 'w') as f:
            f.write('\n'.join(lines) + '\n')
        out = os.path.join(d, 'h.bin')
        symf = os.path.join(d, 'h.sym')
        r = subprocess.run([SJASMPLUS, '--nologo', '--msg=war', '--raw=' + out,
                            '--sym=' + symf, src], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise RuntimeError('sjasmplus failed:\n' + r.stdout + r.stderr)
        image = open(out, 'rb').read()
        sym = {}
        for line in open(symf):
            name, _, val = line.partition(': EQU ')
            if val:
                sym[name.strip()] = int(val, 16)
    return Program(image, sym, dict(profile=profile, parity=parity, border=border))


@dataclass
class Run:
    edges: list = field(default_factory=list)
    values: list = field(default_factory=list)
    carry: bool = False
    t: int = 0
    stopped: bool = False


def run_save(prog, data, block_id, group, machine=None, src=SRC, length=None,
             t_limit=400_000_000):
    mem = bytearray(65536)
    mem[ORG:ORG + len(prog.image)] = prog.image
    mem[src:src + len(data)] = data
    run = Run()

    def port_out(port, value, t):
        if port & 1 == 0:
            run.edges.append(t)
            run.values.append(value)

    cpu = Z80(mem, port_out=port_out, machine=machine)
    cpu.sp = STACK
    cpu.pc = prog.sym['stub']
    cpu.ix = src
    cpu.de = len(data) if length is None else length
    cpu.a = block_id
    cpu.c = group
    stop = prog.sym['stop']
    run.stopped = cpu.run({stop}, t_limit) == stop
    run.carry = bool(cpu.f & 1)
    run.t = cpu.t
    run.mem = mem
    return run


def split_chunks(edges, silence=10_000):
    """Half-pulse lengths between edges, split where an interval is a silence
    (longer than any pulse). Returns (chunks, gaps)."""
    chunks, gaps, cur = [], [], []
    for a, b in zip(edges, edges[1:]):
        d = b - a
        if d > silence:
            chunks.append(cur)
            gaps.append(d)
            cur = []
        else:
            cur.append(d)
    chunks.append(cur)
    return chunks, gaps


def reference_chunks(data, block_id, group, profile, lead=1500, chunk_pilot=112):
    import p4format
    prof = p4format.PROFILES[str(profile)]
    out = []
    for k, (index, body) in enumerate(p4format.chunks(data, group)):
        p = [prof.pilot_half] * (lead if k == 0 else chunk_pilot)
        p += [prof.h, prof.h]
        for b in p4format.frame(block_id, index, body):
            p += p4format.byte_pulses(b, prof)
        out.append(p)
    return out
