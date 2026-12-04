"""Assemble the library into a test program and run p4.load on the Z80 core
against an EAR signal from channel.py.

The test program puts p4fast.asm at $8000, p4load.asm after it, a hook that
counts events, and a stub that calls p4.load or p4.resume with the registers
the test sets, then halts.
"""

from dataclasses import dataclass, field
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

from z80 import Z80                                     # noqa: E402

SJASMPLUS = Path(os.environ.get('SJASMPLUS', ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'))
WORK, PARBUF, STACK = 0xa800, 0x9800, 0xbe00   # work: up to $F60 bytes (guided and repair)
HOOK_LOG = 0xbf80          # events the hook saw: count, then the last 64 events
HINTS_SEEN = 0xbfd0        # guided: bit n set once hint n was reported


@dataclass(frozen=True)
class Options:
    profile: int = 570
    track: int = 1
    parity: int = 1
    guided: int = 0
    hook: int = 1           # assemble a counting hook
    abort_after: int = 0    # the hook stops the load after this many chunk events
    hook_delay: int = 0     # extra T-states the hook spends on every chunk event (x 26)
    repair: int = 0         # P4_REPAIR: mend bad chunks from their least certain symbols
    border: int = 0         # P4_LOAD_BORDER: ROM-like border stripes


_built = {}


def build(opt=Options()):
    if opt in _built:
        return _built[opt]
    lines = [f'P4_WORK equ ${WORK:04x}', f'P4_PROFILE equ {opt.profile}', f'P4_TRACK equ {opt.track}',
             f'P4_PARITY equ {opt.parity}', f'P4_GUIDED equ {opt.guided}', f'P4_REPAIR equ {opt.repair}',
             f'P4_LOAD_BORDER equ {opt.border}']
    if opt.parity:
        lines.append(f'P4_PARBUF equ ${PARBUF:04x}')
    if opt.hook:
        lines.append('P4_HOOK equ test_hook')
    lines += [
        '    org $8000',
        f'    INCLUDE "{ROOT}/src/p4fast.asm"',
        f'    INCLUDE "{ROOT}/src/p4load.asm"',
        'test_hook:',                       # A = event: log it, maybe stop
    ] + ([
        '    or a',
        '    jr nz,.busy_done',
        f'    ld bc,{opt.hook_delay}',
        '.busy:',
        '    dec bc',
        '    ld a,b',
        '    or c',
        '    jr nz,.busy',                     # 26 T a pass
        '    xor a',
        '.busy_done:',
    ] if opt.hook_delay else []) + [
        '    push af',
        f'    ld hl,${HOOK_LOG:04x}',
        '    inc (hl)',
        '    ld a,(hl)',
        '    and 63',
        '    inc a',
        '    ld e,a',
        '    ld d,0',
        '    add hl,de',
        '    pop af',
    ] + ([
        '    cp 1',                          # guided: log a hint as $10*hint + 1
        '    jr nz,.logged',
        '    push hl',
        '    ld a,(p4.hint)',
        '    ld b,a',
        '    inc b',
        '    xor a',
        '    scf',
        '.bit:',
        '    rla',
        '    djnz .bit',                      # A = 1 << hint
        f'    ld hl,${HINTS_SEEN:04x}',
        '    or (hl)',
        '    ld (hl),a',
        '    pop hl',
        '    ld a,(p4.hint)',
        '    add a,a',
        '    add a,a',
        '    add a,a',
        '    add a,a',
        '    or 1',
        '.logged:',
    ] if opt.guided else []) + [
        '    ld (hl),a',
        '    and 15',
        '    or a',
        '    ret nz',
        f'    ld a,{opt.abort_after}',
        '    or a',
        '    ret z',
        '    ld a,(p4.got)',
        f'    cp {opt.abort_after}',
        '    ccf',                           # carry once got >= abort_after
        '    ret',
        'stub_load:',
        '    call p4.load',
        '    halt',
        'stub_resume:',
        '    call p4.resume',
        '    halt',
    ]
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 't.asm'
        src.write_text('\n'.join(lines) + '\n')
        run = subprocess.run([str(SJASMPLUS), '--nologo', '--msg=war', f'--raw={tmp}/t.bin',
                              f'--sym={tmp}/t.sym', str(src)], capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(run.stdout + run.stderr)
        binary = (Path(tmp) / 't.bin').read_bytes()
        sym = {}
        for line in (Path(tmp) / 't.sym').read_text().splitlines():
            m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
            if m:
                sym[m.group(1)] = int(m.group(2), 16)
    _built[opt] = binary, sym
    return _built[opt]


class Ear:
    """port_in: bit 6 of an even port follows the edge list."""

    def __init__(self, edges, first):
        self.edges, self.first, self.i = edges, 1 if first else 0, 0

    def __call__(self, port, t):
        if port & 1:
            return 0xff
        edges, i, n = self.edges, self.i, len(self.edges)
        while i < n and edges[i] <= t:
            i += 1
        self.i = i
        return 0xbf | ((self.first ^ (i & 1)) << 6)


class Space:
    """Wrap a port_in: SPACE goes down once `ready()` turns true and comes up
    two frames later."""

    def __init__(self, port_in, ready, frame):
        self.port_in, self.ready, self.frame, self.down = port_in, ready, frame, None

    def __call__(self, port, t):
        v = self.port_in(port, t) if self.port_in else 0xff
        if port & 1 or not self.ready():
            return v
        if self.down is None:
            self.down = t
        if t < self.down + 2 * self.frame and not port & 0x8000:
            v &= 0xfe
        return v


def interrupt(cpu):
    """Take the frame interrupt, either at a HALT (cpu.pc on it), which runs
    4-T cycles until the frame starts (or once while the interrupt is still
    held, its first 32 T), or at once between two instructions. IM 1 or
    IM 2; the vector read finds $FF on the bus. Returns the T-states spent
    waiting. The pushes are not contended: the frame starts in the border."""
    if not cpu.iff1:
        raise RuntimeError(f'interrupt at {cpu.pc:04x} with interrupts off')
    frame, off = cpu.frame, cpu.frame_offset
    phase = (cpu.t + off) % frame
    if cpu.mem[cpu.pc] == 0x76:
        wait = 4 if phase < 32 else 4 * -(-(frame - phase) // 4)
        ret = (cpu.pc + 1) & 0xffff
    else:
        wait, ret = 0, cpu.pc
    cpu.t += wait
    cpu.sp = (cpu.sp - 2) & 0xffff
    cpu.mem[cpu.sp], cpu.mem[(cpu.sp + 1) & 0xffff] = ret & 255, ret >> 8
    cpu.iff1 = cpu.iff2 = cpu.halted = False
    if cpu.im == 2:
        v = cpu.i << 8 | 0xff
        cpu.pc = cpu.mem[v] | cpu.mem[(v + 1) & 0xffff] << 8
        cpu.t += 19
    else:
        cpu.pc = 0x38
        cpu.t += 13
    return wait


@dataclass
class Run:
    status: int             # A on return, or None if it never returned
    carry: bool
    cpu: object
    sym: dict
    hook_events: list = field(default_factory=list)

    @property
    def hints_seen(self):
        """Guided: the hint values the hook was told about."""
        return {n for n in range(4) if self.cpu.mem[HINTS_SEEN] >> n & 1}

    def mem(self, addr, n):
        return bytes(self.cpu.mem[addr:addr + n])

    def var(self, name):
        return self.cpu.mem[self.sym['p4.' + name]]


def make_cpu(signal, opt, machine=None, phase=0, mem=None, port_out=None):
    binary, sym = build(opt)
    edges, first, _ = signal
    cpu = Z80(port_in=Ear(edges, first), machine=machine) if machine else Z80(port_in=Ear(edges, first))
    cpu.port_out = port_out
    if machine:
        cpu.frame_offset = phase
    if mem is not None:
        cpu.mem[:] = mem
    cpu.mem[0x8000:0x8000 + len(binary)] = binary[:len(binary)]
    return cpu, sym


def load(signal, length, block_id=0xa4, group=0, opt=Options(), dest=0x6000, machine=None,
         phase=0, resume_from=None, extra_seconds=4.0, iy=0x5c3a, regs=None, port_out=None):
    """Call p4.load (or p4.resume with the memory of an earlier Run).
    port_out(port, value, t), if given, sees every OUT."""
    cpu, sym = make_cpu(signal, opt, machine, phase, resume_from.cpu.mem if resume_from else None,
                        port_out)
    if resume_from is None:
        cpu.mem[HOOK_LOG] = 0
        cpu.mem[HINTS_SEEN] = 0
    cpu.sp = STACK
    cpu.ix, cpu.iy = dest, iy
    cpu.d, cpu.e = length >> 8, length & 0xff
    cpu.a, cpu.c = block_id, group
    for k, v in (regs or {}).items():
        setattr(cpu, k, v)
    cpu.pc = sym['stub_resume' if resume_from else 'stub_load']
    halt = {sym['stub_load'] + 3, sym['stub_resume'] + 3}
    stop = cpu.run(frozenset(halt), signal[2] + int(extra_seconds * 3_546_900))
    count = cpu.mem[HOOK_LOG]
    events = [cpu.mem[HOOK_LOG + 1 + k] for k in range(min(count, 63))]
    if stop is None:
        return Run(None, False, cpu, sym, events)
    return Run(cpu.a, bool(cpu.f & 1), cpu, sym, events)
