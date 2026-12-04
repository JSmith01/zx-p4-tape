# The P4 tape format

P4 is a cassette format for the ZX Spectrum that loads about twice as fast as the ROM's, checks every
256 bytes, and can lose a chunk without losing the block. Section 1 defines it exactly. Section 2 says
how the loader in this repository reads it, section 3 why each choice was made, section 4 which
alternatives were dropped, section 5 what the evidence is, and section 6 where it stops working.

If you are deciding whether to trust it, read these three points first:

- **Everything measured here was measured in simulation.** A T-state-exact Z80 core runs the loader
  against an EAR signal made by a model of a cassette deck. Nothing has run on a real Spectrum with a
  real cassette. The three reference decks are tuned to the ROM's failure rate, not measured from
  players (section 5.1).
- The big fault sweeps (sections 5.2 and 5.3) were run with the research prototype `turbo.asm` in the
  `zx3d` repository (`experiments/tape-turbo/`, with its `README.md` and `format-analysis.md`, here called
  "the research notes"). The loader in `src/` is its descendant, with the same edge timing and decisions.
  `sim/sweep.py` runs the library loader through the same decks and the deciding fault points, and gets
  the same results (section 5.9). `tests/test_loader.py` covers every build option, a worn deck on four
  machine models and the threshold eye.
- Where two sources disagree this document uses the newer one (the prototype's README sweeps of 28 and 29 November
  2026 over the earlier model in `format-analysis.md`) and say so.

Terms. T is a T-state of a 3.5 MHz clock (1 T = 285.7 ns). A *half* is the time between two successive
edges. A *period* is two halves, from an edge to the next edge in the same direction.

---

## 1. The format

### 1.1 Definition

`tools/p4format.py` is the normative reference and wins over this text. All lengths are halves in T of a
3.5 MHz clock. The level flips at the end of every half.

**Profiles.** A profile is a shortest half `h` and a step, `step = 570` T in all of them. Symbol `k`
(0..3) is two equal halves of `h + k*(step // 2)`, where `step // 2 = 285`.

| Profile | symbol 0..3, halves (T) | periods (T) | tones (Hz) | raw rate | use |
| --- | --- | --- | --- | --- | --- |
| 570 (default) | 570 855 1140 1425 | 1140 1710 2280 2850 | 3070 2047 1535 1228 | 3509 baud | about 2x the ROM |
| 855 | 855 1140 1425 1710 | 1710 2280 2850 3420 | 2047 1535 1228 1023 | 2729 baud | every half between the ROM's own 0 and 1 |
| 427 | 427 712 997 1282 | 854 1424 1994 2564 | 4098 2458 1755 1365 | 4096 baud | fastest; needs good treble |

(427 is 427.5 rounded down.) The ROM's bit 0 is a period of 1710 T (2047 Hz) and its bit 1 3420 T
(1023 Hz); its average is 2565 T per bit, 1365 baud. The raw rate is two bits per average period,
`2 * 3.5e6 / (2h + 1.5*step)`.

**Pilot half** is `4 * step` = 2280 T in every profile (767 Hz). **Sync** is two halves of `h`.

**Bit order.** A byte is four symbols, each the next two bits taken as a number 0..3, bits 7-6 first
and bits 1-0 last. Byte `$1B` (`00 01 10 11`) is symbols 0 1 2 3, in profile 570 the halves
570 570 855 855 1140 1140 1425 1425. Byte `$E4` is symbols 3 2 1 0.

**Frame**, 261 bytes after the sync (1044 symbols, 2088 halves):

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 1 | block id |
| 1 | 1 | chunk index |
| 2 | 1 | chunk index xor `$FF` |
| 3 | 256 | data |
| 259 | 2 | CRC, high byte first |

The CRC is CRC-16/CCITT-FALSE (polynomial `$1021`, initial `$FFFF`, MSB first, no reflection, no final
xor) over 258 bytes: block id, index and data. The complement byte is not covered. Test vectors: the
CRC of ASCII `123456789` is `$29B1`; block id `$A4`, index 0, data `$00..$FF` gives a frame starting
`A4 00 FF 00 01` and CRC `$E33A`.

**Chunk** = pilot, sync, frame.

**Block**: 1 to 32768 bytes. Data chunk `i` (index `i`, 0 to 127) holds bytes `256*i .. 256*i+255`; the
last one is padded with zeros. `N = ceil(length / 256)` data chunks, at most 128.

**Parity.** A group size `G` of 0 (none) or 1 to 127 is chosen per block. The data chunks are cut into
groups of `G` (the last may be shorter). After each group comes a parity chunk with index `$80 + g`
(`g` = group number from 0). Its 256 data bytes are the xor of the padded bodies of the group's data
chunks. It has the block's id and its own CRC. Bit 7 of the index marks a parity chunk.

**Tape order.** Data chunks 0..G-1, parity `$80`, data chunks G..2G-1, parity `$81`, and so on. The last
chunk on tape is the last data chunk (G = 0) or the last parity chunk. Example, 2049 bytes with G = 8:
0 1 2 3 4 5 6 7 `$80` 8 `$81`.

**Pilots.** 1500 halves (0.977 s) before a block's first chunk, 112 halves (73 ms) before every later
one. A loader needs 16 halves to lock, 64 to calibrate, and the rest of the 112 as time to check and
copy the previous chunk (section 2.5).

**Silence** (the line held at one level) is allowed between any two chunks and between blocks, and not
inside a chunk. Between chunks of a block it must stay under 0.4 s, or a non-guided loader ends the
block there (section 2.7). The saver here leaves 13 to 19 ms after each chunk, because it computes the
next CRC and parity with the level held, and starts the pilot with an edge; a loader sees one very
long pulse before the pilot. Between blocks any length will do. The block id separates blocks, a loader
ignores other ids, and a block may be recorded twice.

**Polarity does not matter.** Both halves of every symbol, pilot and sync are equal, so the wave is a
50% square wave and inverting it changes nothing. The loader tracks level changes, not the level.

**Limits.** 128 data chunks per block because bit 7 of the index is parity. The loader takes at most
255 chunks on the tape and as many parity groups as it has parity buffers (`P4_PARBUF_GROUPS`, 16 by
default, 256 bytes each: 4 KB for a 32 KB block at G = 8). The block length is not on the tape
(section 6).

### 1.2 What a receiver must do

The library loader does this (section 2), but any method that makes the same decisions conforms.

1. Follow edges at either polarity. Find a pilot: a run of halves near `4*step`. Average at least 16.
   Call the mean `p`; the scale `s = p / 2280` absorbs tape speed and the machine's clock (a 128K
   runs at 3.5469 MHz).
2. Find the sync: a half shorter than 5/8 of `p`, followed by a second.
3. Time each symbol as one period, edge to the edge two later, starting at the end of the second sync
   half. The symbol is the number of thresholds the period has reached, at
   `s * (2h + (j + 1/2) * step)` for j = 0, 1, 2. For profile 570 that is 0.625, 0.875 and 1.125 of
   `p` (1425, 1995, 2565 T at nominal speed).
