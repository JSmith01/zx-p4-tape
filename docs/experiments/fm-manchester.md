# Experiment: FM, Manchester and MFM against P4

Status: model, 2 December 2026; a minimal Z80 saver and loader for each option the same day (follow-up
1). Branch `experiment/fm-manchester`, cut from `experiment/nrz-4b5b` (845e999), whose
`sim/linecode.py` it extends. Z80: `bi/`.

## The question

Section 4.3 of `format.md` dropped the biphase family on an estimate. FM and Manchester are DC-free
and self-clocking. But they are read one edge-to-edge interval at a time, so they lose P4's
cancellation of comparator offset (70 to 170 T an interval, by the estimate), and they cost `2h` a bit
against P4's `h + 0.75D`. MFM is faster but needs narrow windows. Nothing was measured. This experiment
puts all three through the same decks and the same model loader as the NRZ experiment
(`nrz-line-codes.md`).

| format | 2 KB block with 8+1, tape s | raw T a bit | shortest half, T | decision margin, T | decisions a chunk |
|---|---|---|---|---|---|
| P4 570 | 6.91 | 988 | 570 | 285, on a full period | 1044 |
| FM h570 | 7.68 | 1140 | 570 | 285, on a half | about 3130 |
| FM h499 | 6.73 | 998 | 499 | 250, on a half | about 3130 |
| Manchester h570 | 7.69 | 1141 | 570 | 285, on a half | about 3130 |
| MFM, shortest 570 | 3.85 | 570 | 570 | 142, on a half | about 1570 |
| MFM, shortest 998 | 6.73 | 998 | 998 | 250, on a half | about 1570 |

FM h570 has P4's treble demand, and FM h499 P4's raw rate. MFM at shortest 570 has P4's treble
demand at 1.7 times its raw rate, and MFM at shortest 998 has P4's rate with pulses 75% wider.

## Method

As in `nrz-line-codes.md`: a 2 KB block with 8+1 parity and P4's chunks, frame and CRC. Only the line
code changes. Every format is played through `sim/channel.py`, at the fault points of `sim/sweep.py`
plus a few more and on the three decks. It is read by the Python model loader, whose P4 matches the Z80
loader on every row the two share.

- **The codes** are written as half-bit windows, with an edge where a window ends (`windows_bi`):
  - *FM* (biphase mark): an edge at every bit boundary, and one in mid-bit for a 1. Gaps are 1 or 2
    windows.
  - *Manchester* (biphase level): an edge in mid-bit always, and one at the boundary between equal
    bits. Gaps are 1 or 2 windows.
  - *MFM*: an edge in mid-bit for a 1, and at the boundary between two 0s. Gaps are 2, 3 or 4 windows.
    It is not DC-free.

  Each chunk has P4's pilot (a half of 4 windows) and a two-half sync. The loader locks, calibrates and
  syncs as for P4.
- **Four readers** (`read_bi`):
  - *pilot cell*: the window from the pilot, each gap rounded to whole windows;
  - *+ bias by level*: the mean difference between high and low pilot halves, removed from every gap of
    that level;
  - *+ tracked bias*: that bias, then followed decision by decision with gain 1/8, as NRZ's best reader;
  - *decision feedback, tracked*: each gap is read as the period it makes with the gap before, less
    that gap's decided length. The two gaps have opposite levels, so offset cancels as on P4's full
    periods, without changing the code. An offset tracked as in `read_p4` takes out the speed error,
    which this reading doubles. A wrong decision carries into the next one, but any error loses the
    chunk anyway.

```sh
python3 sim/linecode.py --only "P4,FM,Manchester,MFM"             # the sweep, about 2.5 min on 10 cores
python3 sim/linecode.py --only "P4,FM,Manchester,MFM" --residue   # the fixed timing error
```

## Results

Right loads of a 2 KB block, first pass, then in brackets after a second pass that keeps the good
chunks. Each format uses its best reader on the bad deck: tracked for P4, *decision feedback* for FM,
Manchester and MFM 998, and *+ tracked bias* for MFM 570.

