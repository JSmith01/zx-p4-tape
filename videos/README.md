# Videos

Films of the demo loading in each format, collected here for upload. Each one is filmed on the
repository's Z80 core through the 48K ROM, not on a real machine: power-on, `LOAD ""` typed, the whole
tape with its sound, then 30 s of the show (the dancing figure and its two-voice tune). They are H.264
1080p50 with 48 kHz PCM sound, from each branch's `video.py` and `encode_video.swift`, with a thumbnail
PNG beside each.

The `.mov` files are too large for git and are not committed (`.gitignore`). Each branch rebuilds its
own, as below, and the copy goes here under the name in the table.

| file | format | branch | tape | video | built there as |
|---|---|---|---|---|---|
| `nrz-4b5b-c1000.mov` | 4B5B NRZI, cell 1000 T | `experiment/nrz-4b5b` | 82.8 s | 2:04 | `build/nrz/nrzshow.mov` |
| `fm-h570.mov` | FM, window 570 T | `experiment/fm-manchester` | 77 s | 1:57 | `build/bi/fm570/fm570.mov` |
| `mfm-285.mov` | MFM, window 285 T (shortest pulse 570 T) | `experiment/fm-manchester` | 49 s | 1:29 | `build/bi/mfm285/mfm285.mov` |
| `digital-a1.mov` | digital A1, for a CD or lossless player | `experiment/digital-max-speed` | 25.4 s | 1:03 | `build/dig/digshow.mov` |

To rebuild one, check out its branch and run (macOS, for `swiftc` and AVFoundation):

```sh
# experiment/nrz-4b5b
python3 nrz/make_show.py && python3 nrz/video.py
swiftc -O nrz/encode_video.swift -o build/nrz/encode_video
build/nrz/encode_video build/nrz/video build/nrz/nrzshow.mov 96

# experiment/fm-manchester (MFM: --code mfm --cell 285, and mfm285 in the paths)
python3 bi/make_show.py --code fm --cell 570 && python3 bi/video.py --code fm --cell 570
swiftc -O bi/encode_video.swift -o build/bi/encode_video
build/bi/encode_video build/bi/fm570/video build/bi/fm570/fm570.mov

# experiment/digital-max-speed
make dig-video
```

For comparison, the P4 tape on `main` is 71.8 s, and the screen and block alone would take about 101 s
in the ROM format. Neither has a video yet.

## Notes for the descriptions

- Every format filmed here is a one-pass experiment: one block, one check, no chunks or parity. A
  block that fails says "rewind". The README's [Experiments](../README.md#experiments) table has the
  pros, cons and numbers.
- All of it is simulation: the Z80 core is T-state exact, and the tape is played as clean pulses. None
  has run on a real Spectrum yet.
- The FM and MFM videos have the same thumbnail: it is taken during the show, which is the same in
  both.
