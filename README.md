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

The default build is 1,153 bytes: 441 of them time the edges, and the rest can go anywhere in RAM. It works on the 48K, 128K, +2, +2A, +3 and Pentagon. Tracking, parity, guided rewinds and ROM-like border stripes can each be turned off or on. An optional repair mode mends chunks that fail their CRC from their least certain symbols, which helps most against edge jitter (see [docs/integration.md](docs/integration.md#repair)). Programs that don't use sjasmplus can link the binaries that `tools/p4build.py` builds.

## Experiments

Other ways to load faster or more reliably were tried against the same simulated decks, each on its own
branch with a write-up in `docs/experiments/` there. The ROM loader is the baseline, and P4 as it is on `main`
the reference.

**Speed and memory.** Speed is in kbps: the line rate, the bits a second of the code itself, then the
rate over a whole 16 KB block of random data, pilots and parity included, as each format's tape writer
lays it out. The model rows have P4's chunks and 8+1 parity; the Z80 demos are one block without
parity, and FM and MFM give their Z80 demos' figures. The demo tape is the BASIC loader, the demo code,
the screen and the 14 KB show block, whole. The loader is its code in bytes, without the saver, as
`p4build.py` and sjasmplus give it (packed: with ZX0, as a program that compresses its code stores it). Work RAM is
what the loader needs besides its code and the stack; it is never stored. The Z80 demos keep two
256-byte class tables there, and their aligned jump page costs up to 255 bytes of padding unless the
code is laid out around it. Reed-Solomon's figures are estimates for a loader not written.

| approach | branch | kbps: line / 16 KB | demo tape | loader, bytes | work RAM, bytes |
|---|---|---|---|---|---|
| **ROM loader** (baseline) | - | 1.37 / 1.34 | 121.7 s, [video](https://youtu.be/YK2aR1u6R0g), [TZX](tapes/rom.tzx), [PZX](tapes/rom.pzx) | 198, in ROM | none, the stack only |
| **P4 570** | `main` | 3.51 / 2.68 | 72.8 s, [video](https://youtu.be/R5TKVXajMpU), [TZX](p4demo.tzx), [PZX](p4demo.pzx) | 1,153 (894 packed) | 1,280, and 256 a parity group |
| **P4 + CRC-aided repair and a sync flywheel** | `experiment/p4-repair-sync` | 3.51 / 2.68 | 71.8 s, the whole demo still in the REM line | 2,511 (1,884 packed) | 4,224, and 256 a parity group |
| **Reed-Solomon in each chunk** (t = 4, model) | `experiment/reed-solomon` | 3.51 / 2.54 | - | about 2,400: P4 and the decoder (974) and its use (estimate) | P4's, and 753 for the decoder (512 of tables, 241 page) and a few hundred of slots (estimate) |
| **4B5B NRZI**, c = 570 (model) | `experiment/nrz-4b5b` | 4.91 / 3.56 | - | not built | - |
| ... + J K markers every 4 bytes, placed by time, + repair (model) | `experiment/nrz-4b5b` | 3.93 / 2.95 | - | not built | - |
| ... Z80 demo, c = 1000 | `experiment/nrz-4b5b` | 2.80 / 2.73 | 81.7 s, [video](https://youtu.be/GICGGUmvOkk), [TZX](tapes/nrz-4b5b-c1000.tzx), [PZX](tapes/nrz-4b5b-c1000.pzx) | 832, and alignment to a page | 512 |
| **FM**, window 570 T (Z80 demo) | `experiment/fm-manchester` | 3.07 / 3.02 | 74.5 s, [video](https://youtu.be/fP78RxtB6g4), [TZX](tapes/fm-h570.tzx), [PZX](tapes/fm-h570.pzx) | 783, and alignment to a page | 512 |
| **MFM**, window 285 T, shortest pulse 570 T (Z80 demo) | `experiment/fm-manchester` | 6.14 / 6.05 | 45.0 s, [video](https://youtu.be/roYs1J7nXws), [TZX](tapes/mfm-285.tzx), [PZX](tapes/mfm-285.pzx) | 889, and alignment to a page | 512 |
| **Digital A1** (CD or lossless player, 44.1 or 48 kHz) | `experiment/digital-max-speed` | 27.8 / 26.6 | 21.3 s, [video](https://youtu.be/SLTfh1InJJY), [TZX](tapes/digital-a1.tzx), [PZX](tapes/digital-a1.pzx) | 828 (584 packed, unpacker included) | none, the stack only |
| ... + a shortened ROM stage: the BASIC loader's ROM blocks at a faster timing the ROM still loads, with short pilots and pauses | `experiment/digital-rom-turbo` | 27.8 / 26.6 | 12.6 s, [TZX](tapes/digital-a1-rom-turbo.tzx), [PZX](tapes/digital-a1-rom-turbo.pzx) | 828 (584 packed, unpacker included) | none, the stack only |

**Reliability.** The deck columns count right loads of a 2 KB block out of 24, with `(n)` after a
second pass. ROM and P4 are the Z80 loaders with P4's 8+1 parity. "Model" rows are the Python model
loader, which matches the Z80 P4 loader row for row. "Z80 demo" rows are minimal one-pass loaders with
no chunks, parity or repair, so one dropout loses the block: compare them with each other, not with P4.
*Single faults* puts the format through seven faults, each alone on a good deck, 6 blocks each: motor
speed ±30%, wow 8%, edge jitter of 15 and 20 us rms, a treble cut at 1.5 kHz, a comparator offset of
0.9 and 10 dropouts a second. ✓ means every block loads, after a second pass if it needs one. Where
not all load, the count follows, with `(n)` after a second pass.

*Reliability* is the one number to go by: the share of blocks that load, rewinding once at most, out
of 100. Half of it is the two decks, averaged, and half the seven faults, averaged, each counted by the
loads after a second pass. 100 means everything loaded. **The ROM loader scores 75**, so a format above
75 is more reliable than the ROM, below 75 less. 90 or more is highly reliable: it loads nearly
everything here. Reed-Solomon's is over the four faults it ran. FM and MFM give their models' scores,
and the NRZ Z80 demo, never put through the faults, its decks alone.

| approach | 16 KB block | reliability, 0-100 | worn deck | bad deck | single faults | pros | cons |
|---|---|---|---|---|---|---|---|
| **ROM loader** (baseline) | 98.0 s | **75** | 22/24 | 5/24 (11) | speed ✗ 0/6, wow ✓, jitter 15 us ✓, jitter 20 us ✓, treble ✓, offset ✓, dropouts ✗ 3/6 (4) | In every Spectrum, nothing to load first. 748 to 830 T of timing margin: loads at 20 us of jitter, where P4 fails. | 1,365 baud. One dropout fails the block, and a retry starts over. Fails at ±30% motor speed. One-byte check. |
| **P4 570** | 48.9 s | **88** | 24/24 | 21/24 (24) | speed ✓, wow ✓ (tracked), jitter 15 us ✗ 1/6 (2), jitter 20 us ✗ 0/6, treble ✓, offset ✓, dropouts ✓ 5/6 (6) | 2x the ROM with the treble demand of a 1.5x turbo. Calibrates on every chunk, so speed ±30% and (tracked) 8% wow load. Parity and resume keep every good chunk. | A 1.2 KB loader. Jitter is its weak spot: 15 us loads 1/6 (tracked), 20 us 0/6. 285 T margin, a third of the ROM's. |
| **P4 + CRC-aided repair and a sync flywheel** | 48.9 s | **93** | 24/24 | 22/24 (24) | as P4, and jitter 15 us ✓; jitter 20 us ✗ 0/6 | No format change. Jitter 15 us: 6/6 instead of 1/6. The flywheel resyncs after a false sync in the pilot. | +1,243 bytes of code, +2,944 of work area. A wrong repair can pass the CRC, about once in 1,000 failed searches, so it is guarded. No help from 17.5 us of jitter on, little on the bad deck. |
| **Reed-Solomon in each chunk** (t = 4, model) | 51.6 s (+5%) | **100** (4 of the 7 faults run) | 24/24 | 20/24 (24) | jitter 15 us ✓ (17.5 us too), jitter 20 us ✓ 0/6 (6), treble ✓, dropouts ✓ 6/6. Speed, wow and offset were not run: the reader is P4's | Mends every chunk damaged only by misread symbols. Jitter 17.5 us: 6/6 (t = 8: 20 us 6/6). The Z80 decoder works: 974 bytes, 24 to 46 ms a damaged chunk with tables. Nothing in the timed part. | A format change. Does not help the bad deck, where most losses are slips and missing frames: 8+1 parity stays. Decoding waits for the end of the block. |
| **4B5B NRZI**, c = 570 (model) | 36.8 s (-25%) | **67** | 23/24 (24) | 3/24 (16) | speed ✓, wow ✓, jitter 15 us ✗ 0/6 (3), jitter 20 us ✗ 0/6, treble ✗ 0/6, offset ✗ 0/6, dropouts ✓ 4/6 (6) | 25% less tape at P4's treble demand. Wider cells (c = 798) beat P4 on jitter: 15 us 6/6. | Read one interval at a time, so comparator offset and droop in long runs (AC coupling) eat the margin: offset 0.9 fails every variant. 8b/10b does better on the bad deck, 9/24 (20). |
| ... + J K markers every 4 bytes, placed by time, + repair (model) | 44.4 s (-9%) | **88** | 24/24 | 16/24 (23) | speed ✓, wow ✓, jitter 15 us ✓, jitter 20 us ✗ 1/6 (3), treble ✓, offset ✗ 0/6, dropouts ✓ 4/6 (6) | Within a few points of P4 on the bad deck on 9% less tape. Jitter 15 us 6/6. | A much more complex loader (markers, suspect groups, up to 64 CRC checks a chunk), not written for the Z80. Offset 0.9 still fails. |
| ... Z80 demo, c = 1000 | 48.0 s | **31** (decks only) | 15/24 (24/24 without dropouts) | 0/24 | not swept. Any dropout loses the block; the bad deck fails without dropouts too | The simplest loader is easy on the Z80: fixed-time paths and a class table. | Loses a block to any dropout. Fails the bad deck with or without dropouts. Slower than P4 on the demo. |
| **FM**, window 570 T (model / Z80 demo) | 43.4 s | **84** (model) | 24/24 / 22/24 | 13/24 (22) / 10/24 (24/24 without dropouts) | model: speed ✓, wow ✓, jitter 15 us ✗ 0/6, jitter 20 us ✗ 0/6, treble ✓, offset ✓, dropouts ✓ 5/6 (6). The Z80 demo was not swept | DC-free and self-clocking, with P4's treble demand. The pilot measures the level offset well enough. Simple Z80 code. Manchester behaves the same. | Three decisions for each of P4's at the same margin, so it loses to noise: 15% of chunks lost on the bad deck against P4's 8%, and 0/6 at 15 us of jitter. With P4's chunks and parity it is slower than P4: 55.2 s for 16 KB. At P4's rate (window 499) it fails on treble. |
| **MFM**, window 285 T, shortest pulse 570 T (model / Z80 demo) | 21.7 s | **46** (model) | 24/24 / 18/24 | 0/24 / 0/24 | model: speed ✓, wow ✓, jitter 15 us ✗ 0/6 (10 us too), jitter 20 us ✗ 0/6, treble ✗ 0/6, offset ✗ 0/6, dropouts ✓ 5/6 (6). The Z80 demo was not swept | The fastest cassette option tried: 1.7x P4's raw rate at the same treble demand. Fine on a good deck. | 142 T margin: fails jitter of 10 us. Not DC-free, and its 4-window runs sag: offset 0.9 and the bad deck fail even with decision feedback. Wider windows at P4's rate do not save it. |
| **Digital A1** (CD or lossless player, 44.1 or 48 kHz) | 4.9 s | - | - | - | not a cassette format, so not swept. In the player model it keeps 5 T or more of margin up to an offset of 0.3 and 100 Hz of EAR coupling, and fails at 0.5 or 400 Hz. No redundancy: any glitch loses the block | 27.8 kbps, about 20x the ROM: 32 KB in 9.6 s. One tape for both sample rates. A probe tape measures the real machine and player and picks a profile. | Only for a digital source, not a cassette: no chunks, parity or repair. An 828-byte loader, 584 packed. The EAR input's AC coupling is a guess, and it decides how fast is safe: the faster profiles fail at a few tens of hertz. |

What came out of them:

- **For a cassette, P4's full-period decisions are what matter.** Every code read one interval at a time
  (NRZ, FM, Manchester, MFM) loses to comparator offset and droop, or makes more decisions for the same
  bits, and does worse on the bad deck.
- **Jitter is P4's weak spot, and there are two fixes.** CRC-aided repair (built, no format change) moves
  the limit from about 12.5 to 15 us. Reed-Solomon in each chunk would reach 17.5 to 20 us, as a format
  change, if real decks turn out to be jitter-limited.
- **Without chunks and parity, any format loses the block to a dropout.** That is why every one-pass
  Z80 demo loses worn-deck blocks that P4 loads.
- **From a digital player the limits are different:** the sampling grid and the EAR input's coupling, not
  the tape. There the A1 format is 8 to 10 times P4.
- Everything is simulation. Real cassettes and players decide between these, starting with the probe
  tape and a P4 WAV on a real 128K.

**Videos and tapes.** The demo loading in each format that has one, filmed on the Z80 core through the
48K ROM: power-on, `LOAD ""`, the whole tape with its sound, then 30 s of the show. All six are in one
[YouTube playlist](https://www.youtube.com/playlist?list=PLa07wGtQAYno). The tapes are the ones filmed,
to `LOAD ""` in an emulator that plays pulses at their exact lengths, such as Fuse (see
[docs/integration.md](docs/integration.md)). They are built from the branches; P4's are at the top of
the repository, the rest in `tapes/`. All six films and their tapes show the earlier layout, with the
whole demo program in the BASIC loader's REM line. Each demo now keeps only its loader there (P4 and the
ROM format also their rewind prompts) and loads its code as a block of its own, in its own format. The
speed table gives the tapes as they are now built. The NRZ, FM, MFM
and A1 demos also stop on a failed load with the ROM's report R Tape loading error, as `LOAD` does,
instead of asking for a rewind; P4 and the ROM format still ask. A1 is meant for a CD or a lossless
player, as a WAV that its branch builds (`make dig-show`); its TZX and PZX show it in an emulator. They
and its video are also of the A1 loader as first built (2,652 bytes, 744 packed). It now shares its
samples in two tails and is 828 bytes, 584 packed; it reads every half as before. A1 with the shortened
ROM stage has tapes but no film: [TZX](tapes/digital-a1-rom-turbo.tzx),
[PZX](tapes/digital-a1-rom-turbo.pzx), built from its branch as it is now. P4 with border stripes also has tapes but
no film: the same demo, with the loader drawing the ROM's red/cyan and blue/yellow stripes
(`make_example.py --border`).

| format | tape | video | tape files |
|---|---|---|---|
| ROM format (baseline) | 118.0 s | [youtu.be/YK2aR1u6R0g](https://youtu.be/YK2aR1u6R0g) | [TZX](tapes/rom.tzx), [PZX](tapes/rom.pzx) |
| P4 570 | 71.8 s | [youtu.be/R5TKVXajMpU](https://youtu.be/R5TKVXajMpU) | [TZX](p4demo.tzx), [PZX](p4demo.pzx) |
| P4 570 with ROM-like border stripes (`P4_LOAD_BORDER`) | 72.8 s | - | [TZX](p4demo-border.tzx), [PZX](p4demo-border.pzx) |
| 4B5B NRZI, cell 1000 T (Z80 demo) | 82.8 s | [youtu.be/GICGGUmvOkk](https://youtu.be/GICGGUmvOkk) | [TZX](tapes/nrz-4b5b-c1000.tzx), [PZX](tapes/nrz-4b5b-c1000.pzx) |
| FM, window 570 T (Z80 demo) | 77 s | [youtu.be/fP78RxtB6g4](https://youtu.be/fP78RxtB6g4) | [TZX](tapes/fm-h570.tzx), [PZX](tapes/fm-h570.pzx) |
| MFM, window 285 T (Z80 demo) | 49 s | [youtu.be/roYs1J7nXws](https://youtu.be/roYs1J7nXws) | [TZX](tapes/mfm-285.tzx), [PZX](tapes/mfm-285.pzx) |
| Digital A1 | 25.4 s | [youtu.be/SLTfh1InJJY](https://youtu.be/SLTfh1InJJY) | [TZX](tapes/digital-a1.tzx), [PZX](tapes/digital-a1.pzx) |

`make videos` films the P4 and ROM ones again into `build/videos/` (macOS). Each experiment branch
films its own with the `video.py` in its folder (`nrz/`, `bi/`, `dig/`), as that folder's README says.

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
| `tapes/` | The demo as filmed in the ROM format and the experimental formats, as TZX and PZX (P4's is at the top). |
| `example/` | The demo: a BASIC loader with the P4 loader and its glue packed in a REM line, then the demo code, a screen and 14 KB in P4. The block holds a short show for the 48K and later: a dancing figure in colour and a two-voice beeper tune (`example/w87/`). `make_example.py --rom` builds the same demo in the ROM format, as a baseline, and `video.py` films either. |
| `sim/` | Z80 core with per-model contention, tape-deck model, test harness, `sweep.py` (fault sweep against the ROM). |
| `tests/` | The test suite. |

## Building and testing

You need python3, sjasmplus and, for the demo, the ZX0 compressor (`z88dk-zx0` from z88dk, or Einar Saukas's `zx0`, v2 format). The Makefile takes them and ZEsarUX (for the 48K ROM image) from `TOOLS_PATH`, which is `../zx3d/.tools` by default. Override `SJASMPLUS`, `ZX0`, or `ZX_ROM48` for the ROM image, to use other installations.

```sh
make            # build/p4.bin and friends, and the demo tape in build/example/
make test       # everything, about 15 minutes on 10 cores
make test-quick # tape writer, saver, round trips, builder: about 2 minutes
make videos     # films of the demo loading in P4 and in the ROM format, into build/videos/ (macOS)
```

The demo tape is `build/example/p4demo.tzx`, also written as `.pzx` and `.wav`. Built copies are kept at the top of the repository, [p4demo.tzx](p4demo.tzx) and [p4demo.pzx](p4demo.pzx), to load in an emulator without building anything. They are the ones filmed, with the whole demo in the REM line; `make tapes` rebuilds and refreshes them.

## Status

Everything here is tested only in simulation: a T-state-exact Z80 core with the contention of each model, and a model of cassette faults. The faults modelled are speed error, wow, flutter, jitter, dropouts, treble loss, azimuth error, hiss, hum and comparator offset. The decks were tuned so the ROM format fails about as often as on worn 1980s players. Nothing has been tried on real hardware yet. The next step is a P4 WAV recorded to cassette and loaded on a real 128K.

## Licence

MIT: see [LICENSE](LICENSE). The demo's ZX0 unpacker, `example/zx0/dzx0_standard.asm`, is by Einar Saukas and Urusergi under the BSD 3-clause licence in [example/zx0/LICENSE](example/zx0/LICENSE). The ROM image the tests load is not part of this repository.