| fault | P4 570 | FM h570 | Manchester h570 | FM h499 | MFM 570 | MFM 998 |
|---|---|---|---|---|---|---|
| tape for 2 KB, s | 6.91 | 7.68 | 7.69 | 6.73 | 3.85 | 6.73 |
| worn deck | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 |
| **bad deck** | **21/24 (24)** | **13/24 (22)** | **15/24 (24)** | **0/24 (5)** | **0/24** | **0/24 (3)** |
| chunks lost, bad deck | 8% | 15% | 16% | 55% | 100% | 66% |
| jitter 10 us rms | 6/6 | 6/6 | 6/6 | 6/6 | 0/6 | 6/6 |
| jitter 15 us rms | 1/6 (6) | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 |
| treble cut 1.5 kHz | 6/6 | 6/6 | 6/6 | 0/6 | 0/6 | 6/6 |
| comparator offset 0.9 | 6/6 | 6/6 | 6/6 | 6/6 | 0/6 | 0/6 |
| wow 8% | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 3/6 (4) |
| dropouts 10/s | 5/6 (6) | 5/6 (6) | 6/6 | 5/6 (6) | 5/6 (6) | 5/6 |

Every format loads every block at speed ±30%, a 2 kHz treble cut (MFM 570 only with tracking), azimuth
250 us (the same), offset 0.5, hum 0.3, AC coupling at 300 and 800 Hz and hiss of 14 dB, and on the
good deck. All fail jitter of 20 us. With jitter of 15 us, P4 untracked loads 4/6 (6), and the best
FM reader (*pilot cell*) 0/6 (3).

By reader, on the bad deck (FM h570 / Manchester h570): *pilot cell* 0/24 / 0/24, *+ bias by level*
13/24 / 14/24, *+ tracked bias* 12/24 / 14/24, *decision feedback* 13/24 / 15/24.

### The fixed timing error

The random faults are off, leaving the low-pass, azimuth, AC coupling and comparator offset. Each
decision is timed against its nominal length, after the pilot's bias by level:

| deck | format | bias by level, T | residue rms, T | worst, T | margin, T | worst / margin |
|---|---|---|---|---|---|---|
| bad | P4 570 | - | 14 | 30 | 285 | 0.10 |
| bad | 8b10b NRZ c570 (for comparison) | ±163 | 53 | 189 | 285 | 0.66 |
| bad | FM h570 | ±160 | 30 | 76 | 285 | 0.27 |
| bad | FM h570, decision feedback | - | 27 | 55 | 285 | 0.19 |
| bad | Manchester h570 | ±160 | 30 | 77 | 285 | 0.27 |
| bad | Manchester h570, decision feedback | - | 27 | 55 | 285 | 0.19 |
| bad | MFM, shortest 570 | ±161 | 45 | 167 | 142 | 1.17 |
| bad | MFM, shortest 570, decision feedback | - | 23 | 76 | 142 | 0.53 |
| bad | MFM, shortest 998 | ±167 | 51 | 179 | 250 | 0.72 |
| bad | MFM, shortest 998, decision feedback | - | 26 | 101 | 250 | 0.41 |

On the worn deck every FM and Manchester row is at most 17 T worst (0.06 of the margin).

## What it shows

1. **Section 4.3's estimate of the offset was right, and the pilot fixes it.** On the bad deck an FM
   gap is ±160 T off by its level, inside the estimated 70 to 170 T. Without a correction FM fails the
   bad deck 0/24. The pilot measures that offset to within 11 T, and after removing it FM's worst
   fixed error is 0.27 of its margin. That is better than NRZ's 0.66, because FM's runs are at most 2
   windows long and sag little, and worse than P4's 0.10. Decision feedback brings it to 0.19 with no
   pilot bias.
