# Experiment: CRC-aided repair and a sturdier sync for P4

Status: model, then built into the Z80 loader as `P4_REPAIR` (1 December 2026). Branch
`experiment/p4-repair-sync`. Model: `sim/p4model.py`. Loader: `src/`, option `P4_REPAIR`.

## Where this comes from

A Reddit discussion of P4 led to an experiment with NRZ line codes (branch `experiment/nrz-4b5b`,
`docs/experiments/nrz-line-codes.md` there). Looking for ideas from other communication standards
turned up two that apply to P4 itself, with no change to its format:

1. **CRC-aided repair**, from Chase decoding and the CRC-aided list decoding of 5G NR. A misread P4
   symbol is a substitution: every symbol is one full period, so a wrong reading does not shift the
   rest of the chunk. When a chunk's CRC fails, the loader can try the least certain symbols at the
   value across their nearest threshold, and let the CRC pick.
2. **A sturdier sync**, from MPEG-TS and telemetry receivers, which confirm a sync and keep their
   timing when it turns out false (a "flywheel"). If the symbols right after a sync are as long as
   pilot, the sync was a hiss glitch inside the pilot. The loader goes back to looking for the sync
   with its calibration in hand, instead of reading a garbage chunk and locking again from scratch.

A first look on the NRZ branch also suggested that P4 often misses its sync on the bad deck. That came
from comparing sync times with expected chunk starts, which wow moves by thousands of T over a block.
Judged by the frames themselves it does not happen: of 216 frames read on 24 bad-deck tapes, 199 were
right, 12 had a good header and a bad CRC, 3 lost the signal inside the frame, and 2 followed a false
sync in the pilot (a one-off check, not kept in the script). A "realign" fix written for missed syncs
never fired and was dropped. A sync of 855 T halves instead of 570, meant to suffer less from sag after
the pilot, was tested (a format change) and did not help. A sync of 1140 T halves was worse: on the bad
deck each half moves by about ±165 T, which brings 1140 to the loader's 1425 T limit for a short half.

## Method

`sim/p4model.py` is a Python model of the library loader. It samples with a 38 T loop, debounces for
0.42 of the shortest half, locks on 16 pilot halves, calibrates on 64, syncs on two short halves and
times each symbol as a full period with wow tracking, as `p4fast.asm` does. It plays 2 KB blocks with
8+1 parity through `sim/channel.py`: the reference decks (24 tapes each) and single faults (6 tapes
each), with a second pass for blocks that fail.

**The model matches the Z80 loader.** Its "as now" column gives the same result as `sim/sweep.py`
(format.md section 5.9) on every row both run: speed ±30% 6/6, wow 8% 6/6, jitter 10 us 6/6 and 20 us
0/6, a 1.5 kHz treble cut 6/6, azimuth 250 us 6/6, offset 0.9 6/6, hiss 14 dB 6/6, dropouts 10/s 5/6
(6), good deck 24/24, worn 24/24, bad 21/24 (24).

The readers:

- **as now**: the library loader's behaviour.
- **+ repair (top 12)**: when the CRC fails, take the 12 symbols nearest a threshold and try them across
  it, singly and in pairs, likeliest (smallest total distance) first, at most 64 CRC checks.
- **+ repair (Z80 rule)**: the same, but the symbols are what a Z80 can note cheaply while loading: the
  first 16 that came within 57 T of a threshold (about one and a half passes of the 38 T loop), sorted
  afterwards. Keeping a sorted "12 nearest" list during loading would not fit the time between edges.
  57 T was chosen from 57, 76 and 114: at 114 the 16 places fill up too early.
- **+ flywheel**: if one of the 4 symbols of the first byte after a sync is pilot-length (a period of
  two pilot halves lies 0.875 of a pilot half past the top threshold; no real symbol lies more than
  0.125 from one), look for the sync again with the same calibration, from the end of that symbol,
  where a real loader would notice. (A first version went back to just after the false sync, which a
  loader reading the tape as it plays cannot do.)
- **+ Z80 repair + flywheel**: both.

The sweep compares every repaired chunk with the tape and counts a wrong one as lost.

## Results

2 KB blocks with 8+1 parity: right loads, `(n)` after a second pass, and the share of chunks lost on
the first pass.

