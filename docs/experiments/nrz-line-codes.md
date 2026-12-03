# Experiment: NRZ line codes (4B5B, 8b/10b) against P4

Status: model only, 1 December 2026; markers, the length check, markers placed by time and a repair search added the same day. A minimal Z80 saver and loader, 2 December 2026 (follow-up 3). Branch `experiment/nrz-4b5b`. Script: `sim/linecode.py`; Z80: `nrz/`.

## The question

A reader suggested that a run-length-limited NRZ code, as in 100BASE-X (4B5B), could carry more bits
than P4's four period lengths in the same tape bandwidth. On paper it does. Both codes below spend 1.25
cells a bit, and their shortest pulse is one cell `c`:

| format | 2 KB block with 8+1, tape s | raw T a bit | shortest half, T | decision margin, T |
|---|---|---|---|---|
| P4 570 | 6.91 | 988 | 570 | 285, on a full period |
| 4B5B NRZI, c = 570 | 5.39 | 713 | 570 | 285, on a half |
| 8b/10b NRZ, c = 570 | 5.39 | 713 | 570 | 285, on a half |
| 4B5B NRZI, c = 798 | 7.55 | 998 | 798 | 399, on a half |
| 8b/10b NRZ, c = 798 | 7.55 | 998 | 798 | 399, on a half |

At c = 570 the treble demand is P4's, and a block takes 22% less tape. At c = 798 the raw rate is
P4's, and pulses and margin are 40% wider. (The c = 798 block is slower than P4 on tape only because
its pilot half is 4c.)

Section 4.3 of `format.md` dropped this family on an estimate: a code read one edge-to-edge interval at
a time loses P4's cancellation of comparator offset, and AC coupling moves the baseline by about 64 T rms
per interval. This experiment measures it.

## Method

- **Same decks, same faults.** Every format is played through `sim/channel.py`: the good, worn and bad
  decks and the fault points of `sim/sweep.py`, plus a few that should hurt NRZ in particular (offset
  0.5, hum 0.3, AC coupling at 300 and 800 Hz, jitter 15 us, treble cut at 2 kHz). The tape is a 2 KB block
  with 8+1 parity and P4's chunks, frame and CRC. Only the line code changes.
- **A Python model of the loader, not Z80 code.** It samples with a 38 T loop and debounces for 0.42 of
  the shortest half after every edge. It locks on 16 pilot halves, calibrates on the next 64, and syncs
  on two short halves, as `p4fast.asm` does. P4 is read on full periods, with or without its wow
  tracking. The NRZ codes are read one half at a time, rounding to a whole number of cells, with three
  readers:
  - *pilot cell*: the cell length from the pilot, nothing else;
  - *+ bias by level*: also the mean difference between high and low pilot halves, removed from every
    half of that level (this removes the static comparator offset);
  - *+ tracked bias*: that bias then follows the data, decision-directed, with the gain P4's wow
    tracking uses (1/8).
- **The P4 model is checked against the Z80.** On every row that `sim/sweep.py` also runs (section 5.9),
  the model's tracked P4 matches the Z80 loader exactly: speed ±30% 6/6, wow 8% 6/6, jitter 10 us 6/6 and
  20 us 0/6, treble cut at 1.5 kHz 6/6, azimuth 250 us 6/6, offset 0.9 6/6, hiss 14 dB 6/6,
  dropouts 10/s 5/6 (6), good deck 24/24, worn 24/24, bad 21/24 (24). Untracked at wow 8% it gives 0/6,
  as in section 5.2. So the model is a fair stand-in for the loader, and the NRZ rows are measured the
  same way.

## Results

Right loads of a 2 KB block, first pass, and in brackets after a second pass that keeps the good
chunks. Each format uses its best reader: tracked for P4, *+ tracked bias* for NRZ.

| fault | P4 570 | 4B5B c570 | 8b/10b c570 | 4B5B c798 | 8b/10b c798 |
|---|---|---|---|---|---|
| tape for 2 KB, s | 6.91 | 5.39 | 5.39 | 7.55 | 7.55 |
| worn deck | 24/24 | 23/24 (24) | 24/24 | 24/24 | 24/24 |
| **bad deck** | **21/24 (24)** | **3/24 (16)** | **9/24 (20)** | **1/24 (5)** | **2/24 (11)** |
| treble cut 1.5 kHz | 6/6 | 0/6 | 6/6 | 6/6 | 6/6 |
| comparator offset 0.9 | 6/6 | 0/6 | 3/6 (5) | 0/6 | 0/6 |
| AC coupling at 800 Hz | 6/6 | 6/6 | 4/6 | 0/6 | 0/6 |
| jitter 15 us rms | 1/6 (6) | 0/6 (3) | 1/6 (4) | 6/6 | 6/6 |
| jitter 20 us rms | 0/6 | 0/6 | 0/6 | 2/6 (5) | 2/6 (6) |
| wow 8% | 6/6 | 6/6 | 6/6 | 0/6 (6) | 6/6 |
| dropouts 10/s | 5/6 (6) | 4/6 (6) | 5/6 (6) | 2/6 (5) | 6/6 |
| hiss 14 dB | 6/6 | 6/6 | 6/6 | 4/6 (6) | 6/6 |

