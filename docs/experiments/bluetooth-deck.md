# Experiment: A1 through Bluetooth and a +2's deck amplifier

Status: simulation only, 7 December 2026. Code: `dig/btpath.py`. Nothing has run on a real Spectrum.

**The report:** A1 tapes did not load on a Spectrum +2 fed from a phone over Bluetooth. A cheap A2DP
receiver board drives a transistor collector on the +2's built-in deck board, and ROM-speed tapes
load through it.

**Result:** in the model, A1 fails because of Bluetooth itself, even with no deck after it. SBC, which
every A2DP receiver supports and cheap boards like this one may be limited to, moves A1's data halves by
up to ±44 T at its best bitpool (53). A1's thresholds are about 36 T from each length, and its margin on a
clean channel is 12 T. Every SBC load fails, with 6 to 12 wrong symbols a kilobyte. At bitpool 35 there
are hundreds. Apple's AAC at 256 kbps passes the codec with 8 to 10 T left. That leaves nothing for a
deck amplifier that cuts treble at 10 kHz or below. Injecting before the deck's playback equaliser
fails at every speed tried. A slower profile, 240 + k·160 T at 14.6 kbps (about 10 times the ROM), gets
through SBC bitpool 53 and every deck filter tried except the equaliser.

## What is modelled

The writer renders a 1 KB random A1 block exactly as `digtape.py` does: band-limited and
precompensated, 16 bits, at 44.1 or 48 kHz. Then:

- **Codec.** ffmpeg encodes the stereo WAV (the same signal in both channels) and decodes it to
  16 bits, as the receiver's decoder hands it to its DAC. Options: SBC at 328 kbps (bitpool 53,
  "high quality", the usual maximum), SBC at 229 kbps (bitpool 35, "middle quality", which some
  links fall back to), Apple's AAC at 256 kbps (`aac_at`, as an iPhone sends it), and aptX. The
  codec's delay is removed by correlation on the pilot's onset. ffmpeg's SBC encoder is BlueZ's,
  not a phone's. L = R lets joint stereo spend every bit on one channel, so this is SBC's best case.
- **Player model** (`sim/digital.py`), at its base values: the DAC, 5 Hz output coupling, 50 Hz EAR
  coupling, and a comparator with no offset or hysteresis.
- **Deck.** What follows the injection point, none of it measured: a second-order Butterworth
  low-pass at 15, 10, 7 or 5 kHz (a tape amplifier only needs 5 to 10 kHz); an extra coupling at
  200 Hz; or the playback equaliser (3180/120 µs, +28 dB of bass against the treble), for an
  injection before it.

Each cell is 3 seeds × a 48K and a 128K, so six loads, with the margin from `dig/eye.py`. A cell shows
the worst margin, or the number of failed loads and the most wrong decisions in one load. After that
comes the error of the data halves through the whole chain, min to max, with the rms in brackets, in T.
Run it with `python3 dig/btpath.py --seeds 3`, about 10 s.

## A1, 44.1 kHz

| codec | wired to EAR | lp 15k | lp 10k | lp 7k | lp 5k | hp 200 | playback EQ | lp 10k + hp 200 |
|---|---|---|---|---|---|---|---|---|
| none | 12 T; ±14 (4) | 6 T; ±19 (6) | 0 T; ±27 (8) | **5/6 fail** | **6/6 fail**, edges lost | 1 T; ±30 (7) | **6/6 fail**, edges lost | **5/6 fail** |
| SBC 328k | **6/6 fail**, 12 wrong; ±44 (9) | **6/6 fail**, 6 wrong | **4/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail**, 36 wrong | **6/6 fail** | **6/6 fail** |
| SBC 229k | **6/6 fail**, 375 wrong; −80..+93 (21) | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** |
| AAC 256k | 8 T; ±17 (4) | 5 T; ±20 (6) | 2 T; ±28 (8) | **5/6 fail** | **6/6 fail** | 1 T; ±31 (8) | **6/6 fail** | **6/6 fail** |
| aptX | **6/6 fail**, 3 wrong; −38..+52 (8) | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** | **6/6 fail** |

