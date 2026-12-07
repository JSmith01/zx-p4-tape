# Digital max-speed loader (experiment)

The fastest load a 48K, 128K, +2 or +3 can take from a CD or a lossless file played at 44.1 or 48 kHz, with
no redundancy: one block, one check at the end. It is not part of P4. The design, the measurements and what
they show are in [docs/experiments/digital-max-speed.md](../docs/experiments/digital-max-speed.md).
Everything here has run only in simulation.

| file | what |
|---|---|
| `digformat.py` | the format: profiles, a block's pulses, the check, a reference reader |
| `gen_loader.py` | writes the Z80 loader for a profile |
| `digload.asm` | the loader for the default profile, as `gen_loader.py` writes it (do not edit) |
| `digtape.py` | the tape writer: ROM blocks and digital blocks as WAV (band-limited), TZX or PZX |
| `romfast.py` | the fast ROM stage: ROM blocks timed close to what LD-BYTES takes, and their margins (below) |
| `digrun.py` | assembles the loader and runs it on the Z80 core (`sim/z80.py`) |
| `eye.py` | the margin at every decision of a load, from the core's own sample times |
| `sweep.py` | the margin swept over the player model's parameters |
| `btpath.py` | A1 through a Bluetooth codec (SBC, AAC, aptX via ffmpeg) and a cassette deck's playback filters ([report](../docs/experiments/bluetooth-deck.md)) |
| `probe.py` | the probe tape: what a real EAR input does, and which profile would load (below) |
| `probe.asm` | the probe's Z80 program, as `probe.py` writes it (do not edit) |
| `nrz.py` | run-length and byte-burst NRZ in the player model, Python readers only (`make dig-nrz`) |
| `boot.asm`, `show.asm`, `make_show.py` | the P4 demo in A1, only the loader at ROM speed: a TZX, PZX and WAVs (`make dig-show`, below) |
| `snafetch.py`, `tapesnap.py`, `snasurvey.py` | game snapshots (from the archive, or made from tapes in ZEsarUX) and the room they leave for a snapshot loader ([report](../docs/experiments/sna-loader-room.md)) |
| `sna2tape.py` | a tape from a `.sna` or `.z80` of a 48K or 128K: the A1 loader at ROM speed, then the snapshot in A1, which starts the game and leaves 20-24 bytes behind (below) |
| `video.py`, `encode_video.swift` | film that tape on the Z80 core, from power-on to 30 s of the show, as a 1080p50 .mov (`make dig-video`) |
| `../sim/digital.py` | the player model: band-limited render, DAC, AC coupling, input low-pass, comparator |
| `../tests/test_dig.py`, `test_probe.py`, `test_nrz.py`, `test_digshow.py`, `test_sna2tape.py` | the tests |

```sh
python3 dig/gen_loader.py --profile A5 -o build/dig/digload.asm   # the loader for another profile
python3 dig/digtape.py out.wav --rate 48000 --dig data.bin         # the default, A1
python3 tests/test_dig.py                                           # a few seconds
make dig-probe                                                      # the probe tape into build/dig/
python3 dig/sweep.py --seeds 3 --json build/dig/sweep.json          # about 5 minutes
```

## The routine

```
dig.load   IX = where to load, DE = length (1-65533)
           -> carry, A = 0: loaded, the check is right
              no carry, A = 1 no pilot in 16,384 halves
                            2 bad length
                            3 BREAK (SPACE) while looking for the pilot
                            4 the data stopped: a half too long for a symbol
                            5 more data than the length
                            6 the check is wrong
```

It turns interrupts off and back on, keeps IY, HL' and SP, and uses everything else. All of it (828 bytes
for A1) must sit in `$8000-$BFFF`, which no model contends. It never writes past `IX + DE`, whatever the
tape holds. Assemble the file at any address in that range; the module is `dig`.

## The tape

Lengths in T-states at 3.5 MHz. A pilot of 1024 halves of 720-756 T, a sync of 360 and 480 T, two check
bytes, the data, and a terminator half. Each byte is four halves, most significant pair first; a pair `k`
is a half of `h + k * D` T. The check is two 8-bit sums (Fletcher-style, mod 256) that come to zero.