Every format loads every block at the other points: speed ±30%, jitter 10 us, a 2 kHz treble cut,
azimuth 250 us, offset 0.5, hum 0.3, and AC coupling at 300 Hz. The good deck loads 24/24 in all of
them. Without a bias for each level, every NRZ code fails the bad deck 0/24. The full tables are at the
end.

### Where the timing error comes from

`python3 sim/linecode.py --residue` turns off the random faults (hiss, jitter, dropouts, wow, flutter,
hum). What is left is the low-pass, azimuth, AC coupling and comparator offset. It times every decision
against its nominal length:

| deck | format | bias by level, T | pilot predicts, T | residue rms, T | worst, T | margin, T | worst / margin |
|---|---|---|---|---|---|---|---|
| worn | P4 570 | - | - | 1 | 4 | 285 | 0.01 |
| worn | 4B5B NRZI c570 | +55 / -55 | +56 / -56 | 23 | 74 | 285 | 0.26 |
| worn | 4B5B NRZI c798 | +55 / -55 | +56 / -56 | 27 | 87 | 399 | 0.22 |
| worn | 8b10b NRZ c570 | +55 / -55 | +56 / -56 | 15 | 55 | 285 | 0.19 |
| worn | 8b10b NRZ c798 | +56 / -56 | +56 / -56 | 20 | 73 | 399 | 0.18 |
| bad | P4 570 | - | - | 14 | 30 | 285 | 0.10 |
| bad | 4B5B NRZI c570 | +162 / -162 | +171 / -171 | 65 | 202 | 285 | 0.71 |
| bad | 4B5B NRZI c798 | +165 / -165 | +180 / -180 | 73 | 236 | 399 | 0.59 |
| bad | 8b10b NRZ c570 | +163 / -163 | +171 / -171 | 53 | 189 | 285 | 0.66 |
| bad | 8b10b NRZ c798 | +166 / -166 | +180 / -180 | 63 | 227 | 399 | 0.57 |

- **The comparator offset is the large term, and the pilot measures it.** It shifts every NRZ half by
  ±55 T on the worn deck and ±165 T on the bad. The pilot predicts it to within 15 T, so the *bias by
  level* reader removes it. With *pilot cell* alone, the bad deck is 0/24.
- **What remains is droop inside long runs.** On the bad deck, removing the AC coupling cuts the NRZ
  residue to 4 to 11 T rms. Removing the treble loss and azimuth cuts it to 6 to 8 T. With both present it
  is 47 to 64 T rms even at zero comparator offset. The high-pass sags the level during a run of 3 to 5
  cells. The low-pass leaves slow edges, so the sag moves the crossing by up to 200 T. That error
  depends on the data, so a bias measured on the pilot cannot predict it.
- **DC balance helps a little, not enough.** 8b/10b keeps the running disparity within ±2, and on the
  bad deck it loads 9/24 against 4B5B's 3/24. But the harm is inside one run, not in the long-term
  average, and 8b/10b allows runs of 5.
- **Wider cells make it worse, not better.** At c = 798 the runs are longer, so they sag further. The
  worst error grows from about 190 T to about 230 T. The margin grows from 285 T to 399 T, but the bad
  deck still fails, and AC coupling at 800 Hz fails 0/6.
- **P4 cancels droop by construction.** Its two halves are equal, so the sag that delays one edge
  advances the next (section 3.1). The residue is 14 T rms and 30 T at worst on the bad deck, a tenth
  of its margin. Section 4.3's estimate of 64 T rms for single intervals was close: this run measures 53
  to 65.

## Conclusions

1. **On a cassette, the reader's limit is not bandwidth.** It is how much of the margin AC coupling and
   offset eat on single intervals. At the same treble demand, the NRZ codes are 22% faster on tape. They
   load a good or worn deck like P4. On the bad deck the best of them loads 9/24 against P4's 21/24, and
   20/24 against 24/24 after a second pass.
2. **He is right on one count: jitter.** At the same raw rate, NRZ at c = 798 has a 399 T margin
   against P4's 285 T. It loads at 15 us of jitter (6/6 against P4's 1/6 tracked, 4/6 untracked) and sometimes at 20 us (2/6 against
   0/6). That is P4's known weak spot (section 6), seen from the other side. If real decks turn out to
   be jitter-limited rather than treble- and AC-limited, this comparison changes. Only a measurement on
   real decks can settle that.
3. **If NRZ is tried again, choose 8b/10b over 4B5B** (DC-balanced, 9/24 against 3/24 on the bad deck),
   with a pilot-measured bias for each level. It would then need a way to cancel the droop that depends
   on the data, for example a correction indexed by the previous run lengths (decision feedback).
   That correction would have to be learned for each tape, because it depends on the deck's filters. It
   would also have to fit in about 240 T after every edge, which nobody has tried on the Z80.
