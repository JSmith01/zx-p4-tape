# P4: a fast, reliable tape format for the ZX Spectrum

P4 loads about twice as fast as the ROM's SAVE format and, in simulation, at least as reliably. It asks for no more treble from the cassette deck than the ROM format does. This repository has:

- the Z80 loader and saver as sjasmplus source;
- tools that write tapes as TZX, PZX or WAV;
- a demo program;
- the emulator-based test suite behind the numbers below.

| | ROM format | P4, profile 570 |
|---|---|---|
| Rate | 1,365 baud on average | 3,509 baud on average, before pilots and parity |
| 16 KB block | 98 s | 49 s with parity, 44 s without |
| Shortest pulse | 855 T | 570 T: the same treble needs as a 1.5× turbo |
| One error | "R Tape loading error", start again | Costs one 256-byte chunk. Parity rebuilds it, or a second pass fills it in |
| Motor speed error | loads at ±20%, fails at ±30% | Calibrated on every chunk: loads at ±30% |
| Wow | 8% loads | Tracked: 8% loads |

## How it works

- **2 bits per period:** every full period of the tape signal carries 2 bits, as one of four lengths.
- **Self-calibrating:** the loader measures the pilot before every 256-byte chunk and sets its three thresholds from it. Motor speed and the machine's clock drop out, and it follows slow speed drift between pilots.
- **Self-contained chunks:** each chunk carries its block ID, its index and a CRC-16. A parity chunk after every group lets the loader rebuild one lost chunk per group.
- **Resumable:** a failed pass can be resumed after a rewind, keeping everything already read.
- **Guided rewinds (optional):** the loader tells the player when to rewind and how far.

[docs/format.md](docs/format.md) has the format, the reasoning and the alternatives that were dropped. [docs/integration.md](docs/integration.md) explains how to use it in a program. [docs/history.md](docs/history.md) compares P4 with the tape formats of the 8-bit era.

## Quick start

```asm
P4_WORK   equ $b000                     ; 1,280 bytes, 256-aligned
P4_PARBUF equ $a000                     ; 256 bytes a parity group
    org $8000
    INCLUDE "zx-p4-tape/src/p4fast.asm" ; must run in $8000-$BFFF
    INCLUDE "zx-p4-tape/src/p4load.asm"

    ld ix,$c000                         ; destination
    ld de,16384                         ; length
    ld a,2                              ; block id
    ld c,8                              ; parity group size on the tape
    call p4.load                        ; carry: whole; A = 1: rewind, call p4.resume
```

```sh
python3 tools/p4tape.py game.tzx --basic game:loader.bas:10 --code game:32768:main.bin \
    --p4 2:level.bin:8
python3 tools/p4tape.py game.wav ...    # the same tape, for a real cassette
```

The default build is 1,153 bytes: 441 of them time the edges, and the rest can go anywhere in RAM. It works on the 48K, 128K, +2, +2A, +3 and Pentagon. Tracking, parity and guided rewinds can each be turned off or on. An optional repair mode mends chunks that fail their CRC from their least certain symbols, which helps most against edge jitter (see [docs/integration.md](docs/integration.md#repair)). Programs that don't use sjasmplus can link the binaries that `tools/p4build.py` builds.

## Repository

| path | contents |
|---|---|
| `src/p4fast.asm` | The timing part: pilot lock, calibration, sync, symbol decoding, wow tracking. |
| `src/p4load.asm` | The entry points, chunk checks and placement, parity rebuild, resume, guided rewinds, hook. |
| `src/p4save.asm` | The saver. |
| `src/p4config.inc`, `src/p4timing.inc` | Options, memory map, and the generated timing constants. |
| `tools/p4format.py` | The format as pulses: the reference everything is tested against. |
| `tools/p4tape.py`, `tools/zxtap.py` | Tape writer (TZX, PZX, WAV), standard blocks and a BASIC tokenizer. |
| `tools/p4build.py` | Configured binaries with `.inc`, `.h` and `.json` symbol files. |
| `tools/gen_timing.py` | Derives `src/p4timing.inc` from the T-states of `p4fast.asm`. |
| `example/` | The demo: a BASIC loader with the demo code packed in a REM line, then a screen and 14 KB in P4. The block holds a short show for the 48K and later: a dancing figure in colour and a two-voice beeper tune (`example/w87/`). |
| `sim/` | Z80 core with per-model contention, tape-deck model, test harness, `sweep.py` (fault sweep against the ROM). |
| `tests/` | The test suite. |

## Building and testing

You need python3, sjasmplus and, for the demo, the ZX0 compressor (`z88dk-zx0` from z88dk, or Einar Saukas's `zx0`, v2 format). The Makefile takes them and ZEsarUX (for the 48K ROM image) from `TOOLS_PATH`, which is `../zx3d/.tools` by default. Override `SJASMPLUS`, `ZX0`, or `ZX_ROM48` for the ROM image, to use other installations.

```sh
make            # build/p4.bin and friends, and the demo tape in build/example/
make test       # everything, about 15 minutes on 10 cores
make test-quick # tape writer, saver, round trips, builder: about 2 minutes
```

The demo tape is `build/example/p4demo.tzx`, also written as `.pzx` and `.wav`. Built copies are kept at the top of the repository, [p4demo.tzx](p4demo.tzx) and [p4demo.pzx](p4demo.pzx), to load in an emulator without building anything; `make tapes` rebuilds and refreshes them.

## Status

Everything here is tested only in simulation: a T-state-exact Z80 core with the contention of each model, and a model of cassette faults. The faults modelled are speed error, wow, flutter, jitter, dropouts, treble loss, azimuth error, hiss, hum and comparator offset. The decks were tuned so the ROM format fails about as often as on worn 1980s players. Nothing has been tried on real hardware yet. The next step is a P4 WAV recorded to cassette and loaded on a real 128K.

## Licence

MIT: see [LICENSE](LICENSE). The demo's ZX0 unpacker, `example/zx0/dzx0_standard.asm`, is by Einar Saukas and Urusergi under the BSD 3-clause licence in [example/zx0/LICENSE](example/zx0/LICENSE). The ROM image the tests load is not part of this repository.
