# Integrating P4 into a program

This guide covers loading P4 blocks in a ZX Spectrum program, making the tape, and saving from the Spectrum. [format.md](format.md) describes the format and why it is built this way.

## What a program gets

- **`p4.load` reads one block.** You pass the destination, the length in bytes, a block ID and the parity group size it was saved with. The bytes land exactly there, and nothing around them is touched.
- **`p4.resume` continues an earlier load.** It keeps the chunks already read. A failed pass therefore needs only a rewind and another play, not a fresh start.
- **`p4.save` writes a block in the same format** through the MIC output.
- **The loader works on the 48K, 128K, +2, +2A, +3 and Pentagon**, and the clones that share their timings.
- **It calibrates on every chunk**, so motor speed, the 128K's faster clock and slow speed drift (wow) don't matter.

## Requirements

- **The timing code must run in $8000–$BFFF.** `p4fast.asm` (347–556 bytes) times tape edges, and its timing breaks in RAM the ULA contends. `$4000–$7FFF` is contended on every model, and so is `$C000–$FFFF` on a 128K with an odd bank paged in or on a +2A/+3 with banks 4–7. `p4fast.asm` asserts the range at assembly time. `P4_FAST_ANYWHERE equ 1` turns the check off, for instance for a Pentagon-only build.
- **Everything else may go anywhere.** That covers `p4load.asm`, the work area, the parity buffers and the destination, contended or not. The loader copies each chunk into place between chunks, when timing doesn't matter. This includes the stack.
- **Interrupts are off while the loader runs.** The loader turns them off itself, and on return restores the state it found.

## Including the source (sjasmplus)

```asm
P4_WORK      equ $b000          ; 256-aligned, P4_WORK_SIZE bytes
P4_PARBUF    equ $a000          ; 256-aligned, 256 bytes a parity group
P4_HOOK      equ my_hook        ; optional: see below

    org $8000
    INCLUDE "zx-p4-tape/src/p4fast.asm"     ; must end up in $8000-$BFFF
    INCLUDE "zx-p4-tape/src/p4load.asm"     ; anywhere

load_level:
    ld ix,$c000                 ; destination
    ld de,12345                 ; length in bytes, 1-32768
    ld a,$21                    ; block id, as written on the tape
    ld c,8                      ; parity group size the tape was made with
    call p4.load
    ret c                       ; whole
    ...                         ; A = 1: ask for a rewind, then call p4.resume
```

Both files include `p4config.inc`, which reads the options below. Define the options before the first `INCLUDE`. The two files may be included in either order and at different addresses. All labels live in `MODULE p4`.

To keep `p4fast.asm` in a fixed spot while the rest of the program moves, assemble it with `DISP $BE00` … `ENT` and copy it there before loading. That's how zx3d's kernel runs its tape code.

### Options