| profile | h, D (T) | kbps | 32 KB | 48 KB |
|---|---|---|---|---|
| **A1 (default)** | 144, 72 | 27.8 | 9.6 s | 14.4 s |
| A7 | 144, 64 | 29.2 | 9.2 s | 13.7 s |
| A5 | 120, 72 | 30.7 | 8.8 s | 13.0 s |
| A6 | 120, 64 | 32.4 | 8.3 s | 12.3 s |
| A2 | 144, 48 | 32.4 | 8.3 s | 12.3 s |
| A8 | 96, 72 | 34.3 | 7.9 s | 11.7 s |
| A3 | 120, 48 | 36.5 | 7.4 s | 11.0 s |
| A4 | 96, 48 | 41.7 | 6.5 s | 9.7 s |
| W44 | 2-5 samples at 44.1 kHz | 25.2 | 10.6 s | 15.8 s |
| W48 | 2-5 samples at 48 kHz | 27.4 | 9.8 s | 14.6 s |

Times are for random data, pilot included; zeros are the shortest halves, so most real data loads faster.
W44 and W48 are the whole-sample baseline, written as plain square waves of whole samples. Why A1 is the
default, and why the faster profiles are not, is in the experiment document.

## The demo tape

`make dig-show` builds main's demo (`example/`) with its screen and 14 KB block in A1 instead of P4, into
`build/dig/show/`:

| file | for |
|---|---|
| `digshow.tzx`, `digshow.pzx` | emulators |
| `digshow-44k.wav`, `digshow-48k.wav` | a player at 44.1 or 48 kHz, as for the probe tape (below) |

It is the same BASIC loader as main's, but its line 1 REM holds only the A1 loader: `boot.asm` and
`digload.asm`, 865 bytes, packed with ZX0 to 630 with the REM stub's unpacker. `boot.asm` loads the
demo's code, `show.asm` (848 bytes), as the first A1 block to `$8400` and jumps there. The code loads
the screen straight into the display and the 14 KB block to `$C000` with boot's `load`, each a plain A1
block, checks the block's sum and plays the show (the figure and its tune) until a key. A block that
fails to load stops with the ROM's own report, `R Tape loading error`, as `LOAD` does, and SPACE while
the loader waits for a pilot with `D BREAK - CONT repeats`.

The ROM blocks are written at `romfast.py`'s F10 timing, and the pauses are cut to what the loader
needs (`--layout fast`, the default; `--layout standard` writes the ROM's own timing with a 1 s pause
after each block). The show starts 12.8 s after the tape does, and the tape is 12.6 s long: 7.0 s for
the ROM stage and its pause, then 5.5 s of A1, the three blocks with 0.1 s between them. Before, with
the whole program in the REM line at standard timing, the show started at 23.7 s, and main's P4 tape is
71.8 s. Packing the A1 blocks with ZX0 as well (the middle columns) took the show to 9.0 s; the blocks
are kept plain.

| | before: standard ROM blocks, program in the REM | F10, program in the REM, payload packed | F10, only the loader in the REM, payload packed | F10, only the loader in the REM, plain blocks (default) |
|---|---|---|---|---|
| header: pilot, pause | 5.0 s, 1 s | 2.0 s, none | 2.0 s, none | 2.0 s, none |
| BASIC block: bytes, pilot, bits | 1,493, 2.0 s, 8.6 s | 1,502, 1.6 s, 6.9 s | 693, 1.6 s, 3.1 s | 688, 1.6 s, 3.1 s |
| pause before A1 | 1 s | 0.3 s | 0.15 s | 0.15 s |
| A1: bytes, time | 21,104 in two blocks, 4.8 s and a 1 s pause | 3,323, 1.2 s | 4,024, 1.3 s | 21,952 in three blocks, 5.3 s and two 0.1 s pauses |
| **the show starts** | **23.7 s** | **12.6 s** | **9.0 s** | **12.8 s** |
| whole tape | 24.5 s | 12.2 s | 8.5 s | 12.6 s |

`make test-digshow` (also in `make test-dig`, about 20 s) boots the 48K ROM on the Z80 core, types
`LOAD ""` and plays the whole tape: the TZX's pulses and both WAVs through the player model, on a 48K, a
128K and a +3 (44.1 kHz only). Each must return to BASIC with 0 OK after the show, with the screen and
the block right. SPACE while the loader waits for the code's pilot must stop it with report D, and a
dropout in the 14 KB block must stop it with report R, on the TZX on a 48K and the 48 kHz WAV on a 128K.