At 48 kHz the picture is the same. SBC and the deck cases fail as at 44.1 kHz, and AAC is about 2 T
better. aptX loads 5 of 6 times wired and 3 of 6 at 15 kHz.

## Slower profiles through SBC

These are the same loader, generated for wider steps (`--profile h,D`), at 44.1 kHz (48 kHz in
brackets). Each cell is 2 seeds × 2 machines:

| profile | kbps | SBC 328k, wired | lp 10k | lp 7k | lp 10k + hp 200 | SBC 229k, wired |
|---|---|---|---|---|---|---|
| A1: 144 + k·72 | 27.8 | fail (fail) | fail (fail) | fail (fail) | fail (fail) | fail |
| 144 + k·96 | 24.3 | 3/4 fail (2/4) | 2/4 fail (fail) | 1 T (fail) | fail (fail) | fail |
| 144 + k·128 | 20.8 | 13 T (13) | 6 T (1) | 10 T (2/4 fail) | fail (fail) | fail |
| 192 + k·128 | 18.2 | 22 T (21) | 7 T (9) | 6 T (1/4 fail) | fail (fail) | fail |
| 240 + k·160 | 14.6 | 37 T (34) | 38 T (29) | 15 T (17) | 5 T (8) | 10 T (3/4 fail) |

At 240 + k·160 a 5 kHz low-pass still loads (0 T with SBC 328k), and the playback equaliser still
fails, with hundreds of edges lost. 288 + k·192 does not fit the generator's sync window.

## What it shows

- **The codec, not the sample grid.** SBC's subbands above 5.5 kHz, where A1's edges are, get few
  bits. Its quantisation noise spreads over a 128-sample block and moves each zero crossing. The
  rms error is 9 T against 4 T for the clean path, with peaks of ±44 T, beyond A1's 36 T. The
  precompensation the writer does assumes a flat channel to 20 kHz, and the codec undoes it.
- **AAC at 256 kbps is close to transparent for A1**, but the receiver chooses the codec, and boards
  like the one in the report may support only SBC. An iPhone falls back to SBC with them.
- **The deck matters as much.** A second-order roll-off at 10 kHz or below leaves A1 no margin even on
  a perfect signal. If the injection point is before the playback equaliser, the +28 dB of bass
  turns A1's unbalanced halves into baseline wander, and short halves stop crossing at all. ROM
  pulses survive both: they are 2 kHz and below, and every bit is two equal halves, so they carry no
  DC.
- **What the reporter should have seen.** The model predicts that the ROM stage loads and the first
  A1 block fails its check, with `R Tape loading error` (status 6, a wrong sum). Lost edges would
  give status 4 instead, with the same report. The reporter hasn't said yet which they saw.

## What would help

1. **Wired, and as close to the EAR comparator as possible.** Use the phone's wired output or a
   USB-C/Lightning adapter, with no equaliser. Inject after the deck's playback filters, or straight
   into the +2's EAR path. This is the fix the model supports for A1 as it is.
2. **If Bluetooth has to stay,** a slow profile such as 240 + k·160 (14.6 kbps) survives SBC
   bitpool 53 and the deck filters tried, but not bitpool 35 with a deck filter. It needs its own
   tapes (below), and a check on real hardware.
3. **The probe tape** played over the same path measures what the reporter's +2 actually does.

## Demo tapes for the reporter

`make dig-show-bt` builds the demo tape (`dig/make_show.py`) in two new profiles, `BT1` (144 + k·128,
20.8 kbps) and `BT2` (240 + k·160, 14.6 kbps). Each has its own loader in the REM line: 941 and
1,015 bytes, 636 and 642 packed. The layout, `bt`, is chosen for this path:

- **The ROM blocks at the ROM's own timing**, which the reporter's path already loads, not the
  shortened F10 stage. The ROM stage takes 11.2 s.
- **The short pauses of the fast layout**, so a receiver has little silence to mute on.
- **Digital pilots of 2,048 halves instead of 1,024.** The loader locks after 32 halves and measures
  on 256, so a receiver that fades in can lose up to about 0.35 s of pilot.