| fault | as now | + repair (Z80 rule) | + flywheel | + Z80 repair + flywheel |
|---|---|---|---|---|
| jitter 12.5 us rms | 6/6, 2% | 6/6, 0% | 6/6, 2% | 6/6, 0% |
| **jitter 15 us rms** | **1/6 (6), 24%** | **6/6, 2%** | 1/6 (6), 24% | **6/6, 2%** |
| jitter 17.5 us rms | 0/6, 85% | 0/6 (2), 39% | 0/6, 85% | 0/6 (2), 39% |
| jitter 20 us rms | 0/6, 100% | 0/6, 98% | 0/6, 100% | 0/6, 98% |
| hiss 14 dB | 6/6, 2% | 6/6, 2% | 6/6, 0% | 6/6, 0% |
| hiss 12 dB | 0/6, 65% | 0/6, 63% | 0/6, 56% | 0/6 (1), 54% |
| worn deck | 24/24, 1% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| bad deck | 21/24 (24), 8% | 22/24 (24), 7% | 21/24 (24), 7% | 22/24 (24), 6% |

Every reader loads every block at the other points: speed ±30%, wow 8%, jitter 10 us, a 1.5 kHz treble
cut, azimuth 250 us, offset 0.9, hum 0.3, AC coupling at 800 Hz, dropouts 10/s (5/6, 6 after a second
pass, for all) and the good deck. The top-12 repair does a little better than the Z80 rule at 17.5 us
(35% of chunks lost against 39%) and the same elsewhere. The 855 T sync gives the same picture (full
tables below).

Over all the sweep's tapes the repair fixed 81 chunks (Z80 rule) and 87 (top 12) in profile 570, with
no wrong frame let through. In the 855 T sync runs it fixed 93 (Z80 rule) and let **one wrong frame
through**, and 100 (top 12) with none. The flywheel resynced 38 times.

## What it shows

1. **Repair moves P4's jitter limit up by about 2.5 us.** At 15 us rms P4 now loads every block, where
   it loaded 1 in 6 before. Format.md section 6 puts P4's limit at 10 to 11 us and the 2x two-length
   format's at about 17. At 17.5 us repair more than halves the chunks lost. At 20 us there are too many errors
   per chunk for any repair to find.
2. **It does little on the bad deck,** 8% of chunks lost to 7%. There, most damaged chunks have errors
   outside the symbols nearest a threshold.
3. **The flywheel helps against hiss** (12 dB: 65% of chunks lost to 56%) and a little on the bad deck.
   Both together lose 6% of chunks on the bad deck, against 8%.
4. **A wrong repair can get through, so it needs a guard.** A 16-bit CRC passes a wrong candidate about
   once in 65,536 tries, so a search of up to 64 tries is fooled about once in 1,000 failed searches.
   The sweep ran a few hundred failed searches, most at 17.5 and 20 us of jitter, and one fooled the
   CRC: a chunk of wrong data counted as loaded. Ways to keep that rare:
   - repair only the chunks that the 8+1 parity cannot rebuild;
   - spend fewer checks (16 tries make it about once in 4,000);
   - give up on chunks with many near-threshold symbols, which are the ones where the search fails;
   - let the program check the whole block (its own checksum) when it cares.
5. **No change to the sync.** Sync halves of 855 T do no better than 570, and 1140 T does worse.

## What it would cost on the Z80

None of this is written. Estimates:

- **Flywheel**: after the sync, if the first symbols are far longer than any real one, jump back to the
  sync search and keep the calibration. A few compares and a jump.
- **Noting near-threshold symbols**: two extra compares around the decision, and now and then storing
  a 2-byte position in a 16-entry list. Probably a few tens of T, in time the loader now spends idle
  after a decision (format.md section 2.4 found room for tracking the same way). The timing constants
  would have to be regenerated (`tools/gen_timing.py`).
- **The repair**: CRC-16 is linear, so the change to the CRC from changing one symbol can be computed
  once for each noted position, by running the CRC over the rest of the frame: about 13,000 T each,
  200,000 T for 16. After that each try is two 16-bit XORs. That is more than the spare time in a
  chunk's pilot (format.md section 6), so the repair would run when the block ends, for the chunks
  parity cannot rebuild, with their noted positions kept.

## Recommendation

Worth building into the Z80 loader as options: the repair with the Z80 rule, guarded as in point 4,
and the flywheel. Both leave the format as it is. That is now done; see the next section.

## The Z80 version

Both ideas are in the library loader behind `P4_REPAIR equ 1` (docs/integration.md, "Repair"). Built
without it, the loader works as before; only its pilot-restart counter moved from IY to memory.

### How it fits

- **Noting, in the timed part.** After each symbol's first edge the loader had about 96 T of idle
  debounce. 81 T of it now look up the previous symbol's count in a 256-byte table (`NEARP`, indexed by
  twice the count) and store the code in a per-symbol buffer (`SYMS`, one byte a symbol, through IX;
  the table through IY). Calibration marks the 12 counts within 1.5 counts of the three thresholds,
  with the direction and the distance, and clears them before the next. `tools/gen_timing.py` counts
  the 81 T, and the threshold eye on a clean tape is unchanged (5.5 to 6.5 counts in every profile).
