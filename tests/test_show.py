"""The demo's show (example/w87/play.asm) on the Z80 core of each model,
started straight from memory with the screen and block in place, as the
demo leaves them after loading. For each model it checks that

- every pass of the sound loop takes exactly one scan line: the ULA never
  holds the CPU, so the pitch is steady (the 48K, 128K and +2A/+3 contend
  the screen and port $FE);
- every frame reaches its HALT before the next interrupt;
- what the beam shows of the figure in any frame is one whole picture, and
  the pictures follow each other in order;
- the tune's voices play the notes notes.py wrote, at the right times;
- a key stops it, and it returns to BASIC with SP, IY and HL' as it found
  them.

    python3 tests/test_show.py              # builds the example first
    python3 tests/test_show.py --sweep 48k  # find the sync delays for a model
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'example' / 'w87')]

import figure                                           # noqa: E402
import harness                                          # noqa: E402
import notes                                            # noqa: E402
from z80 import Z80                                     # noqa: E402

OUT = ROOT / 'build' / 'example'
ROM = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
RETURN = 0x7f00                                         # play's caller
LINE = {'48k': 224, '128k': 228, 'plus3': 228, 'pentagon': 224}
MODEL = {'48k': 0, '128k': 1, 'plus3': 1, 'pentagon': 2}            # play.asm's models table
FIRST = {'48k': 14335, '128k': 14361, 'plus3': 14365, 'pentagon': 14336}   # first display fetch


def load(out=OUT):
    info = json.loads((out / 'p4demo.json').read_text())
    sym = {}
    for line in (out / info['symbols']).read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    return ((out / info['boot']).read_bytes(), (out / info['code']).read_bytes(), info['code_at'],
            (out / info['screen']).read_bytes(), (out / info['data']).read_bytes(), sym)


def pictures():
    """Each frame of the figure as its 96 lines of (8 bitmap bytes, 8 attributes)."""
    out = []
    for bitmap, attrs in figure.frames(16):
        out.append([bytes(bitmap[y]) + bytes(attrs[(y // 8) * 8:(y // 8) * 8 + 8]) for y in range(96)])
    return out


class Show:
    """play.asm running on a fresh machine; `frames` frames, then a key."""

    def __init__(self, machine, frames, out=OUT, frame_offset=0, coarse=None, fine=None):
        boot, code, code_at, scr, data, sym = load(out)
        self.sym, self.machine = sym, machine
        cpu = self.cpu = Z80(machine=machine)
        if ROM.exists():
            cpu.mem[0:16384] = ROM.read_bytes()
        cpu.mem[0x8000:0x8000 + len(boot)] = boot
        cpu.mem[code_at:code_at + len(code)] = code
        cpu.mem[0x4000:0x5b00] = scr
        cpu.mem[0xc000:0xc000 + len(data)] = data
        if coarse is not None:                          # --sweep: patch the models table
            rec = sym['w87.models'] + 8 * MODEL[machine]
            cpu.mem[rec + 5], cpu.mem[rec + 6] = coarse, fine
        cpu.frame_offset = frame_offset
        cpu.sp = 0x7ff0
        cpu.mem[0x7ff0], cpu.mem[0x7ff1] = RETURN & 255, RETURN >> 8
        cpu.pc = sym['w87.play']
        cpu.iy, cpu.h_, cpu.l_ = 0x5c3a, 0x12, 0x34
        self.key_after, self.frames, self.played = frames, 0, 0
        self.spare = cpu.frame                          # least T from a HALT to the interrupt
        self.outs = []
        self.late = []                                  # frames whose HALT came after the interrupt
        cpu.port_out = lambda port, v, t: self.outs.append((t, v)) if not port & 1 else None
        cpu.port_in = harness.Space(None, lambda: self.frames >= self.key_after, cpu.frame)

    def run(self, on_line=None):
        """Until play returns. on_line(show, frame t0) is called with the frame's
        start after each interrupt, to look at the display as it goes."""
        cpu, sym = self.cpu, self.sym
        halts = {sym['w87.vsync'], sym['w87.detect.sync']}
        limit = cpu.t + (self.key_after + 20) * cpu.frame
        while True:
            next_int = cpu.t - (cpu.t + cpu.frame_offset) % cpu.frame + cpu.frame
            stop = cpu.run(halts | {RETURN}, min(limit, next_int))
            if stop is None:
                if cpu.t >= limit:
                    raise RuntimeError('play did not return')
                if cpu.iff1:                            # an interrupt between instructions
                    harness.interrupt(cpu)
                continue
            if stop == RETURN:
                return
            phase = (cpu.t + cpu.frame_offset) % cpu.frame
            if stop == sym['w87.vsync']:
                if phase < cpu.frame // 2 and self.played:
                    self.late.append((self.frames, phase))
                elif self.played:
                    self.spare = min(self.spare, cpu.frame - phase)
                self.played += 1
            harness.interrupt(cpu)
            self.frames += 1
            if on_line and stop == sym['w87.vsync']:
                start = cpu.t - (cpu.t + cpu.frame_offset) % cpu.frame
                on_line(self, start)


def passes_steady(show):
    """The sound loop's OUTs: within each frame both come once a line, at the
    same place in it. Returns (bad intervals, passes seen, OUT phases in the line)."""
    line = LINE[show.machine]
    cpu = show.cpu
    bad = seen = 0
    phases = set()
    outs = show.outs[:-1]                               # the last is quit's
    for i in range(2, len(outs)):
        d = outs[i][0] - outs[i - 2][0]
        if d < 2 * line:                                # same frame
            seen += 1
            if d != line:
                bad += 1
            else:
                phases.add((outs[i][0] + cpu.frame_offset) % cpu.frame % line)
    return bad, seen, phases


def watch_beam(pics):
    """An on_line that records which pictures each frame's display could be."""
    region_top = figure.FIG_ROW * 8

    def look(show, start):
        cpu = show.cpu
        line = LINE[show.machine]
        fit = set(range(-1, 16))
        for y in range(96):
            t = start + FIRST[show.machine] + (region_top + y) * line
            cpu.run(frozenset(), t)
            if cpu.pc in (show.sym['w87.vsync'],):
                break
            row = figure.FIG_ROW + y // 8
            a = figure.screen_addr(row, y % 8, figure.FIG_COL) + 0x4000
            at = 0x5800 + row * 32 + figure.FIG_COL
            seen = bytes(cpu.mem[a:a + 8]) + bytes(cpu.mem[at:at + 8])
            fit &= {i for i in range(16) if pics[i][y] == seen} | ({-1} if seen == bytes(16) else set())
        show.shown.append(fit)
    return look