2. **FM and Manchester then lose to P4 on noise, through the number of decisions.** At the same
   treble demand and the same 285 T margin, they make about three decisions for each one of P4's:
   1.5 a bit against 0.5. A gap and a full period take the same jitter from their two edges, so each
   decision is about as likely to fail. With three times as many decisions, a chunk is about three
   times as likely to fail. P4 untracked loses 9% of chunks at 15 us of jitter, which predicts about
   25% for FM. The best FM reader loses 39%. On the bad deck FM loses 15% of chunks and P4 8%.
3. **Decision feedback works and changes nothing.** It cancels the offset without a pilot bias, as
   expected, but the loads are the same as with *+ bias by level*, because after the pilot correction
   the fixed error is no longer what fails. With jitter it does worse (78% of chunks lost at 15 us,
   against 39%), as tracking does for P4 (24% against 9%).
4. **Manchester and FM are the same format here.** Their gaps take the same lengths in the same
   proportions, and they load within noise of each other (13 to 15 of 24 on the bad deck).
5. **FM at P4's rate fails on treble.** FM h499 has the same raw rate as P4, so its pulses are 12%
   narrower. It fails a 1.5 kHz cut and the bad deck (0/24, 5 after a second pass), as `format.md` 4.6
   found for P4 at h = 427.