- **The flywheel, in the same place.** One compare against a count two steps past the top threshold.
  In the first byte of a chunk, a symbol that long sends the loader back to the sync search with its
  calibration. Later in a chunk it reads on, because looking for a sync inside data would find a false
  one and run into the next chunk.
- **Remembering, after a bad CRC.** When a chunk with a good header fails its CRC, the loader scans
  `SYMS` for notes (8 codes at a time), keeps up to 16 with the chunk's CRC in one of 16 slots, and
  copies the chunk's bytes to where they belong. This takes about 21,000 T of the next pilot. A chunk
  heard this way also counts as part of the block, so a tape whose every chunk fails its CRC ends
  when it goes quiet instead of waiting for ever.
- **Repairing, at the end.** Before parity rebuilds anything, each remembered chunk that parity can't
  rebuild is tried: the noted symbols at the value across their threshold, singly and in pairs, the
  nearest first, at most 64 checks. The CRC is linear, so no check recomputes it. When the chunk is
  remembered, the loader keeps the CRC read xor the CRC of what was read: the change a repair must
  make. Each candidate's own change is worked out once, as the CRC from zero of its xor followed by
  the bytes to the end of the frame, with a 1 KB table that jumps 16 zero bytes at a time (about
  1,000 T a candidate). Every check is then a 16-bit compare, and a chunk with 16 notes takes about
  25,000 T, where a first version, recomputing the CRC for each check, took up to 1.5 million.
  Notes in the header and the padding are left out; notes in the CRC bytes count as changes to the
  CRC read. The last chunk's padding is zero, so a misread there is folded into the change wanted
  when the chunk is remembered, and needs no candidate.
- **With guided rewinds.** Before it asks for a rewind, the guided loader tries to mend what it
  remembered, in the pilot of the next chunk, and asks again. Each remembered chunk is tried once
  until it is heard again. A first version used the full CRC recompute here and lost the next chunk
  while it worked, which without parity then needed the rewind anyway; at 25,000 T a chunk it fits.

Costs, from `tools/p4build.py`: the timing part grows from 441 to 556 bytes, the rest from 712 to
1,955 (1,269 to 2,582 with guided rewinds), the work area from 1,280 to 4,224 bytes (2,048 to 4,992
guided). Building the jump table takes about 80,000 T at the start of a load. After a good chunk the loader needs about 430 T more
before the next sync search; after a bad one about 21,000 T more (51,000 T after the chunk in all,
against the 73,000 T the pilot allows at nominal speed and 57,000 T at 28% fast).

### Results on the Z80 core

`sim/sweep.py`, 2 KB blocks with 8+1 parity, `(n)` after a second pass:

| fault | ROM | P4 570 | P4 570, repair |
|---|---|---|---|
| jitter 12.5 us | 6/6 | 6/6 | 6/6 |
| **jitter 15 us** | 6/6 | **1/6 (2)** | **6/6** |
| jitter 17.5 us | 6/6 | 0/6 | 0/6 |
| jitter 20 us | 6/6 | 0/6 | 0/6 |
| hiss 12 dB | 0/6 | 0/6 (2) | 0/6 |
| worn deck | 22/24 | 24/24 | 24/24 |
| bad deck | 5/24 (11) | 21/24 (24) | 22/24 (24) |

Every other point (speed ±30%, wow 8%, jitter 10 us, a 1.5 kHz treble cut, azimuth 250 us, offset
0.9, hiss 14 dB, dropouts 10/s, the good deck) gives the same result for both. The P4 570 column matches
format.md section 5.9 on every row both sweeps run.

A separate run of 120 loads with repair on (30 each at 15, 17.5 and 20 us of jitter and on the bad
deck) repaired 138 chunks and returned no block with wrong data. At 15 us it loaded 30 of 30.

`tests/test_loader.py` adds clean loads of the repair build in every profile, with and without
parity and guided rewinds, its threshold eye, a 32 KB guided load with repair (the time between
chunks), and cases on hand-made tapes:
- two misread chunks in a group (repair mends one, parity the other);
- one misread chunk in a group, which is left to parity;
- misreads in the short last chunk, in a CRC byte, and two in one chunk;
- a misread in the last chunk's padding;
- a misread a whole step off, which is not guessed at;
- a false sync 12 pilot halves before the real one;
- guided loads, with and without parity, that mend instead of asking for a rewind;
- the caller's registers kept.