4. **For P4 nothing changes.** The experiment supports section 4.3 with measurements in place of the
   estimate.

## What this does not cover

- No Z80 code for the readers measured here. Reading NRZ needs a decision and up to five bits of output
  after every edge, and a table lookup every 5 or 10 bits, all inside the debounce (about 240 T at c =
  570). Follow-up 3 has a minimal Z80 saver and loader, at a wider cell.
- The reader models are simple. A better NRZ reader (decision feedback, a PLL, or adaptive thresholds)
  could do better. This is a fair first test, not the last word.
- Only the decks in `sim/channel.py`, as everywhere in this repository. None of this has run on a real
  cassette.

## Follow-up: markers between groups and a length check

The next suggestion was to add sync markers between groups of bytes. A loader that can find them
knows each group's length on the tape. That gives it two things:

- **A clock for each group.** The group is a known number of cells, so its length on tape gives the
  actual cell length there. Speed changes from one group to the next stop mattering.
- **A length check.** The gaps read inside a group must add up to its known number of cells. If they
  come to one too many or one too few, one gap was misread, and the culprit is most likely the gap
  whose reading came nearest the rounding boundary. Moving that gap by one cell mends the group.

A third idea was to decide each cell by whether it is mostly high or mostly low against that
clock. That is the same as asking whether each edge comes before or after the middle of its cell, so it
reads edges against an absolute grid instead of timing gaps. A quick check on the bad deck, with no
noise and data edges 45 cells apart standing in for markers, gave 81 T rms against 65 T for gap timing
(89 T against 76 T with wow, flutter, jitter and hum). Neighbouring edges tend to shift together, and
timing a gap cancels most of that shared shift, while a grid takes each edge's whole shift. That check
was a one-off and is not in the script, so the rest of this section times gaps and uses the markers
for the clock and the length check.

### What was built

- **Groups.** A frame is cut into groups of 4 or 8 bytes. Each group is its 4B5B bits plus a
  closing 1, so it is exactly 10 x bytes + 1 cells and ends on an edge.
- **Two markers.**
  - A *5-cell gap*, which 4B5B data never makes (its longest gap is 4 cells).
  - FDDI's *J K* delimiter (`11000 10001`), whose first 1 is the closing one. It makes gaps of 1, 4
    and 4 cells. 4B5B data never makes two 4-cell gaps in a row (the self-test checks every
    sequence of three code words), and no gap is longer than the data's own longest.
- **The reader** (`read_nrzm`), in three modes:
  - *markers resync*: the plain 4B5B reader with tracked bias by level, which also gets back in step
    at each marker and rides through dropouts to the next one.
  - *+ group clock, length fix*: also re-rounds each group's gaps with the cell length its markers
    give, and mends a group that is one cell off.
  - *+ tracked bias*: both.

  A marker is taken where the count says it is due, with loose checks, or by its shape when the count
  went wrong. A marker that turns up two groups late means one was missed, and both groups are lost.
- **An erasure-code column (oracle).** It counts a chunk as saved if the only damage is in at most two
  groups the reader flagged. That is what a Reed-Solomon code with 8 check bytes a chunk could refill.
  No such code is on the tape (it would add about 3%, about 0.15 s to a 2 KB block). The column is an
  upper bound for that idea, not a measurement of an implementation.

### Results

The best reader for each format, 2 KB blocks with 8+1 parity, `(n)` after a second pass, and the share
of chunks lost on the first pass on the bad deck. The numbers come from the reader as it stands after
follow-up 2, which passes gaps it read ahead (looking for a marker) on to the next group. A first
version dropped them, which made groups look as if an edge had been lost; that is fixed.

| fault | P4 570 | 4B5B, no markers | 5-cell marker /4 B | J K /4 B | J K /8 B | J K /8 B + erasure code (oracle) |
|---|---|---|---|---|---|---|
| tape for 2 KB, s | 6.91 | 5.39 | 5.96 | 6.34 | 5.86 | about 6.0 |
| raw T a bit | 988 | 713 | 819 | 890 | 800 | about 825 |
| worn deck | 24/24 | 23/24 (24) | 23/24 (24) | 24/24 | 24/24 | 24/24 |
| **bad deck** | **21/24 (24)** | **3/24 (16)** | **0/24** | **3/24 (11)** | **1/24 (11)** | **13/24 (24)** |
| chunks lost, bad deck | 8% | 33% | 96% | 41% | 38% | 14% |
| treble cut 1.5 kHz | 6/6 | 0/6 | 0/6 | 6/6 | 4/6 (5) | 6/6 |
| jitter 15 us rms | 1/6 (6) | 0/6 (3) | 6/6 | 5/6 (6) | 6/6 | 6/6 |
| jitter 20 us rms | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 (2) |
| dropouts 10/s | 5/6 (6) | 4/6 (6) | 1/6 (5) | 4/6 (6) | 3/6 (6) | 5/6 (6) |
| AC coupling at 800 Hz | 6/6 | 6/6 | 0/6 | 6/6 | 6/6 | 6/6 |
| azimuth 250 us | 6/6 | 6/6 | 4/6 (5) | 6/6 | 6/6 | 6/6 |
| comparator offset 0.9 | 6/6 | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 |