4. Read 261 bytes. Accept the chunk if the block id is the wanted one, the complement matches, the
   index is in range (data below `N`, parity `$80 + g` with `g` below the group count) and the CRC
   matches.
5. When the last chunk on tape has arrived or the tape has been quiet over 0.4 s, rebuild: a group
   missing exactly one data chunk and holding its parity chunk gets it back as the xor of the parity
   chunk and the group's other chunks. Anything else missing means failure.

Every pulse error of an encoder comes straight out of the 285 T decision margin (half a step). The
saver here is exact to the T-state apart from 0 to 6 T of I/O contention on `OUT ($FE)`. A rule of
thumb: keep a software encoder under about 10 T of error per half.

### 1.3 Tape time

Figures from `p4format.block_pulses` with random data (compressed data is close to random). Time
depends on the data. In profile 570 a chunk with its 112-half pilot takes 0.418 s if every symbol is 0,
0.668 s for random data (pilot 0.073 s, frame 0.595 s) and 0.918 s if every symbol is 3. One block
including its 0.98 s lead pilot; the ROM column is one standard block with a flag of `$80` or more
(2.0 s of pilot), without header:

| Format | s per KB | 2 KB block | 32 KB block | speed-up at 32 KB |
| --- | --- | --- | --- | --- |
| ROM | 6.00 | 14.1 s | 194.2 s | 1.00 |
| 570, no parity | 2.67 | 6.3 s | 86.4 s | 2.25 |
| 570, 8+1 | 3.01 | 6.9 s | 97.1 s | 2.00 |
| 855, no parity | 3.35 | 7.6 s | 108.1 s | 1.79 |
| 855, 8+1 | 3.77 | 8.4 s | 121.6 s | 1.60 |
| 427, no parity | 2.33 | 5.6 s | 75.5 s | 2.57 |
| 427, 8+1 | 2.62 | 6.1 s | 84.8 s | 2.29 |