`make dig-video` films the TZX's pulses on the core's 48K: power-on, `LOAD ""` typed, the ROM stage, the
A1 block, 30 s of the show, then SPACE. The output is `build/dig/digshow.mov` (H.264 1080p50, 48 kHz
PCM sound of the tape and the speaker, 51.3 s) and a thumbnail, `digshow.png`, taken at 40 s. It needs macOS
for `swiftc` and AVFoundation, and takes about a minute.

### For a Bluetooth link into a deck

`make dig-show-bt` builds the same demo in the slower `BT1` (20.8 kbps) and `BT2` (14.6 kbps) profiles,
with the `bt` layout: the ROM blocks at the ROM's own timing, short pauses and digital pilots twice as
long. It copies their TZX and PZX to `tapes/digital-bt1.*` and `digital-bt2.*`; the WAVs to play
stay in `build/dig/show-bt1/` and `show-bt2/`. `make test-digshow-bt`
also plays them through SBC, AAC and deck filters. Why and how they fare:
[docs/experiments/bluetooth-deck.md](../docs/experiments/bluetooth-deck.md#demo-tapes-for-the-reporter).
`make_show.py --profile` takes any profile; each tape gets the loader generated for its profile.

## Snapshots to tape

`sna2tape.py` makes a tape of a snapshot, `.sna` or `.z80`, of a 48K, 128K, +2, +2A, +3 or Pentagon 128,
that loads with the A1 loader and starts the game where the snapshot left it:

```sh
python3 dig/sna2tape.py game.z80 -o game.tzx                 # or .pzx, or .wav (--rate 48000)
python3 dig/sna2tape.py game.sna -o game.tzx --rom standard  # the ROM's own timing for the BASIC part
```

`make sna2tape` builds the same tool as one program, `build/sna2tape`, from `dig/sna2tape.c`. It needs
only a C compiler and zlib, and none of the tools the Python one calls (sjasmplus, z88dk-zx0), so it can
be copied anywhere. It takes the same options and writes the same tapes and report, byte for byte: so
it did for 451 real snapshots, with `--quick`, and seven of them without it, as TZX; for one as PZX and
WAV as well.

```sh
build/sna2tape game.z80 -o game.tzx
```

It packs with Einar Saukas's ZX0 compressor, built in, and writes the Z80 code itself. The two pieces
it can't write itself, the A1 loader and the ZX0 unpacker, are assembled in advance into
`dig/sna2tape_blobs.h`, with the words that hold an address marked so they can be moved. After a change
to either, or to the BASIC line, `make sna2tape-blobs` remakes that header.

The snapshot's RAM is all the game's, so the loader has to borrow some of it and give it back:

1. **The ROM stage** is the demo tape's: the BASIC loader with the A1 loader packed in its REM line,
   at F10 timing by default. The REM line's code pages in the 48K ROM and bank 0 on a 128K or +2A/+3
   (a 48K tape locks the paging there), and unpacks the loader (938 bytes for a 48K tape, about 610
   packed) to **X**: about 1 KB of uncontended RAM, placed where the snapshot's own bytes there pack
   best. For a 48K tape that is anywhere in `$8000-$FFFF`, for a 128K tape in bank 2.
2. **A 128K's other banks** come first: all but 5, 2 and the one the snapshot has at `$C000`. Each is
   paged in at `$C000` in turn. Those that pack come as many to an A1 block as fit below X and are
   unpacked from there, with a pause after the block for the unpacking. The rest load straight to
   `$C000`.
3. **The 48K the Z80 sees** loads around X, the part below X and the part above it. Each part goes
   packed with ZX0 or as it is, whichever loads and unpacks sooner, in one block or two. The tool
   picks from five layouts by their exact A1 time and the unpacking's (21 T a byte unpacked and 100 T
   a byte packed, measured on the core). A 128K tape then sets `$1FFD`'s ROM bit and the snapshot's
   `$7FFD`, its lock included; and the AY's registers where the snapshot has them (a `.z80`).
4. **The finishing code** comes in that RAM, in **R**: a run of one value, anywhere in the 48K the Z80
   sees, as long as the code (about 160 bytes). Just before R is **W**, a stretch whose bytes pack
   well enough to make room for X's own bytes, packed, as well. The code puts X's bytes back over the
   loader, unpacks W in place, and sets I, IM, the border, IX, IY and the alternate registers.