All of them load every block at speed ±30%, wow 8%, jitter 10 us, a 2 kHz treble cut, offset 0.5, hum
0.3, AC coupling at 300 Hz and on the good deck.

What becomes of each group on the bad deck, judged against what is on the tape
(`python3 sim/linecode.py --groups`, 6 tapes of 9 chunks):

| format | groups | clean | one cell off | of them mended | 2+ cells off | lost or extra edge | wrong but adds up | lost to a missed marker | lost with the signal |
|---|---|---|---|---|---|---|---|---|---|
| 4B5B, 5-cell marker /4 bytes, c570 | 3498 | 3198 (91.4%) | 114 (3.3%) | 69 (2.0%) | 5 (0.1%) | 72 (2.1%) | 66 (1.9%) | 43 (1.2%) | 0 (0.0%) |
| 4B5B, J K marker /4 bytes, c570 | 3564 | 3501 (98.2%) | 6 (0.2%) | 5 (0.1%) | 0 (0.0%) | 11 (0.3%) | 4 (0.1%) | 42 (1.2%) | 0 (0.0%) |
| 4B5B, J K marker /8 bytes, c570 | 1782 | 1754 (98.4%) | 13 (0.7%) | 10 (0.6%) | 0 (0.0%) | 3 (0.2%) | 2 (0.1%) | 10 (0.6%) | 0 (0.0%) |

The fixed timing error with markers on the tape (no noise, as in the residue table above):

| deck | format | bias by level, T | pilot predicts, T | residue rms, T | worst, T | margin, T | worst / margin |
|---|---|---|---|---|---|---|---|
| worn | P4 570 | - | - | 1 | 4 | 285 | 0.01 |
| worn | 4B5B NRZI c570 | +55 / -55 | +56 / -56 | 23 | 74 | 285 | 0.26 |
| worn | 4B5B, 5-cell marker /4 bytes, c570 | +55 / -55 | +56 / -56 | 34 | 106 | 285 | 0.37 |
| worn | 4B5B, J K marker /4 bytes, c570 | +54 / -54 | +56 / -56 | 23 | 74 | 285 | 0.26 |
| worn | 4B5B, J K marker /8 bytes, c570 | +54 / -54 | +56 / -56 | 23 | 74 | 285 | 0.26 |
| bad | P4 570 | - | - | 14 | 30 | 285 | 0.10 |
| bad | 4B5B NRZI c570 | +162 / -162 | +171 / -171 | 65 | 202 | 285 | 0.71 |
| bad | 4B5B, 5-cell marker /4 bytes, c570 | +166 / -166 | +171 / -171 | 89 | 300 | 285 | 1.05 |
| bad | 4B5B, J K marker /4 bytes, c570 | +163 / -163 | +171 / -171 | 68 | 219 | 285 | 0.77 |
| bad | 4B5B, J K marker /8 bytes, c570 | +162 / -162 | +171 / -171 | 67 | 219 | 285 | 0.77 |

### What it shows

1. **The length check works where it is meant to.** It mends most groups that are one cell off (10
   of 13 with J K markers every 8 bytes). Wherever errors are single misread gaps it lifts NRZ a long
   way. At 15 us of jitter, J K every 8 bytes loads 6/6, against 0/6 for 4B5B without markers and 1/6 for
   P4. At a 1.5 kHz treble cut it loads 4/6 to 6/6, against 0/6.
2. **On the bad deck its biggest loss is the marker itself.** Hiss does most of the damage there:
   with hiss off 99.7% of groups are clean, and with dropouts off nothing changes. The commonest loss
   is a missed marker, a 4-cell marker gap shortened by sag and hiss, and it costs two groups.
   One-cell misreads come next, and the check mends most of them. Even so, 98% of groups come through.
   But a chunk has 33 groups of 8 bytes, and one bad group fails it.
3. **Markers cost more than they return on their own.** They add 9% to the tape at 8 bytes and 18% at 4,
   and every extra 4-cell gap is one more place to go wrong. The bad deck loses 38% of chunks with J K
   every 8 bytes against 33% without markers.
4. **The marker must not be a long gap.** A 5-cell gap sags more than anything in the data. It raises
   the fixed error on the bad deck from 65 to 89 T rms, with the worst case past the margin. It loses
   96% of chunks there and fails AC coupling at 800 Hz. J K, whose longest gap is the data's own 4
   cells, adds almost nothing (68 T rms).