With 8+1 parity 570 carries 256 * 8 / (0.668 * 9/8) = 2724 baud, against the ROM's 1365. The README
reports 14.0 s and 6.9 s for the ROM and 570 + parity on 2 KB, which agrees. For a 69 KB game in nine
blocks (69374 bytes, 1 s pauses; zx3d's Zero Inertia) it gives ROM 434 s, 570 with 8+1 225 s (1.93x), 427 199 s (2.18x) and
855 279 s (1.56x). The earlier model says 209 s (2.05x) for 570. This document uses 225 s: the model took the pilot
as 4.5% of the tape, but a P4 chunk pilot (112 halves of 2280 T) is 11% of a chunk.

---

## 2. How the loader reads it

`src/p4fast.asm` times edges, `src/p4load.asm` does everything between chunks, and
`tools/gen_timing.py` writes `src/p4timing.inc`, the timing constants for each profile.

### 2.1 Sampling

The loop is `inc b / ret z / in a,($fe) / xor e / add a,a / jp p`: 4 + 5 + 11 + 4 + 4 + 10 = 38 T. `E`
holds the last level as bit 6, so a level change shows in the sign bit. B counts passes, and `ret z` is
the timeout: for a pilot half B starts at 144 and wraps after 112 passes (4256 T, about 1.2 ms). After an edge
the loop ignores the signal for a debounce of about 0.42 `h` (the ROM waits 358 T after an edge, the
same 0.42 of its 855 T zero). Every path from one edge to the next sample takes the same time, B's
start value makes up the rest, and `gen_timing.py` counts those dead times in T-states. Change the code
between two edges and the constants must be regenerated; `tests/test_loader.py` checks that the
thresholds still sit between the symbols' counts.

**Border stripes** (`P4_LOAD_BORDER`) keep the colour in E's low bits and flip it with the level, so
each edge costs an `OUT ($FE),A` of 11 T more, and the sync 15 T more to change the colours. That time
comes out of the debounce, not the margin, but it must not move the sampling phase: a symbol's dead time
grows by exactly one pass, 11 + 11 + 16 = 38 T, with one more debounce pass after its first edge, and
B's start takes the pass back. Growth of 22 T alone changes how the phase walks from symbol to symbol;
the eye stays as wide, but symbols that land just past a threshold read up to a count further past it,
outside the 1.5 counts repair tries. The longest dead time, after a byte's last edge, goes from 295 to
306 T in profiles 570 and 427 with tracking: 0.72 of profile 427's shortest pulse.

A symbol is one count: first half, debounce, second half, with B not reset between them. That is the
period between like edges, less fixed dead times. The detecting sample trails its edge by 0 to 37 T,
but the latency of the middle edge cancels, so a decision is uncertain by one pass (plus or minus
19 T), not two.

### 2.2 Calibration on every pilot

1. **Lock.** 16 consecutive halves, each at least 0.72 of the nominal pilot half (1642 T). A shorter
   half restarts the search.
2. **Calibrate.** The next 64 pilot halves are summed under the same test. Thresholds are computed from
   the sum to 1/128 of a count, so the fraction of the mean survives. 64 halves are good to
   38/64 = 0.6 T.
3. **Thresholds.** Written into the operands of the three `cp n` of the decision (self-modifying code),
   each a fixed fraction of the pilot half, `(2h + (k + 1/2) * 570) / 2280`:

   | Profile | thresholds, fraction of the pilot half | `N0`, first one in sixteenths |
   | --- | --- | --- |
   | 570 | 0.625, 0.875, 1.125 | 10 |
   | 855 | 0.875, 1.125, 1.375 | 14 |
   | 427 | 0.4996, 0.7496, 0.9996 | 8 |

   Profile 427 is 2 T off the sixteenths 0.5, 0.75, 1.0, which `gen_timing.py` allows by assertion.
   The pilot half is 4 steps so that this works: the thresholds are fixed sixteenths, one step (a
   quarter of a pilot half) apart, and the code multiplies by `N0` once and adds a quarter of the mean
   between thresholds.
4. **Sync.** A half shorter than 5/8 of the mean pilot half, then a second short one (a lone short
   half is taken as a glitch). The first symbol starts where the second sync half ends.

Speed and the machine's clock cancel because the thresholds are the loader's own measure of the pilot,
in its own T-states. The README reports the thresholds staying between 0.42 and 0.54 of the way from
one symbol's counts to the next across plus or minus 20% motor speed on a clean tape.

### 2.3 The decision

The symbol is the number of thresholds the count has reached: the high bit is `B >= T2`, the low bit
is the parity of the three comparisons. Two bits at a time go into a register behind a marker bit; a
full byte goes to the staging buffer.

### 2.4 Wow tracking

On by default (`P4_TRACK`). After a decision the loader knows which symbol it chose and so what the
count should have been (that symbol's centre). With `e` = count - centre, it keeps an offset in eighths
of a count, `offset += e`, and lowers the next symbol's count by `round(offset / 8)`. Every pilot resets
it.

- It is a first-order loop with bandwidth `f_symbol / (2 pi * 8)`, 35 Hz at 1754 symbols a second.
  Wow at 0.8 Hz leaves about 2% of itself, flutter at 22 Hz about half.
- It feeds back about 0.26 of the measurement noise (5 T). A burst of errors can drag it, but that
  chunk is lost anyway and the next pilot resets it. The correction is additive, wrong by up to 40% of
  itself across four lengths, which suits wow of a few percent.
- Cost: 42 T after each decision and 82 T after the next symbol's first edge, mostly replacing delay
  that was idle, about 30 bytes, and one count of eye on a clean tape (5.5 to 4.5 on a 128K, in loop
  counts, section 5.5).

### 2.5 Checking chunks and the pilot budget

The loader reads 261 bytes into a staging buffer and does nothing else meanwhile. In the next chunk's
pilot it compares the block id, checks the index against its complement and range, checks the CRC
(table-driven, about 115 T per byte counted from the code, 512-byte table), and, if the chunk passes and is new,
copies it with `ldir` and marks it good. A failed chunk is dropped; a second copy of a held chunk is
dropped. No loader in the simulations ever accepted wrong bytes.

Measured on the Z80 core from the last byte of a chunk to the start of the search for the next pilot:
**about 35 600 T**, the same for every chunk of the plain loader. The pilot leaves `112 - 16 - 64 = 32`
halves, 72 960 T, so the margin is about 37 400 T (16 halves). The guided loader does more (section 6).

### 2.6 Quiet, restarts, the end of a block

`find_sync` gives up ("no chunk") on a timeout (no edge for 112 passes) or when the restart budget is
spent. Each pilot candidate that fails (a half too short) counts a restart in `RESTARTS`; 16 * 256 = 4096 of
them without a chunk give up too. Any framed chunk (261 bytes read, good or bad, any block id) resets
both counters.

- Before the first chunk nothing ends the wait. If `P4_HOOK` is set it is called every 64 timeouts
  (about 80 ms), so a program can look at the keys.
- Afterwards 329 timeouts without a chunk (`SIL_LIMIT`, 329 * 1.216 ms = 0.40 s), or 4096 restarts,
  mean "the tape has stopped or run out". The restarts catch hiss and non-pilot signals, in a fraction
  of a second for hiss and a couple of seconds for data-like pulses (estimated, not measured).
- The loader also stops the moment the last chunk on tape has arrived.

It then verifies: each group missing one data chunk with its parity chunk present is rebuilt by xor;
anything else missing returns `A = 1`, carry clear. `p4.resume` runs the loader again keeping the
chunks already held, so after a rewind only the gaps need filling.

### 2.7 Guided rewind

With `P4_GUIDED` the loader builds a map from chunk index to tape position and, after each good chunk,
finds every group with more chunks missing than parity can rebuild. It publishes:

| `hint` | meaning | `hint_dist` |
| --- | --- | --- |
| 0 | loading normally | none |
| 1 | rewind: a chunk parity cannot rebuild has gone by | chunks to go back |
| 2 | keep playing: chunks already held are skipped | chunks until the one still needed |
| 3 | still missing after `P4_REPEAT_LIMIT` (2) rewinds: the tape is probably damaged there | as for 1 |

`hint_chunk` is the index wanted. A pause of over 0.4 s starts a new pass, and only a new pass counts as
a repeat. A guided loader returns only with the block whole or when the hook asks it to stop. The
loader does not know chunk durations; a chunk is 0.67 s on average, 0.42 to 0.92 s by content.

---

## 3. Why these choices

### 3.1 What limits speed on a cassette

**The amplitude of the shortest pulse, not timing.** The channel is a low-pass (head wear, replay
amplifier) with a head azimuth error, then AC coupling into the EAR comparator. As pulses shorten the
signal stops swinging far enough to cross the comparator's threshold, and the pulse is lost. That is a
cliff, and parity cannot repair what was never seen. The research model gives the weakest pulse's
amplitude `a_min` (fraction of signal peak, 2-pole low-pass) as a function of `x = fc * h / 3.5e6`:

| x | 0.24 | 0.29 | 0.33 | 0.37 | 0.41 | 0.49 | 0.59 | 0.75 or more |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| a_min | 0.17 | 0.38 | 0.47 | 0.61 | 0.71 | 0.90 | 1.02 | 1.08 |

A fit that includes azimuth gives the shortest half that keeps `a_min` at 80% (fc in Hz, az in us,
result in T): `h_80 = sqrt((1.53e6 / fc)^2 + (3.5 * az)^2)`. For h = 570 that is fc = 2.7 kHz with no
azimuth error or az = 163 us with no treble loss. (The research notes quote 176 us, and 77 us for a
3x two-length format, which has h = 285; the formula gives 163 and 81, used here.) 80% is a design
margin: a pulse is lost when its amplitude falls below comparator offset plus hum plus noise, and the
worn and bad decks have offsets of 0.2 and 0.35. The bad deck (3.5 kHz, 110 us) has `h_80` = 582 T, so
P4 570 sits at `a_min` = 0.77 there, a little short of the margin, and loads (section 5.2). With a small
offset a single fault can go much further: a 1.5 kHz cut leaves `a_min` about 0.2 and P4 570 still loads
on the good deck (offset 0.05).

**Why a full period.** A comparator at `theta` instead of zero crosses a rising edge late by
`theta / slope_r` and a falling one early by `theta / slope_f`. A half-pulse changes by
`theta * (1/slope_r + 1/slope_f)`, first order. A period between like edges changes by
`theta * (1/slope_end - 1/slope_start)`, zero when the slopes match (exactly zero for a one-pole
channel, for any data). Model, 2-pole low-pass, worst case over data and polarity, for a two-length
format at `N` times the ROM's speed:

| Channel | half-pulse error, offset 0.2 / 0.35 | full-period error |
| --- | --- | --- |
| N = 1, fc 4 kHz | 71 / 121 T | 1 / 1 T |
| N = 2, fc 4 kHz | 82 / 132 T | 15 / 16 T |
| N = 3, fc 6 kHz | 56 / 90 T | 10 / 10 T |
| N = 3, fc 4 kHz | 101 / 171 T | 30 / 45 T |

Against a margin of 285 T, 10 to 45 T is tolerable and 70 to 170 T is not. That is why a symbol is
timed whole and has two equal halves. Intersymbol interference on full periods is small too:
plus or minus 5 T at 6 kHz, 15 T at 4 kHz, 27 T on the bad deck.

### 3.2 Two bits per period beat faster two-length FSK

Two constraints set the speed: `h` (amplitude) and the step `D` between period lengths (timing, margin
`D/2`). Two lengths, `2h` and `2h + D`, cost `2h + D/2` per bit on average. Four, `2h + k*D`, cost
`2h + 1.5*D` for two bits: `h + 0.75*D` a bit. Four beat two whenever `D < 4h`. At equal treble demand
(h = 570):

| Format, h = 570 | T per bit | game, model | margin per decision |
| --- | --- | --- | --- |
| two lengths, periods 1:2 | 1710 | 348 s | 570 T |
| two lengths, 1:1.75 | 1568 | 321 s | 428 T |
| two lengths, 1:1.5 | 1425 | 293 s | 285 T |
| P4, D = 570 | 998 | 209 s | 285 T |

At the same bit time of 998 T the two-length format has h = 333 against P4's 570; at 855 T (3x the
ROM) h = 285 against 427.5, with a 285 T margin in both. P4 pays with relative margin: 285 T is 10% of
the longest period (2850 T), where two lengths keep 25%. That shows up as wow (section 3.8) and jitter.
It buys the pulses of the 1.5x two-length format, which takes the same treble loss, in 64% of its time
(225 s against 351 s for the game).

### 3.3 Why step 570 and h = 570

- 570 is 855 / 1.5, the pulse of a 1.5x ROM-style format (3070 Hz). On the sweeps' bad deck 570 loads
  and 427 does not; where between them the cliff lies was not mapped.
- A step of 570 gives a 285 T (81 us) margin, that of the 3x two-length prototype, whose jitter limit
  the model puts at 10 to 11 us rms per edge. 428 would give 214 T, too thin on the bad deck
  (section 4).
- With h = step = 570 the thresholds are 2.5, 3.5 and 4.5 steps, exactly 0.625, 0.875, 1.125 of a
  four-step pilot half (section 2.2).
- 3509 baud raw is 2.57 times the ROM; after pilots and 8+1 parity it is twice.

Profile 855 is for the cautious (no pulse outside the ROM's own range) and 427 for good decks.

### 3.4 256-byte chunks with an index and a CRC

The error this channel makes is a lost or extra edge (dropout, click). It slips the bit count and
everything after it in the chunk is gone; bits do not flip alone. So the chunk is the unit of loss, and
the cheap remedy is to replace whole chunks, not correct bits (section 4.9).

Chunk size trades pilot cost against exposure: a bigger chunk exposes more tape to each dropout and has
fewer groups. Model, 2x two-length format with 8+1 at 0.004 killer dropouts a second: 128 bytes fail
0.7% of loads in 262 s, 256 bytes 1.2% in 251 s, 512 bytes 2.2% in 252 s. 256 is the middle, and a
chunk's address is `dest + 256*index`, one add to a high byte. The frame carries a **block id** (in
the CRC, so a neighbouring block's or a second copy's chunks are told apart), an **index and its
complement** (checked directly, not in the CRC: a damaged header is rejected before the 35 000 T CRC,
and a random pair passes with probability 1/256 on top of the CRC's 1/65536), 256 data bytes and a
**CRC-16**.

### 3.5 CRC-16, not an XOR byte

Typical damage is a slip: the bytes after it are the right ones shifted by a few bits, so they look
random. A one-byte check passes random data with probability 1/256, a CRC-16 with 1/65536, and the CCITT
polynomial detects every burst up to 16 bits, every odd number of bit errors and every double error in
a frame this long. My arithmetic, assuming 1% of the 276 chunks of the game load are damaged: 2.8
damaged chunks a load, so about 1.1% of loads would hold silent garbage with a byte check and 4e-5 with
the CRC.

Cost: 115 T a byte (about 29 400 T a chunk, counted from the code) and a 512-byte table. The research notes' bitwise
CRC (about 490 T a byte, 35 ms a chunk) would not fit the 20.8 ms the pilot leaves. They also considered
Fletcher-16 (about 53 T a byte, no table, undetected 1.5e-5 per bad chunk, the same as a CRC's
1/65536). The sources do not say why the CRC won; the figures say equal odds on random garbage, a burst
guarantee Fletcher lacks, and a cost that fits (about 35 600 T of 72 960 T).

### 3.6 Parity groups of 8

Chunks lost independently with probability `p` fail a group of `G` data chunks plus one parity chunk
when two or more of its `G + 1` are lost. For 276 data chunks, `276/G` groups:

    F = (276/G) * (G+1) * G / 2 * p^2 = 138 * (G+1) * p^2

At p = 1%, G = 8 that is 12% against 94% with no parity (1 - 0.99^276). Exact figures for the game's
blocks, probability that the load fails (model, independent chunk losses, research notes):

| Scheme | tape overhead | p = 0.1% | 0.3% | 1% | 2% | 5% |
| --- | --- | --- | --- | --- | --- | --- |
| none | 0 | 24% | 56% | 94% | 99.6% | 100% |
| 16+1 | 7.6% | 0.21% | 1.9% | 18% | 52% | 98% |
| **8+1** | **14.1%** | **0.12%** | **1.1%** | **11%** | **35%** | **91%** |
| 4+1 | 26% | 0.07% | 0.6% | 6.4% | 23% | 79% |
| 16+2 | 15.2% | 0.001% | 0.03% | 1.1% | 7.6% | 60% |

Halving G from 8 to 4 costs 11% more tape and does not quite halve F. Minimising expected time
`(1 + 1/G) * (1 + 1.3*F)` gives `G = 0.075 / p`: exactly 10 at p = 1%, 31 at 0.3%. So 8+1 is the
time-optimum for a chunk loss near 1%. For the 0.2 to 0.4% the model gives P4 570 on the bad deck the
optimum is larger (about 19 to 38) and 8 buys robustness for 12.5% of tape; a good deck could use a
larger `G`. Any `G` from 1 to 127 is valid. 16+2 (section 4.9) has the overhead of 8+1 and fails `11*p`
times as often; this format does not define a second parity chunk. The RAM cost is one 256-byte buffer
per group until the block is whole.

### 3.7 Calibration on every chunk

Speed and the machine's clock scale every period. A threshold that is a fixed multiple of the pilot
just measured follows both. The ROM's fixed threshold does not: it fails at 30% slow, and at 28% fast
its leader test fails first. What remains is the speed change between pilot and bit, up to `2*(W + F)`
of the period for peak wow `W` and flutter `F`, since a chunk takes 0.4 to 0.9 s and spans about half
a wow cycle (0.8 Hz is 1.25 s). A fresh calibration per chunk bounds that drift to one chunk. The pilot
also lets the loader come back after any loss: the next pilot restarts everything.

Why 112 halves (73 ms, 11% of a chunk): **lock 16**, plus 64 more at 0.72 of a pilot half or longer:
80 in a row, which data cannot make in profiles 570 and 427 (their longest halves are 0.625 and 0.56 of a
pilot half; section 6 for 855). **Calibrate 64**: `N` halves are good to `38/N` T, 2.4 T for 16 and
0.6 T for 64; the research found 16 or 32 enough for accuracy, and the library takes 64 and keeps the
fraction. **Busy 32**: the previous chunk's check and copy take about 35 600 T (15.6 halves), and the other
16 absorb a bit slip that makes the loader read the next pilot's first halves as data. A loader that
does less could use a shorter pilot (the research sketches 48 halves for a copy-only one); the saver's
`P4_LEAD_PILOT` and `P4_CHUNK_PILOT` are settable, the format fixes 1500 and 112.

### 3.8 Why the timing code lives in $8000-$BFFF, and what tracking costs

On a 128K the ULA stalls the CPU by up to 6 T when code or port access meets the display's memory, so
an instruction takes different times in the display area (61.7% of the frame) and in the border. T per
pass of the 38 T loop on a 128K (research notes):

| Loop | nominal | uncontended code, display lines | contended code, display lines | slowest pass |
| --- | --- | --- | --- | --- |
| P4, 38 T | 38 | 39.3 (+3.4%) | 54.0 (+42%) | 80 |
| ROM, 59 T | 59 | 61.4 | 85.4 | 131 |

The `IN` is I/O-contended even from uncontended code (the 3.4%). Calibration absorbs the average; the
display/border swing costs about one count of P4's 6.5-count eye. Contended RAM is `$4000-$7FFF`, and on
the +2A and +3 also banks 4 to 7, so `$C000` is not safe there either. `$8000-$BFFF` is bank 2 on every
128K model and plain RAM on the 48K: uncontended everywhere. The source asserts it
(`P4_FAST_ANYWHERE` overrides). Evidence: the ROM loader copied to `$5E00` on a 128K has an edge
threshold of 3596 to 3728 machine T in display lines, while a one bit is 3466, so every 1 reads as 0;
from `$BE00` the band is 2481 to 2636 and the margins are the ROM's own (748 T for zeros, 830 T for
ones). In the machine runs (section 5.5) P4 with its code at `$6000` fails on the 48K, 128K and
+2A/+3 and loads only on the Pentagon.

The stack and the data need not move: `p4fast.asm` calls nothing between edges and stores one byte per
8 bits, at most 6 T once per byte. `p4load.asm` may sit anywhere.

**Wow tracking.** Untracked P4's margin of 285 T is the same for every symbol, 10% of the longest
period, and wow scales with the period. The worst case `2*(W + F)` costs 51 T on the worn deck and 103 T
on the bad. Tracking removes the slow part (section 5.3): at 8% wow untracked P4 570 loads 0 of 6 and
tracked 6 of 6 (427 and 855 the same); on the bad deck 570 goes from 19/24 to 21/24 and 855 from 15/24
to 20/24. It changes nothing within noise for dropouts and cannot help jitter. Its cost is in 2.4.

---

## 4. Alternatives considered and dropped

| Alternative | Number that decided | Verdict |
| --- | --- | --- |
| ROM format as is | 1365 baud; game 434 s; one killer dropout fails a block | the baseline (4.1) |
| two-length FSK, 1.5x | game 351 s with parity | loads the bad deck; P4 570 takes 36% less time |
| two-length FSK, 2x | 265 s with parity | bad deck 0/24; fails a 1.5 kHz cut |
| two-length FSK, 2.5x and 3x | h = 342 and 285 T | fail a 2 kHz cut; 3x fails 160 us azimuth and 11/24 on the worn deck without parity |
| other 0/1 ratios | 20% wider pulse for 40% less margin | dominated (4.2) |
| half-period decisions, FM, Manchester | 70 to 170 T of offset error per interval | slower or fragile (4.3) |
| MFM, RLL | windows of 0.25h and 0.17h on single intervals | needs a PLL (4.3) |
| eight period lengths | 1045 T a bit against 998 T | slower; margin shrinks if made faster (4.4) |
| P4 with D = 428 | 214 T margin, 188 s | too thin on the bad deck (4.5) |
| h = 427 as the default | 6.1 s against 6.9 s per 2 KB | bad deck 0/24 (4.6) |
| 34 T loop | gains 2 T of 285 | I/O contention costs 11.8% (4.7) |
| 31 T parity loop | gains 3.5 T | key press flips the parity (4.7) |
| Reed-Solomon in a chunk | over 1 KB, 0.2 to 1 s a codeword | cannot follow a bit slip (4.8) |
| per-chunk FEC, interleaving | errors are slips, chunk is the erasure unit | replacement wins (4.8) |
| 16+2 (P+Q) parity | `11*p` times 8+1's failures, 1% more tape | deferred, not rejected (4.9) |
| ROM-compatible layout | one XOR byte, no chunks | not tried (4.10) |

### 4.1 The ROM format and scaled two-length FSK

The ROM has timing margin to spare (748 T for a zero, 830 T for a one on a 128K) and little else: no
calibration (it fails at -30% and, on its leader test, +30% speed), no recovery (one killer dropout
fails the block; the research puts that at 3.1e-4 per second on the worn deck and 2.0e-3 on the bad),
and a one-byte check. In the sweeps it loaded a 2 KB block 22/24 on the worn deck and 5/24 on the bad.

The prototype first divided every ROM length by `N` and calibrated on its pilot, with the same chunks,
CRC and parity as P4 (`turbo.asm`). With 8+1 parity, 2 KB, 6 seeds (section 5.2 has the rest):

| | ROM | 1.5x | 2x | 2.5x | 3x |
| --- | --- | --- | --- | --- | --- |
| game load, s | 434 | 351 | 265 | 214 | model: 181 |
| treble cut at 2 kHz | 6/6 | 6/6 | 6/6 | 0/6 | 0/6 |
| treble cut at 1.5 kHz | 6/6 | 6/6 | 0/6 | 0/6 | 0/6 |
| azimuth 160 us | 6/6 | 6/6 | 6/6 | 6/6 | 0/6 |
| azimuth 250 us | 6/6 | 6/6 | 0/6 | 0/6 | 0/6 |
| jitter 20 us rms | 6/6 | 6/6 | 2/6 | 0/6 | 0/6 |
| worn deck | 22/24 | 24/24 | 24/24 | 23/24 (24) | 21/24 (24) |
| bad deck | 5/24 (11) | 20/24 (24) | 0/24 | 0/24 | 0/24 |

(Brackets: right loads after one more pass.) Each step up the ladder gives up treble and azimuth
tolerance; only 1.5x loads the bad deck. P4 570 has the 1.5x pulses and takes 225 s where 1.5x takes
351 s. Two lengths have the most timing margin (570 T at 1.5x) and need no tracking. Had the code been
kept, the research would have stopped at 2x ("the ceiling to ship") with a 1.5x copy for weak
decks.

### 4.2 Other 0/1 ratios

At a fixed bit time `t` with the long period `r` times the short: `h = t/(1+r)`, margin
`t*(r-1)/(1+r)`. At 3x (t = 855 T): r = 2 gives h = 285 and margin 285; r = 1.75 gives 311 and 233;
r = 1.5 gives 342 and 171. 20% wider pulses cost 40% of the margin, and P4 at the same bit time has
h = 427.5 and margin 285. Dominated.

### 4.3 Half-period decisions, FM, Manchester, MFM, RLL

Timing single intervals doubles the rate at a given `h` and loses the offset cancellation of 3.1.
The offset error is 70 to 170 T per interval; per-polarity thresholds from the pilot remove the static
part, but what follows hum and data stays (about 24 T at hum 0.06). "Each half a bit" (855 T a bit,
181 s) is not DC-free: through AC coupling at 60 to 120 Hz random data leaves a baseline wander of about
0.16 of the signal at h = 570, which the comparator turns into about 64 T rms per interval, enough
alone to bring the margin-to-noise ratio down to about 4. FM, biphase and Manchester are DC-free and
cost `2h` a bit (1140 T, 237 s against 209 s) and still suffer offset on their long intervals. MFM
(570 T a bit, 125 s) and RLL(2,7) need windows of 0.25h and 0.17h, 142 T at h = 570, on single
intervals: a peak detector and PLL job. Their one advantage, damage that stays local after a dropout,
matters only to a code that corrects errors inside a chunk.

### 4.4 Eight period lengths

Three bits for `2h + k*D`, k = 0..7: `(2h + 3.5*D)/3` a bit, 1045 T at h = D = 570 against P4's 998 T. They
tie at `D = 0.8h`; going below it makes eight lengths slightly faster, but the margin `D/2` falls under
228 T. The margin is the scarce resource, so no.

### 4.5 P4 with D = 428

`h + 0.75*D` = 891 T a bit, 188 s for the game, margin 214 T. The research calls it too thin on the
bad deck (the tracked model has z = 4.1 on the bad deck at D = 570). Above about 10 us rms of edge
jitter P4 at D = 570 needs a wider step, not a narrower one: D = 684 costs 9% of speed. No Z80 code was
written for 428, so only the model speaks.

### 4.6 h = 427 as the default

12% faster than 570 (6.1 s against 6.9 s per 2 KB with parity, 199 s against 225 s for the game), and
it fails where 2x two-length FSK fails, because its shortest pulse is 2x's: 1.5 kHz cut 0/6, azimuth
250 us 0/6, bad deck 0/24 with or without tracking. 570 loads the bad deck 19/24 (21/24 tracked, 24/24
after a second pass). That decided it. 427 stays as a profile.

### 4.7 Faster loops

Decision quantisation is plus or minus half a pass, so 38 T to 34 T gains 2 T of 285. On a 128K a 34 T
unrolled loop runs 11.8% slow in display lines (38.0 T) against 3.4% for 38 T. A 31 T loop
(`inc d / ret z / in f,(c) / jp pe`) is nearly flat under contention and would gain 3.5 T, but it tests
parity, so a key press flips it, and it needs bits 5 and 7 of the port to hold still. The research
preferred a 40 T loop with `jr z` (display lines +1.8%, half the display/border swing). The library
kept the prototype's 38 T loop, the one the sweeps and machine runs used; the sources give no reason.
None of this moves the result by more than 5%.

### 4.8 Error correction inside a chunk

Reed-Solomon (RS(255,223) and kin) needs over 1 KB of code with tables, 0.2 to 1 s a codeword on a Z80,
and cannot follow a bit slip, the only error this channel makes. Interleaving inside a chunk does
nothing: a slip takes everything after it, so the chunk is the erasure unit and parity across chunks is
already an interleave 256 bytes deep. Two adjacent chunks die together only when a dropout outlasts
the spare part of a pilot (6 ms at the prototype's 3x; for P4 it is longer, 32 halves or 21 ms by my
arithmetic).

### 4.9 16+2 parity, and when to check

16+2 uses two parity chunks per group of 16: P = xor, Q = sum of `g^i * D_i` over GF(256) (the RAID-6
construction). Q accumulates at about 60 T a byte (15 000 T a chunk, inside a pilot); rebuilding two
chunks solves a 2x2 system, about 45 ms a pair. About 150 to 200 bytes of code and one more 256-byte
accumulator, 1% more tape than 8+1 (15.2% against 14.1%), and `11*p` times 8+1's failures: 33 times fewer
at p = 0.3%, 10 times at 1%. The research recommends it "when memory allows". It is deferred, not
rejected. The prototype checked every CRC only after the block, which would have needed the parity
pages and tables kept and a pass longer than the gap between blocks; P4 checks each chunk during the
next pilot, so only good chunks are ever stored.

### 4.10 ROM-compatible layout

The research didn't consider this; the reasoning here is new. A layout the ROM could load (a
header, one flag byte, one XOR byte over the whole block, one pilot) would give up exactly what P4 adds:
per-chunk checks and indexes, recovery and a calibrating threshold. P4 lives beside the ROM format
instead: `tools/p4tape.py` builds tapes with ROM blocks (BASIC, code) followed by P4 blocks.