The hand-made misreads in the tests sit 25 T past a threshold, so whether they read wrong depends
on the phase of the loader's 38 T sampling, which moves whenever the time between chunks changes.
Each repair test therefore plays its tape at 8 phases (`PHASES`): every run must load right, and some
run must show the case under test. On such a tape, at 155 T a half, a misread at a given phase
either reads right anyway or is mended (57 of 57 in a sweep of 96); a few cases land outside the
1.5 counts that are noted, which real tape will do too.

## Reproducing

```sh
python3 sim/p4model.py            # the model, about 2 minutes on 10 cores
python3 sim/sweep.py              # the Z80 loader, repair included, about 3 minutes
python3 tests/test_loader.py      # about 8 minutes
```

## Full results

### P4 570

| fault | as now | + repair (top 12) | + repair (Z80 rule) | + flywheel | + Z80 repair + flywheel |
|---|---|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=12.5 | 6/6, 2% | 6/6, 0% | 6/6, 0% | 6/6, 2% | 6/6, 0% |
| jitter_us=15 | 1/6 (6), 24% | 6/6, 2% | 6/6, 2% | 1/6 (6), 24% | 6/6, 2% |
| jitter_us=17.5 | 0/6, 85% | 0/6 (4), 35% | 0/6 (2), 39% | 0/6, 85% | 0/6 (2), 39% |
| jitter_us=20 | 0/6, 100% | 0/6, 98% | 0/6, 98% | 0/6, 100% | 0/6, 98% |
| lowpass_hz=1500 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 2% | 6/6, 2% | 6/6, 2% | 6/6, 0% | 6/6, 0% |
| snr_db=12 | 0/6, 65% | 0/6, 63% | 0/6, 63% | 0/6, 56% | 0/6 (1), 54% |
| dropouts_per_s=10 | 5/6 (6), 7% | 5/6 (6), 7% | 5/6 (6), 7% | 5/6 (6), 7% | 5/6 (6), 7% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 1% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=bad | 21/24 (24), 8% | 22/24 (24), 7% | 22/24 (24), 7% | 21/24 (24), 7% | 22/24 (24), 6% |

### P4 570, sync 855

| fault | as now | + repair (top 12) | + repair (Z80 rule) | + flywheel | + Z80 repair + flywheel |
|---|---|---|---|---|---|
| speed=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| speed=-0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| wow=0.08 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=10 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter_us=12.5 | 6/6, 2% | 6/6, 0% | 6/6, 0% | 6/6, 2% | 6/6, 0% |
| jitter_us=15 | 2/6 (3), 30% | 6/6, 0% | 6/6, 2% | 2/6 (3), 30% | 6/6, 2% |
| jitter_us=17.5 | 0/6, 85% | 0/6 (3), 30% | 0/6 (3), 35% | 0/6, 85% | 0/6 (3), 35% |
| jitter_us=20 | 0/6, 100% | 0/6, 96% | 0/6, 96% | 0/6, 100% | 0/6, 96% |
| lowpass_hz=1500 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| azimuth_us=250 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| offset=0.9 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| hum=0.3 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| highpass_hz=800 | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| snr_db=14 | 6/6, 4% | 6/6, 4% | 6/6, 4% | 6/6, 2% | 6/6, 2% |
| snr_db=12 | 0/6, 61% | 0/6, 61% | 0/6, 61% | 0/6 (1), 52% | 0/6 (1), 52% |
| dropouts_per_s=10 | 5/6 (6), 6% | 5/6 (6), 6% | 5/6 (6), 6% | 5/6 (6), 6% | 5/6 (6), 6% |
| deck=good | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=worn | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% | 24/24, 0% |
| deck=bad | 20/24 (24), 8% | 21/24 (24), 7% | 20/24 (24), 8% | 20/24 (24), 7% | 20/24 (24), 7% |

What each idea did over all tapes (both passes): chunks repaired, of which the CRC let a wrong one through (counted as lost), flywheel resyncs.

| format | reader | repaired | wrong | flywheel |
|---|---|---|---|---|
| P4 570 | as now | 0 | 0 | 0 |
| P4 570 | + repair (top 12) | 87 | 0 | 0 |
| P4 570 | + repair (Z80 rule) | 81 | 0 | 0 |
| P4 570 | + flywheel | 0 | 0 | 38 |
| P4 570 | + Z80 repair + flywheel | 81 | 0 | 38 |
| P4 570, sync 855 | as now | 0 | 0 | 0 |
| P4 570, sync 855 | + repair (top 12) | 100 | 0 | 0 |
| P4 570, sync 855 | + repair (Z80 rule) | 93 | 1 | 0 |
| P4 570, sync 855 | + flywheel | 0 | 0 | 41 |
| P4 570, sync 855 | + Z80 repair + flywheel | 93 | 1 | 41 |