| EQU | default | meaning |
|---|---|---|
| `P4_WORK` | required | Work area, 256-aligned. Size is `P4_WORK_SIZE`: $500 (1,280 bytes), $800 (2,048 bytes) with `P4_GUIDED`, or with `P4_REPAIR` $1080 (4,224 bytes) with the default 16 repair slots, $1380 (4,992 bytes) with `P4_GUIDED` as well; each slot more or less is 38 bytes. |
| `P4_PARBUF` | required with parity | Buffers for parity chunks: 256 bytes per group, 256-aligned. |
| `P4_PARBUF_GROUPS` | 16 | Groups `P4_PARBUF` can hold. A block with more groups is refused (status 2). |
| `P4_PROFILE` | 570 | Pulse width: 570, 855 or 427 T. Must match the tape. |
| `P4_TRACK` | 1 | Wow tracking: follow slow speed drift between pilots. |
| `P4_PARITY` | 1 | Rebuild one lost chunk per parity group. With 0, the group size passed must be 0. |
| `P4_GUIDED` | 0 | Guided rewinds: tell the player when to rewind and how far (see below). |
| `P4_REPEAT_LIMIT` | 2 | Guided: rewinds for the same chunk before it reports "damaged". |
| `P4_REPAIR` | 0 | Mend chunks that fail their CRC by trying their least certain symbols, and recover from a false sync in a pilot (see [Repair](#repair)). Needs `P4_TRACK`. |
| `P4_REPAIR_SLOTS` | 16 | Repair: chunks with a bad CRC it can remember, 1–64. 38 bytes each. |
| `P4_REPAIR_TRIES` | 64 | Repair: CRC checks it may spend on one chunk, 1–255. Fewer tries mean a smaller chance of a wrong repair. |
| `P4_HOOK` | none | Address of a routine called between chunks (see below). |
| `P4_FAST_ANYWHERE` | 0 | 1 lets `p4fast.asm` sit outside $8000–$BFFF. |
| `P4_LOAD_BORDER` | 0 | 1: ROM-like border stripes while loading, red and cyan in the pilots, blue and yellow in the data, with MIC clear. The border keeps its last stripe after the call: set it again if it matters. Costs 18 bytes in `p4fast.asm` (22 with `P4_REPAIR`) and no timing margin (see [docs/format.md](format.md#21-sampling)). |

The saver, `p4save.asm`, reads `P4_PROFILE` and three options of its own:

| EQU | default | meaning |
|---|---|---|
| `P4_SAVE_PARITY` | none | A 256-byte buffer. Without it, the saver refuses a non-zero group size. |
| `P4_SAVE_BORDER` | 0 | 1: ROM-like border stripes while saving. |
| `P4_LEAD_PILOT`, `P4_CHUNK_PILOT` | 1500, 112 | Pilot lengths in half-pulses. Keep the defaults unless a hook needs more time between chunks. |

### Sizes

The timing part and the rest, in bytes, from `tools/p4build.py`. "ZX0" is both parts in one piece,
packed with ZX0 v2 (`z88dk-zx0`): what a program that compresses its code stores for the loader.
Unpacking needs the 68-byte `example/zx0/dzx0_standard.asm`, unless the program has it already. The
work area is RAM the loader uses while it runs; it is never stored.

| tracking | parity | guided | repair | `p4fast.asm` | `p4load.asm` | ZX0 | work area |
|---|---|---|---|---|---|---|---|
| on | on | off | off | 441 | 712 | 894 | 1,280 |
| on | on | on | off | 441 | 1,269 | 1,287 | 2,048 |
| on | off | off | off | 441 | 488 | 726 | 1,280 |
| on | off | on | off | 441 | 1,045 | 1,125 | 2,048 |
| off | on | off | off | 347 | 712 | 820 | 1,280 |
| off | off | off | off | 347 | 488 | 650 | 1,280 |
| on | on | off | on | 556 | 1,955 | 1,884 | 4,224 |
| on | off | off | on | 556 | 1,731 | 1,720 | 4,224 |
| on | on | on | on | 556 | 2,582 | 2,331 | 4,992 |
| on | off | on | on | 556 | 2,358 | 2,173 | 4,992 |

`P4_LOAD_BORDER` adds 18 bytes to `p4fast.asm` (22 with repair) and nothing to `p4load.asm`; the
first row packs to 902 bytes with it. On top of that come the parity buffers, 256 bytes per group in the largest block loaded. The saver, `p4save.asm`, is 606 bytes with parity support and 523 without. It also needs its own 256-byte buffer when it saves with parity.

## The calls

### `p4.load` and `p4.resume`

| | |
|---|---|
| **In** | IX = destination (any address). DE = length, 1–32,768. A = block ID. C = parity group size, 0–127 (0: none). |
| **Out** | Carry and A = 0: the block is whole. |
| | No carry, A = 1: the tape went quiet, about 0.4 s of no signal, with chunks missing that parity can't rebuild. |
| | No carry, A = 2: bad arguments. |
| | No carry, A = 3: `P4_HOOK` asked to stop. |
| **Kept** | IX, IY, the alternate registers and the interrupt state. A BASIC `USR` can therefore return. |
| **Changed** | AF, BC, DE, HL. |

- **Length, block ID and group size are not on the tape.** The program must know them; the tool that wrote the tape prints them.
- **Chunks of other blocks are skipped.** Chunks with a different block ID, or with an index the call doesn't expect, are ignored. Several blocks can therefore share a tape, and the loader passes by the ones it doesn't want.
- **The destination has to fit.** It must not overlap the loader, its work area or the parity buffers. It must hold `length` bytes, which may span banks only if they are paged together for the whole call.
- **On a 128K, page in a destination's bank before calling.** Keep it, and the work area, paged in until the call returns.
- **A guided loader returns only when the block is whole (0) or the hook stops it (3).** It never returns 1: it asks for rewinds instead.

`p4.resume` takes the same registers, and must be given the same arguments as the call it continues. It keeps every chunk that passed its CRC, ignores chunks it already has and finishes as soon as the block is whole. A typical non-guided loop:

```asm
    call p4.load
.again:
    ret c
    cp 3
    jr z,.stopped               ; BREAK, from the hook
    call say_rewind             ; "Rewind a little and press PLAY"
    ld ix,dest
    ld de,length
    ld c,group
    ld a,block_id
    call p4.resume
    jr .again
```

### State a program can read

| byte | meaning |
|---|---|
| `p4.got` | Chunks held so far, data and parity. |
| `p4.total` | Chunks on the tape for this block: data chunks plus one parity chunk per group. |
| `p4.fixed` | Chunks rebuilt from parity on the last return. |
| `p4.repaired` | With `P4_REPAIR`: chunks mended from their least certain symbols, since the `p4.load` that began the block. |
| `p4.status` | The last result. |
| `p4.seen_id`, `p4.seen_index` | The block ID and chunk index of the last chunk heard, from any block (see the tape map below). |
| `p4.hint`, `p4.hint_dist`, `p4.hint_chunk` | Guided only: see below. |

`p4.got` against `p4.total` makes a progress bar. With parity, a block can be whole before `got` reaches `total`.

### The hook

`P4_HOOK` is called with interrupts off and A set to an event:

| A | when | time it may take |
|---|---|---|
| 0 | A chunk has been read and placed. | Keep it under 20,000 T (about 6 ms), or 15,000 T for guided loads of blocks over 16 KB with parity. It runs during the next chunk's pilot, which the loader also needs to lock and calibrate on. On a clean tape chunks start to be lost at about 32,000 T; noise costs re-locks. For more time, lengthen the chunk pilot: each extra 10 half-pulses adds 22,800 T. |
| 1 | Guided only: `p4.hint` has changed. | Same as 0. |
| 3 | A chunk of another block has gone by. `p4.seen_id` and `p4.seen_index` say which. | Same as 0. |
| 2 | Waiting: after every 64 timeouts of the search, about every 80 ms when there's no signal at all. Noise between blocks can make it rarer. | Anything short. A long hook only delays finding the next pilot. |

- **Return with carry clear to carry on, or carry set to stop.** Stopping makes the call return status 3. Checking SPACE on event 2 gives a BREAK key.
- **Registers:** the hook may change any register. The loader keeps IX and IY itself.
- **Paging:** the hook must not page out the loader, the work area, the parity buffers or the destination.
- **The border:** the hook may write to port $FE (border colour), but should keep bit 3 (MIC) clear. With `P4_LOAD_BORDER` the next edge of the tape replaces its colour.

## Repair

With `P4_REPAIR equ 1` the loader does two more things.

**It mends chunks that fail their CRC.** Every P4 symbol is one full period, so a symbol read wrong stays in its place and the rest of the chunk is still right. While it reads, the loader notes each symbol whose count came within 1.5 counts (about 57 T) of a threshold. When a chunk with a good header fails its CRC, it keeps up to 16 of those notes, the CRC read and the CRC of what was read, and puts the chunk's bytes where they belong. At the end of the block, for each such chunk that parity can't rebuild, it tries the noted symbols at the value across their threshold, one at a time and then in pairs, until the CRC passes or it has made `P4_REPAIR_TRIES` checks. The CRC is linear, so each candidate's effect on it is worked out once (about 1,000 T, with a table that jumps 16 bytes at a time) and each check is a compare. The last chunk's padding is known to be zero, so a misread there is put right without a check.

With guided rewinds, the loader tries this before it asks for a rewind: if mending the chunks it remembered makes the block whole, or leaves every group within what parity can rebuild, it asks for nothing. Each remembered chunk is tried once, until it is heard again.

This is for edge jitter, P4's weak spot: on the simulated decks, a 2 KB block with 15 us rms of jitter loads every time instead of 1 in 6. It does little for chunks broken by dropouts or lost pulses, whose errors are not near a threshold.

**It recovers from a false sync.** If the first byte after a sync has a symbol as long as two pilot halves, the sync was a glitch in the pilot (hiss, usually). The loader looks for the sync again with the calibration it has, instead of reading a chunk of garbage and losing the real one.

What it costs:

- **Memory:** about 1,400 bytes more code and a 4,224-byte work area (with 16 slots; 4,992 with guided rewinds).
- **Time between chunks:** about 430 T more after a good chunk. After a chunk that fails its CRC, about 21,000 T to remember it, during the next pilot. Together with the CRC check, the next lock then starts about 51,000 T after the chunk. The lock needs to start within about 73,000 T on a tape at nominal speed, and within about 57,000 T on one running 28% fast, the most the lock accepts.
- **Time at the start:** about 80,000 T to build the jump table, before the tape is heard.
- **Time to mend:** about 25,000 T for a chunk with 16 noted symbols, less with fewer. With guided rewinds this can happen in the pilot of the next chunk, which has room for about one such chunk; a longer job can cost the next chunk, which the rewind logic then asks for.
- **Registers:** it uses IX and IY inside, but still keeps the caller's IX and IY.

**A wrong repair is possible.** A 16-bit CRC passes a wrong candidate about once in 65,536 tries, so a search of 64 tries is fooled about once in 1,000 searches that fail. A wrong repair means a chunk of wrong data in a block that reports itself whole. To keep that rare, the loader repairs only chunks that parity can't rebuild, and only tries symbols that were near a threshold. Lower `P4_REPAIR_TRIES` for a smaller risk (16 tries: about once in 4,000). A program that must never take wrong data should check the block itself, with its own checksum.

## Guided rewinds

With `P4_GUIDED equ 1`, the loader tracks which chunks are missing and where they sit on the tape. It also tracks whether parity can still cover the gaps. It never gives up: it tells the player what to do and keeps listening.

| `p4.hint` | meaning | `p4.hint_dist` |
|---|---|---|
| 0 | Loading normally. | – |
| 1 | Rewind: a chunk that parity can't rebuild has gone by. | Chunks to go back. |
| 2 | Keep playing. On a normal pass this is the usual state, with `hint_dist` = 1. After rewinding too far, `hint_dist` counts chunks already held that will be skipped. | Chunks until the next one needed. |
| 3 | Still missing after `P4_REPEAT_LIMIT` rewinds: the tape is probably damaged at that spot. | As for 1. |

- **`hint_chunk`** is the index of the chunk wanted.
- **Converting `hint_dist` to tape time:** a chunk takes about 0.7 s at profile 570, 0.85 s at 855 and 0.6 s at 427. A rewind of "a few seconds more than asked" is safe: the loader skips what it already has.
- **A new pass starts** when the signal stops for about 0.4 s (the player pressing STOP). A repeated request only counts as a repeat on a new pass.
- **Showing hints:** use the hook's event 1. In simulated trials on a bad deck, players who rewound 0.7 to 2.5 times the asked distance always finished, with 0.19 rewinds on average.
- **Hint 3 is not always real damage.** On a bad deck with no damage it came up 3 times in 32 trials, when noise took the same chunk three passes running. Word it as "try again, or try another copy", not "your tape is broken".

## Finding the block from anywhere on the tape

Every chunk names its block and its index, so the loader always knows where the tape is, even while it is skipping other blocks. With the tape map that `tools/p4tape.py --map map.inc` writes, a program can work out from the hook's event 3 how far the wanted block is. It can then say "rewind about 40 s" or "fast-forward about 12 s" even when the player starts the tape in the wrong place.

The `.inc` map has one row per P4 block, then a 0:

```asm
p4_tape_map:
    db $21, 14                  ; block id, chunks on the tape
    dw 1460, 1509, 662          ; start and first frame in 1/50 s, mean chunk in ms
    ...
    db 0
```

The block heard is `p4.seen_id`, so the tape is at about `first frame + seen_index position × chunk length`, and the wanted block starts at its row's start. The position comes from the tape order: data chunk i is at `i + i / G` with parity groups of G, and parity chunk $80+g at `g × (G+1) + G`. Take the difference, and say it in seconds. `--map map.json` writes the same information, with every chunk's exact times, for build scripts.

In the experiment's simulated trials, the tape started at a random point of a three-block tape. A caller using the map loaded every block, 48 of 48. Hints alone managed 33 of 48.

## Making the tape

`tools/p4tape.py` writes TZX, PZX and WAV. It handles standard ROM blocks, for the BASIC loader and the code that holds P4, and P4 blocks together:

```sh
python3 tools/p4tape.py game.tzx \
    --basic game:loader.bas:10 \
    --code game:32768:build/main.bin \
    --p4 0x21:build/level1.bin:8 \
    --p4 0x22:build/level2.bin:8
```

| option | meaning |
|---|---|
| `--basic NAME:FILE[:LINE]` | A BASIC program from text (a small tokenizer: enough for loaders), with an optional auto-start line. |
| `--code NAME:START:FILE` | A CODE block in the ROM format. |
| `--tap FILE` | Every block of an existing `.tap`. |
| `--p4 ID:FILE[:GROUP]` | A P4 block: block ID, the file, and the parity group size (0 by default; 8 is a good choice). |
| `--profile 570\|855\|427` | Applies to the P4 blocks that follow. |
| `--pause MS` | Silence before the next block (1,000 ms by default). |
| `--lead-pilot N`, `--chunk-pilot N` | Pilot lengths in half-pulses. |
| `--tzx-data generalized` | Uses TZX ID $19 instead of pulse sequences. It's smaller, but fewer players support it. |
| `--rate`, `--bits`, `--invert` | WAV only. |
| `--map FILE` | Also write the tape map: `.inc` for an assembler table, `.json` with every chunk's times. |

The same is available from Python, for a program's build script:

```python
import p4tape                    # zx-p4-tape/tools on sys.path
tape = p4tape.Tape()
tape.rom_basic('game', '10 CLEAR VAL "32767": LOAD "" CODE: RANDOMIZE USR VAL "32768"', autostart=10)
tape.rom_code('game', 32768, main_bin)
tape.p4(level1, 0x21, group=8)
tape.write_tzx('build/game.tzx')
tape.write_wav('build/game.wav')
```

The block ID, the group size and the profile written here must match what the program passes to `p4.load`.

**Code in the BASIC loader.** A short program can skip its CODE header and block by riding in a REM line: `rem_code={1: code}` (on `rom_basic`, or `zxtap.basic_program`) makes line 1 a REM followed by those bytes. They start at PROG + 5, and PROG moves with Interface 1 and TR-DOS, so call them through it: `RANDOMIZE USR (PEEK VAL "23635"+VAL "256"*PEEK VAL "23636"+VAL "5")`. USR passes that address in BC. The P4 timing code still has to run from `$8000`–`$BFFF`, so the REM code must copy or unpack the program there. The demo does this. `example/remstub.asm` copies the ZX0 unpacker and the packed boot out of the REM line, unpacks the boot to `$8000` and jumps there. The boot (`example/boot.asm`) is the loader and only the glue its loads need: the rewind prompt, the hook and print. Its 1,378 bytes take 1,169 in the REM line, and the tape is about 10 s shorter than with a CODE block. The boot loads the rest of the demo, 920 bytes, as the first P4 block on the tape, with the same rewind prompt, and jumps to it.

**Which file for which player:**

- **TZX or PZX** for emulators and tape-file players (TZXDuino and similar). Pick an emulator that plays the pulses at their exact lengths, as Fuse does. ZEsarUX's `--realtape` mode doesn't: it rounds every pulse to its audio sample rate, and only an untracked build loads, from PZX on a 48K (see format.md §5.7). Its standard tape mode doesn't run custom loaders at all.
- **In a TZX** the standard block just before a P4 block is written as a turbo data block (ID $11) at ROM timings. Emulators that load standard blocks instantly, like Fuse with tape traps on, stop the tape after them, and nothing would start it again for P4. A $11 block plays in real time, so the tape runs on into P4. The ROM loads it as usual.
- **WAV** for playing from a computer or phone, or for recording onto a cassette. Record at normal level with noise reduction (Dolby) off, on a deck whose heads are clean and aligned. The default 44.1 kHz, 8-bit file is enough: edges stay within a tenth of a sample.

## Saving from the Spectrum

```asm
P4_SAVE_PARITY equ $a000        ; 256 bytes, only for saving with parity
    INCLUDE "zx-p4-tape/src/p4save.asm"     ; in $8000-$BFFF, with its stack

    ld ix,scores
    ld de,scores_len
    ld a,$70                    ; block id
    ld c,4                      ; parity group size, 0 for none
    call p4.save                ; carry: saved; NC: bad arguments
```

- **Output:** the saver toggles MIC (bit 3 of port $FE). Its half-pulses match `tools/p4format.py` to the T-state on uncontended machines. On a 48K or 128K they stay within 6 T, because the ULA delays the `OUT`s.
- **Gaps:** it computes each chunk's CRC and parity before that chunk's pilot, which leaves 13–19 ms of silence between chunks. The loader accepts that.
- **Registers:** like the loader, it keeps IX, IY, the alternate registers and the interrupt state.
- **Placement:** its code, its stack and preferably the source data should be in $8000–$BFFF. A read from contended RAM can stretch a pulse by up to 6 T.

## Without sjasmplus

`tools/p4build.py` assembles a configured loader, and optionally the saver, into binaries at fixed addresses. It writes:

- `OUT.bin`, or `OUT-fast.bin` and `OUT-load.bin` with `--load-org`;
- `OUT.inc` with EQUs, `OUT.h` with C defines, and `OUT.json`.

```sh
python3 tools/p4build.py --org 0x8000 --work 0xb000 --parbuf 0xa000 -o build/p4
python3 tools/p4build.py --org 0x8000 --load-org 0x6000 --work 0xb000 \
    --no-parity --guided --hook 0x7000 --save -o build/p4
```

The flags match the EQUs: `--profile`, `--no-track`, `--no-parity`, `--guided`, `--repeat-limit`, `--repair`, `--hook`, `--groups`, `--save`, `--save-parity`, `--border` (the saver's `P4_SAVE_BORDER`), `--load-border`. (`--repair` keeps the default 16 slots and 64 tries.) Load the binaries at their addresses and call `P4_LOAD` with the registers above.

From z88dk C, wrap the call in a small assembly routine that sets IX, DE, A and C. z88dk's own frame pointer use of IX is safe, because the loader keeps IX.

## Checking an integration

`sim/` holds the tools the library is tested with:

- a T-state-exact Z80 core with the contention of each Spectrum model;
- a tape-deck model;
- `sim/harness.py`, which assembles a test program around the library and calls it.

`tests/test_example.py` runs `example/` end to end. It boots the 48K ROM, types `LOAD ""` and plays it the whole demo tape, clean and through a worn deck, until BASIC reports 0 OK. After the ROM's own "R Tape loading error" it rewinds and types `LOAD ""` again, up to three times. A copy of that test is the easiest way to check a program's own loading code before trying it on hardware.

`tests/test_show.py` runs what the demo does once its block is in, on each model: a sound loop that takes exactly one scan line a pass, with its screen writes and speaker OUTs placed where the ULA leaves the bus alone. It checks that no pass is ever held up by contention, that what the beam shows is always one whole picture, and that the tune plays on time. The Z80 core has no interrupts of its own; `harness.interrupt` takes one at a HALT or between instructions.

`make test` runs everything, in about 15 minutes on a 10-core machine, most of it two 32 KB guided loads. `python3 sim/sweep.py` puts the loader and the ROM's LD-BYTES through the reference decks and fault points (about 2 minutes). It needs the 48K ROM image that ZEsarUX ships; set `ZX_ROM48` if it lives elsewhere.

## Checklist

- [ ] `p4fast.asm`, and `p4save.asm` if used, assemble to $8000–$BFFF, or run from there after being copied.
- [ ] `P4_WORK` and `P4_PARBUF` are 256-aligned and don't overlap the code, the stack or any destination.
- [ ] The block ID, length, group size and profile in each call match the tape.
- [ ] A 128K program pages in each destination's bank before calling, and keeps the work area paged in.
- [ ] Status 1 leads to a rewind prompt and `p4.resume`, not a restart.
- [ ] Any hook returns within its time budget, with carry clear unless it means to stop.
- [ ] The tape for real decks is a WAV recorded cleanly, or a TZX for a player that keeps pulse lengths exact.