---

## 5. Evidence

### 5.1 What was simulated

- **Z80 core** (`sim/z80.py`): T-state exact, no interrupts (the loader runs with them off). With
  `machine=` set, `sim/contention.py` adds the memory and I/O contention of the 48K, 128K/+2 and
  +2A/+3 (Fuse tables); the Pentagon has none. No other ULA behaviour is modelled.
- **Deck** (`sim/channel.py`): motor speed error, wow, flutter, edge jitter, dropouts, azimuth, hiss,
  a 2nd-order treble roll-off, AC coupling, hum and a comparator with an offset. A linear filter chain
  plus white noise. Real heads saturate, the oxide's response varies with level and dropouts cluster;
  none of that is modelled.
- **Reference decks**, tuned so that the ROM loads a 2 KB block through the worn deck about 9 times in
  10 and through the bad deck about 1 in 5. Not measured from players.

| | GOOD | WORN | BAD |
| --- | --- | --- | --- |
| speed error | +1% | -4% | -8% |
| wow (0.8 Hz) / flutter (22 Hz) | 0.2% / 0.1% | 0.6% / 0.3% | 1.2% / 0.6% |
| edge jitter rms | 1 us | 3 us | 6 us |
| SNR | 40 dB | 26 dB | 20 dB |
| low-pass / high-pass | 10 kHz / 30 Hz | 5.5 kHz / 60 Hz | 3.5 kHz / 120 Hz |
| azimuth | 0 | 60 us | 110 us |
| comparator offset / hum | 0.05 / 0 | 0.2 / 0.03 | 0.35 / 0.06 |
| dropouts (2 ms mean) | none | 0.3/s to 0.3 of level | 0.2/s to 0.25 of level |

