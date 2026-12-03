# FM, Manchester and MFM: the simplest tape savers and loaders

A demo for the experiment in [docs/experiments/fm-manchester.md](../docs/experiments/fm-manchester.md).
It is not part of P4. A block is read in one pass and checked by a CRC-16, with no chunks, parity or
repair, like the NRZ demo on the `experiment/nrz-4b5b` branch, whose loader this one follows.

| file | what |
|---|---|
| `bi.asm` | `bi.save` and `bi.load`, for any of the three codes |
| `boot.asm` | the demo's REM line: `bi.load` and the few bytes that start it |
| `show.asm` | the P4 demo's code, which loads its screen and 14 KB block in FM, Manchester or MFM |
| `make_show.py` | builds its tape: `build/bi/<code><cell>/<code><cell>.tzx` and `.pzx` |
| `video.py`, `encode_video.swift` | film it on the Z80 core through the 48K ROM, as a 1080p50 movie |
| `../tools/bitape.py` | the format in Python: pulses, decoding, TZX and PZX |
| `../tests/test_bi.py` | the tests, for the five options of the experiment |
| `../tests/test_bishow.py` | the demo tapes end to end through the 48K ROM, for the five options |

```sh
python3 tests/test_bi.py --quick                             # about 15 s on 10 cores
python3 tests/test_bishow.py                                 # about 30 s on 10 cores
python3 tools/bitape.py out.tzx data.bin manchester 570      # a tape of one block
```

## The demo

The demo is the P4 demo (`example/demo.asm`) with its tape in FM, Manchester or MFM. It has the same
BASIC loader, but its REM line holds only `boot.asm`: `bi.load`, without the saver (`BI_SAVER` 0), and
the few bytes that start it. The rest comes off the tape in the branch's format, as three bi blocks:

1. the demo's code, `show.asm` with the show's player (`example/w87/play.asm`), 906 to 914 bytes. Boot
   loads it to `$8500` and jumps there.
2. the screen, loaded straight into the display.
3. the 14 KB block (the dancing figure and the two-voice tune), loaded at `$C000`.

The code loads the screen and the block through boot's `load`, checks the block's sum, and plays the
show until a key is pressed. There are no chunks or parity. A block that fails to load stops as the
ROM's `LOAD` does, with BASIC's report "R Tape loading error". SPACE while the loader waits for a pilot
gives "D BREAK - CONT repeats".

| option | REM line, bytes (loader unpacked) | code block, bytes | tape, s |
|---|---|---|---|
| FM h570 | 653 (1,042) | 906 | 74.5 |
| FM h499 | 655 (1,042) | 906 | 67.1 |
| Manchester h570 | 657 (1,042) | 914 | 74.6 |
| MFM, shortest 570 | 684 (1,054) | 907 | 45.0 |
| MFM, shortest 998 | 684 (1,054) | 907 | 67.3 |

The REM line's bytes are `example/remstub.asm` with the ZX0 unpacker and the packed loader. The
unpacked loader includes 130 to 224 bytes of padding before the jump table, which must start a page.
Before, the REM line held the whole demo: 1,702 to 1,765 bytes, from 2,753 to 2,765 unpacked, and the
tapes took 2 to 4 s longer (FM h570 76.6 s, MFM shortest 570 48.7 s).

```sh
python3 bi/make_show.py --code fm --cell 570        # build/bi/fm570/fm570.tzx and .pzx, 75 s
python3 bi/make_show.py --code mfm --cell 285       # build/bi/mfm285/mfm285.tzx and .pzx, 45 s
python3 bi/video.py --code fm --cell 570            # frames and sound, about half a minute
swiftc -O bi/encode_video.swift -o build/bi/encode_video
build/bi/encode_video build/bi/fm570/video build/bi/fm570/fm570.mov
```

The P4 demo's own tape takes 72 s, with parity.

`video.py` and `encode_video.swift` are the NRZ demo's, pointed at this tape. The videos filmed so far
show the earlier layout, with the whole demo in the REM line (77 s and 49 s tapes).

## The routines

