# Experiment: FM, Manchester and MFM against P4

Status: model only, 2 December 2026. Branch `experiment/fm-manchester`, cut from `experiment/nrz-4b5b`
(845e999), whose `sim/linecode.py` it extends. No Z80 code.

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

- No Z80 code. An FM reader would be easy to write, with one threshold and a bit every one or two
  edges. It would not change the conclusion.
- No repair. P4's `P4_REPAIR` mends chunks from their least certain symbols. FM could do the same, but
  it has three times as many symbols to doubt.
- Only the decks in `sim/channel.py`. None of this has run on a real cassette.
