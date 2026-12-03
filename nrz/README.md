# NRZ demo: the simplest 4B5B tape saver and loader

A demo for the line-code experiment ([docs/experiments/nrz-line-codes.md](../docs/experiments/nrz-line-codes.md)).
It is not part of P4. It is one block, read in one pass and checked by a CRC-16, with no chunks, parity
or repair.

| file | what |
|---|---|
| `nrz.asm` | `nrz.save` and `nrz.load` |
| `demo.asm` | loads a screen and shows it; then S saves it, L loads one |
| `make_demo.py` | builds `build/nrz/nrzdemo.tzx` |
| `boot.asm` | the show tape's REM line: the loader and the few bytes that load `show.asm` and report a failed load |
| `show.asm` | the P4 demo (`example/`) with its screen and 14 KB block in NRZ: animation and music once loaded |
| `make_show.py` | builds `build/nrz/show/nrzshow.tzx` |
| `video.py`, `encode_video.swift` | film the show tape on the Z80 core, from power-on to 30 s of the show, as a 1080p50 .mov |
| `../tools/nrztape.py` | the format in Python: pulses, decoding, TZX |
| `../tests/test_nrz.py` | the tests |

```sh
python3 nrz/make_demo.py          # build/nrz/nrzdemo.tzx: LOAD "" it
python3 nrz/make_show.py          # build/nrz/show/nrzshow.tzx: the P4 demo, loaded in NRZ
python3 tests/test_nrz.py         # about 30 s
```

The video: `python3 nrz/video.py` films the show tape into `build/nrz/video`. Then
`swiftc -O nrz/encode_video.swift -o build/nrz/encode_video` and
`build/nrz/encode_video build/nrz/video build/nrz/nrzshow.mov 96` encode it with macOS's AVFoundation.
The result is H.264 1080p50 with 48 kHz PCM sound, plus a thumbnail PNG taken at 96 s.
A film made before the code left the REM line shows the earlier layout of the tape.

## The routines

```
nrz.save   IX = data, DE = length            -> carry set
nrz.load   IX = where to load, DE = length   -> carry set: loaded, CRC good
                                                carry clear, A = 1 tape stopped in the data,
                                                2 bad code word or half, 3 CRC, 4 SPACE
```

Both turn interrupts off and turn them back on before returning. Both must run in `$8000-$BFFF`, and
the saver must read from uncontended RAM: they count every T-state. Before including `nrz.asm`, you
can set four things:

- `NRZ_CELL`: the cell in T-states, 1000 by default (400 to 1600).
- `NRZ_PILOT`: the pilot halves, 1024 by default.
- `NRZ_WORK`: 1 KB of tables, page-aligned, `$B000` by default.
- `NRZ_LOAD_ONLY`: 1 leaves the saver out, 0 by default.

## The tape

- **Pilot:** `NRZ_PILOT` halves of 4 cells.
- **Sync:** two halves of 1 cell.
- **Data:** the bytes and then their CRC-16/XMODEM, high byte first. Each byte is two 4B5B code words,
  high nibble first. They're written in NRZI: a 1 is an edge at the end of its cell. A closing 1
  follows the last word.

Every half is 1 to 4 cells long. At a cell of 1000 T, a 2 KB block takes 7 s, against about 12 s in
the ROM format.

## The show tape

`make_show.py` builds the P4 demo's tape with NRZ in place of P4. The ROM loads the same BASIC loader,
whose REM line holds only the loader and `boot.asm`: 894 bytes, 677 packed with ZX0 and its unpacker
(`example/remstub.asm`). Then come three NRZ blocks: the demo's code (`show.asm` with the show player,
914 bytes, loaded at `$8400`), the screen and the 14 KB block. The tape takes 81.7 s at a cell of 1000 T.
With the whole program in the REM line it was 2,349 bytes, 1,699 packed, and the tape 82.8 s.

A block that fails to load stops the demo as LOAD does: report R Tape loading error. SPACE while the
loader waits for a pilot gives report D BREAK - CONT repeats. There are no rewinds: load the tape again.

## On the simulated decks

The tape loads on the good deck, and on the worn deck when it has no dropouts. With dropouts, it loses
blocks that a dropout hits. It fails the bad deck. The experiment doc gives the numbers and the
reasons.