```
bi.save   IX = data, DE = length            -> carry set
bi.load   IX = where to load, DE = length   -> carry set: loaded, CRC good
                                               carry clear, A = 1 tape stopped in the data,
                                               2 a gap the code cannot make, 3 CRC, 4 SPACE
```

Both turn interrupts off, and turn them back on before returning. Both must run in `$8000-$BFFF`, and
the saver must read from uncontended RAM, because they count every T-state. Before including `bi.asm`,
set:

- `BI_CODE`: 0 FM, 1 Manchester, 2 MFM. The default is 0.
- `BI_CELL`: the window (half a bit) in T-states. The default is 570, or 499 for MFM. It can be 250 to
  1600, and the shortest gap must be at least 480 T.
- `BI_PILOT`: the number of pilot halves, 1024 by default.
- `BI_WORK`: 1 KB of tables, page-aligned, at `$B000` by default.
- `BI_SAVER`: 0 leaves `bi.save` out, for a program that only loads. The default is 1.

The options measured in the experiment:

| option | `BI_CODE` | `BI_CELL` | bit, T | shortest gap, T | 2 KB, s |
|---|---|---|---|---|---|
| FM h570 | 0 | 570 | 1140 | 570 | 6.0 |
| FM h499 | 0 | 499 | 998 | 499 | 5.3 |
| Manchester h570 | 1 | 570 | 1140 | 570 | 6.0 |
| MFM, shortest 570 | 2 | 285 | 570 | 570 | 3.0 |
| MFM, shortest 998 | 2 | 499 | 998 | 998 | 5.3 |

The times are for one block with its pilot, without parity.

## The tape

- **Pilot:** `BI_PILOT` halves of 4 windows.
- **Sync:** two halves of 1 window (FM, Manchester) or 2 (MFM).
- **Data:** the bytes and then their CRC-16/XMODEM, high byte first, most significant bit first, then
  a last bit 1, of which only its two windows are sent. Each bit takes two windows, and each window
  ends in an edge or not. Which windows have edges depends on the bit `b` and the one before it, `p`:
  - FM `(b, 1)`: an edge at every bit boundary, and one in the middle of a 1;
  - Manchester `(p == b, 1)`: an edge in the middle of every bit, whose direction is the bit, and one
    at the boundary between two equal bits;
  - MFM `(p == b == 0, b)`: an edge in the middle of a 1, and one at the boundary between two 0s.

  `p` starts at 1. For Manchester and MFM the sync's last edge is the middle of a preamble bit 1, and
  for FM it is the boundary before the first bit.

## How it works

- **Saver.** At the start, it builds a table of each byte's 16 windows, one for a previous bit of 0
  and one for 1. A byte is 16 windows of exactly `BI_CELL` T, written out unrolled. Window 2 counts
  the byte. Window 6 fetches the next byte's windows into `DE'`. Window 16 moves them into `DE`. So
  no window carries more than about 120 T of work, and a window can be as short as 250 T.
- **Loader.** It locks onto the pilot, calibrates and syncs like the NRZ demo. It measures a bias for
  each level on the pilot and builds a class table for each level from it. After every edge, a
  sampling loop of 40 T has counted the gap in passes. The class table turns the count into a class,
  and the class and the decoder's state pick a handler from a jump table.
  - FM has 2 states: at a boundary, or in mid-bit after the middle edge of a 1.
  - Manchester has 2 states. It reads a bit from the level after each middle edge, compared with the
    level after the sync.
  - MFM has 2 states: in mid-bit, or at a boundary between two 0s.

  A handler shifts 0, 1 or 2 bits into `D` behind a marker bit. When the marker falls out, `D` is a
  byte. Every path from an edge back into the loop takes 40k + 8 T and leaves k in `B`.
- **Size.** About 1.8 KB with the aligned jump table, and 1 KB of tables at `BI_WORK`.
- **Time after an edge.** The longest path, a gap that ends a byte, is back to sampling at 0.72 to 0.74
  of the shortest gap (0.57 for MFM at cell 499). Once per block, the switch to the CRC takes 0.86 to
  0.9 (0.65).