5. **Markers make error correction inside a chunk possible, and that is where they pay.** Section 4.8
   ruled Reed-Solomon out because a slip shifts the rest of the chunk. With markers, damage stays in its
   group and the reader knows which group. If a code could refill two flagged groups, J K every 8 bytes
   would lose 14% of chunks on the bad deck instead of 38%, and load 13/24 (24 after a second pass),
   at about 825 T a bit against P4's 988. It is still behind P4 (8%, 21/24, 24), and P4 could use the
   same code too. Reed-Solomon on a Z80 was judged not feasible, so follow-up 2 tries cheaper repairs.

So the markers do what was hoped for single misreads, but on their own they lose more to missed
markers than the length check wins back. The one place NRZ keeps winning is random jitter, where the
length check makes it clearly better than P4.

## Follow-up 2: markers placed by time, and a repair search

Reed-Solomon on a Z80 was judged not feasible, so this follow-up tries two cheaper ways to win back
what follow-up 1 lost. Both are in `read_nrzm` and `repair`.

- **Markers placed by time** (`+ markers by time`). The reader knows when a marker is due. If none has
  turned up 2 cells after the group and its marker should have ended, it places the marker by time.
  The group ends at the edge nearest its length and the marker at the edge nearest its own end. The
  gaps after that go to the next group, and the group becomes a suspect. A missed marker no longer
  costs the next group.
- **A repair search** (`+ repair search`). A suspect is a group the reader knows is doubtful: its
  cells did not add up, a gap was over 4 cells, a code word was invalid, the length fix moved a gap, or
  its marker was placed by time. When the chunk's CRC fails, the loader tries likely readings of each
  suspect:
  - as read;
  - one gap rounded the other way, the one nearest the boundary first;
  - three gaps merged around one under 0.8 cell (an extra edge pair, hiss across a sagging run);
  - one gap split into three (a short pulse that never crossed the threshold);
  - two of these, when one is not enough.

  It keeps only readings that make a whole group of valid 4B5B code words, at most 8 a group. It tries
  the combinations likeliest first, at most 64 CRC checks a chunk, and keeps the first frame whose CRC
  passes. The sweep checks every repaired frame against the tape and counts a wrong one as lost.

### Results

2 KB blocks with 8+1 parity, `(n)` after a second pass:

| fault | P4 570 | 4B5B, no markers | J K /4 B, by time | J K /4 B, + repair | J K /8 B, by time | J K /8 B, + repair |
|---|---|---|---|---|---|---|
| tape for 2 KB, s | 6.91 | 5.39 | 6.34 | 6.34 | 5.86 | 5.86 |
| raw T a bit | 988 | 713 | 890 | 890 | 800 | 800 |
| worn deck | 24/24 | 23/24 (24) | 24/24 | 24/24 | 24/24 | 24/24 |
| **bad deck** | **21/24 (24)** | **3/24 (16)** | **9/24 (22)** | **16/24 (23)** | **6/24 (17)** | **14/24 (23)** |
| chunks lost, bad deck | 8% | 33% | 20% | 12% | 23% | 17% |
| treble cut 1.5 kHz | 6/6 | 0/6 | 6/6 | 6/6 | 4/6 (5) | 6/6 |
| jitter 15 us rms | 1/6 (6) | 0/6 (3) | 5/6 (6) | 6/6 | 6/6 | 6/6 |
| jitter 20 us rms | 0/6 | 0/6 | 0/6 | 1/6 (3) | 0/6 | 0/6 (4) |
| dropouts 10/s | 5/6 (6) | 4/6 (6) | 4/6 (6) | 4/6 (6) | 3/6 (6) | 5/6 (6) |
| comparator offset 0.9 | 6/6 | 0/6 | 0/6 | 0/6 | 0/6 | 0/6 |

All of these load every block at the remaining fault points (speed ±30%, wow 8%, jitter 10 us, a 2 kHz
treble cut, azimuth 250 us, offset 0.5, hum 0.3, AC coupling at 300 and 800 Hz, hiss 14 dB) and on the
good deck.

The repair search fixed 74 chunks with J K every 4 bytes and 99 every 8 bytes, over all the sweep's
tapes, and let no wrong frame through. With the 5-cell marker it fixed 158 and let one wrong frame
through. A search spends up to 64 checks against a 16-bit CRC, so a wrong pass is about 1 in 1,000 per
failed search: rare, but real.

What is left, from a one-off check on 12 bad-deck tapes with J K every 8 bytes (108 chunks; the
script is not kept): 89 chunks read right, 8 were repaired, 5 had a wrong group that looked fine to
the reader, 3 needed a repair outside the candidates, and 6 were lost before reading (pilot missed or a
false sync). Giving the search the three most doubtful-looking groups as well rescued none of the 5.

### What it shows

1. **Placing markers by time is the bigger win, and the cheaper one.** It takes chunk loss on the bad
   deck from 41% to 20% (J K every 4 bytes) and from 38% to 23% (every 8). On a Z80 it is a running
   sum of time and a comparison.
2. **The repair search adds 6 to 8 points.** With both, J K every 4 bytes loses 12% of chunks on the
   bad deck and loads 23/24 after a second pass. Every 8 bytes loses 17%, also 23/24.