5. **T**, the last 20-24 bytes, sits just below the snapshot's SP. It fills R with its value, takes DE,
   BC, HL and AF from its own tail, which ends at SP, and jumps to the PC, with EI if the snapshot had
   interrupts on. R is set so that it is the snapshot's own value when the game's first instruction
   runs.

Interrupts stay off from the A1 stage on. What is left afterwards is T's bytes, in the part of the
stack the game's next pushes overwrite. When no run of one value is long enough for R, R goes into the
screen, where its fill changes the fewest visible pixels: pixels where ink and paper are the same don't
count, and the top and bottom rows count least. When SP has no RAM below it, T goes there too. The
tool reports where everything went.

A 128K snapshot makes a 128K tape, unless its paging is locked as a 48K has it (bank 0, the 48K ROM):
then a 48K tape, which loads on a 48K too. `--target 48k` takes the 48K the Z80 sees of any 128K
snapshot. A 128K tape stops with `4 Out of memory` before it loads anything on a 48K, or on a 128K
locked in 48 BASIC: its REM line checks that bank 1 is not bank 0.

A Pentagon 128 needs nothing of its own. It decodes `$7FFD` as a 128K does, takes the `$1FFD` write as
`$7FFD` as a 128K does, and has no contended memory, which the loaders don't count on. So a 128K tape
loads on it, and a Pentagon's snapshot (a `.z80` for hardware 9, or a 128K `.sna`) makes an ordinary
128K tape, which loads on a 128K, +2, +2A and +3 too. There a game that counts on the Pentagon's timing
may run differently: the report says so. A `.sna` taken with the TR-DOS ROM paged in is refused, as a
tape can't page that ROM back.

On the 100 games of the [snapshot survey](../docs/experiments/sna-loader-room.md) from 1986-1988, the
game starts 11.3-19.0 s after the tape does, 16.4 s in the median, about 7.4 s of it the ROM stage. 98
find a run for R. In *The Great Escape*, the fill changes 77 weighted pixels (a one-pixel gap in each
of six character rows of the flagpole and the frame), in *Sir Fred* 4. On 268 other 48K snapshots, from
that survey's first sample (smaller programs: 9.7 s in the median), one puts R in the screen (263
weighted pixels), and three have SP at `$4002`, with T at the top of the screen. Of that sample's 68
128K snapshots, 14 are locked as a 48K and make 48K tapes. The other 54 make 128K tapes of one to six
A1 blocks, and their games start 10.4-34.8 s after the tape does, 17.9 s in the median. All find a
run for R.

`make test-sna2tape` (also in `make test-dig`, about a minute) runs the tapes on the Z80 core for eleven
made-up snapshots, each sending the planner a different way, one of them a Pentagon's `.z80`. The 48K
ones run on a 48K, a 128K, a +3 and a Pentagon, the 128K ones on all but the 48K: the TZX's pulses, and
a 44.1 kHz WAV through the player model. Each tape must also be the same bytes from `build/sna2tape` as
from `sna2tape.py`: the TZX, and the WAV where the test plays one. The core's memory is flat, so the
test pages the banks itself. At the jump to the PC, every register must be the snapshot's, and all of
RAM but T and a damaged R; on a 128K, all eight banks, `$7FFD`, `$1FFD`'s ROM bit and the AY's
registers too. A dropout must stop the loader at its HALT, with a red border, and a 128K tape on a 48K
must stop with `4 Out of memory`. `python3 tests/test_sna2tape.py game.z80 ...` runs real snapshots the
same way (`--machine plus3` or `pentagon` for those). All 436 above pass, the 128K ones on the +3 and
the Pentagon as well, and so do the first sample's four Pentagon `.z80`s, on a 128K and a Pentagon.

## The probe tape: which profile your machine and player can take

