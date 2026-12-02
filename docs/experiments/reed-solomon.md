# Experiment: Reed-Solomon check bytes in every P4 chunk

Status: model and a working Z80 decoder, 1 December 2026. Branch `experiment/reed-solomon`. Not in
the loader, and it would change the format.

## The question

format.md section 4.8 dropped Reed-Solomon inside a chunk for two reasons: "over 1 KB of code with
tables, 0.2 to 1 s a codeword on a Z80", and "cannot follow a bit slip, the only error this channel
makes". Neither was measured. Since then the repair experiment ([p4-repair-sync.md](p4-repair-sync.md))
found that a misread P4 symbol is a substitution: every symbol is one full period, so a wrong reading
does not move the rest of the chunk. That is the error a Reed-Solomon code corrects. This experiment
measures both claims.

## Method

**The code.** Each 261-byte frame (id, index, complement, 256 data bytes, CRC) is split into two
interleaved codewords (even and odd bytes, 131 and 130 bytes), because a GF(256) codeword holds at
most 255. Each codeword gets 2t check bytes of a shortened RS code (field `$11D`, roots `alpha^0` to
`alpha^(2t-1)`). The check bytes follow the CRC on tape. The CRC stays. It decides whether to decode
at all, and it is the guard against a wrong correction. `sim/rs.py` is the Python codec.

**The model.** `sim/rsmodel.py` writes 2 KB blocks with 8+1 parity, with t = 2, 4 and 8 (8, 16 and 32
check bytes per chunk). It plays them through `sim/channel.py` and reads them with the model loader
of `sim/p4model.py` (flywheel on), which matched the Z80 loader row for row in the repair experiment.
The single faults use 6 tapes each and the reference decks 24, each with a second pass. Readers:

- **plain**: the loader without repair;
- **repair**: `P4_REPAIR` as built (CRC-aided repair, Z80 rule);
- **rs**: RS, errors only;
- **rs+er**: RS with erasures. Each codeword is retried with its 2, 4, .., 2t least certain bytes
  erased, by the certainty a Z80 notes (a symbol within 57 T of a threshold).

Every mended chunk is compared with the tape, and a wrong one counts as lost.

**The Z80 decoder.** `sim/rsdec.asm` is a general errors-and-erasures decoder for any n up to 255 and
2t from 2 to 16. It computes syndromes by Horner's rule, runs Berlekamp-Massey from the erasure locator
G(x), divides the errata locator by G(x) so that the Chien search looks only for the unknown errors,
and finds every value by Forney. `sim/test_rsdec.py` runs it on the T-state-exact core against
`sim/rs.py`.

## Results: the Z80 decoder

Two builds, chosen by `RS_TABLES`:

- **compact** (`RS_TABLES = 0`): 974 bytes of code and the EXP and LOG tables (512 bytes), built at
  run time in 16,000 T. Every multiplication goes through the logs.
- **fast** (`RS_TABLES = 7` for t = 4): 1,239 bytes of code, the same 512 bytes and seven more
  256-byte tables of `x * alpha^j`, 2,304 bytes of tables in all, built in 106,000 T. Syndrome j runs
  through table j at 22 T a byte (86 T with logs), and a Chien search for up to 4 errors keeps its
  terms as values in four registers, stepping each through a table.

Both use a 241-byte work page. In 600 random cases (n from 2t+2 to 255, 2t of 4, 8 and 16, up to one
erratum past capacity) every build corrected every word within `2e + f <= 2t` and agreed with the
reference on every success and failure. Past capacity it returned a wrong codeword 19 times, as the
reference does: any bounded-distance decoder can, and that is what the CRC is for.

T-states for one P4 codeword (131 + 2t bytes), the worst of 5 tries:

| build | 2t | clean (syndromes only) | 1 error | t/2 errors | t errors | 2t erasures |
|---|---|---|---|---|---|---|
| first version | 8 | 96,300 | 145,000 | 162,400 | 202,300 | 240,400 |
| compact | 4 | 38,700 | 63,400 | 72,900 | 90,000 | 50,700 |
| compact | 8 | 87,900 | 125,400 | 147,700 | 182,500 | 124,300 |
| compact | 16 | 194,600 | 244,900 | 310,200 | 406,800 | 322,800 |
| fast, 7 tables | 4 | 14,500 | 33,900 | 34,100 | 38,800 | 26,500 |
| fast, 7 tables | 8 | **29,300** | **55,200** | 63,200 | **80,300** | 65,600 |
| fast, 15 tables | 16 | 61,500 | 99,100 | 137,900 | 274,000 | 189,700 |

