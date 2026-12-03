# Experiment: the fastest load from a digital player

Status: built and measured in simulation, 2 December 2026. Branch `experiment/digital-max-speed`.
Code: `dig/` (format, writer, loader generator, sweep; [dig/README.md](../../dig/README.md)),
`sim/digital.py` (the player model), `tests/test_dig.py`. Nothing has run on a real Spectrum.

**Result:** the default is A1 (pulses of 144 + k·72 T), 27.8 kbps: 32 KB in 9.6 s and 48 KB in 14.4 s,
pilot included. The faster profiles the outline aimed at (A2, A3: 32 to 36 kbps) fail in the model as
soon as the EAR input has an AC coupling of a few tens of hertz. A1 is only 1.5% faster than the
whole-sample format at 48 kHz; what band-limiting buys is margin, and one tape for both sample rates.
The outline below is kept as written; [Where the outline was wrong](#where-the-outline-was-wrong)
lists what the measurements changed.

## The question

P4 was designed for a cassette deck. What is the fastest a 48K, 128K, +2 or +3 can load when the sound
comes from a CD or a digital player (44.1 or 48 kHz, 16 bits, lossless)? The load is short, so the tape
carries no redundancy: no chunks, no parity, no repair. It only has to know at the end whether the load
was right, as the ROM loader does.

## What changes with a digital source

| | cassette (P4's case) | digital player |
|---|---|---|
| Speed error, wow, flutter | up to 8%, tracked | none: crystal clocks, parts in 10,000 |
| Dropouts | the main cause of loss | none |
| Treble | 3.5 to 10 kHz, sets the shortest pulse | flat to 0.45 of the sample rate (20 to 21.6 kHz) |
| Edge jitter | 1 to 6 us rms | well under 1 T if the wave is rendered band-limited (measured: ±1 T only if the writer cancels its own ringing, and the EAR coupling then adds ±11 T) |
| Comparator offset, AC coupling | present | still present: they are in the Spectrum and the cable |
| Errors | random | systematic: wrong volume, an equaliser, a lossy codec |

Three consequences:

- **Calibration on the pilot is not needed for speed.** The 48K's 3.5 MHz and the 128K's 3.5469 MHz
  differ by 1.3%, which is 5 T on a 400 T pulse. Thresholds can be constants.
- **The edge can sit anywhere, not on a sample.** A band-limited wave puts a zero crossing between
  samples to a fraction of a T-state. The sample rate then sets only the bandwidth, so one format
  serves 44.1 and 48 kHz. A pulse of 96 T (27 us) still comes through a 0.45 fs brick wall at 0.85 of
  full height at 44.1 kHz and 0.96 at 48 kHz; 120 T is at full height at both.
- **What remains is the Spectrum itself:** how finely the Z80 can time an edge, how long it needs per
  symbol, and the EAR input's own offset and filter. The repository has no measurement of that input
  (`sim/channel.py` models a deck, not a Spectrum).

## Prior art

- **k7zx and CargandoLeches** (Francisco Villa, Antonio Villena, 2011 on). Their site lists eight
  speeds per sample rate, `rate / (4, 3.5, 3.25, 3, 2.75, 2.5, 2.25, 1.75)` bits a second: 11.0 to
  25.2 kbps at 44.1 kHz and 12.0 to 27.4 kbps at 48 kHz, on real machines, with a checksum. It quotes
  about 30 s for a 48K snapshot. The site does not describe the modulation. The fastest figure is
  exactly what two bits per pulse with pulses of 2, 3, 4 and 5 samples would give, so that is my
  reading of it, not a quoted fact. The faster variant "hangs or fails if you press any key", which
  fits a loop that reads the level as the parity of the port.
- **ZQLoader** (oxidaan, 2023 on). One bit per edge-to-edge interval, 118 T for a zero and 293 T for a
  one by default, so about 17 kbps; a 48K game in 25 to 30 s with its own RLE.
- The fastest of these is the baseline to beat: **27.4 kbps at 48 kHz, 25.2 kbps at 44.1 kHz.**

Sources: [CargandoLeches FAQ](https://cargandoleches.speccy.org/faq.en.html),
[about](https://cargandoleches.speccy.org/acerca.en.html), [ZQLoader](https://github.com/oxidaan/zqloader).
A Spectrum Computing thread on the maximum tape speed could not be fetched.

## What sets the rate

A symbol is one of `M` lengths `h + k*D`. It carries `log2(M)` bits in `h + (M-1)*D/2` on average.

- **`h`, the shortest pulse**, is set by the audio bandwidth (about 90 T) and by the Z80's dead time
  after an edge. P4's loop needs about 240 T after an edge. The reader proposed below needs 11 T.
- **`D`, the step**, is set by how finely the Z80 times an edge. A sampling pitch of 24 T puts an edge
  to within plus or minus 12 T, so `D = 48` leaves 12 T for everything else and `D = 72` leaves 24 T.
- **Single interval or full period.** P4 times full periods because a comparator offset moves the two
  edges of a pulse in opposite directions. A full period costs two pulses a symbol. A single interval
  costs one, and the offset has to be measured on the pilot and taken out.

Raw rates at 3.5 MHz, and the time for 32 KB and 48 KB of data:

| scheme | `h`, `D`, `M` | kbps | T a bit | 32 KB | 48 KB |
|---|---|---|---|---|---|
| ROM | | 1.4 | 2565 | 194 s | 290 s |
| P4 570, no parity | | 3.5 | 998 | 86 s | 128 s |
| whole samples at 44.1 kHz, 2 to 5 | 159, 79, 4 | 25.2 | 139 | 10.4 s | 15.6 s |
| whole samples at 48 kHz, 2 to 5 | 146, 73, 4 | 27.4 | 128 | 9.6 s | 14.3 s |
| A1: single interval, safe | 144, 72, 4 | 27.8 | 126 | 9.4 s | 14.2 s |
| **A2: single interval** | **144, 48, 4** | **32.4** | **108** | **8.1 s** | **12.1 s** |
| **A3: single interval, short pulse** | **120, 48, 4** | **36.5** | **96** | **7.2 s** | **10.8 s** |
| A4: single interval, at the band edge | 96, 48, 4 | 41.7 | 84 | 6.3 s | 9.4 s |
| A3 with 6 or 8 lengths | 120, 48, 6 / 8 | 37.7 / 36.5 | 93 / 96 | 7.0 s | 10.4 s |
| B: full period, 8 lengths | 2 x 120, 48, 8 | 25.7 | 136 | 10.2 s | 15.3 s |
| C: one bit per 1.5 samples, sliced | | 29 to 32 | 109 to 119 | 8.2 s | 12.3 s |

The limit of any code built from intervals `h + k*D` is 40 kbps at 144/48, 45 kbps at 120/48 and
51 kbps at 96/48 (the root of `x^h / (1 - x^D) = 1`). Four equal-probability lengths reach 81% of it.

## The ways

**A. Band-limited pulse widths, two bits per interval (recommended).** Each edge-to-edge interval is
one of four lengths. The WAV is rendered band-limited, so lengths are in T-states and the step can be
48 T, two thirds of a sample. Profiles A1 to A4 differ only in constants. A1 has the prior art's
margins and is the fallback. A2 and A3 are the targets. A4 is there to find where it breaks. The
comparator offset shifts high pulses one way and low pulses the other by the same amount; the pilot
measures it and the loader delays one polarity's thresholds to match.

**B. Full periods, P4's way.** Immune to offset with no calibration. It needs two pulses a symbol, so
even with eight lengths it stays under the whole-sample prior art. Worth building only as a reference
that needs no offset correction.

**C. Slice the level on a clock (shaped NRZ).** The Z80 samples the EAR bit once per bit and the DAC's
filter is the pulse shaper. The Z80 can do this at 30 T a bit; the channel allows about 1.5 samples a
bit. It needs clock recovery with T-state trims (the two clocks are free-running and the machines
differ by 1.3%), and random data has no guaranteed edges and a baseline that wanders with AC coupling.
The NRZ experiment found the same faults on tape. It is no faster than A3. Model it only if A falls
short.

**D. More lengths, or a variable-length code.** Six lengths gain 3% over four and break the byte into
awkward pieces. A code that used short pulses more often could gain up to 20% towards the limit above,
at the cost of a decoder that no longer maps symbols to bit pairs. Not worth it before A is measured.

**E. Fewer bits to send.** Compression is not redundancy and is the largest lever left: ZX0 roughly
halves a game. It is independent of the format and the demo already uses it.

**F. The ROM stage.** The loader has to arrive at ROM speed first, and that can take longer than the
payload: a header and a 700-byte block take about 12 s with standard pilots. With no speed error the
tape can sit at the fast edge of what the ROM accepts (short pilots, pulses about 20% short). That
needs its own measurement against LD-BYTES and belongs after A.

## Reading it: a chain of samples, not a counting loop

The reader for A is new to this repository. Time is the position in straight-line code:

```asm
; one sample, 24 T. BC = $FFFE selects no key row, so the parity of the port
; is the EAR level and a key press cannot change it.
    add a,n         ;  7 T: n = 1 << shift where a threshold passes, else 0
    in f,(c)        ; 12 T
    ret pe          ;  5 T not taken; 11 T taken ("ret po" in the other polarity's chain)
```

- **A chain is about a dozen samples.** Passing a threshold adds 1 to the symbol in place, so by the
  time the edge arrives `A` already holds the two bits. There is no count, no compare and no table.
- **The stack is the program.** `SP` points at a list of chain addresses: phase 1, phase 2, phase 3,
  then the byte handler. The `ret` that detects the edge also enters the next chain, in 11 T. Eight
  chains (four bit positions, two polarities) are about 500 bytes.
- **The byte handler** stores `A`, adds it to the check, clears it and resets `SP`: about 45 T, once
  per byte, inside the next pulse's first samples.
- **No end test per byte.** The data ends with a pulse longer than any symbol. The chain runs off its
  end into the finish, which compares the address reached with the expected one and tests the check.
- **24 T is a multiple of 8,** the ULA's contention cycle. On a 48K the `IN` locks to a free slot and
  the chain keeps the same pace in the border and the display. A 22 T loop would run 9% slow in display
  lines, which is 36 T on a 400 T pulse. On a 128K the line is 228 T, so the lock slips 4 T once per
  line; the +2A and +3 do not contend I/O. Every path between two `IN`s has to be a multiple of 8 T.
- **The offset correction** is a delay at the head of each polarity's chains, set from the pilot by
  self-modifying code in 4 T steps.

Alternatives for the reader: a counting loop (26 T with `in f,(c)` and `jp pe`, then a table lookup
of about 60 T an edge) is smaller and slower to turn round; capturing raw samples with `ini` at 16 T
and decoding afterwards needs a byte of RAM per sample.

## The check

One check at the end, as the ROM does, but stronger than its XOR byte, since the usual damage is a
slip that scrambles everything after it:

| check | cost | misses random damage |
|---|---|---|
| XOR byte (the ROM's) | 8 T a byte, inline | 1 in 256 |
| **16-bit Fletcher sum, inline** | **16 T a byte** | **1 in 65,536** |
| CRC-16 after the load | 1.05 s per 32 KB with a table | 1 in 65,536, and all short bursts |

Plus the length: the terminator must arrive exactly at the last byte. Recommended: the inline Fletcher
sum, with the CRC as an option to compare.

## Unknowns that only a real machine can settle

- **The EAR input.** Its filter, threshold, hysteresis and level differ between the 48K issues, the
  128K and the +2A/+3, and none are measured here. CargandoLeches shows that 146 T pulses in 73 T steps
  work. Whether 120 T or 96 T pulses and 48 T steps do is the open question.
- **The player.** Volume, output coupling, any equaliser or "enhancer", and lossy codecs.
- So the deliverables include a **probe tape**: pulses of swept lengths and a Spectrum program that
  shows what it measured for each polarity. It turns these unknowns into numbers on one's own machine.

## Plan

1. **Channel.** A digital-player model beside `sim/channel.py`: band-limited render to 16-bit samples
   at 44.1 or 48 kHz, DAC reconstruction, output and input coupling, an EAR comparator with offset and
   hysteresis, level, polarity, clock error. Parameters, since the real values are unknown.
2. **Format and writer.** Pilot, sync, four-length data, terminator, check. WAV at both rates, and TZX
   and PZX for emulators.
3. **Loader.** The chain reader for A with the pilot's offset measurement, generated from the profile
   constants. Tests on the Z80 core: T-state exact paths, contention on the 48K, 128K and +3, a load
   into screen memory, key presses, both polarities.
4. **Measure.** The eye at every decision for A1 to A4 at both sample rates, swept over offset, level,
   hysteresis, coupling and clock error, against a whole-sample baseline in the same harness. Pick the
   fastest profile with a clear margin as the default.
5. **Then, if they pay:** the probe tape, B as a reference, the fast ROM stage (F), and C in the model.
   The probe tape is built ([below](#the-probe-tape)); the rest is not.

## What was built

Steps 1 to 4 of the plan, and the probe tape from step 5 ([its own section](#the-probe-tape)).

- **The player model**, `sim/digital.py`, beside `sim/channel.py` (which is unchanged). The writer
  renders each edge as a band-limited step (Kaiser-windowed sinc, cut at 0.45 of the sample rate) and
  quantises to 16 bits at a written level of half full scale. A 4x Kaiser interpolator stands in for the
  DAC. Then a first-order high-pass for the player's output (5 Hz), one for the EAR input (50 Hz), an
  optional first-order low-pass at the input, and a comparator with level, offset, hysteresis and
  polarity that finds each crossing by cubic interpolation. Edge times come out in the machine's
  T-states, with a clock error if asked. Every one of these values is a parameter with a guessed
  default; none is measured.
- **The writer precompensates.** A band-limited step rings, and the ringing of one edge moves the
  crossing of the next. The writer moves each edge until the rendered wave crosses where it should
  (Newton's method on the sum of steps, six rounds).
- **The format**, `dig/digformat.py`: a pilot of 1024 halves of 720 to 756 T (dithered in 3 T steps so
  the loader's sampling phase moves through it), a sync of 360 and 480 T, two check bytes, the data at
  two bits a half, and a terminator half. Profiles A1 to A4 as outlined, A5 to A8 between them, and W44
  and W48, the whole-sample baseline (2 to 5 samples, written as plain square waves). The writer,
  `dig/digtape.py`, makes WAV at any rate, TZX (ROM blocks as turbo blocks, the digital block as pulse
  sequences) and PZX, with the ROM blocks of `tools/p4tape.py`.
- **The loader**, `dig/gen_loader.py` writes it from the profile's constants; `dig/digload.asm` is the
  default. Entry and exit as `p4.load`: IX the destination, DE the length, carry on success, an error
  code in A otherwise ([dig/README.md](../../dig/README.md)). The data chains are as outlined. What
  had to change is below.
- **The tests**, `tests/test_dig.py` (`make test-dig`), 148 checks in a few seconds.
- **The sweep**, `dig/sweep.py` (`make dig-sweep`).

### How the loader came out

- **Sixteen heads and two tails, not eight chains.** A chain is unrolled through every sample a symbol
  can need, to `h + 3.5 D`: 14 samples for A1, 9 for A3. Each set has the four positions of a byte, and
  position 0 has five variants (the first, with nothing to store yet; after each check byte, which only
  goes into the sums, the second then loading the destination; every data byte; the last). As first
  built, each of these sixteen heads had its own chain of samples, and so did the sync, in 2.6 KB. But
  the samples of every chain of one level are the same; only what a chain adds where the symbol goes up
  differs (64, 16, 4 or 1, by position). So now each head ends with `jp (ix)` or `jp (iy)` (8 T) into one
  of two tails, one for each level, and a tail's first sample shifts A left by two bits (`add a,a`
  twice, 8 T, in place of its 7 T `add a,n`) before the samples add 1 where the symbol goes up: A
  becomes `4 A + k`. The sync code waits a fixed time after sync_a and enters the tail of sync_b's
  level, so sync_b is timed by the same samples as the data.
- **The byte handler is split over the heads of three chains.** Samples must start by `h - 4` T after
  the edge, or a symbol 0 is seen late and its lag carries into the next decision. After the 11 T `ret`,
  the 8 T jump, the offset slide and the 20 T of the first sample, that leaves 41 T for A1 and A3. The
  whole handler (store, sums, count) is about 95 T, and every T it takes is a T of slide lost. So head
  0 stores the byte (31 T with `ld sp`), head 1 adds it to the two sums (32 T, in the alternate
  registers), head 2 counts bytes (32 T on the last byte, 27 on every 256th, 16 on the others), and head
  3 does nothing. Every head is padded to the same length, 41 T for A1, since they share the tails;
  `ld r,a` (9 T) pads the lengths that NOPs, `cp 0` and jumps cannot.
- **Thresholds** are constants: `θ_k = h + (k - 0.5) D - 12`, on a multiple of 8, computed at the
  middle of the 48K and 128K clocks. Centring costs at most 2 T a decision.
- **The offset correction** is a slide of `4V` NOPs at the start of each tail. From the pilot the loader
  finds `v`, the offset in 8 T steps, and points IX and IY into the slides so that one level enters `2v`
  NOPs later and the other `2v` earlier. (As first built, every chain had its own slide and the loader
  patched 30 list entries.) `V` is the largest slide that still lets every head place its first sample
  in time: 5 (±40 T) for A1, A2 and A7, 4 for A3, 2 for A5 and A6, and 1 for A4. A8 has no slide that
  lets its heads in time; it takes 2, with every first sample at 96 T, where symbol 0 ends. As first
  built it took 1, with the three lightest heads in time and the others at 96 T.
- **The offset measurement** counts each pilot half with a 40 T loop and sums high counts minus low
  counts over 256 halves. Over 128 halves, as first built, contention left the count a step out (8 T)
  on a perfect signal in about 1 load in 6 on the 48K and the 128K (never on the +3). Over 256 it was
  2 in 122.
- **The check** is the Fletcher pair of 8-bit sums, mod 256, with the two check bytes first and chosen
  so both sums end at zero. The loader checks the length by the terminator: an edge where the end
  should be is code 5, a half too long before it is code 4.
- **Size**: 746 bytes (A4) to 836 (W44); A1 is 828 bytes, against 2,652 as first built. It must sit
  in `$8000-$BFFF`. Every profile but A8 samples at exactly the times it did as first built, with the
  same slide, so it reads every half as before.

## Method

**On the Z80 core** (`sim/z80.py` with `sim/contention.py`): the loader assembled with sjasmplus, fed
edge times through the EAR bit, on a 48K at 3.5 MHz, a 128K at 3.5469 MHz and a +3, at random frame
phases. The tests check every path from one `IN` to the next on the plain core (exact, at offsets from
−21 to +26 T), the contended paths (the 48K locks once and then keeps time; the 128K slips 4 T at a
time; the +3 is exact), loads on each machine and profile, 6912 bytes into the screen, both polarities,
39 keys held (and SPACE stopping the search with code 3), the offset measurement, damage (a wrong
symbol, a lost edge, an extra edge, a tape that stops, 5 bytes too many and too few, 72 random
damages: none returned carry with wrong bytes, none wrote past the length), registers kept, and the
writer's WAV, TZX and PZX.

**The margin** at a decision is how far the edge could have moved, earlier and later, before the
loader would have decided differently. It is measured from the core's own log of `IN` times, so
contention and the slide are in it. The worst margin over a load is its figure; a negative one is a
wrong symbol.

**The sweep** plays 1 KB of random data per point, three data seeds, on a 48K and a 128K each, from a
base player (output coupling 5 Hz, EAR coupling 50 Hz, no input low-pass, level 1, no offset or
hysteresis), one parameter at a time, and three corners:

| corner | offset | hysteresis | EAR coupling | input low-pass |
|---|---|---|---|---|
| mild | 0.1 | 0.05 | 20 Hz | 30 kHz |
| middling | 0.2 | 0.1 | 50 Hz | 20 kHz |
| harsh | 0.3 | 0.2 | 100 Hz | 15 kHz |

Offset and hysteresis are in units of the written peak at the comparator; level scales the signal
against them (the level points carry an offset of 0.1 and hysteresis of 0.1).

## Results

### On a perfect signal

Edges exactly where the tape says, 1 KB at three frame phases; the worst margin in T:

| profile | kbps | 48K | 128K | +3 |
|---|---|---|---|---|
| A1 (144, 72) | 27.8 | 28 | 20 | 20 |
| A7 (144, 64) | 29.2 | 20 | 7 | 19 |
| A5 (120, 72) | 30.7 | 28 | 20 | 21 |
| A6 (120, 64) | 32.4 | 20 | 8 | 19 |
| A2 (144, 48) | 32.4 | 12 | 3 | 11 |
| A8 (96, 72) | 34.3 | 28 | 19 | 21 |
| A3 (120, 48) | 36.5 | 12 | 4 | 10 |
| A4 (96, 48) | 41.7 | 12 | 4 | 10 |
| W44, as written at 44.1 kHz | 25.2 | 3 | 7 | 8 |
| W48, as written at 48 kHz | 27.4 | 2 | 1 | 7 |

A 6912-byte load into the screen, A1: 28 T on the 48K, 20 T on the 128K and the +3 (on the +3 a store
into contended memory is delayed by up to 7 T; the chains have room for it). For the W rows "perfect"
means the whole-sample square wave through the DAC with no couplings: rounding each edge to a sample
already moves it by up to ±11 T (44.1 kHz) or ±10 T (48 kHz).

On the 48K and the +3 the D = 48 profiles have the 12 T the outline expected (`D/2 - 12`). On the 128K
they keep 3.5 T: the 4 T slip at each display line and the 1.3% clock difference eat the rest. Lengths
that are multiples of 24 T (A1, A5, A8) do better than `D/2 - 12` on the 48K, because every half then
leaves the sampling phase where it was; A6 and A7 (D = 64) do not.

### What the channel does to the halves

The error of each data half's length after the whole chain (writer, DAC, couplings, low-pass,
comparator), A1, worst over three seeds, in T; and the offset the pilot sees against the one the data
has (high halves minus low, halved):

| player | 44.1 kHz | 48 kHz |
|---|---|---|
| base (output 5 Hz, EAR 50 Hz) | −13 to +14 | −11 to +11 |
| no EAR coupling | −4 to +4 | −4 to +4 |
| EAR coupling 20 Hz | −11 to +11 | −9 to +9 |
| EAR coupling 100 Hz | −18 to +19 | −15 to +15 |
| EAR coupling 200 Hz | −25 to +25 | −21 to +22 |
| EAR coupling 400 Hz | −33 to +31 | −26 to +27 |
| low-pass 20 kHz | −15 to +16 | −13 to +13 |
| low-pass 10 kHz | −19 to +19 | −17 to +18 |
| low-pass 7 kHz | −26 to +28 | −25 to +24 |
| hysteresis 0.4 | −16 to +16 | −12 to +12 |
| clock ±1% | −13 to +14 | −11 to +11 |

| offset | pilot sees (44.1 / 48) | data has (44.1 / 48) |
|---|---|---|
| 0.1 | −9.2 / −8.1 | −8.4 / −8.5 |
| 0.2 | −18.6 / −16.2 | −17.3 / −16.9 |
| 0.3 | −28.0 / −24.5 | −26.2 / −25.3 |
| 0.5 | −47.9 / −41.9 | −45.0 / −43.1 |
| level 0.25 (with offset 0.1) | −38.3 / −33.5 | −36.1 / −34.7 |

The offset rows' own ranges are mostly the offset itself, which the correction takes out.

- **The writer's own ringing** moved halves by ±10 T (A1) and ±20 T (A3) before precompensation; with it,
  under ±1 T, except A4 at 44.1 kHz (±16 T: its 96 T pulses sit too close to the band edge for the
  correction to converge).
- **The EAR's AC coupling is the largest term.** With no coupling the whole chain is within ±4 T. At
  20 Hz it is ±11 T, at 50 Hz ±13 T, at 200 Hz ±25 T. Random data is not DC-balanced over a few
  halves, so the baseline wanders and every crossing moves. The pilot is balanced and does not see it.
- **The pilot predicts the data's offset** to within 2 T at every point, so the correction works as far
  as its range goes.
- An offset of 0.1 moves each half by about 9 T; level scales the offset and hysteresis, so a quarter
  level with offset 0.1 is offset 0.4.

### The sweep

Worst margin in T over six loads (three seeds, two machines) at each point; **n/6** where n loads
failed. `V` is the slide (±8V T of offset correction). A selection; the full table is at the end.
These sweeps ran on the loader as first built, with sixteen chains. The two-tail loader samples at the
same times (A8 aside), but its shorter sync puts the data at other frame phases, so a re-run moves single
points by a few T either way. With two seeds, A1 failed 7 of its 232 loads both ways, and A8 75 as first
built and 63 with two tails.

| profile | kHz | kbps | V | base | offset 0.3 | offset 0.5 | hyst. 0.4 | level 0.25 | no EAR coupling | coupling 200 Hz | coupling 400 Hz | low-pass 10 kHz | low-pass 7 kHz | clock −1% | clock +1% | mild | middling | harsh |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | 44.1 | 27.8 | 5 | 12 | 5 | **2/6** | 9 | 0 | 18 | 1 | **5/6** | 7 | **1/6** | 7 | 9 | 13 | 0 | 1 |
| A1 | 48 | 27.8 | 5 | 12 | 8 | **4/6** | 11 | 2 | 18 | 3 | **2/6** | 9 | 1 | 10 | 11 | 12 | 5 | 2 |
| A7 | 44.1 | 29.2 | 5 | 2 | **2/6** | **6/6** | **2/6** | **5/6** | 7 | **2/6** | **6/6** | **1/6** | **5/6** | **6/6** | 7 | 4 | **3/6** | **6/6** |
| A7 | 48 | 29.2 | 5 | 3 | 1 | **6/6** | 3 | **4/6** | 5 | **1/6** | **5/6** | **2/6** | **5/6** | **6/6** | 10 | 1 | 0 | **4/6** |
| A5 | 44.1 | 30.7 | 2 | 11 | **3/6** | **6/6** | 5 | **6/6** | 19 | 0 | **5/6** | **5/6** | **6/6** | 8 | 10 | 12 | **1/6** | **6/6** |
| A5 | 48 | 30.7 | 2 | 11 | **2/6** | **6/6** | 10 | **6/6** | 18 | **3/6** | **4/6** | **1/6** | **4/6** | 9 | 11 | 13 | 4 | **5/6** |
| A8 | 44.1 | 34.3 | 1 | 10 | **6/6** | **6/6** | 9 | **6/6** | 18 | **2/6** | **6/6** | **6/6** | **6/6** | 8 | 8 | 9 | **6/6** | **6/6** |
| A8 | 48 | 34.3 | 1 | 11 | **6/6** | **6/6** | 8 | **6/6** | 17 | **4/6** | **4/6** | **5/6** | **6/6** | 11 | 8 | 11 | **5/6** | **6/6** |
| A6 | 44.1 | 32.4 | 2 | 4 | **6/6** | **6/6** | 1 | **6/6** | 7 | **3/6** | **6/6** | **3/6** | **6/6** | **5/6** | 7 | 3 | **3/6** | **6/6** |
| A6 | 48 | 32.4 | 2 | 1 | **6/6** | **6/6** | 2 | **6/6** | 6 | **3/6** | **6/6** | **2/6** | **6/6** | **6/6** | 6 | 3 | **2/6** | **6/6** |
| A2 | 44.1 | 32.4 | 5 | 1 | **6/6** | **6/6** | **2/6** | **6/6** | 3 | **5/6** | **6/6** | **6/6** | **6/6** | **5/6** | 2 | **2/6** | **5/6** | **6/6** |
| A2 | 48 | 32.4 | 5 | **1/6** | **6/6** | **6/6** | **2/6** | **6/6** | 3 | **5/6** | **6/6** | **6/6** | **5/6** | **4/6** | 2 | **2/6** | **6/6** | **6/6** |
| A3 | 44.1 | 36.5 | 4 | **2/6** | **6/6** | **6/6** | **5/6** | **6/6** | 3 | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **1/6** | **3/6** | **5/6** | **6/6** |
| A3 | 48 | 36.5 | 4 | **2/6** | **6/6** | **6/6** | **3/6** | **6/6** | 2 | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | 2 | **2/6** | **6/6** | **6/6** |
| A4 | 44.1 | 41.7 | 1 | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **4/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** |
| A4 | 48 | 41.7 | 1 | **4/6** | **6/6** | **6/6** | **6/6** | **6/6** | **2/6** | **6/6** | **6/6** | **6/6** | **6/6** | **6/6** | **3/6** | **4/6** | **6/6** | **6/6** |
| W44 | 44.1 | 25.2 | 5 | 2 | 3 | **6/6** | 2 | **1/6** | 4 | 1 | **3/6** | 3 | 5 | 6 | 0 | 5 | 4 | 3 |
| W48 | 48 | 27.4 | 5 | 0 | **1/6** | **5/6** | **1/6** | 1 | 3 | **2/6** | **3/6** | 3 | 6 | **3/6** | 2 | **1/6** | 4 | 3 |

Over all 29 points, loads that succeeded on each machine (of 87) and the median worst margin:

| profile | 44.1 kHz, 48K | 44.1 kHz, 128K | 48 kHz, 48K | 48 kHz, 128K |
|---|---|---|---|---|
| A1 | 85, 13 T | 81, 10 T | 84, 15 T | 84, 11 T |
| A7 | 70, 6 T | 53, 2 T | 73, 7 T | 62, 2 T |
| A5 | 70, 11 T | 65, 9 T | 74, 13 T | 69, 10 T |
| A8 | 57, 10 T | 56, 8 T | 62, 11 T | 60, 8 T |
| A6 | 61, 5 T | 54, 2 T | 63, 6 T | 59, 2 T |
| A2 | 48, 1 T | 36, −1 T | 52, 1 T | 34, −1 T |
| A3 | 38, −1 T | 15, −3 T | 42, 0 T | 27, −1 T |
| A4 | 1 | 4 | 11 | 8 |
| W44 | 82, 7 T | 81, 6 T | | |
| W48 | | | 74, 3 T | 62, 2 T |

### Load times

Random data, pilot (0.216 s) included, at 3.5 MHz tape timing. Zeros are the shortest symbol, so most
real data loads faster.

| profile | kbps | 32 KB | 48 KB | base margin | passes every corner |
|---|---|---|---|---|---|
| **A1 (default)** | 27.8 | 9.6 s | 14.4 s | 12 T | yes, 0 to 5 T |
| A7 | 29.2 | 9.2 s | 13.7 s | 2 T | no |
| A5 | 30.7 | 8.8 s | 13.0 s | 11 T | no (offset 0.3, level 0.25, harsh) |
| A6 | 32.4 | 8.3 s | 12.3 s | 1 T | no |
| A2 | 32.4 | 8.3 s | 12.3 s | fails 1/6 | no |
| A8 | 34.3 | 7.9 s | 11.7 s | 10 T | no (any offset ≥ 0.2) |
| A3 | 36.5 | 7.4 s | 11.0 s | fails 2/6 | no |
| A4 | 41.7 | 6.5 s | 9.7 s | fails | no |
| W44 (whole samples, 44.1 kHz) | 25.2 | 10.6 s | 15.8 s | 2 T | yes, 3 to 5 T |
| W48 (whole samples, 48 kHz) | 27.4 | 9.8 s | 14.6 s | 0 T | no (mild fails 1/6) |

## What it shows

- **A1 is the fastest profile with a clear margin, so it is the default.** 12 T at the base player on
  both machines and both rates, and 5 T or more on every single change up to an offset of 0.3,
  hysteresis 0.4, EAR coupling 100 Hz, a 10 kHz low-pass and a clock 1% off. It is down to 0 to 3 T at
  a quarter level and at 200 Hz coupling, and fails beyond the slide's ±40 T (offset 0.5), at 400 Hz
  coupling, and once at 44.1 kHz with a 7 kHz low-pass. At the middling and harsh corners it still
  loads, with 0 to 5 T to spare.
- **Its gain over the whole-sample format is margin, not speed.** A1 is 1.5% faster than W48 and 10%
  faster than W44. At the base player W48 has no margin left and W44 2 T, against A1's 12 T; W48 fails at
  the mild corner. The same A1 tape serves 44.1 and 48 kHz.
- **The EAR's AC coupling sets the limit, not the sampling grid.** With no coupling the channel is
  within ±4 T and A5 and A8 keep 17 to 19 T; even A2 and A3 load with 2 to 3 T. At 50 Hz the wander of
  random data adds ±11 to ±13 T, which a 12 T budget (D = 48) cannot take. Which of A1, A5 or A3 is
  right for a real machine depends on that one number, which nobody has measured.
- **The 128K costs about 8 T.** The 4 T slip at every display line, and its clock 1.3% off the 48K's,
  take the D = 48 profiles from 12 T to 3.5 T on a perfect signal.
- **Steps that are multiples of 24 T are worth more than their size.** A5 (D = 72) does better than A7
  (D = 64) although A7's pulses are longer; with D = 64 the sampling phase moves from half to half.
- **The offset correction works within its range.** The pilot predicts the data's offset to 2 T. The
  range is the slide: ±40 T for A1, ±16 T for A5 (which is why A5 fails at offset 0.3), ±8 T for A8
  (±16 T with the two tails).
- **The next profile up, if the probe tape shows a small offset and a low EAR coupling, is A5:** 10%
  faster than A1 (8.8 s for 32 KB), 11 T at the base, but only ±16 T of offset correction.

## Where the outline was wrong

- **"Eight chains are about 500 bytes."** As first built, sixteen chains plus sync chains, 2.0 to 2.7 KB;
  A1 was 2.6 KB. A chain has to be unrolled to the longest symbol, and position 0 needs five variants.
  With the samples in two tails it is 0.75 to 0.84 KB, A1 828 bytes.
- **"The byte handler, about 45 T, inside the next pulse's first samples."** It does not fit in one
  head: samples must start by `h - 4`. It is split over three heads (31, 32 and 32 T at most).
- **"Offset correction in 4 T steps."** Every path between `IN`s must stay a multiple of 8 T, so the
  steps are 8 T, and the residual after correction is up to 4 T plus the measurement's error.
- **"Edge jitter well under 1 T if the wave is rendered band-limited."** Only once the writer cancels
  its own ringing; without that the halves move by ±10 to ±20 T. And the EAR coupling then adds
  ±11 T at 20 Hz and ±13 T at 50 Hz, which the outline did not size.
- **"A2 and A3 are the targets."** They need a 12 T budget for everything but the sampling grid. On the
  128K the grid alone leaves 3.5 T, and a 50 Hz coupling takes more than 12 T. With the base player
  they are not usable; A1, the "safe" fallback, is the result.
- **"A4 is there to find where it breaks."** It breaks at once: it does not load at 44.1 kHz even on
  the base player, and its writer correction does not converge there.
- **"The pilot measures it."** It does, but it took 256 pilot halves, not the 128 first built:
  contention adds noise to the counts, and 128 left the 48K and 128K a step (8 T) out in 1 load in 6.
- **"16-bit Fletcher sum, 16 T a byte."** 32 T, in the alternate registers of chain 1's head, and mod
  256 rather than mod 255 (two errors of 128 at an even distance cancel). For random damage it still
  misses about 1 in 65,536; the 72 random damages in the tests were all caught.
- **The pilot of the first build (600 T halves, sync 280 T)** sat too close to the counting windows on a
  128K; it became 720 and 360 T.
- **The rate table** gave times without the pilot; with it they are 0.2 s longer.

## The probe tape

The answer above turns on values nobody has measured: the EAR input's coupling, offset and filtering,
and the player's. The probe tape measures them on one's own machine and player, and says which profile
would load and with how much to spare. How to play it and read it is in
[dig/README.md](../../dig/README.md#the-probe-tape-which-profile-your-machine-and-player-can-take).

### What is on it

`make dig-probe` writes `build/dig/probe-44k.wav`, `probe-48k.wav`, `probe.tzx` and `probe.pzx`
(`dig/probe.py`). 79 s in all:

- **The program**, at ROM speed (47 s with the pause after it): one BASIC block whose line 1 is a REM
  holding the code. Line 10 is `CLEAR VAL "32767": RANDOMIZE USR` the REM's address; a 17-byte relocator
  copies the 6.9 KB program to `$8000` and runs it. It has its own 5x7 font and calls nothing in the
  ROM, so it runs the same on a 48K, a 128K or +2 (48 BASIC or 128 BASIC) and a +2A or +3. Every
  measuring path is a multiple of 8 T and runs from `$8000-$BFFF`.
- **The probe signal** (33 s), in sections. Each section is a lead of 256 halves of 720-741 T, the sync
  of 360 and 480 T, the content, and a terminator half of 1500 T, then a pause: 0.3 s after a tone,
  3 s after a profile, in which the probe works out and prints what it measured (2.2 s for a profile).
  1. A tone of 720 T, 256 halves: the reference.
  2. Tones of 96 to 360 T in 24 T steps, 256 halves each.
  3. For each A profile, 4,096 halves of a known pseudo-random symbol sequence (LFSR) at the
     profile's four lengths, in rate order: A1, A7, A5, A6, A2, A8, A3, A4.
  4. A 2 KB block in A1, loaded by the A1 loader itself into `$C000` and checked byte for byte.

Every tone and profile half carries a known dither of 0 to 21 T in 3 T steps, from a second LFSR the
program runs too, and subtracts. Without it, a length that is a multiple of 24 T leaves the 24 T sampling
grid at the same phase half after half, and the means came out up to 5 T wrong on a perfect signal.

### How it measures

The probe times halves with the loaders' own chain reader (`add a,1 / in f,(c) / ret po|pe`, a sample
every 24 T). An edge ends the chain in a handler of 72, 80 or 88 T, cycling, that stores the sample count
in a buffer at `$C000` and enters the next chain; a half reads as `8(3n + p + 6)` T, `p` the handler's
phase. So each half is known to the 24 T grid, and a half shorter than the handler, about 88 T, cannot
be timed at all. A section ends when the line is quiet for longer than a chain (1,784 T); a capture of
fewer than 40 halves (noise in a pause) is thrown away and the probe listens again.

From the counts, for each section: the sync, then the content, which must have exactly the halves the
tape wrote (`EDGES ±n` otherwise).

- **A tone**: the mean error of the high halves and of the low halves, each clamped to ±255 T, against
  length plus dither, in the machine's T-states. The 720 T tone's difference, halved, is `OFS`; it also
  gives the slide `v` (8 T steps) that the loaders would apply.
- **A profile**: for each level and symbol, the least and greatest error of its halves. Corrected by the
  slide the profile's loader would take from `OFS` (clamped to its `V`), the margin is the least of
  `emin + EL[s]` (how much earlier the edge could come) and `UL[s] - emax` (how much later), with
  `EL` and `UL` from the loader's thresholds, `θ_k` and `fall_at` from `gen_loader.py`, plus a grid
  allowance `GRID` = 18 T. That allowance is not derived: the extremes of 4,096 halves seen on a 24 T grid
  are not the loader's sample times, and `GRID` was chosen so that the probe agrees with the loader's own
  margin (below).
- **The A1 block**: the real loader, as `dig.load`; its status or `WRONG BYTES`.

### The screen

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

That is a perfect signal on a 48K. Row 1: the reference tone's high and low means, in T longer than
written, and `OFS`, half their difference (positive: high halves longer). Rows 4-9: the same for each
tone, or its status (`NO SYNC`, `EDGES ±n`, `NO END`). Rows 12-19: each profile's margin in T and the
verdict, `YES` at 10 or more, `THIN` from 0 to 9, `NO` below 0 or when the section failed (then the
status stands in place of the margin). Row 21: the A1 block. Rows 22-23 are left for BASIC's report.
Until the probe signal arrives row 21 reads `WAITING FOR THE PROBE SIGNAL`; SPACE gives `BREAK`.

### How good the figures are

All of it is from the Z80 core and the player model (`tests/test_probe.py`):

| figure | resolution |
|---|---|
| a tone's `HI`, `LO` | ±3 T of the edges' own mean, on a 48K and a +3; on a 128K or +2 they also read about 1.2% of the length short |
| `OFS` | ±2.5 T, every model point (offsets up to 38 T, both rates, 48K and 128K) |
| a profile's margin | against the loader's worst margin over a 1 KB load at the same point: median difference 0, 90% within -5 to +8 T |
| the verdict | never `YES` where a load failed, never `NO` where the loader had 10 T or more, over every point of the sweep |

- **The margin calibration**: the probe and the loader (as `dig/sweep.py` measures it) at every point of
  the sweep, both rates, on a 48K and a 128K. At first two `YES` (margins of 8 and 9) were loads that
  failed; `YES` starts at 10 since. The tests repeat it at seven points: the base player, offset 0.3,
  EAR coupling 200 Hz and none, level 0.25, a 7 kHz input low-pass and the harsh corner.
- **Lengths are in the machine's T-states.** A 128K or +3 runs 1.3% faster than the tape's 3.5 MHz,
  so a perfect 720 T tone reads +10 on a +3. On a 128K or +2 the contention slip of 4 T a display line
  nearly cancels that (it reads about 1.2% short of the machine's own count). Both levels alike, so `OFS`
  is not affected, and the margins were calibrated on the 48K and 128K as they read.
- **On a clean channel the probe is pessimistic.** On a perfect signal it gives A1 19 T on a 48K and
  15-16 T on a 128K and +3, where the loader has 28 and 20 T ([the table above](#on-a-perfect-signal));
  A2, A3 and A4 read `THIN` (3 T) where the loader has 12 T on a 48K. With no wander the loader's sampling
  phase locks to lengths that are multiples of 24 T, and `GRID` was fitted to channels that wander. Where
  it matters, at margins near the verdict thresholds, it agrees with the loader as the table says. The
  probe's figure is the worst of 4,096 halves, the loader's of one 1 KB load, and a 1 KB load's worst moves
  by several T from one data seed to the next.

### What it cannot measure

- **Halves under about 88 T**: the handler is still running when the edge comes. The 72 T tone of the
  brief was dropped for this reason; the shortest tone is 96 T, which the probe can just time.
- **The spread of single halves**: a half is known to the 24 T grid, and the dither averages it out of
  the means. So jitter and wander below about 10 T do not show in the tone table. The profile sections
  are where they show, as the extremes their margin is made from.
- **The W profiles**, and a cross-check with the loader for any profile but A1.
- **A player that runs fast** cannot be told from a Spectrum that runs slow: both make every length
  read long by the same fraction.
- **What changes between plays**: one run is one sample of the player and the machine. Two runs at two
  volumes are the minimum for a choice.

### Where it differs from the brief

- **No tone spread on screen**: the grid hides spread below about 10 T, which would read 0 on any
  decent channel; the profile margins carry the same information in the units that matter.
- **No 72 T tone** (above), and the tones are 96 to 360 T plus the 720 T reference, 256 halves each.
- **Only A1 is cross-checked** with its real loader; one loader fits beside the probe, eight do not.
- **The program is a BASIC block with the code in a REM line**, not a BASIC loader and a CODE block,
  with its own font: one ROM block, nothing that differs between the ROMs.
- **The margin is calibrated in the model**, through `GRID`; it is an estimate, not the loader's own
  sample times. A real machine's figure is good to the extent the model's EAR is like the real one in
  kind.
- **Pauses of 3 s after each profile** (the analysis takes 2.2 s), so the probe signal is 33 s.
- **The 128K reads about 1.2% short**, from the contention slip; noted on the screen's figures above,
  not corrected on the machine.

## NRZ in the model: run-length and byte-burst

Two NRZ schemes, measured in the player model with Python readers that keep the Z80's timing. No Z80
reader exists for either. Code in `dig/nrz.py`, tests in `tests/test_nrz.py`, tables from `make dig-nrz`.

### The schemes

- **Run-length NRZ** (`RL<c>k<k>`): one bit per cell of `c` T, written **NRZI**: an edge at the start of
  every 1, none for a 0. After `k - 1` zeros in a row a 1 is stuffed, so every half is `n c` with
  `1 <= n <= k`. NRZI rather than NRZ-L because the bits then follow from the run lengths alone. The
  reader never needs to know which level it is on, an inverted tape reads the same, and stuffing is one
  rule. Random data gives runs with P(n) = 2^-n, one bit a cell.
- **Byte-burst NRZ** (`B<c>x<bits>`): NRZ-L in bursts, a UART. A sync cell whose level is the opposite of
  the cell before (so its leading edge is always there), then `bits` data cells, each read by one sample
  at a fixed time after the IN that saw the sync edge: the middle of the cell less the 12 T mean lag, on
  multiples of 8.
- Both start like an A block: the same pilot and sync, the offset measured on 256 pilot halves, the
  Fletcher check bytes first. Cells of 96, 104, 112, 120 and 144 T; run caps of 4, 5, 6 and 8; bursts of 4,
  8 and 16 bits.

**Stuffing** on 64 KB of random data: 7.19% at k = 4, 3.37% at k = 5, 1.63% at k = 6, 0.40% at k = 8. So
"under 2%" holds for k >= 6.

### The readers

- **Run-length**: the A loader's reader. After the IN that saw an edge, samples every 24 T on a grid
  aligned to the thresholds. The thresholds sit between `n` and `n + 1` cells (`(n + 1/2) c - 12`, on a
  multiple of 8, at the middle of the 48K and 128K clocks). The first sample comes no later than `c - 4`.
  Each half's samples slide by ±8v T, `v` from the pilot, as in the loader. The margin is measured as
  `dig/eye.py` does: how far each edge could move, earlier and later, before the decision would change.
- **Burst**: the sync edge is found by 24 T samples. Each data sample's margin is the distance from the
  edge it should see to it and to the sample before. Three offset corrections:
  - `none`;
  - `sync`: move the burst's samples by the sync edge's own offset (its polarity is known: two code paths a
    burst);
  - `edge`: also move each sample by the offset of the edge it would see. Its polarity is the opposite of
    the level just sampled, so this takes two variants of every sample slot.

  Offsets are applied in 8 T steps.
- **The machine** is modelled IN by IN: an `IN f,(c)` with BC = $FFFE has the cycles N:1, C:3. On the 48K
  and 128K the C:3 cycle waits the ULA's delay for its phase, from the contention tables of
  `sim/contention.py`; the +3 has none. Clocks are 3.5 and 3.5469 MHz. So the 128K's 4 T slip at each
  display line is in the model, not an allowance. The test checks the model against the core's own IN
  times for a 24 T loop on all three machines.
- **The control.** A1 and A5 through the same Python reader (with the loader's own sample tables), on the
  same renderings, data and frame phases as the Z80 sweep:
  - pass or fail the same at 114 of 116 points; the other two are within 1.5 T of zero;
  - the worst margin at a point (over six loads) within −2.4 T to +4.5 T of the Z80's for 90% of the
    points, never more than 7 T off;
  - a single load on the 128K agrees within −2 T to +3 T. On the 48K a single load moves by up to ±15 T,
    because the margin of a locked sampling grid depends on the phase the sync leaves, which the Python
    reader draws at random.

  So the comparison below is good to a few T at a point.
- **The universal burst cadence.** On a 48K an edge comes at 1.0 machine T per tape T. On a +3, and on a
  128K in the border, it comes at 1.0134. In the 128K's display lines the samples lose 4 T in 228, so they
  see 1.0134 / 1.0175 = 0.996. The reader's cadence is the middle, 1.0047: at most ±0.87% off. That is
  ±7 T at the last sample of a 96 T byte and ±11 T at 144 T, not the 16 T the brief estimated, because on
  the 128K the line slip and the faster clock work against each other.

### What the channel does to runs

The error of each run's length (T) by its length in cells, `RL120k8`, 48 kHz, 48K, one load: mean, and
min to max.

| point | 1 | 2 | 4 | 6 | 8 |
|---|---|---|---|---|---|
| base (EAR coupling 50 Hz) | +0.4 (−14 to +15) | −0.0 (−16 to +17) | −1.1 (−14 to +13) | −1.2 (−13 to +10) | −1.4 (−14 to +12) |
| no EAR coupling | +0.0 (−3 to +3) | −0.0 (−3 to +3) | +0.0 (−3 to +3) | −0.2 (−3 to +3) | +0.4 (−1 to +3) |
| EAR coupling 200 Hz | +1.6 (−32 to +37) | −0.1 (−32 to +34) | −3.4 (−32 to +26) | −5.2 (−24 to +15) | −8.6 (−35 to +15) |
| input low-pass 7 kHz | −4.7 (−43 to +39) | +1.9 (−32 to +45) | +9.1 (−21 to +40) | +4.0 (−25 to +30) | +7.6 (−23 to +34) |
| offset 0.3 | +0.6 (−33 to +36) | −1.2 (−44 to +45) | −1.4 (−39 to +37) | +1.1 (−37 to +33) | −6.6 (−36 to +31) |
| harsh | +1.6 (−64 to +71) | −3.1 (−72 to +64) | −1.0 (−55 to +54) | −0.6 (−48 to +49) | −10.7 (−64 to +47) |

- **Droop** is the drift of the mean with run length: about −1.4 T over 8 cells at 50 Hz and −9 T at
  200 Hz. A few T at 50 Hz, as the brief expected.
- **Wander** is the spread, and it does not grow with run length: ±15 T at 50 Hz, ±35 T at 200 Hz, and
  ±40 to ±70 T at offset 0.3 and the harsh corner. It is the same baseline wander the A profiles see. What
  hurts NRZ more is the **one-cell half**, which is shorter than A1's shortest (144 T). At the harsh corner
  at 44.1 kHz (15 kHz low-pass, hysteresis 0.2, offset 0.3), every failure of RL120 with k = 5 to 8 was a
  lost edge or a wrong decision beside one-cell halves.
- **The writer cannot render 96 T cells**, at either rate, nor 104 T at 44.1 kHz. Even with no EAR
  coupling, single edges come out up to a whole cell off: the precompensation does not converge, and the
  wave peaks at 3.1 times the written level for 96 T at 44.1 kHz (1.6 times at 104 T). The NRZ tapes in the
  model are written at 0.3 of full scale for that headroom, the A profiles at 0.5 as before. So every 96 T
  scheme fails at the base point, and the rows that would have beaten A1 on rate are not available. A
  writer that optimises all the edges together might do better; that is not tried. A real player asked
  for 3 times its level would clip anyway.
- **104 and 112 T against multiples of 24**: on a perfect signal they lose nothing measurable (RL104k8
  32-40 T on a 48K, RL96k8 32-34 T). In the channel the writer limits them at 44.1 kHz, and at 48 kHz
  RL112 behaves like RL120 with 8 T less to spare.

### Against A1

Margins in T from the Python reader. "A1 points" are the sweep points where all six A1 loads passed (26
at 44.1 kHz, 27 at 48 kHz; A1 fails offset 0.5 and EAR coupling 400 Hz, and the 7 kHz low-pass at
44.1 kHz). Each figure is the worst over six loads. `-` means an edge was lost or an extra one appeared.

| scheme | kbps | 44.1 kHz: A1 points failed, worst | base | harsh | 48 kHz: A1 points failed, worst | base | harsh |
|---|---|---|---|---|---|---|---|
| A1 | 27.8 | 0/26, **2** | 11 | 2 | 0/27, **2** | 12 | 2 |
| A5 | 30.7 | 5/26, - | 9 | **6/6 fail** | 5/27, -19 | 12 | **5/6 fail** |
| RL96k8 | 36.3 | 26/26, - | **6/6 fail** | **6/6 fail** | 27/27, - | **4/6 fail** | **6/6 fail** |
| RL104k8 | 33.5 | 26/26, - | **6/6 fail** | **6/6 fail** | 4/27, - | 15 | **6/6 fail** |
| RL112k4 | 29.2 | 2/26, - | 16 | **6/6 fail** | 0/27, **1** | 22 | 13 |
| RL112k5 | 30.2 | 3/26, - | 20 | **6/6 fail** | 0/27, **2** | 23 | 2 |
| RL120k4 | 27.2 | 0/26, **8** | 21 | 8 | 0/27, **1** | 26 | 17 |
| RL120k5 | 28.2 | 1/26, - | 26 | **2/6 fail** | 0/27, **7** | 30 | 11 |
| RL120k6 | 28.7 | 1/26, - | 20 | **5/6 fail** | 0/27, **5** | 23 | 13 |
| RL120k8 | 29.0 | 1/26, - | 22 | **4/6 fail** | 0/27, **1** | 18 | 8 |
| RL144k4 | 22.7 | 0/26, **22** | 38 | 23 | 0/27, **21** | 40 | 21 |
| RL144k8 | 24.2 | 0/26, **11** | 34 | 11 | 0/27, **10** | 37 | 12 |
| B96x8/sync | 32.4 | 26/26, - | **6/6 fail** | **6/6 fail** | 27/27, - | **4/6 fail** | **6/6 fail** |
| B112x8/sync | 27.8 | 7/26, - | 17 | **6/6 fail** | 3/27, -18 | 24 | **6/6 fail** |
| B120x4/sync | 23.3 | 2/26, - | 30 | **5/6 fail** | 1/27, -9 | 31 | **2/6 fail** |
| B120x8/sync | 25.9 | 3/26, - | 23 | **6/6 fail** | 2/27, -6 | 25 | **5/6 fail** |
| B144x4/sync | 19.4 | 0/26, **11** | 44 | 11 | 0/27, **8** | 43 | 8 |
| B144x8/sync | 21.6 | 0/26, **6** | 36 | 6 | 0/27, **0** | 38 | 0 |
| B144x16/sync | 22.9 | 1/26, -5 | 30 | **2/6 fail** | 0/27, **5** | 32 | 5 |

The burst rows use the `sync` correction. The three corrections compared:

| burst | correction | offset 0.3 (44.1 / 48) | harsh (44.1 / 48) | worst at A1 points (44.1 / 48) |
|---|---|---|---|---|
| B120x8 | none | **6/6 fail** / 3 | **6/6 fail** / **6/6 fail** | 4 fail / 3 fail |
| B120x8 | sync | 9 / 15 | **6/6 fail** / **5/6 fail** | 3 fail / 2 fail |
| B120x8 | edge | 1 / 2 | **6/6 fail** / **6/6 fail** | 3 fail / 3 fail |
| B144x8 | none | 10 / 15 | **6/6 fail** / **6/6 fail** | 1 fail / 1 fail |
| B144x8 | sync | 27 / 31 | 6 / 0 | 6 / 0 |
| B144x8 | edge | 17 / 17 | **1/6 fail** / **3/6 fail** | 1 fail / 2 fail |

- **`edge` does worse than `sync`.** Moving each sample for the polarity of the edge it would see also
  moves the sample before the next edge, so the window between two samples shrinks from both ends. The
  pilot's figure overestimated the data edges' shift (13.9 T against the 11.4 T measured at offset 0.3),
  and the 8 T steps then overcorrect. The two code paths of `sync` are worth having; per-edge correction
  is not.
- **Machine-matched tapes** (a tape cut for the 48K at 3.5 MHz, or for the +3 at 3.5469 MHz, cadence 1.0):
  a 144 T burst holds at ±1% player clock error up to 16 bits (19 to 24 T). 32 bits break at −1%, and 128
  bits fail at EAR coupling 200 Hz even with no clock error, because the wander between the sync edge and
  an edge 128 cells on is larger than between neighbours. At 144 T, 16-bit bursts give 22.9 kbps against
  21.6 for 8 bits: matching the tape to the machine buys 6%. At 120 T no burst length passes the harsh
  corner. (`build/dig/nrz-report.md` has the full table.)

**Verdict on tape rate: no NRZ point beats A1 with a clear margin at every point A1 passes.**
- RL120k4 passes all of them at both rates, with more margin than A1 almost everywhere (harsh 8 and 17 T
  against 2). But it is slower (27.2 kbps): stuffing at k = 4 costs more than NRZ gains. At 48 kHz its
  worst point, the 7 kHz low-pass, is 1 T against A1's 3.
- RL120k5 to k8 (28.2 to 29.0 kbps) and RL112 (29.2 to 30.2 kbps) lose edges at the harsh corner or the
  quarter level at 44.1 kHz.
- RL144 with k = 4 or 8 is robust (10 to 22 T at every point) but runs at 22.7 to 24.2 kbps.
- The faster rows (96 and 104 T, 33 to 36 kbps) do not get past the writer.

### Total time, with the ROM stage

The ROM stage is the loader loaded at ROM speed: a BASIC program whose line 1 REM holds the loader (as the
probe tape does), one header and one data block with `tools/p4tape.py`'s pilots and a 1 s pause after
each. It comes to 9.3 s plus 5.3 ms a byte. **For the A1 loader as first built (2,656 bytes with the
test stub) it was 23.2 s**, against 14.4 s for a 48 KB payload; the brief's 24 s was close. With the
samples in two tails (832 bytes) it is 13.9 s. The earlier load times above leave it out. A
separate CODE block after a BASIC loader would add a second header, about 5 s more.

**The loader packs well.** ZX0 (`z88dk-zx0`) took the first-built A1 loader from 2,656 to 664 bytes, a
quarter: its chains were the same few instructions over and over. The two-tail loader has much less
repetition left to remove, and packs from 832 to 504 bytes (A5 to 506, A3 to 503). On tape that is 504
bytes, plus the 68-byte `example/zx0/dzx0_standard.asm` and a 12-byte stub (`ld hl,packed;
ld de,$8000; call dzx0; jp $8000`), all in the REM line: 584 bytes, against 744 as first built.
Unpacking to `$8000` takes 60,449 T, 0.017 s, measured on the Z80 core, which checks the bytes against
the loader.

Loader sizes: A1 as built and packed; the others are the estimates from the sketches below.

| scheme | loader | ROM stage | 8 KB | 32 KB | 48 KB |
|---|---|---|---|---|---|
| A1 chain loader, as first built | 2,656 B | 23.2 s | 25.8 s | 32.9 s | 37.6 s |
| A1 chain loader as first built, ZX0-packed | 744 B | 13.5 s | 16.1 s | 23.2 s | 27.9 s |
| A1 loader with two tails | 832 B | 13.9 s | 16.5 s | 23.5 s | 28.3 s |
| **A1 loader with two tails, ZX0-packed** | 584 B | 12.7 s | **15.3 s** | **22.3 s** | **27.0 s** |
| run-length NRZ chain reader, RL120k4 | about 5,500 B | 39.8 s | 42.4 s | 49.7 s | 54.5 s |
| byte-burst reader, B144x4 (19.4 kbps) | about 400 B | 11.5 s | 15.1 s | 25.2 s | 32.0 s |
| byte-burst reader, B144x8 (21.6 kbps) | about 400 B | 11.5 s | 14.8 s | 23.9 s | 30.0 s |
| two stages: burst reader, then the A1 loader through it at 19.4 kbps, then the payload in A1 | about 400 B | 11.5 s | 15.2 s | 22.3 s | 27.0 s |
| two stages, with the A1 loader ZX0-packed through the burst reader | about 400 B | 11.5 s | 15.1 s | 22.1 s | 26.8 s |

The ROM-stage times use the bytes as they are (a 1 bit takes twice as long as a 0 at ROM speed): the
packed loader's own bytes, and the two-tail A1 loader's bytes for the estimated sizes. (Starting with
the first-built loader's bytes, the estimates came 0.1 to 1.6 s shorter.) The paper design that
generated A1's chains at start-up, about 1,100 bytes, is gone from the table: the two-tail loader is
smaller as it stands.

The loader's size matters more than the tape rate. A kilobyte at ROM speed takes 5.3 s, as long as 18 KB
takes in A1. **The two tails take 9.3 s off every size, and packing 1.2 s more**; neither needs new
code at load time. The two-stage load with a burst reader now ties with the packed loader, or beats it
by 0.2 s if the A1 loader is packed as well. That is not worth a new reader. (The burst reader carries only A1's loader, in
B144x4, which has 8 to 11 T at A1's worst points; the payload keeps A1's margins either way.)

### Sketches of the Z80 readers (not built)

**Run-length NRZ.**
- A run carries a variable number of bits. The byte is kept in chains: one chain for each bit position
  `p` (0-7) the run's leading 1 lands on, times whether that 1 is a stuffed one (it is exactly when the
  run before was `k` long), times the two levels. That is 32 chains.
- The value added to the byte does not depend on the run's length: `1 << (7 - p)`, or nothing for a stuffed
  1. But the next chain does depend on it, `p + n`, so a fixed `ret` list will not do. The sample regions
  must add a code to A and the next head must dispatch on it (`ld l,a; jp (hl)`, 8 T), through a stub per
  (chain, n) that stores the byte when `p + n` passes 8.
- **Dead time against the cell**: after the detecting IN, 11 T `ret` + 8 T dispatch + 17 T stub
  (`ld a,base; jp`) + 19 T to the next IN's end + 8V T slide = 55 + 8V T, with the store 13 T more.
  - At c = 96 the first sample is at 88 T: V <= 4 with no store, V <= 2 with it (±16 T of offset
    correction, where offset 0.3 needs about ±28).
  - At c = 120 the first sample is at 96 T: V <= 3 with the store.
  - At c = 144 the first sample is at 136 T: V = 5 fits with room.
- **The check** cannot go in the heads as A's does. It is cheaper to run it over memory after the load
  (about 20 T a byte: 0.3 s for 48 KB).
- **No sample can be skipped in mid-cell.** The next run is timed from the sample that saw this edge, so
  the samples must stay 24 T apart all the way to `k c`, or the lag carries into the next decision.
- **Size**: each chain is unrolled to `k c + c/2`: 16 to 48 samples of 5 bytes, plus the slide and the
  head. 32 chains and 32 k stubs come to 4.6 KB (c = 96, k = 4) to 11 KB (c = 144, k = 8); about 5.5 KB for
  RL120k4.
- **Too tight at c = 96** (V <= 2), and too big for its ROM stage at any c. Generating the chains at
  start-up would fix the size, not the dead time.

**Byte-burst.**
- **Search**: a 24 T chain of samples across the window where the sync edge is due, from the last data
  sample. The edge is 0.5 c + 12 T after it: 6 samples, 2 variants for its known polarity, about 60 bytes.
- **A data slot**: `in a,(c)` 12, `rla` 4, `rla` 4, `rl e` 8 = 28 T. That leaves 116 T of each 144 T cell
  (68 T at 96 T) for the rest:
  - the store, `ld (hl),e; inc hl`, 13 T;
  - the byte count, about 24 T;
  - the polarity (`xor`), 4 T;
  - and a real CRC-16, bit by bit, about 30 T a bit, which fits beside the sample.
- **With the `sync` correction**, two copies of the 8 slots (the sync edge's two polarities), each about
  10 bytes: 160 bytes.
- **The cadence variant**: one, at 1.0047, for a universal tape. On a 48K or +3 tape cut for its clock, a
  second copy picked from the pilot's length (720 T reads 9.6 T longer at 3.5469 MHz, plain over 256
  halves) costs about 160 bytes more. Telling a 128K from a +3 takes a ROM byte, not the pilot.
- **With the pilot search and offset measurement** (about 120 bytes, simpler than A's), about 400 bytes.
  That is more than the brief's 200 to 300 because of the `sync` correction's two copies.
- **Nothing in it looks infeasible.** At 144 T it has more free time than it needs.

### Where the brief's estimates were wrong

- **Rates**: right for burst (32.4 and 25.9 kbps). For run-length they leave out stuffing: at k = 4, which
  the 120 T cells need to pass the harsh corner, it costs 7%, so 120 T gives 27.2 kbps, not 29.2.
- **"Margin left after the grid: 48 T at c = 120, 36 at c = 96."** On a perfect signal, about 40 and 32 T on
  a 48K, 34 and 27 on a 128K. In the channel, wander (±15 to ±70 T) takes most of it, as with A1. The
  margin is larger than A1's at most points, but not where A1 is weakest.
- **96 T cells** do not get past the writer, at either rate. That was the brief's expected risk, and it is
  the deciding one.
- **The 128K's slip over a byte**: about ±7 T at 96 T, not 16 T, because the slip and the faster clock
  oppose.
- **"The sampler cannot correct a comparator offset per edge"**: it can, because the polarity of the next
  possible edge is the opposite of the level just sampled. But in the model it does not pay; correcting
  the burst's reference by the sync edge's polarity does (27 to 31 T against 10 to 15 at offset 0.3).
- **Droop**: as expected, a few T over 8 cells at 50 Hz. Stuffing under 2% holds for k >= 6.
- **The burst reader's size**: about 400 bytes with the correction, not 200 to 300.
- **The A1 ROM stage**: 23.2 s as first built, close to the 24 s given; 13.9 s with the two tails.

### Recommendation

- **Do not write a run-length NRZ reader.** In the model it does not beat A1 at A1's own points, its fast
  cells fail in the writer, and its loader would cost 15 s or more at ROM speed.
- **Share the samples, then pack with ZX0.** With its sixteen heads running into two tails and packed,
  the A1 loader goes on tape as 584 bytes with its unpacker and takes 12.7 s at ROM speed instead of
  23.2 s: 22.3 s for 32 KB and 27.0 s for 48 KB in all, against 32.9 and 37.6 s as first built, and 23.2
  and 27.9 s for the first-built loader packed. It reads every half as before; it needs no new reader,
  only the packer and the unpacker the repository already has.
- **Do not write the byte-burst reader for now.** As a first stage it would save at most 0.2 s a load
  at the cost of a new, untested 400-byte reader. Alone it is faster only for small payloads (8 KB in
  14.8 s against 15.3 s), and its 144 T cells carry 19 to 22 kbps.
- All of it is simulation, and the EAR values are guesses. The probe tape should be played on real
  machines before any of these choices is final.

## The demo tape

Main's demo (`example/`), with its screen and 14 KB block in A1 instead of P4 (`dig/show.asm`,
`dig/make_show.py`, `make dig-show`). The BASIC loader is the same, and the REM line holds the A1 loader,
the show and the sum check. That is 1,891 bytes, packed with ZX0 to 1,435, the unpacker included (3,715
and 1,592 with the first-built loader). This is
the recommendation above put into practice. Times here are with standard ROM blocks and a 1 s pause after
each block, the last one too (`--layout standard`); [the fast ROM stage](#the-fast-rom-stage-f) takes the
whole tape to 15.9 s, and [only the loader at ROM speed](#only-the-loader-at-rom-speed-the-rest-in-a1) to 12.6 s; both are now the default.

| | ROM stage | screen and block | whole tape |
|---|---|---|---|
| main's P4 tape (`p4demo.tzx`) | 20.2 s (1,928 B in the REM) | 51.6 s in P4, with its pauses | 71.8 s |
| A1 tape (`digshow.tzx`) | 17.7 s (1,435 B in the REM) | 6.8 s (4.8 s of A1 and two 1 s pauses) | 24.5 s |
| A1 tape, fast ROM stage, payload as it is | 10.9 s | 5.0 s (4.8 s of A1, 0.1 s pauses) | 15.9 s |
| A1 tape, only the loader in the REM (the default) | 7.0 s (630 B in the REM) | 5.6 s (21,952 bytes in three plain blocks) | 12.6 s |

On the Z80 core (`tests/test_digshow.py`), the whole tape from `LOAD ""` loads and runs the show on the
48K and the 128K. That holds for the TZX's pulses and for both WAVs through the model's player at its
base point, with no reload. `make dig-video` films it on the core's 48K as a 62 s 1080p50 movie with
the tape's and the speaker's sound, as the NRZ and FM branches film theirs. Not yet run in an emulator or
on a real machine.

## The fast ROM stage (F)

Branch `experiment/digital-rom-turbo`, 3 December 2026. Code: `dig/romfast.py`, the `rom_timing` of
`dig/digtape.py`, the layouts of `dig/make_show.py`; tests in `tests/test_romfast.py` and
`tests/test_digshow.py`. Simulation only.

The ROM stage was most of the demo tape: 17.7 s of 24.5. Its blocks were written as the ROM saves them,
with a 5 s pilot before the header, a 2 s pilot before the data and a 1 s pause after each, all of it
there for a cassette deck started by hand and its motor. From a digital player none of that is needed.
LD-BYTES itself, the same code in every model's 48 BASIC ROM, decides how short the blocks can be.

### What LD-BYTES needs

Measured on the Z80 core with the 48K ROM, on the 48K, 128K and +3 contention models, from ideal edges.

- **The pilot.** After the first edge it sees, LD-BYTES waits about 1 s without looking (`LD-WAIT`,
  $0415 rounds of `DJNZ`), then needs 256 pilot periods in a row of 43 to 99 counts of its 59 T loop. A
  shorter one sends it back to the start, and to another 1 s wait. At 2168 T that is 1.32 s of pilot
  from the moment LD-BYTES is looking: a pilot of 1.2 s fails and 1.35 s loads. The pilot half itself
  can be 1,750 to 3,350 T; the standard 2168 T sits well inside, and a shorter one would save only
  0.04 s a block.
- **The pause after the header** is not needed: LD-BYTES is looking for the data's pilot 13 ms after
  the header's last edge, once it has printed the name. The data can follow at once.
- **A 1 bit** is a full period of 28 counts or more from `B = $B0`: halves of at least 1,312 T on the
  48K (1,292 on the 128K and +3, whose clock is faster). The ROM writes 1,710 T, 30% over.
- **A 0 bit** has no lower threshold of its own, but after each edge LD-BYTES spends 400 to 600 T before
  it samples again (more after the eighth bit of a byte), and two edges inside that blind time lose a
  bit. With 1 halves of 1,710 T, 0 halves fail below 496 T on the 48K. The two cliffs are not independent: a 0 whose edge
  lands in the blind time is seen late, and the 1 after it reads short. So the timings were chosen by
  searching pairs, for the least time a byte at each margin:

| zero, one (T) | margin | byte with 4 ones | against the ROM's |
|---|---|---|---|
| 520, 1360 | 0.3% | 15,040 T | -27% |
| 540, 1440 (**F5**) | 5.3% | 15,840 T | -23% |
| 580, 1500 (**F10**) | 10.0% | 16,640 T | -19% |
| 640, 1540 (**F14**) | 14.1% | 17,440 T | -15% |
| 855, 1710 (the ROM's) | 23.1% | 20,520 T | |

The margin is how much shorter every data half could be, as a share, and the block still loads: the
worst of three machines and three data seeds, by bisection to 0.5%. Margin is cheap: going from 0.3% to
10% costs 1,600 T a byte, 0.7 s on the demo's 1,493 bytes.

### Through the player

`dig/romfast.py --sweep` plays a 128-byte block through `sim/digital.py`'s player at both rates, at
the points of `dig/sweep.py` that A1 was swept over, into LD-BYTES on the 48K, 128K and +3. The
channel's error on each edge is taken from one rendering, and the margin found as above with that error
kept.

Worst margin over the 48K, 128K and +3 and two data seeds. The TZX column is the ideal edges; the axes are
changed one at a time from the base player (output coupling 5 Hz, EAR coupling 50 Hz).

| timing | kHz | TZX | base | offset 0.1 | offset 0.2 | offset 0.3 | offset 0.5 | hysteresis 0.2 | hysteresis 0.4 | level 0.25 | level 2.0 | in_highpass_hz 0.0 | in_highpass_hz 100.0 | in_highpass_hz 400.0 | in_lowpass_hz 15000.0 | in_lowpass_hz 7000.0 | clock_error -0.01 | clock_error 0.01 | corner middling | corner harsh |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| standard | 44.1 | 23.1% | 22.8% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 22.8% | 23.1% | 23.1% | 22.5% | 23.8% | 23.1% | 23.1% |
| standard | 48 | 23.1% | 22.8% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 23.1% | 22.8% | 22.8% | 23.1% | 23.1% | 22.5% | 23.8% | 23.1% | 23.1% |
| F14 | 44.1 | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 13.7% | 14.1% | 14.1% | 13.1% | 15.0% | 14.1% | 13.7% |
| F14 | 48 | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 14.1% | 13.7% | 14.1% | 14.1% | 14.1% | 13.7% | 14.1% | 14.1% | 13.1% | 15.0% | 14.1% | 13.7% |
| F10 | 44.1 | 10.0% | 9.7% | 10.0% | 9.7% | 10.0% | 9.7% | 10.0% | 9.7% | 9.7% | 10.0% | 10.0% | 9.7% | 9.7% | 10.0% | 9.7% | 9.1% | 10.9% | 10.0% | 9.7% |
| F10 | 48 | 10.0% | 9.7% | 10.0% | 10.0% | 9.7% | 9.7% | 10.0% | 10.0% | 9.7% | 10.0% | 10.0% | 9.7% | 9.7% | 10.0% | 9.7% | 8.7% | 10.6% | 9.7% | 9.7% |
| F5 | 44.1 | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 4.1% | 6.2% | 5.3% | 5.3% |
| F5 | 48 | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 5.3% | 4.4% | 6.2% | 5.3% | 5.3% |

The player model hardly touches the ROM stage: its edge errors are a few T against halves of 580 to
1,500 T, and LD-BYTES times full periods, so a comparator offset, which lengthens one half and shortens
the other, cancels in the 1 bits. A slow machine (clock -1%) takes 1% off, F10's worst point at 8.7%. Everything that fails A1 in
its sweep (offset 0.5, EAR coupling at 400 Hz, a 7 kHz low-pass) leaves F10 with 9% or more.

### The demo tape with it

`make_show.py --layout fast` (the default now) writes the ROM blocks at F10. Header pilot 2.0 s and no
pause after it, data pilot 1.6 s. Then 0.3 s before the screen: the program is in `dig.load` 0.28 s
after the BASIC block's last edge (unpacking and `CLS`). A1's pilot of 0.21 s needs only 288 of its
1,024 halves, so 0.15 s of slack remains. 0.1 s between the screen and the block, where `dig.load` is
called again at once, and 0.1 s at the end.

| | standard | fast |
|---|---|---|
| header: pilot, bits, pause | 5.0 s, 0.10 s, 1 s | 2.0 s, 0.08 s, none |
| BASIC block (1,493 bytes, 47% ones): pilot, bits | 2.0 s, 8.6 s | 1.6 s, 6.9 s |
| pause before the screen | 1 s | 0.3 s |
| screen and block in A1, pause between | 4.8 s, 1 s | 4.8 s, 0.1 s |
| **the block in** | **23.5 s** | **15.8 s** |
| whole tape, the pause after included | 24.5 s | 15.9 s |
| ROM stage | 17.7 s | 10.9 s |

Of the 7.7 s saved, 4.4 s come from the pilots and the header's pause and 1.7 s from the bits. The
other 1.6 s are the pauses on either side of the A1 screen. `tests/test_digshow.py` runs the whole fast
tape from `LOAD ""` and shows the show with no reload on the 48K, 128K and +3. That covers the TZX's
pulses, both WAVs on the 48K and 128K, and the 44.1 kHz WAV on the +3.

**Why 2.0 s before the header and not 1.6 s.** The header's pilot starts the tape. A player that mutes
the start of a track, or PLAY pressed just before ENTER, eats into it. LD-BYTES then sees its first edge
later, and 1.32 s are still needed after it. 2.0 s leaves 0.68 s for that; the data's pilot, which
follows the header without the player stopping, keeps 0.27 s.

**What is left.** At F5 the bits would save another 0.34 s. A 1.6 s header pilot would save 0.4 s and
a 1.4 s data pilot 0.2 s, about 1 s in all, each by cutting a margin that real players have not been
measured against. The larger lever was the 1,493 bytes the ROM still had to load, 6.9 s even at F10:
a kilobyte of them costs 4.7 s at F10 and 5.9 s at the ROM's timing. The next section takes that to 688. The probe tape keeps the standard timing,
since it is what you play when a channel is in doubt.

### Only the loader at ROM speed, the rest in A1

With the ROM stage at 10.9 s, the REM line still carried the whole demo program: of its 1,897 bytes
only 828 were the A1 loader, the rest the show player (687) and the demo's own code and messages (382).
At F10 every byte at ROM speed costs about 4.7 ms, as much as 16 bytes in A1.

So the REM line now holds only the loader. `dig/boot.asm` is the A1 loader and 37 bytes that start it,
865 bytes, 630 packed with the REM stub's unpacker. It loads the demo's code, `dig/show.asm` with the
show player (848 bytes), as the first A1 block to `$8400` and jumps there. The code loads the screen
straight into the display and the 14 KB block to `$C000` through boot's `load`, each a plain A1 block,
and checks the block's sum as before. `make_show.py` assembles the boot twice, first for the address of
`load` that the code needs, then with the code's length, and checks that nothing in the boot moved.

A failed load no longer waits for the next pilot: like `LOAD`, it stops with the ROM's report R Tape
loading error, and SPACE while the loader waits for a pilot with D BREAK - CONT repeats (`rst 8` with
the ROM's codes, the border put back from `BORDCR` first). The title and the "rewind" and "Stopped."
messages went. The loader is looking for the code's pilot 0.16 s after the BASIC block, once `CLEAR`
and the unpacking are done, and a block still loads with a pause of 20 ms, so 150 ms leaves 0.14 s to
spare. Between the A1 blocks, where the code calls `load` again at once, the blocks load with no pause
at all on the core; 0.1 s is kept.

Packing the three parts with ZX0 into one A1 block was tried on the way: 4,024 bytes, unpacked with the
REM stub's copy of `dzx0_standard`, which the show started 3.8 s sooner. The demo keeps the blocks
plain, as they are on the other branches, and loads the screen straight into the display.

| | standard ROM blocks, program in the REM, payload as it is | F10, program in the REM, payload packed | F10, only the loader in the REM, payload packed | F10, only the loader in the REM, plain blocks (the default) |
|---|---|---|---|---|
| bytes at ROM speed (BASIC block) | 1,493 | 1,502 | 693 | 688 |
| ROM stage | 17.7 s | 10.9 s | 7.0 s | 7.0 s |
| A1 on tape, with its pauses | 6.8 s | 1.3 s | 1.4 s | 5.6 s |
| from the last A1 block's end to the show | 0.24 s | 0.53 s | 0.60 s | 0.30 s |
| **the show starts** | **23.7 s** | **12.6 s** | **9.0 s** | **12.8 s** |
| whole tape | 24.5 s | 12.2 s | 8.5 s | 12.6 s |

Times from the start of the tape on the core's 48K (the packed columns were built and measured on the
way, and are not kept as options). Unpacking 21 KB with the standard unpacker took 0.29 s, and the sum
check takes 0.16 s. `tests/test_digshow.py` runs the tape on the 48K, 128K and +3, from the TZX and the
WAVs, and checks reports D and R.

## What it does not cover

- **No real hardware.** Every figure is from the model and the Z80 core. The EAR input's coupling,
  threshold, hysteresis and level are guesses, and they decide the answer: with no EAR coupling A3
  loads at 36.5 kbps with a few T to spare; with 50 Hz only A1 has a clear margin. The probe tape
  is what would settle it; it is built but has not been played on a real machine.
- **Not built:** B (full periods), C (shaped NRZ), D (more lengths). F, the fast ROM stage, is
  [above](#the-fast-rom-stage-f). The TZX and PZX files, the demo tape's included, were checked against the pulse list, the
  reference reader and the Z80 core, not in an emulator.
- **The player** is a clean 16-bit DAC with one assumed interpolation filter. A player with a different
  filter rings differently, and the writer's precompensation is tuned to the model's. Lossy codecs,
  equalisers, resampling between 44.1 and 48 kHz, and a player that runs slow or fast by more than its
  crystal are not modelled.
- **The machines** are the core's 48K, 128K and +3 contention models at their nominal clocks, with the
  clock errors of the sweep (±1%). Issue differences of the 48K, the +2's EAR circuit and the Pentagon
  and other clones are not in it.
- **Ideas not tried:** tracking the baseline wander from the decided symbols (there is free time in
  head 3), writer pre-emphasis for an assumed coupling, and a DC-balanced code (which costs
  rate).

## Reproducing

```sh
make test-dig                                  # the loader, the probe's quick checks, the NRZ model and the demo tape, about 40 s
make test-probe                                # the probe against the loader on the model, a few minutes
make dig-probe                                 # the probe tape into build/dig/
make dig-nrz                                   # NRZ in the model: build/dig/nrz-report.md, about 5 minutes
make dig-show                                  # the demo tape in A1 into build/dig/show/ (--layout standard: ROM timing)
make test-romfast                              # the fast ROM stage against LD-BYTES, about 30 s
make dig-romfast                               # its margins through the player model, build/dig/romfast-sweep.md
make dig-video                                 # its video, build/dig/digshow.mov (macOS), about a minute
python3 dig/sweep.py --seeds 3 --json build/dig/sweep.json > build/dig/sweep.md   # about 5 minutes
python3 dig/digtape.py demo.wav --rate 44100 --basic loader.bas --code loader.bin --dig game.bin
```

## Full results

Worst margin in T at every point of the sweep; **n/6 fail** where n of six loads failed.

| profile | kHz | kbps | base | offset 0.0 | offset 0.1 | offset 0.2 | offset 0.3 | offset 0.5 | hysteresis 0.1 | hysteresis 0.2 | hysteresis 0.4 | level 0.25 | level 0.5 | level 2.0 | EAR coupling Hz 0.0 | EAR coupling Hz 20.0 | EAR coupling Hz 100.0 | EAR coupling Hz 200.0 | EAR coupling Hz 400.0 | low-pass Hz 30000.0 | low-pass Hz 20000.0 | low-pass Hz 15000.0 | low-pass Hz 10000.0 | low-pass Hz 7000.0 | clock error -0.01 | clock error -0.005 | clock error 0.005 | clock error 0.01 | mild | middling | harsh |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | 44.1 | 27.8 | 12 | 13 | 7 | 6 | 5 | **2/6 fail** | 13 | 9 | 9 | 0 | 5 | 6 | 18 | 15 | 9 | 1 | **5/6 fail** | 8 | 11 | 7 | 7 | **1/6 fail** | 7 | 11 | 10 | 9 | 13 | 0 | 1 |
| A1 | 48 | 27.8 | 12 | 12 | 12 | 9 | 8 | **4/6 fail** | 13 | 14 | 11 | 2 | 8 | 8 | 18 | 16 | 9 | 3 | **2/6 fail** | 13 | 10 | 10 | 9 | 1 | 10 | 12 | 12 | 11 | 12 | 5 | 2 |
| A7 | 44.1 | 29.2 | 2 | 4 | 1 | **1/6 fail** | **2/6 fail** | **6/6 fail** | 2 | 1 | **2/6 fail** | **5/6 fail** | 2 | 0 | 7 | 3 | **1/6 fail** | **2/6 fail** | **6/6 fail** | 3 | **1/6 fail** | **1/6 fail** | **1/6 fail** | **5/6 fail** | **6/6 fail** | **3/6 fail** | 6 | 7 | 4 | **3/6 fail** | **6/6 fail** |
| A7 | 48 | 29.2 | 3 | 5 | 2 | 2 | 1 | **6/6 fail** | 1 | **1/6 fail** | 3 | **4/6 fail** | 1 | **2/6 fail** | 5 | 4 | 0 | **1/6 fail** | **5/6 fail** | 3 | 0 | 2 | **2/6 fail** | **5/6 fail** | **6/6 fail** | **3/6 fail** | 8 | 10 | 1 | 0 | **4/6 fail** |
| A5 | 44.1 | 30.7 | 11 | 11 | 7 | 2 | **3/6 fail** | **6/6 fail** | 10 | 8 | 5 | **6/6 fail** | 3 | 5 | 19 | 13 | 3 | 0 | **5/6 fail** | 11 | 6 | **1/6 fail** | **5/6 fail** | **6/6 fail** | 8 | 10 | 9 | 10 | 12 | **1/6 fail** | **6/6 fail** |
| A5 | 48 | 30.7 | 11 | 10 | 8 | 4 | **2/6 fail** | **6/6 fail** | 11 | 11 | 10 | **6/6 fail** | 5 | 9 | 18 | 14 | 8 | **3/6 fail** | **4/6 fail** | 10 | 10 | 10 | **1/6 fail** | **4/6 fail** | 9 | 8 | 12 | 11 | 13 | 4 | **5/6 fail** |
| A8 | 44.1 | 34.3 | 10 | 11 | 7 | **5/6 fail** | **6/6 fail** | **6/6 fail** | 10 | 9 | 9 | **6/6 fail** | **5/6 fail** | 2 | 18 | 14 | 5 | **2/6 fail** | **6/6 fail** | 8 | 7 | **1/6 fail** | **6/6 fail** | **6/6 fail** | 8 | 9 | 10 | 8 | 9 | **6/6 fail** | **6/6 fail** |
| A8 | 48 | 34.3 | 11 | 11 | 8 | 2 | **6/6 fail** | **6/6 fail** | 10 | 10 | 8 | **6/6 fail** | **3/6 fail** | 7 | 17 | 13 | 2 | **4/6 fail** | **4/6 fail** | 7 | 7 | **1/6 fail** | **5/6 fail** | **6/6 fail** | 11 | 9 | 9 | 8 | 11 | **5/6 fail** | **6/6 fail** |
| A6 | 44.1 | 32.4 | 4 | 5 | **1/6 fail** | **1/6 fail** | **6/6 fail** | **6/6 fail** | 0 | 3 | 1 | **6/6 fail** | **1/6 fail** | **1/6 fail** | 7 | 5 | **2/6 fail** | **3/6 fail** | **6/6 fail** | 4 | 2 | **1/6 fail** | **3/6 fail** | **6/6 fail** | **5/6 fail** | **2/6 fail** | 8 | 7 | 3 | **3/6 fail** | **6/6 fail** |
| A6 | 48 | 32.4 | 1 | 4 | **1/6 fail** | 2 | **6/6 fail** | **6/6 fail** | 3 | 3 | 2 | **6/6 fail** | 1 | 0 | 6 | 2 | 1 | **3/6 fail** | **6/6 fail** | 3 | 1 | 1 | **2/6 fail** | **6/6 fail** | **6/6 fail** | **2/6 fail** | 6 | 6 | 3 | **2/6 fail** | **6/6 fail** |
| A2 | 44.1 | 32.4 | 1 | **2/6 fail** | 1 | **5/6 fail** | **6/6 fail** | **6/6 fail** | **1/6 fail** | **1/6 fail** | **2/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | 3 | 1 | **2/6 fail** | **5/6 fail** | **6/6 fail** | 0 | **1/6 fail** | **2/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **3/6 fail** | 2 | 2 | **2/6 fail** | **5/6 fail** | **6/6 fail** |
| A2 | 48 | 32.4 | **1/6 fail** | 1 | **1/6 fail** | **3/6 fail** | **6/6 fail** | **6/6 fail** | 1 | **1/6 fail** | **2/6 fail** | **6/6 fail** | **3/6 fail** | **4/6 fail** | 3 | **1/6 fail** | **2/6 fail** | **5/6 fail** | **6/6 fail** | **1/6 fail** | **4/6 fail** | **5/6 fail** | **6/6 fail** | **5/6 fail** | **4/6 fail** | **2/6 fail** | 0 | 2 | **2/6 fail** | **6/6 fail** | **6/6 fail** |
| A3 | 44.1 | 36.5 | **2/6 fail** | **3/6 fail** | **4/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **2/6 fail** | **3/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | 3 | 2 | **5/6 fail** | **6/6 fail** | **6/6 fail** | **3/6 fail** | **2/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **4/6 fail** | **2/6 fail** | **1/6 fail** | **3/6 fail** | **5/6 fail** | **6/6 fail** |
| A3 | 48 | 36.5 | **2/6 fail** | **1/6 fail** | **2/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **1/6 fail** | **1/6 fail** | **3/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | 2 | 1 | **5/6 fail** | **6/6 fail** | **6/6 fail** | **2/6 fail** | **3/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **2/6 fail** | 0 | 2 | **2/6 fail** | **6/6 fail** | **6/6 fail** |
| A4 | 44.1 | 41.7 | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **4/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** |
| A4 | 48 | 41.7 | **4/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **2/6 fail** | **4/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **5/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **5/6 fail** | **3/6 fail** | **4/6 fail** | **6/6 fail** | **6/6 fail** |
| W44 | 44.1 | 25.2 | 2 | 2 | 5 | 4 | 3 | **6/6 fail** | **1/6 fail** | 1 | 2 | **1/6 fail** | 1 | 3 | 4 | 4 | 1 | 1 | **3/6 fail** | 1 | 7 | 5 | 3 | 5 | 6 | 5 | 5 | 0 | 5 | 4 | 3 |
| W48 | 48 | 27.4 | 0 | 1 | **5/6 fail** | **4/6 fail** | **1/6 fail** | **5/6 fail** | 0 | 2 | **1/6 fail** | 1 | **4/6 fail** | **5/6 fail** | 3 | 1 | **1/6 fail** | **2/6 fail** | **3/6 fail** | 2 | 2 | 1 | 3 | 6 | **3/6 fail** | **3/6 fail** | 2 | 2 | **1/6 fail** | 4 | 3 |