Everything above is from a model of the player and the EAR input whose values are guesses. The probe
tape measures them on your own Spectrum and player, and says which profile would load and with how much
to spare. What it measures and how is in the
[experiment document](../docs/experiments/digital-max-speed.md#the-probe-tape).

**Build it** with `make dig-probe`. It writes, in `build/dig/`:

| file | for |
|---|---|
| `probe-44k.wav` | a CD player, or a phone or computer playing at 44.1 kHz |
| `probe-48k.wav` | a player or sound card that runs at 48 kHz |
| `probe.tzx`, `probe.pzx` | emulators (they show what a perfect signal gives) |

**Play it.**

1. Use the WAV that matches the player's own rate: 44.1 kHz for a CD or most phones, 48 kHz for most
   computer sound cards. A player that resamples one rate to the other changes every length; if you
   are unsure, run both and keep the better.
2. Play it as a lossless file (WAV, FLAC, or a CD you burned from the WAV), never MP3 or AAC.
3. Turn off everything that shapes the sound: equaliser, bass boost, "enhancer", loudness, normalising,
   crossfade, gapless "smart" fades, and Bluetooth (play from the wired headphone or line output).
4. Volume: near the top, below where it clips. On a phone, the maximum without a volume warning.
   Then try it a step lower: the profile you choose should pass at both.
5. On the Spectrum: `LOAD ""` (on a 128K, +2 or +3, choose Tape Loader from the menu). The program
   loads at ROM speed in about 47 s; then the probe takes about 33 s more. Do not stop the player
   between the two. SPACE stops the probe and goes back to BASIC.

**Read the screen.** On a good channel it looks like this (a perfect signal on a 48K):

```
DIGITAL TAPE PROBE 1
TONE 720  HI  +0 LO  +0 OFS  +0

 LEN   HI   LO   LEN   HI   LO
  96   +0   +0   240   -1   +1
 120   +1   -1   264   +1   -1
 144   +1   -1   288   -1   +1
 168   +0   +0   312   +1   -1
 192   +0   +0   336   +1   -1
 216   -1   +1   360   +0   +0

PROFILE KBPS MARGIN VERDICT
 A1     27.8   +19  YES
 A7     29.2   +11  YES
 A5     30.7   +19  YES
 A6     32.4   +12  YES
 A2     32.4    +3  THIN
 A8     34.3   +19  YES
 A3     36.5    +3  THIN
 A4     41.7    +3  THIN

A1 LOADER: OK, 2048 BYTES
```

- **`TONE 720`**: a steady tone of 720 T halves. `HI` and `LO` are how much longer, in T, the high and
  the low halves came out than the tape wrote, averaged over 128 of each. `OFS` is half their
  difference: positive means the high halves are longer. This is the offset each loader measures on
  its pilot and corrects, up to ±40 T for A1, A2 and A7 and less for the others. Good to about ±3 T.
- **The tone table**: the same for tones of 96 to 360 T. On a good channel every figure is within a
  few T. Figures that grow apart as the tone gets shorter show the input's filtering. Instead of
  numbers a line can show `EDGES -n` (n edges lost: the input cannot follow halves that short),
  `EDGES +n` (extra edges: noise, or a level too low), `NO SYNC` (the section was not found) or
  `NO END`. On a 128K or +2 the figures read about 1% short, and on a +2A or +3 about 1% long, of the
  length (the machines' clocks and contention); that is the same for both levels, so `OFS` is not
  affected.
- **The profile table**: for each profile, the probe plays 4,096 halves of a known random sequence at
  that profile's lengths and finds, after the loader's own offset correction, how far the worst half
  could have moved before the loader would misread it. That is the `MARGIN` in T: `YES` at 10 or more,
  `THIN` from 0 to 9, `NO` below 0 or if the section did not come through (its status is shown
  instead).
- **`A1 LOADER`**: a real 2 KB block in the default profile, loaded by the real loader and checked byte
  by byte: `OK, 2048 BYTES`, `ERROR n` (the loader's code, as in the table above), or `WRONG BYTES`
  (the check passed on wrong data, which should never happen).
- Rows 22 and 23 are left to BASIC's report when the probe returns.

**Choose a profile.** Take the fastest profile with `YES` (the table is in rate order, fastest at the
bottom). `THIN` loads may work on one run and fail the next; use them only if the probe says `YES` for
them at a second volume and on a second run. The margin errs low on a very clean channel (a perfect
signal shows A2, A3 and A4 `THIN` at 3 T where the loader has 12 T): it is fitted to channels that
wander, where the choice is close. If `A1` itself is not `YES`, check the volume and the
player's settings first: `OFS` far from 0 or `EDGES` lines on the longer tones point at the level or
the player, not at the profile. Then build the loader for the profile you chose with
`python3 dig/gen_loader.py --profile A5` and write the tape with `--profile` (see `digtape.py --help`).

What the probe cannot see: halves shorter than about 88 T (it cannot time them), the spread of
single halves within its 24 T grid (the profile margins show it; the tone table does not), the W
profiles, and the difference between a player that runs fast and a Spectrum that runs slow.