**Sweeps**: a random 2 KB block (ZX0 data is close to random), 6 seeds per fault point, 24 per
reference deck, each fault alone on top of the good deck. A cell counts right loads; `(n)` is the
count after one more pass (the ROM starts over, chunked loaders keep their good chunks). No loader ever
accepted wrong bytes. At 6 seeds a difference of one or two is noise.

### 5.2 Faults one at a time

Chunked loaders have 8+1 parity, P4 has no tracking (sweep of 29 November). The README says all three
P4 widths loaded every block at every other point of that sweep, except hiss at 10 dB and below.

| fault | ROM | FSK 1.5x | FSK 2x | P4 427 | P4 570 | P4 855 |
| --- | --- | --- | --- | --- | --- | --- |
| 2 KB block, tape s | 14.0 | 10.3 | 7.7 | 6.1 | 6.9 | 8.4 |
| game, s | 434 | 351 | 265 | 199 | 225 | 279 |
| treble cut 1.5 kHz | 6/6 | 6/6 | 0/6 | 0/6 | 6/6 | 6/6 |
| azimuth 250 us | 6/6 | 6/6 | 0/6 | 0/6 | 6/6 | 6/6 |
| wow 4% | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 3/6 (5) |
| wow 8% | 6/6 | 6/6 | 6/6 | 1/6 (2) | 0/6 | 0/6 |
| jitter 20 us rms | 6/6 | 6/6 | 2/6 | 0/6 | 0/6 | 0/6 |
| dropouts 10/s | 3/6 (4) | 5/6 (6) | 5/6 (6) | 6/6 | 6/6 | 5/6 (6) |
| dropouts 30/s | 0/6 | 0/6 (2) | 1/6 | 0/6 (3) | 0/6 (2) | 0/6 |
| worn deck | 22/24 | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 |
| bad deck | 5/24 (11) | 20/24 (24) | 0/24 | 0/24 | 19/24 (24) | 15/24 (22) |

