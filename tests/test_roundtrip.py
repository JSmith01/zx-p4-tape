"""Save with src/p4save.asm, load with the loader: the saver's own output,
silences between chunks included, straight and through the worn deck.

    python3 tests/test_roundtrip.py
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'tests')]

import channel                                          # noqa: E402
import harness                                          # noqa: E402
from harness import Options                             # noqa: E402
import savehelp                                         # noqa: E402


def trip(job):
    profile, group, machine, deck_name, seed = job
    data = random.Random(seed).randbytes(3000)
    prog = savehelp.build(profile=profile, parity=bool(group))
    saved = savehelp.run_save(prog, data, 0x5a, group, machine=machine)
    pulses = [b - a for a, b in zip(saved.edges, saved.edges[1:])]
    if deck_name == 'clean':
        signal = channel.ideal(pulses, clock=channel.CLOCK_128)
    else:
        signal = channel.play(pulses, channel.DECKS[deck_name], seed=seed)
    r = harness.load(signal, 3000, 0x5a, group, Options(profile=profile), dest=0x6000, machine='128k')
    ok = saved.carry and r.status == 0 and r.mem(0x6000, 3000) == data
    return (f'save on {machine or "plain"}, load on 128k: profile {profile} group {group} {deck_name}', ok,
            f'status {r.status} fixed {r.var("fixed")}')


def main():
    jobs = [(p, g, m, d, s) for s, (p, g, m, d) in enumerate([
        (570, 0, None, 'clean'), (570, 8, '48k', 'clean'), (855, 3, 'plus3', 'clean'),
        (570, 8, '128k', 'worn'), (855, 8, '48k', 'worn'), (427, 0, 'pentagon', 'clean')])]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(trip, jobs))
    failed = 0
    for name, ok, detail in results:
        failed += not ok
        print(('ok   ' if ok else 'FAIL ') + name + '  ' + detail)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