A chunk is two codewords, and a chunk that fails its CRC has an error in at least one. At t = 4 the
fast build decodes it in 84,000 to 161,000 T, **24 to 46 ms**; the compact build in 61 to 104 ms. The
first version took 70 to 115 ms. The earlier estimate of 0.2 to 1 s a codeword was for RS(255,223),
t = 16, and is the right order for a plain decoder of that code; the compact build takes 0.06 to 0.12
s for a 147-byte codeword at 2t = 16. P4 needs a much smaller code.

Where the fast build's time goes, for 4 errors in a t = 4 codeword (80,300 T): syndromes 30,000,
Berlekamp-Massey 19,000, the Chien search 13,000, the evaluator 7,000, Forney 6,000. The syndromes
are close to the floor of this method. What made the rest faster:

- **Chien over the unknown errors only.** Berlekamp-Massey started from G(x) gives L(x) = G(x) s(x).
  Dividing by G(x) leaves s(x), of degree at most t, so the search has at most 4 terms at t = 4
  whatever the erasures, and none at all when there are only erasures. That halved the time with 8
  erasures, in both builds.
- **Degree bounds in Berlekamp-Massey.** The locator after step r has degree at most
  max(L, r + 1 + f - L), so each step works out only that many coefficients instead of 2t + 1, and
  the discrepancy sums only L + 1 terms.
- **Inline multiplications** where one factor's log is known for a whole loop.

Even the fast build cannot decode in the next chunk's pilot (at most about 22,000 T are left there
after a bad chunk), so a loader would decode at the end of the block, as `P4_REPAIR` does.

## Results: the model

2 KB blocks with 8+1 parity: right loads, `(n)` after a second pass, and the share of chunks lost on
the first pass.

| fault | plain | repair | RS t=2, rs | RS t=2, rs+er | RS t=4, rs | RS t=4, rs+er | RS t=8, rs |
|---|---|---|---|---|---|---|---|
| jitter 12.5 us | 6/6, 1.9% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| jitter 15 us | 1/6 (6), 24% | 6/6, 1.9% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| **jitter 17.5 us** | 0/6, 85% | 0/6 (2), 39% | 4/6 (6), 13% | 6/6, 3.7% | **6/6, 0%** | 6/6, 0% | 6/6, 0% |
| **jitter 20 us** | 0/6, 100% | 0/6, 98% | 0/6, 89% | 0/6, 83% | 0/6 (6), 30% | 1/6 (6), 22% | **6/6, 0%** |
| hiss 14 dB | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 1.9% |
| hiss 12 dB | 0/6, 56% | 0/6 (1), 54% | 0/6 (2), 57% | 0/6 (2), 57% | 0/6 (1), 65% | 0/6 (1), 65% | 0/6, 48% |
| dropouts 10/s | 5/6 (6), 7.4% | 5/6 (6), 7.4% | 6/6, 3.7% | 6/6, 3.7% | 6/6, 3.7% | 6/6, 3.7% | 6/6, 1.9% |
| treble cut 1.5 kHz | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% | 6/6, 0% |
| worn deck | 24/24, 0.5% | 24/24, 0% | 24/24, 1.9% | 24/24, 1.9% | 24/24, 1.4% | 24/24, 1.4% | 24/24, 0.5% |
| bad deck | 21/24 (24), 6.9% | 22/24 (24), 6.5% | 22/24 (24), 6.9% | 22/24 (24), 6.9% | 20/24 (24), 8.3% | 20/24 (24), 8.3% | 18/24 (24), 10.2% |

Tape time of the 2 KB block with 8+1 parity: 6.91 s now, 7.07 s at t = 2 (+2.3%), 7.24 s at t = 4
(+4.8%), 7.56 s at t = 8 (+9.4%). t = 8 with erasures gave the same as t = 8 without them.

**Without parity** RS does not replace 8+1. On the bad deck it loads 10 to 12 of 24 on the first pass,
against 13 of 24 for the loader as it is.

**Why the bad deck does not improve.** A second script went through 96 bad-deck tapes (864 chunks a
format, one pass) and sorted every lost chunk by the best frame read for it:

| | lost | slip | no frame | substitutions left |
|---|---|---|---|---|
| now (no repair) | 84 (9.7%) | 38 | 19 | 27 |
| RS t=2 | 62 (7.2%) | 42 | 20 | 0 |
| RS t=4 | 68 (7.9%) | 33 | 34 | 1 |
| RS t=8 | 75 (8.7%) | 36 | 36 | 3 |

