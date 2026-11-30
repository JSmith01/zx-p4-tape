"""The demo end to end on the Z80 core: boot the 48K ROM, type LOAD "", and
play the whole demo tape to it (clean, then through the worn deck, on a 48K
and a 128K). The ROM loads the BASIC loader, which runs the REM line's code;
that unpacks the demo, which loads the P4 blocks and returns to BASIC.
The REM line's code is also run on its own from another address, as it
would be with Interface 1 or TR-DOS moving the program.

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
import zxtap                                            # noqa: E402
from z80 import Z80                                     # noqa: E402

OUT = ROOT / 'build' / 'example'
ROM = Path(os.environ.get('ZX_ROM48', ROOT.parent / 'zx3d' / '.tools' / 'zesarux' / '48.rom'))
WAIT_KEY = 0x15d4                                       # the ROM waiting for a key
MAIN_4 = 0x1303                                         # the HALT before a report
LAST_K, FLAGS, ERR_NR = 23560, 23611, 23610
TAPE_ERROR = 26                                         # report R
KEYS = [0xef, 0x22, 0x22, 0x0d]                         # LOAD "" ENTER
SECOND = int(p4format.CLOCK)


def load_info():
    info = json.loads((OUT / 'p4demo.json').read_text())
    sym = {}
    for line in (OUT / info['symbols']).read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    return info, sym


def tape_pulses(info, scr, data):
    """The demo tape as one pulse list, each block followed by a second of
    silence as the tape writer puts it."""
    pulses = []
    for block in zxtap.tap_blocks(OUT / info['rom_blocks']):
        pulses += p4format.rom_pulses(block) + [SECOND]
    pulses += p4format.block_pulses(scr, 1, 8) + [SECOND]
    return pulses + p4format.block_pulses(data, 2, 8)


def booted(machine):
    cpu = Z80(machine=machine)
    cpu.mem[0:16384] = ROM.read_bytes()
    return cpu if cpu.run(frozenset({WAIT_KEY}), 80_000_000) else None


def run(job):
    deck_name, machine, seed = job
    info, sym = load_info()
    scr = (OUT / info['screen']).read_bytes()
    data = (OUT / info['data']).read_bytes()
    deck = None if deck_name == 'clean' else channel.DECKS[deck_name].but(
        clock=channel.CLOCK_48 if machine == '48k' else channel.CLOCK_128)
    pulses = tape_pulses(info, scr, data)

    name = f'demo, {deck_name} tape, {machine}, seed {seed}'
    cpu = booted(machine)
    if cpu is None:
        return name, False, 'the ROM did not boot'
    retries = 0
    while True:
        for key in KEYS:                                # the editor takes one key a wait
            cpu.mem[LAST_K] = key
            cpu.mem[FLAGS] |= 0x20
            cpu.run(frozenset(), cpu.t + 1)             # off WAIT_KEY
            if key != KEYS[-1] and cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
                return name, False, 'the editor did not take the keys'
        if deck is None:
            edges, first, end = channel.ideal(pulses, clock=channel.CLOCK_48)
        else:
            edges, first, end = channel.play(pulses, deck, seed=seed + 1000 * retries)
        cpu.port_in = harness.Ear([e + cpu.t for e in edges], first)
        stop = cpu.run(frozenset({MAIN_4, WAIT_KEY}), cpu.t + int(end) + 10 * 3_546_900)
        # "R Tape loading error" comes from the ROM's own loader: rewind and
        # type LOAD "" again, as a user would
        if stop != MAIN_4 or cpu.mem[ERR_NR] != TAPE_ERROR or retries == 3:
            break
        retries += 1
        cpu.pc, cpu.halted = MAIN_4 + 1, False          # the interrupt that ends the HALT
        if cpu.run(frozenset({WAIT_KEY}), cpu.t + 10_000_000) is None:
            return name, False, 'no editor after the tape loading error'
    result = cpu.mem[sym['result']]
    # the demo prints on rows 0-1 and 21: compare the bitmap's middle third
    # and the attributes of rows 2-15
    screen_ok = (bytes(cpu.mem[0x4800:0x5000]) == scr[0x0800:0x1000]
                 and bytes(cpu.mem[0x5840:0x5a00]) == scr[0x1840:0x1a00])
    data_ok = bytes(cpu.mem[0xc000:0x10000]) == data
    report = cpu.mem[ERR_NR]
    ok = stop == MAIN_4 and report == 0xff and result == 0 and screen_ok and data_ok
    return (name, ok,
            f'reported {"0 OK" if stop == MAIN_4 and report == 0xff else (stop, report)} '
            f'result {result} screen {screen_ok} data {data_ok} '
            f'fixed {cpu.mem[sym["p4.fixed"]]} ROM retries {retries} in {cpu.t / 3_546_900:.0f} s')


def relocated(at):
    """The REM line's code run from `at` unpacks the demo at $8000."""
    info, _ = load_info()
    stub = (OUT / info['stub']).read_bytes()
    code = (OUT / info['code']).read_bytes()
    cpu = booted(None)
    cpu.mem[at:at + len(stub)] = stub
    cpu.b, cpu.c = at >> 8, at & 255                    # USR passes its address in BC
    cpu.sp = 0x7ff0
    cpu.pc = at
    t0 = cpu.t
    stop = cpu.run(frozenset({0x8000}), cpu.t + 10 * 3_546_900)
    ok = stop == 0x8000 and bytes(cpu.mem[0x8000:0x8000 + len(code)]) == code
    return f'REM code run from {at}', ok, f'unpacked {len(code)} bytes in {(cpu.t - t0) / 3_546.9:.0f} ms'


def main():
    subprocess.run([sys.executable, str(ROOT / 'example' / 'make_example.py')], check=True)
    jobs = [('clean', '48k', 0), ('clean', '128k', 0), ('worn', '48k', 1), ('worn', '128k', 2)]
    with ProcessPoolExecutor() as pool:
        results = [relocated(at) for at in (23760, 23760 + 58, 24001)]
        results += list(pool.map(run, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