3. **That is close to P4, not past it.** P4 loses 8% and loads 24/24 after a second pass. A 2 KB
   block takes 8% less tape than P4 with J K every 4 bytes (6.34 s against 6.91 s), and 15% less every
   8 bytes (5.86 s).
   On the worn deck all of them load everything. Against jitter NRZ is now clearly ahead (15 us:
   6/6 against 1/6).
4. **What it does not fix.** A comparator offset of 0.9 still fails every NRZ variant (0/6) where P4
   loads 6/6: a threshold that high cuts into long runs as they sag. 20 us of jitter still fails
   everything (at best 1/6).
5. **The Z80 cost is in the repair.** The loader must keep the gap counts of suspect groups, about 50
   bytes each, generate candidates, and run up to 64 CRC checks. A table-driven CRC-16 over 258 bytes is
   roughly 15,000 T on a Z80 (an estimate, not measured), so 64 checks are about 1 million T, 0.3 s.
   That is far more than the spare time in a chunk's pilot (section 6), so repairs would wait until the
   block ends, with the suspects stored. None of it has been written.

With markers placed by time and a repair search, 4B5B comes within a few points of P4 on the worst
deck on 8 to 15% less tape, at the price of a much more complex loader and with the offset weakness left. On
decks the model calls worn or better, the extra speed costs nothing in reliability. Whether that
trade is worth it still depends on what real decks suffer from.

## Follow-up 3: a minimal Z80 saver and loader

`nrz/nrz.asm` is the simplest 4B5B NRZI saver and loader that works: one block, read in one pass,
checked by a CRC-16. It has no markers, repair, parity or chunks. It uses a cell of 1000 T by default
(400 to 1600 assemble), and the loader keeps a bias for each level, measured on the pilot.
`nrz/make_demo.py` builds a tape: a BASIC loader and the code in the ROM format, then a screen in NRZ.
The demo shows the screen, and then S saves it and L loads one. `nrz/make_show.py` builds the P4
demo's tape in NRZ. The REM line of its BASIC loader holds only the loader and a boot, 894 bytes (677
packed). They load three NRZ blocks: the demo's code (914 bytes), the screen and the 14 KB block, in
81.7 s of tape. A block that fails to load ends in report R Tape loading error, as LOAD does. See
`nrz/README.md`.

### How it reads

- **Time.** The loader samples EAR in a 40 T loop that counts passes in B, like `p4fast.asm`. Every path
  from an edge back into a loop is padded to 40k + 8 T and starts the loop with B = k. B therefore counts
  from the edge, whatever the path did in between: deciding a half, shifting its bits, finishing a
  code word, storing a byte, switching to the CRC. `tests/test_nrz.py` checks this at every edge. On an
  ideal tape, the time between two edges the loader sees is 40 B + 8 at every edge, at cells of 400,
  600, 1000 and 1600 T.
- **Deciding a half costs the same on every path.** A 256-byte table maps B to the entry of a chain of
  bit steps: 3 zeros then a one for a 4-cell half, down to the one alone. The loader jumps into the chain
  with `JP (HL)` in 26 T. There is one table for each level. Each is built from the pilot's thresholds at
  1.5, 2.5, 3.5 and 4.5 cells, shifted by that level's bias. This makes the bias free at run time.
- **Each bit step is 40 T.** A step shifts the bit into D behind a marker 1. When the marker reaches bit
  5, a call looks the code word up in a 32-entry table, and every byte is stored. Each of those paths
  is a multiple of 40 T and adds its passes to B. The longest path, a 4-cell half that finishes a
  byte, takes 0.69 cell before the loader samples again; the switch to the CRC, once a block, takes
  0.77 cell.
- **The saver** emits each cell in exactly 1000 T. It keeps the 10 code bits of the current byte in DE,
  and two 256-byte tables built at the start give them for the next byte.

About 1.2 KB of code with its aligned page, and 1 KB of tables at `NRZ_WORK`.

### Results

The saver's edges match `tools/nrztape.py` to the T-state. The demo tape and the show tape load through
the 48K ROM on the Z80 core: clean on a 48K, and through the worn deck without dropouts on a 128K. The
show tape stops with report R when 2 ms of its 14 KB block go missing, and with report D for SPACE
before the code's pilot. A 2 KB block,
saved by the Z80 saver and loaded by the Z80 loader through `sim/channel.py`, over 24 seeds:

| cell | tape for 2 KB, s | good | worn | worn, no dropouts | bad | bad, no dropouts |
|---|---|---|---|---|---|---|
| 1000 | 7.0 | 24/24 | 15/24 | 24/24 | 0/24 | 0/24 |
| 800 | 5.6 | 24/24 | 19/24 | 24/24 | 0/24 | 0/24 |

- **The Z80 loader reads as well as the model.** On 12 worn-deck tapes at cell 1000, the model reader
  of this experiment (`find_pilot` and `read_nrz`, run on the same edges) fails the same 6 tapes as the
  Z80 loader.