Other points of the first sweep (two-length formats): speed plus or minus 30%: ROM 0/12, all chunked
12/12; wow 8% with flutter 4%: all 12/12; threshold offset 0.9, hum 0.8 and AC coupling to 800 Hz broke
nothing; hiss 14 dB: all 6/6; hiss 10 dB: all 0/6, the ROM too.

What it shows:

- **Treble loss limits speed, not timing.** Wow, flutter and motor speed do not matter to a calibrating
  loader. A shortest pulse of 570 T or longer survives a 1.5 kHz cut; 427 T (as in 2x) only a 2 kHz cut.
- **Parity is worth its 12.5% of tape.** On the bad deck it takes the 1.5x format from 6/24 to 20/24
  against the ROM's 5/24; on the worn deck 2x goes from 23/24 to 24/24.
- **Resuming beats retrying.** A second pass that fills only the missing chunks nearly always finishes
  (bad deck, 1.5x: 24/24); the ROM starting over gets 11/24.
- **P4 570 does what 1.5x does in 64% of the time** and is 15% faster than 2x, which fails on the bad
  deck. It costs tolerance to wow (untracked) and jitter.

### 5.3 Tracked against untracked

| fault | ROM | P4 427 | tracked | P4 570 | tracked | P4 855 | tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| wow 4% | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 3/6 (5) | 6/6 |
| wow 8% | 6/6 | 1/6 (2) | 6/6 | 0/6 | 6/6 | 0/6 | 6/6 |
| jitter 20 us rms | 6/6 | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 |
| dropouts 10/s | 3/6 (4) | 6/6 | 4/6 (6) | 6/6 | 5/6 (6) | 5/6 (6) | 6/6 |
| dropouts 30/s | 0/6 | 0/6 (3) | 0/6 | 0/6 (2) | 1/6 | 0/6 | 0/6 (1) |
| worn deck | 22/24 | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 |
| bad deck | 5/24 (11) | 0/24 | 0/24 | 19/24 (24) | 21/24 (24) | 15/24 (22) | 20/24 (24) |

