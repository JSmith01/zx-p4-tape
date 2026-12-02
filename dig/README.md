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
| `digrun.py` | assembles the loader and runs it on the Z80 core (`sim/z80.py`) |
| `eye.py` | the margin at every decision of a load, from the core's own sample times |
| `sweep.py` | the margin swept over the player model's parameters |
| `../sim/digital.py` | the player model: band-limited render, DAC, AC coupling, input low-pass, comparator |
| `../tests/test_dig.py` | the tests |

```sh
python3 dig/gen_loader.py --profile A5 -o build/dig/digload.asm   # the loader for another profile
python3 dig/digtape.py out.wav --rate 48000 --dig data.bin         # the default, A1
python3 tests/test_dig.py                                           # a few seconds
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

It turns interrupts off and back on, keeps IY, HL' and SP, and uses everything else. All of it (2.6 KB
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