- **Every failure on the worn deck is a dropout.** With dropouts off, the worn deck loads everything. A
  block of several seconds, read in one pass with nothing to resynchronise on, meets a dropout about
  every 3 s on that deck and is lost. P4 survives them with chunks, parity and a second pass, and the
  repair work above is for the same problem. A shorter block, or the narrower cell (less tape), loses
  fewer.
- **The bad deck fails with or without dropouts,** as the measurements above predict for 4B5B without
  markers and repair (1/24 for c = 798).
- **The bias for each level does not matter at this cell on the worn deck.** It loads the same tapes
  with and without it: the 500 T margin covers a 55 T offset. It costs nothing at run time, so it stays.
- **Speed.** A 2 KB block takes 7.0 s with its pilot at cell 1000 and 5.6 s at cell 800. The ROM format
  takes about 12 s, and P4 6.9 s with parity.

So the simplest NRZ loader is easy to write on the Z80. Fixed-time paths and a class table give it all
the time it needs at a cell of 1000 T. It loads anything a good deck plays, but not a block with a
dropout in it. Getting past dropouts takes the same machinery P4 already has, and the narrow cells
where NRZ would beat P4 on speed leave much less time after each edge.

## Reproducing

```sh
python3 sim/linecode.py --json build/linecode/results.json   # about 3 minutes on 10 cores
python3 sim/linecode.py --residue
python3 sim/linecode.py --groups                               # the marker groups on the bad deck
python3 tests/test_nrz.py --seeds 24                           # the Z80 saver and loader, about 1 minute
python3 nrz/make_demo.py                                       # build/nrz/nrzdemo.tzx
```

## Full results

Each cell: right loads first pass, (after a second pass), and the share of chunks lost on the first
pass.

### P4 570

| fault | untracked | tracked |
|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 0/6, 57% | 6/6, 0% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 4/6 (6), 9% | 1/6 (6), 24% |
| jitter_us=20 | 0/6, 98% | 0/6, 100% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 6/6, 0% | 6/6, 0% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 6/6, 0% | 6/6, 0% |
| hum=0.3 | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 2% | 6/6, 2% |
| dropouts_per_s=10 | 5/6 (6), 7% | 5/6 (6), 7% |
| deck=good | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 1% | 24/24, 1% |
| deck=bad | 21/24 (24), 8% | 21/24 (24), 8% |

### 4B5B NRZI c570

| fault | pilot cell | + bias by level | + tracked bias |
|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 0/6 (2), 37% | 0/6 (2), 33% | 6/6, 2% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 2/6 (4), 30% | 1/6 (5), 35% | 0/6 (3), 48% |
| jitter_us=20 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 0/6, 100% | 0/6, 100% | 0/6, 69% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 6% | 6/6, 6% | 6/6, 6% |
| dropouts_per_s=10 | 4/6 (6), 15% | 4/6 (6), 15% | 4/6 (6), 15% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 22/24 (24), 3% | 23/24 (24), 1% | 23/24 (24), 1% |
| deck=bad | 0/24, 100% | 2/24 (8), 37% | 3/24 (16), 33% |

### 4B5B NRZI c798

| fault | pilot cell | + bias by level | + tracked bias |
|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 0/6, 56% | 0/6, 57% | 0/6 (6), 22% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 6/6, 2% | 6/6, 0% | 6/6, 2% |
| jitter_us=20 | 3/6 (5), 19% | 4/6 (6), 15% | 2/6 (5), 24% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| snr_db=14 | 4/6 (6), 9% | 4/6 (6), 9% | 4/6 (6), 9% |
| dropouts_per_s=10 | 2/6 (5), 20% | 2/6 (5), 20% | 2/6 (5), 20% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 4% | 24/24, 4% | 24/24, 3% |
| deck=bad | 0/24, 100% | 0/24 (5), 55% | 1/24 (5), 55% |

### 8b10b NRZ c570

| fault | pilot cell | + bias by level | + tracked bias |
|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 0/6 (2), 37% | 0/6 (2), 35% | 6/6, 4% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 3/6 (5), 26% | 2/6 (4), 28% | 1/6 (4), 39% |
| jitter_us=20 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 0/6, 91% | 5/6 (6), 9% | 6/6, 6% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 80% | 3/6 (5), 20% | 3/6 (5), 20% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 4/6, 17% | 4/6, 17% | 4/6, 17% |
| snr_db=14 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| dropouts_per_s=10 | 5/6 (6), 4% | 5/6 (6), 4% | 5/6 (6), 4% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=bad | 0/24, 100% | 10/24 (22), 21% | 9/24 (20), 23% |

### 8b10b NRZ c798

| fault | pilot cell | + bias by level | + tracked bias |
|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 0/6, 56% | 0/6, 56% | 6/6, 7% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 6/6, 2% | 6/6, 2% | 6/6, 0% |
| jitter_us=20 | 3/6 (6), 19% | 3/6 (6), 22% | 2/6 (6), 22% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| snr_db=14 | 6/6, 2% | 6/6, 2% | 6/6, 2% |
| dropouts_per_s=10 | 6/6, 2% | 6/6, 2% | 6/6, 2% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 2% | 24/24, 2% | 24/24, 2% |
| deck=bad | 0/24, 93% | 1/24 (10), 40% | 2/24 (11), 40% |