With tracking, P4 570 loads the game in 225 to 226 s and is at least as reliable as the ROM at every
fault point except edge jitter of 20 us and more (README).

### 5.4 Dropouts and whole-game success (model)

From the analytic model in `format-analysis.md`, not Z80 runs. Dropouts are Poisson with depths
exponential (mean 3.5 dB, an assumption), anchored so the ROM loads the 69 KB game 88% of the time on
the worn deck and 45% on the bad (a 2 KB "9 in 10" is only `0.9^34` = 3% for the game). "Spacing" is the
pessimistic case where dropout depth scales with frequency. One pass, all nine blocks:

| | ROM | P4 570 + 8+1, flat | P4 570 + 8+1, spacing | P4 570, no parity |
| --- | --- | --- | --- | --- |
| worn deck | 88% | 99.99% | 99.94% | 93% |
| bad deck | 45% | 99.4% | 98.1% | 54% |

Chunks with parity beat the ROM format by a wide margin wherever the format reads at all; without
parity a chunked format is about as good as the ROM; what separates formats is whether they read at
all on a deck short of treble, set by `h` alone. The model matches the Z80 kill-depth runs on the worn
deck and is looser on the bad one.

### 5.5 Machines and contention

`machines.py` runs the loader at random frame phases with each model's contention in four layouts:
everything in `$8000-$BFFF` (fast), code and tables at `$6000`, the block in a contended bank at
`$C000`, the stack at `$7F00`. "Eye" is the closest any decision came to the wrong side of a threshold
on a clean tape, in 38 T counts; "loads" is right loads of a worn-deck 2 KB block.

| P4 570, layout | 48K | 128K, +2 | +2A, +3 | Pentagon |
| --- | --- | --- | --- | --- |
| fast | eye 5.5, 8/8 | eye 5.5, 8/8 | eye 6.5, 8/8 | eye 6.5, 8/8 |
| fast, tracked | eye 4.5, 8/8 | eye 4.5, 8/8 | eye 5.5, 8/8 | eye 5.5, 8/8 |
| code at `$6000` | no sync, 0/8 | no sync, 0/8 | wrong symbols, 0/8 | eye 6.5, 8/8 |
| block or stack contended | eye 5.5, 8/8 | eye 5.5, 8/8 | eye 6.5, 8/8 | eye 6.5, 8/8 |

For comparison 2x two-length FSK has eye 9.5 to 10.5 when fast and 0.5 to 2.5 with code in contended
RAM (it still loads). Profile 855 behaves like 570. The tracked 48K eye, 4.5 counts, is 171 T of the
285 T margin. `tests/test_loader.py` repeats the eye check (at least 4 counts) for all three profiles
with and without tracking, and loads a 4 KB worn-deck block at G = 8 on the 48K, 128K, +3 and Pentagon,
two seeds each.

### 5.6 Guided rewinds

`rewind.py` simulates a player who notices a hint 0.5 to 2 s late and rewinds 0.7 to 2.5 times the asked
distance, so sometimes too little and often into the previous block. Each pass hears new noise, but tape
damage (30 ms of no signal) stays. The ROM player rewinds by the time since the block began. It gives
up after 6 rewinds. 2 KB, P4 570, 16 trials per row:

| format | deck | damage | loaded | rewinds (mean, max) | said "damaged" | mean time, s |
| --- | --- | --- | --- | --- | --- | --- |
| ROM | worn | none | 16/16 | 0.12, 1 | n/a | 21.5 |
| P4, no parity | worn | none | 15/16 | 0.19, 2 | 0 | 10.6 |
| P4 + parity | worn | none | 16/16 | 0.06, 1 | 0 | 10.3 |
| ROM | bad | none | 2/16 | 2.56, 6 | n/a | 31.1 |
| P4, no parity | bad | none | 14/16 | 1.06, 6 | 2 | 15.1 |
| P4 + parity | bad | none | 16/16 | 0.19, 1 | 0 | 12.0 |
| P4, no parity | good | one spot | 0/16 | 6, 6 | 16 | none |
| P4 + parity | good | one spot | 16/16 | 0, 0 | 0 | 9.3 |
| P4 + parity | good | two spots in a group | 0/16 | 6, 6 | 16 | none |

"Damaged" means unrecoverable from this tape (one spot without parity, two in a group); every such trial
said so. With no damage on the bad deck it was said 2 times in 32, when noise took one chunk on three
passes running: a wrapper should say "try again" there, not "your tape is broken".

### 5.7 Emulators

