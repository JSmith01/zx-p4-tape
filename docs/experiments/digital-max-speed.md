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

## What was built

Steps 1 to 4 of the plan. Nothing from step 5.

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

- **Sixteen data chains, not eight**, plus the sync chains. A chain is unrolled through every sample a
  symbol can need, to `h + 3.5 D`: 14 samples for A1, 9 for A3. Each set has the four positions of a
  byte, and position 0 has five variants (the first, with nothing to store yet; after each check byte,
  which goes to scratch, the second then loading the destination; every data byte; the last).
- **The byte handler is split over the heads of three chains.** Samples must start by `h - 4` T after
  the edge, or a symbol 0 is seen late and its lag carries into the next decision. After the 11 T `ret`,
  the offset slide and the 19 T of the first sample, that leaves 70 T for A1 and 54 T for A3. The whole
  handler (store, sums, count) is 109 T, and every T it takes is a T of slide lost. So chain 0's head
  stores the byte (35 T with `ld sp`), chain 1's adds it to the two sums (32 T, in the alternate
  registers), chain 2's counts bytes (42 T on every path), and chain 3's does nothing.
- **Thresholds** are constants: `θ_k = h + (k - 0.5) D - 12`, on a multiple of 8, computed at the
  middle of the 48K and 128K clocks. Centring costs at most 2 T a decision.
- **The offset correction** is a slide of `4V` NOPs at the head of every chain. From the pilot the loader
  finds `v`, the offset in 8 T steps, and patches the chain lists so that one polarity enters `2v` NOPs
  later and the other `2v` earlier. `V` is the largest slide that still lets every chain place its first
  sample in time: 5 (±40 T) for A1, A2 and A7, 4 for A3, 2 for A5 and A6, and 1 for A4 and A8.
- **The offset measurement** counts each pilot half with a 40 T loop and sums high counts minus low
  counts over 256 halves. Over 128 halves, as first built, contention left the count a step out (8 T)
  on a perfect signal in about 1 load in 6 on the 48K and the 128K (never on the +3). Over 256 it was
  2 in 122.
- **The check** is the Fletcher pair of 8-bit sums, mod 256, with the two check bytes first and chosen
  so both sums end at zero. The loader checks the length by the terminator: an edge where the end
  should be is code 5, a half too long before it is code 4.
- **Size**: 2.0 KB (A4) to 2.7 KB (W44); A1 is 2,655 bytes. It must sit in `$8000-$BFFF`.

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
  range is the slide: ±40 T for A1, ±16 T for A5 (which is why A5 fails at offset 0.3), ±8 T for A8.
- **The next profile up, if the probe tape shows a small offset and a low EAR coupling, is A5:** 10%
  faster than A1 (8.8 s for 32 KB), 11 T at the base, but only ±16 T of offset correction.

## Where the outline was wrong

- **"Eight chains are about 500 bytes."** Sixteen chains plus sync chains, 2.0 to 2.7 KB; A1 is 2.6 KB.
  A chain has to be unrolled to the longest symbol, and position 0 needs five variants.
- **"The byte handler, about 45 T, inside the next pulse's first samples."** It does not fit in one
  head: samples must start by `h - 4`. It is split over three chain heads (35, 32 and 42 T).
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

## What it does not cover

- **No real hardware.** Every figure is from the model and the Z80 core. The EAR input's coupling,
  threshold, hysteresis and level are guesses, and they decide the answer: with no EAR coupling A3
  loads at 36.5 kbps with a few T to spare; with 50 Hz only A1 has a clear margin. The probe tape
  (step 5) is what would settle it, and it is not built.
- **Not built:** the probe tape, B (full periods), F (the fast ROM stage), C (shaped NRZ), D (more
  lengths). No demo tape was made, and the TZX and PZX files were checked against the pulse list and
  the reference reader, not in an emulator.
- **The player** is a clean 16-bit DAC with one assumed interpolation filter. A player with a different
  filter rings differently, and the writer's precompensation is tuned to the model's. Lossy codecs,
  equalisers, resampling between 44.1 and 48 kHz, and a player that runs slow or fast by more than its
  crystal are not modelled.
- **The machines** are the core's 48K, 128K and +3 contention models at their nominal clocks, with the
  clock errors of the sweep (±1%). Issue differences of the 48K, the +2's EAR circuit and the Pentagon
  and other clones are not in it.
- **Ideas not tried:** tracking the baseline wander from the decided symbols (there is free time in
  chain 3's head), writer pre-emphasis for an assumed coupling, and a DC-balanced code (which costs
  rate).

## Reproducing

```sh
make test-dig                                  # 148 checks, a few seconds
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