6. **MFM fails where section 4.3 said it would.** Its windows are too narrow: at shortest 570
   (1.7 times P4's rate) 10 us of jitter is enough to fail it. Wider pulses at P4's rate do not save it.
   It is not DC-free and has 4-window runs that sag, so offset 0.9 and the bad deck fail (0/24) even with
   decision feedback.

## Conclusions

- **FM and Manchester are slower than P4 and less robust,** and the model says it clearly. At P4's
  treble demand they take 11% more tape (7.68 s against 6.91 s a 2 KB block). They load the worn deck
  and every single fault P4 loads except jitter at 15 us. On the bad deck they load 13 to 15 of 24
  against 21, 22 to 24 after a second pass against 24. Matching P4's rate costs the treble tolerance.
- **What went wrong is not what section 4.3 expected.** The comparator offset was the predicted
  problem, and the pilot already measures it well enough. FM's handicap is structural: it makes three
  decisions where P4 makes one. P4's four lengths a period put two bits in each decision, and that
  matters as much as timing full periods does.
- **For P4 nothing changes.** Section 4.3's verdict ("slower or fragile") stands, now on measurements:
  FM and Manchester are slower *and* more fragile than P4, and MFM is fragile.

## What this does not cover

- The model's readers only. Follow-up 1 has Z80 code, but without chunks and parity, so its
  results are not comparable row for row.
- No repair. P4's `P4_REPAIR` mends chunks from their least certain symbols. FM could do the same, but
  it has three times as many symbols to doubt.
- Only the decks in `sim/channel.py`. None of this has run on a real cassette.

## Follow-up 1: a minimal Z80 saver and loader for each option

`bi/bi.asm` is the simplest saver and loader for all three codes: one block, read in one pass, checked
by a CRC-16, with no chunks, parity or repair. It is the same scope as the NRZ demo on
`experiment/nrz-4b5b`. `BI_CODE` picks the code, and `BI_CELL` the window (half a bit). `bi/README.md`
has the tape and the routines, and `tools/bitape.py` writes the same tape in Python.

### How it works

- **Saver.** It builds a table of each byte's 16 windows: one for a previous bit of 0 and one for 1,
  because Manchester and MFM depend on the bit before. It writes a byte as 16 unrolled windows of
  exactly `BI_CELL` T. The next byte's windows are fetched into `DE'` during window 6, so no window
  does more than about 120 T of work. That is what lets MFM run at a window of 285 T.
- **Loader.** It locks onto the pilot, calibrates and syncs like the NRZ loader, and measures a bias
  for each level on the pilot. After each edge it times the gap with a 40 T sampling loop. A class
  table for each level (with that bias built in) gives the gap's length in windows. The class and the
  decoder's state (two states for each code) pick a handler, which shifts 0, 1 or 2 bits into a
  register. Manchester reads each bit from the level after its middle edge, compared with the level
  after the sync, as a Manchester decoder should. Every path from an edge back into the loop takes
  40k + 8 T and leaves k in the pass count, as in the NRZ loader.
- **Size.** About 1.8 KB, and 1 KB of tables.

### Results

`tests/test_bi.py`, for each option:

- The saver's edges match `tools/bitape.py` to the T-state.
- The loader keeps the 40k + 8 rule at every edge it sees, 3,000 to 4,800 edges a tape.
- A damaged block, a block cut short and a gap the code cannot make fail with the right code.
- The format's windows are those of the model in `sim/linecode.py`.

A 2 KB block saved by the Z80 saver and loaded by the Z80 loader on the 128K, 24 seeds per deck, in
one pass with no parity:

| option | tape for 2 KB, s | good | worn | worn, no dropouts | bad | bad, no dropouts |
|---|---|---|---|---|---|---|
| FM h570 | 6.0 | 24/24 | 22/24 | 24/24 | 10/24 | 24/24 |
| FM h499 | 5.3 | 24/24 | 23/24 | 24/24 | 1/24 | 3/24 |
| Manchester h570 | 6.0 | 24/24 | 16/24 | 24/24 | 8/24 | 23/24 |
| MFM, shortest 570 | 3.0 | 24/24 | 18/24 | 24/24 | 0/24 | 0/24 |
| MFM, shortest 998 | 5.3 | 24/24 | 15/24 | 24/24 | 0/24 | 0/24 |

Every failure was a gap the code cannot make (A = 2) or a CRC mismatch (A = 3). Neither ever loaded
wrong bytes.

### What it shows

1. **All five are easy to write on the Z80.** With one table for each level and a jump table for each
   state, a gap costs the same on every path. The loader is back to sampling at 0.72 to 0.74 of the
   shortest gap after the longest regular path (0.57 for MFM at cell 499), and at 0.86 to 0.9 once per
   block at the switch to the CRC.
2. **The Z80 loader reads FM and Manchester as well as the model says, or better.** With dropouts off,
   FM h570 loads all 24 blocks on the bad deck and Manchester 23, each 2 KB in one pass. Dropouts do
   the damage, as for the NRZ demo: one block read in one pass cannot get past one. P4 survives
   dropouts with chunks, parity and a second pass. These loaders have none of them, so they are not
   comparable with P4's 21/24 on this deck.
3. **The treble and window limits are the model's.** FM h499 and both MFMs fail the bad deck even
   without dropouts, as in the sweep above (treble for FM h499, narrow windows and sag for MFM).
4. **FM and Manchester differ here only in noise.** The worn deck's 22/24 against 16/24 comes from
   dropouts landing in different places on tapes of the same length. With dropouts off, both load
   everything.

The conclusion above stands. Giving FM chunks, parity and a second pass would make it a slower P4
making three decisions for each one of P4's. That was not built.

### The demo tapes

`bi/make_show.py` builds the P4 demo's tape with its blocks in any of the five options. The REM line of
the BASIC loader holds only `bi.load` and the few bytes that start it: 653 to 684 bytes, packed from
1,042 to 1,054. The demo's code (906 to 914 bytes), the screen and the 14 KB block follow as three bi
blocks. The whole tape takes 74.5 s for FM h570 and 45.0 s for MFM with a shortest gap of 570 T; the P4
demo's takes 72 s, with parity. A block that fails stops with BASIC's "R Tape loading error", as the
ROM's `LOAD` does, and SPACE gives "D BREAK - CONT repeats". `tests/test_bishow.py` loads every option
through the 48K ROM on a 48K and a 128K, and checks both reports. `bi/README.md` has the figures for
each option. The videos filmed so far show the earlier layout, with the whole demo in the REM line.