**ZEsarUX's real-tape mode** turns a TZX or PZX into audio at about 15.6 kHz (224 T a sample) before
playing it. The TZX converter rounds each pulse to the nearest sample and has no ID $19; the PZX
converter rounds each pulse up. Of the demo's builds, only the one without wow tracking loaded, and only
from PZX on a 48K: tracking takes the fixed rounding of each symbol for a speed change. A simulation of
that rounding reproduces the failures, while pure 224 T of edge jitter does not. So it is an emulator
artefact, not a flaw of the format, and that mode can't be used to judge P4.

**Fuse** (from the Fuse and libspectrum sources; the app itself has not been run) plays every pulse at
its exact length, scaled to each machine's CPU clock. The demo's edges as libspectrum produces them,
from TZX and from PZX, load in the simulator on a 48K and a 128K. Fuse can't accelerate P4: its loader
patterns don't match P4's loop, and its pulse blocks carry no bit-length marks. Nor does it recognise
the loop to start the tape on its own. With tape traps on (the default) it loads standard (ID $10)
blocks instantly and leaves the tape stopped, so a $10 block right before P4 would leave the loader
waiting for Play. `p4tape.py` therefore writes that block as a turbo data block (ID $11) at ROM
timings. It has the same edges, but Fuse plays it in real time and the tape runs on into P4. The PZX
writer puts standard blocks in pulse blocks, which Fuse doesn't trap, with the same effect.

### 5.8 What the evidence does not cover

No real hardware: the research notes name loading a recorded tape on a real 128K as the next check.
Deck models, not decks (saturation, clustered dropouts, a worn spot). Contention only in the machine
runs and only with the worn deck; Timex, Inves, Scorpion and other clones were not tried. The sweeps
used the prototype's P4 build, not `src/`. Six seeds a point.

### 5.9 The library loader through the same decks

`python3 sim/sweep.py` (2026-11-29) runs `src/` as built by default (profile 570, tracking on) and the
48K ROM's LD-BYTES on the same signals: 2 KB blocks, 6 seeds per fault point, 24 per reference deck,
128K timing without contention. Parity is 8+1 except where marked. `(n)` counts right loads after a
second pass, a fresh LD-BYTES call for the ROM, `p4.resume` for P4.

| fault | ROM | P4 570 | P4 570, no parity | P4 855 |
|---|---|---|---|---|
| speed=0.3 | 0/6 | 6/6 | 6/6 | 6/6 |
| speed=-0.3 | 0/6 | 6/6 | 6/6 | 6/6 |
| wow=0.08 | 6/6 | 6/6 | 6/6 | 6/6 |
| jitter_us=10 | 6/6 | 6/6 | 6/6 | 6/6 |
| jitter_us=20 | 6/6 | 0/6 | 0/6 | 0/6 |
| lowpass_hz=1500 | 6/6 | 6/6 | 6/6 | 6/6 |
| azimuth_us=250 | 6/6 | 6/6 | 6/6 | 6/6 |
| offset=0.9 | 6/6 | 6/6 | 6/6 | 6/6 |
| snr_db=14 | 6/6 | 6/6 | 6/6 | 6/6 |
| dropouts_per_s=10 | 3/6 (4) | 5/6 (6) | 5/6 (6) | 6/6 |
| deck=good | 24/24 | 24/24 | 24/24 | 24/24 |
| deck=worn | 22/24 | 24/24 | 22/24 (24) | 24/24 |
| deck=bad | 5/24 (11) | 21/24 (24) | 11/24 (24) | 18/24 (24) |

The rows agree with the prototype's sweep (sections 5.2 and 5.3): the ROM fails at plus or minus 30%
motor speed and P4 doesn't; 20 us of jitter fails P4 at every profile and not the ROM; treble loss,
azimuth, offset and hiss at these levels break neither; on the bad deck P4 570 loads 21 of 24 against
the ROM's 5, and every block after a second pass.

---

## 6. Known limits

- **Edge jitter of 20 us rms and more.** All P4 profiles fail (0/6, tracked or not) where the ROM and
  the 1.5x two-length format load (6/6). The model puts P4 570's limit at 10 to 11 us rms (1% of chunks
  failing), the ROM's at about 28 us, 2x two-length at about 17 us. The reference decks have 3 to 6 us;
  real decks are unmeasured. The remedy is a wider step (D = 684 costs 9% of speed), which the loader's
  constants do not offer: only the three profiles exist.
  The `P4_REPAIR` build option ([experiments/p4-repair-sync.md](experiments/p4-repair-sync.md),
  integration.md) repairs failed chunks by trying their least certain symbols against the CRC: P4 570
  then loads every block at 15 us (6/6 on the Z80 core, against 1/6), with no change to the format.
- **Hiss below about 10 dB SNR** breaks every format, the ROM's too; 14 dB loads in all of them.
- **The block length is not on the tape.** The program must know it and pass it in `DE`. The loader
  writes exactly `length` bytes (the last chunk's padding is dropped) but cannot tell a short block from
  a long one.
- **32 KB per block** (128 data chunks). Longer data is several blocks with different ids.
- **Last-chunk padding.** Up to 255 zero bytes ride on tape (128 on average, 0.33 s per block in
  profile 570). Parity chunks are always full.
- **Data-dependent time**: 0.42 s a chunk for zeros to 0.92 s for ones in profile 570.
- **Speed range.** From the constants (not simulated): the lock needs pilot halves of at least 0.72 of
  nominal, so a tape more than about 28% fast is not locked; a pilot half longer than about 2x nominal
  times out, and a symbol longer than 1.68 times its nominal length overflows the counter. The README
  tested plus or minus 20% on the P4 thresholds, and plus or minus 30% only on the two-length prototype.
- **Profile 855 and the lock.** Its longest half, 1710 T, is 0.75 of a pilot half, just above the lock's
  0.72. Eighty consecutive halves of symbol 3 (ten bytes of `$FF`) could look like a pilot to a loader
  hunting through data on a slow tape, and cost a chunk (the CRC catches it). In 570 and 427 the
  longest half is 0.625 and 0.56 and cannot.
- **The pilot budget.** After each chunk the loader checks and places it during the next chunk's
  pilot, which leaves 72 960 T before the lock and calibration must start. Measured on the Z80 core
  (ideal tape, chunks back to back), T from the last byte of a chunk to the next search:

  | Loader | any block | 4 KB, G=8 | 16 KB, G=8 | 32 KB, G=8 | 16 KB, G=0 | 32 KB, G=0 |
  | --- | --- | --- | --- | --- | --- | --- |
  | plain | 35 600 | | | | | |
  | guided | | 38 900 | 44 200 | 51 300 | 38 200 | 40 400 |

  The guided loader scans the groups behind the tape position after each chunk, and stops at the first
  gap still to come; without parity it only looks for the first missing chunk. Every combination loads
  32 KB in one pass. What remains is the budget for `P4_HOOK`'s chunk event: about 37 000 T with the
  plain loader, 21 000 T with the guided one at 32 KB with parity. A longer `--chunk-pilot` buys
  2280 T a half.
- **Dropouts longer than a chunk's spare pilot** (a few tens of ms) take two neighbouring chunks, and
  two lost chunks in one group defeat 8+1. The sweeps use dropouts of about 2 ms; the rewind trials use
  30 ms of no signal.
- **Real tapes** have not been tried (section 5.8).