### 4B5B, 5-cell marker /4 bytes, c570

| fault | markers resync | + group clock, length fix | + tracked bias | + erasure code, 2 groups (oracle) | + markers by time | + repair search |
|---|---|---|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 1/6 (5), 31% | 6/6, 4% | 6/6, 7% | 6/6, 2% | 6/6, 7% | 6/6, 0% |
| jitter_us=20 | 0/6, 100% | 0/6, 74% | 0/6, 85% | 0/6, 63% | 0/6, 85% | 0/6 (4), 44% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 0/6, 100% | 0/6, 100% | 0/6, 93% | 0/6, 70% | 0/6, 93% | 0/6, 61% |
| azimuth_us=250 | 4/6 (5), 9% | 4/6 (5), 9% | 4/6 (5), 9% | 6/6, 4% | 4/6 (5), 9% | 6/6, 4% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| snr_db=14 | 5/6 (6), 7% | 5/6 (6), 7% | 5/6 (6), 7% | 6/6, 2% | 5/6 (6), 7% | 6/6, 2% |
| dropouts_per_s=10 | 1/6 (5), 22% | 1/6 (5), 20% | 1/6 (5), 20% | 6/6, 6% | 1/6 (5), 20% | 3/6 (6), 15% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 22/24 (24), 5% | 23/24 (24), 4% | 23/24 (24), 4% | 24/24, 0% | 24/24, 2% | 24/24, 1% |
| deck=bad | 0/24, 100% | 0/24, 96% | 0/24, 96% | 0/24, 82% | 0/24, 96% | 0/24, 84% |

### 4B5B, J K marker /4 bytes, c570

| fault | markers resync | + group clock, length fix | + tracked bias | + erasure code, 2 groups (oracle) | + markers by time | + repair search |
|---|---|---|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=10 | 6/6, 2% | 6/6, 2% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 0/6 (4), 39% | 6/6, 2% | 5/6 (6), 4% | 5/6 (6), 4% | 5/6 (6), 4% | 6/6, 2% |
| jitter_us=20 | 0/6, 100% | 0/6, 72% | 0/6, 70% | 0/6, 50% | 0/6, 69% | 1/6 (3), 43% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 0/6 (2), 43% | 3/6 (4), 17% | 6/6, 4% | 6/6, 2% | 6/6, 4% | 6/6, 2% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| dropouts_per_s=10 | 4/6 (6), 11% | 4/6 (6), 11% | 4/6 (6), 11% | 5/6 (6), 4% | 4/6 (6), 11% | 4/6 (6), 11% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 3% | 24/24, 3% | 24/24, 3% | 24/24, 2% | 24/24, 3% | 24/24, 1% |
| deck=bad | 0/24, 56% | 2/24 (11), 43% | 3/24 (11), 41% | 14/24 (23), 15% | 9/24 (22), 20% | 16/24 (23), 12% |

### 4B5B, J K marker /8 bytes, c570

| fault | markers resync | + group clock, length fix | + tracked bias | + erasure code, 2 groups (oracle) | + markers by time | + repair search |
|---|---|---|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=15 | 2/6 (5), 26% | 6/6, 4% | 6/6, 4% | 6/6, 0% | 6/6, 4% | 6/6, 0% |
| jitter_us=20 | 0/6, 100% | 0/6, 78% | 0/6, 80% | 0/6 (2), 44% | 0/6, 80% | 0/6 (4), 43% |
| lowpass_hz=2000 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| lowpass_hz=1500 | 0/6, 54% | 2/6 (4), 39% | 4/6 (5), 13% | 6/6, 2% | 4/6 (5), 13% | 6/6, 2% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.5 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% | 0/6, 100% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=300 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 4% | 6/6, 4% | 6/6, 4% | 6/6, 2% | 6/6, 4% | 6/6, 2% |
| dropouts_per_s=10 | 3/6 (6), 13% | 3/6 (6), 13% | 3/6 (6), 13% | 5/6 (6), 6% | 3/6 (6), 13% | 5/6 (6), 7% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 0% | 24/24, 1% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=bad | 0/24 (5), 50% | 1/24 (12), 40% | 1/24 (11), 38% | 13/24 (24), 14% | 6/24 (17), 23% | 14/24 (23), 17% |

Repair search: chunks it repaired, how many of those the CRC let through wrong (counted as lost above), and the most CRC checks one chunk took:

| format | reader | repaired | wrong | most checks |
|---|---|---|---|---|
| 4B5B, 5-cell marker /4 bytes, c570 | + repair search | 158 | 1 | 64 |
| 4B5B, J K marker /4 bytes, c570 | + repair search | 74 | 0 | 64 |
| 4B5B, J K marker /8 bytes, c570 | + repair search | 99 | 0 | 64 |