| tape | length | the show starts | files |
|---|---|---|---|
| BT1, 20.8 kbps | 18.3 s | 19.5 s after the tape does | [TZX](../../tapes/digital-bt1.tzx), [PZX](../../tapes/digital-bt1.pzx) |
| BT2, 14.6 kbps | 21.2 s | 22.4 s | [TZX](../../tapes/digital-bt2.tzx), [PZX](../../tapes/digital-bt2.pzx) |

The WAVs are the ones to play, and they are not in the repository: `make dig-show-bt` writes them
to `build/dig/show-bt1/` and `show-bt2/` as `digshow-44k.wav` and `digshow-48k.wav`. A1-family
tapes place edges between samples, and a TZX-to-WAV tool rounds them to whole samples.

`make test-digshow-bt` runs `tests/test_digshow.py --profile BTn --layout bt --bt`. It boots the 48K ROM
on the Z80 core, types `LOAD ""` and plays the whole tape, as for A1, through the codec and deck as
well. The A1 tape's runs are there for comparison. ok is a load that reaches the show with the
screen and the block right; R is `R Tape loading error`:

| channel (48K / 128K) | A1 (fast layout) | BT1 | BT2 |
|---|---|---|---|
| TZX, the WAVs through the base player, +3, SPACE, dropout | all pass | all pass | all pass |
| 44.1 kHz, SBC 328k, wired | R / R | ok / ok | ok / ok |
| 44.1 kHz, SBC 328k, lp 10k + hp 200 | R / R | R / R | R / R |
| 44.1 kHz, SBC 328k, lp 7k | R / R | R / R | R / ok |
| 44.1 kHz, SBC 229k, wired | R / R | R / R | R / R |
| 44.1 kHz, AAC 256k, wired | ok / R | R / R | ok / ok |
| 44.1 kHz, AAC 256k, lp 10k + hp 200 | R / R | R / R | ok / ok |
| 48 kHz, SBC 328k, wired | R / R | ok / ok | ok / ok |
| 48 kHz, SBC 328k, lp 10k + hp 200 | R / R | R / R | ok / ok |
| 48 kHz, AAC 256k, wired | ok / ok | ok / ok | ok / ok |
| 48 kHz, AAC 256k, lp 10k + hp 200 | R / R | R / R | ok / ok |

The whole tape is harder than the 1 KB random blocks above, for two reasons:

- **The thresholds sit 12 T early.** An edge can come at most about D/2 − 12 T early, so 52 T for
  BT1 and 68 T for BT2, not D/2.
- **The demo's own blocks have heavier tails.** In the BT1 AAC case one half of the screen comes
  through 56 T early, and that is enough. The worst block is the code, which is random-like, with
  data halves −72 to +63 T off in BT2 through SBC 328k with lp 10k and hp 200 at 44.1 kHz.

Most of that error is the 200 Hz coupling, not the codec. The halves of an A1-family byte are not
balanced, the coupling turns that into baseline wander, and longer halves wander more. A slower
profile of the same kind therefore stops helping. BT2 is also at the format's limit: its longest
half, 720 T, is the pilot's, and 288 + k·192 doesn't fit the generator's sync window. Getting much past
this needs a DC-free coding, for example a symbol as a full period of two equal halves, as P4 does,
and a new loader.

**What to send the reporter:** BT2 first, then BT1. Play the WAV from the phone over the same
Bluetooth link, at the volume the ROM tapes load at, with any equaliser or sound effects off. If the
44.1 kHz file fails, try the 48 kHz one: the phone resamples it to whatever rate the link runs at.
What it reports, and when, says which block failed: the code block about 12 s into the tape, the
screen about 14 to 15 s, the 14 KB block at the end.

## Caveats

- None of the deck values are measured. The +2's deck circuit after the reported injection point is
  not known.
- ffmpeg's encoders stand in for the phone's. aptX through ffmpeg gives an occasional isolated
  glitch, a half too long (status 4), even on the slow profiles. A real aptX link may not do that.
- A Bluetooth receiver that mutes on silence and fades back in could also eat the start of a pilot
  after the 0.1 to 0.15 s pauses. This is not modelled.
