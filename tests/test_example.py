"""The demo end to end on the Z80 core: boot the 48K ROM, put the demo code
where the BASIC loader puts it, call it as USR does, and play the P4 part of
the demo tape to it (clean, then through the worn deck, on a 48K and a 128K).

    python3 tests/test_example.py           # builds the example first
"""

from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]

import channel                                          # noqa: E402
import harness                                          # noqa: E402
import p4format                                         # noqa: E402
from z80 import Z80                                     # noqa: E402

OUT = ROOT / 'build' / 'example'
ROM = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
SENTINEL = 0x7ff0


def p4_signal(scr, data, deck, seed):
    p = p4format.block_pulses(scr, 1, 8)
    gap = [int(1.0 * p4format.CLOCK)]                   # a second of silence
    q = p4format.block_pulses(data, 2, 8)
    pulses = p + gap + q
    if deck is None:
        return channel.ideal(pulses, clock=channel.CLOCK_48), len(p)
    return channel.play(pulses, deck, seed=seed), len(p)


def run(job):
    deck_name, machine, seed = job
    info = json.loads((OUT / 'p4demo.json').read_text())
    code = (OUT / info['code']).read_bytes()
    sym = {}
    for line in (OUT / info['symbols']).read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    scr = (OUT / info['screen']).read_bytes()
    data = (OUT / info['data']).read_bytes()
    deck = None if deck_name == 'clean' else channel.DECKS[deck_name].but(
        clock=channel.CLOCK_48 if machine == '48k' else channel.CLOCK_128)
    (edges, first, end), _ = p4_signal(scr, data, deck, seed)

    cpu = Z80(machine=machine)
    cpu.mem[0:16384] = ROM.read_bytes()
    boot = cpu.run(frozenset({0x15d4}), 80_000_000)    # the ROM waiting for a key
    if boot is None:
        return f'{deck_name} {machine} seed {seed}', False, 'the ROM did not boot'
    cpu.mem[0x8000:0x8000 + len(code)] = code
    cpu.port_in = harness.Ear([e + cpu.t for e in edges], first)
    cpu.sp = SENTINEL
    cpu.mem[SENTINEL] = 0xf0                           # return address: $7FF0... a HALT there
    cpu.mem[SENTINEL + 1] = 0x7f
    cpu.mem[0x7ff0] = 0x76
    cpu.pc = 0x8000
    stop = cpu.run(frozenset({0x7ff0}), cpu.t + int(end) + 10 * 3_546_900)
    result = cpu.mem[sym['result']]
    # the demo prints on rows 0-1 and 21: compare the bitmap's middle third
    # and the attributes of rows 2-15
    screen_ok = (bytes(cpu.mem[0x4800:0x5000]) == scr[0x0800:0x1000]
                 and bytes(cpu.mem[0x5840:0x5a00]) == scr[0x1840:0x1a00])
    data_ok = bytes(cpu.mem[0xc000:0x10000]) == data
    ok = stop == 0x7ff0 and result == 0 and screen_ok and data_ok
    return (f'demo, {deck_name} tape, {machine}, seed {seed}', ok,
            f'returned {stop is not None} result {result} screen {screen_ok} data {data_ok} '
            f'fixed {cpu.mem[sym["p4.fixed"]]} in {cpu.t / 3_546_900:.0f} s')


def main():
    subprocess.run([sys.executable, str(ROOT / 'example' / 'make_example.py')], check=True)
    jobs = [('clean', '48k', 0), ('clean', '128k', 0), ('worn', '48k', 1), ('worn', '128k', 2)]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