RS mends every chunk damaged only by substitutions on that deck, about a third of the losses. The rest
are slips (an edge lost or added, mostly in a dropout) and chunks with no frame at all. Those are what
the old note described, and only parity across chunks or a second pass brings them back. "No frame"
grows with the check bytes (19 to 34). The likely cause is that a frame read from a bad sync runs
further into the next chunk's pilot before it ends, so the next chunk loses its lock. A loader that
stops a frame on a run of pilot-length periods would avoid it. That was not tried.

**Wrong data.** No reader let a wrong chunk through. RS without erasures rejected every word it could
not correct by itself: the CRC never had to catch it (0 cases at t = 4 and t = 8, 13 at t = 2). With
erasures the decoder tries more often and is fooled more: the CRC caught 98 wrong corrections at
t = 2 and 26 at t = 4. Each of those had a 1 in 65,536 chance of passing.

## What it shows

1. **Both reasons in section 4.8 were wrong for P4.** Most damage is substitutions: about 75% of
   damaged frames over the sweep, about 40% on the bad deck. A decoder for the code P4 would use is
   974 bytes and 61 to 104 ms a damaged chunk, or 24 to 46 ms with 1.8 KB more tables, not "over 1 KB"
   and "0.2 to 1 s a codeword".
2. **RS is the jitter remedy that format.md section 6 is missing.** t = 4 (16 bytes a chunk, +4.8% of
   tape) loads every block at 17.5 us, where repair loads none on the first pass. t = 8 (+9.4%) loads
   every block at 20 us, where every P4 profile fails today and the ROM loads. Section 6 names a wider
   step (D = 684) as the remedy, at 9% of speed.
3. **It does not help the bad deck,** where two-thirds of the losses are slips and missing frames. 8+1
   parity stays.
4. **Errors only is the better choice.** Erasures need the symbol noting of `P4_REPAIR` in the timed
   part. They gain one step only at t = 2, and they multiply the wrong corrections the CRC has to catch.
   Errors-only RS needs nothing in the timed part.
5. **RS with the CRC is safer than CRC-aided repair.** Repair spends up to 64 CRC checks on a failed
   chunk and is fooled about once in 1,000 failed searches (p4-repair-sync.md point 4). An RS decoder
   that fails says so, and a wrong correction must also pass the CRC.

## What it would cost

Measured: the decoder above. Estimated, nothing written:

- **Format.** A frame of 261 + 4t bytes, so a new format version, flagged so that a loader knows to
  expect the check bytes. An old loader would meet the check bytes where it expects the gap before a
  pilot. It ignores halves that do not look like pilot, so it probably still loads, but that is untested.
- **Loader.** The frame loop reads 4t more bytes into a buffer. A chunk whose CRC fails keeps its
  check bytes (16 at t = 4) in a slot. At the end of the block, before parity, each kept chunk is
  gathered into two codewords, decoded and checked against its CRC again. A chunk with a damaged
  header has no known place; it would need a 277-byte holding buffer, or be left to parity. Perhaps
  1.2 KB of code with the compact decoder, plus 512 bytes of tables and a few hundred bytes of
  slots (1.5 KB and 2.3 KB of tables with the fast one). That is about what `P4_REPAIR` costs (1,243
  bytes more code, 2,944 more work area), and the timed part is not touched.
- **Waiting.** 24 to 46 ms a damaged chunk at the end of the block with the fast build, 61 to 104 ms
  with the compact one. Negligible on the worn deck. At 17.5 us of jitter, where about 85% of chunks
  fail their CRC, a 32 KB block would take about 4 s more with the fast build (about 10 s compact),
  instead of failing.
- **Saver.** Encoding is a shift register with 2t multiplications a byte: roughly 70,000 T a codeword
  with log tables, about 40 ms of held level after each chunk at t = 4. `tools/p4tape.py` would
  encode in Python.

## Recommendation

Feasible, and worth it if jitter turns out to matter on real decks. The strongest form is errors-only
RS at t = 4, two codewords a chunk, kept alongside 8+1 parity. It has the largest jitter gain for its
tape and nothing in the timed part. It is a format change, so it should wait for the real-cassette
tests in the README's next step: if real decks show jitter of 10 us or more, this is the remedy; if
they show dropouts, parity already covers them. Section 4.8 of format.md now points here.

## Reproducing

```sh
python3 sim/rs.py              # codec self-test, 1 s
python3 sim/test_rsdec.py      # three decoder builds against sim/rs.py, with timings, about 8 s
python3 sim/rsmodel.py         # the model sweep, about 4 minutes on 10 cores
```