def run_model(job):
    machine, frames = job
    pics = pictures()
    show = Show(machine, frames)
    show.shown = []
    show.duties = []
    look = watch_beam(pics)

    def on_frame(s, start):
        sym = s.sym
        m = s.cpu.mem
        s.duties.append((m[sym['w87.pass.duty1'] + 1], m[sym['w87.pass.duty2'] + 1],
                         m[sym['w87.lower'] + 3] | m[sym['w87.lower'] + 4] << 8,
                         m[sym['w87.upper'] + 3] | m[sym['w87.upper'] + 4] << 8))
        look(s, start)
    show.run(on_frame)
    cpu, sym = show.cpu, show.sym
    problems = []
    bad, seen, phases = passes_steady(show)
    if bad or seen < frames * 250:
        problems.append(f'{bad} of {seen} passes off a line')
    if show.late:
        problems.append(f'late HALTs {show.late[:4]}')
    # every frame shows one picture, in order: -1 (none yet), 0, 1, ... 15, 0, ...
    order = []
    for fit in show.shown:
        if not fit:
            problems.append(f'a torn frame at {len(order)}')
            break
        order.append(min(fit))
    pics_seen = [p for i, p in enumerate(order) if (i == 0 or p != order[i - 1]) and p >= 0]
    if pics_seen != [i % 16 for i in range(len(pics_seen))]:
        problems.append(f'pictures out of order {pics_seen[:20]}')
    # the tune: frame by frame against notes.py
    lo, up = notes.lower(), notes.upper()

    def at(events, f):
        f %= notes.frames_long()
        for n, note in events:
            if f < n:
                return notes.step(note) if note else 0
            f -= n
    for f, (d1, d2, s1, s2) in enumerate(show.duties):
        if (s1, s2) != (at(lo, f), at(up, f)):
            problems.append(f'frame {f}: steps {s1} {s2}, want {at(lo, f)} {at(up, f)}')
            break
    regs_ok = cpu.sp == 0x7ff2 and cpu.iy == 0x5c3a and (cpu.h_, cpu.l_) == (0x12, 0x34) and cpu.iff1
    if not regs_ok:
        problems.append(f'returned with SP {cpu.sp:04x} IY {cpu.iy:04x} HL\' {cpu.h_:02x}{cpu.l_:02x}')
    model = cpu.mem[sym['w87.model']]
    if model != MODEL[machine]:
        problems.append(f'took it for model {model}')
    return (machine, not problems,
            '; '.join(problems) or f'{seen} passes steady, OUTs at {sorted(phases)} of the line, '
            f'{len(pics_seen)} pictures in {len(show.shown)} frames, HALT {show.spare} T early or more')


def sweep(machine):
    """Every coarse/fine sync delay: which keep the loop off the ULA."""
    good = []
    for coarse in range(1, 20):
        for fine in range(0, 9):
            show = Show(machine, 3, coarse=coarse, fine=fine)
            show.run()
            bad, seen, phases = passes_steady(show)
            delay = 13 * coarse - 4 * fine
            print(f'coarse {coarse:2} fine {fine}  delay {delay:4}  off {bad:4} of {seen}  '
                  f'phases {sorted(phases)[:3]}')
            if not bad:
                good.append((delay, coarse, fine))
    print('good:', good)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--sweep')
    p.add_argument('--frames', type=int, default=120)
    p.add_argument('--no-build', action='store_true')
    a = p.parse_args()
    if not a.no_build:
        subprocess.run([sys.executable, str(ROOT / 'example' / 'make_example.py')], check=True,
                       stdout=subprocess.DEVNULL)
    if a.sweep:
        sweep(a.sweep)
        return
    jobs = [(m, a.frames) for m in ('48k', '128k', 'plus3', 'pentagon')]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run_model, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
