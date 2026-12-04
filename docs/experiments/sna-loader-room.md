# Room for a snapshot loader in 300 games

The question: could a loader take a game's snapshot from a digital source with the A1 loader, start
the game, and leave as little of itself behind as possible? The A1 loader is 828 bytes. With the code
that restores the snapshot and its own stack, it needs about 1 KB, and while it loads it must sit in
memory that no model contends. On a 48K that means `$8000-$FFFF`, and on a 128K banks 0 and 2. All of
that memory belongs to the game. So the loader needs a place whose bytes it can give back afterwards.

## The scheme

The loader runs in any 1 KB of uncontended memory, X. The game's own bytes for X can't go to X while
the loader runs there. They go into a place H somewhere else in RAM, contended memory and the screen
included, whose original contents can be rebuilt cheaply:

- **A. A hole:** at least 1 KB of a single byte value. The bytes for X are loaded into the hole. At
  the end they are copied back to X, over the loader, and the hole is filled back with its value.
- **B. A packable window:** 1.5 KB that packs well enough to free 1 KB. The window comes from the
  tape packed, the bytes for X go into the space that frees, and at the end they are copied back and
  the window is unpacked in place. Two packers are measured:
  - a trivial RLE (`c < 128`: copy `c+1` bytes; `c >= 128`: repeat the next byte `c-125` times),
    about 20 bytes of unpacker;
  - ZX0, packed backwards for unpacking in place, about 70 bytes of unpacker.

If H is itself in uncontended memory, X can simply be H, and nothing needs moving.

The last step needs a short routine outside both X and H: the copy back, the fill or unpack, the
registers, and a `RET` to the PC the snapshot keeps on its stack. The natural place for it is just
below the snapshot's SP. Nothing the game will read lives there, and the game's own pushes and
interrupts overwrite it. A 48K `.sna` already uses the 2 bytes there for the PC.

## The sample

ZXDB lists only 184 games with a `.sna` download, almost all of them later additions rather than the
classic World of Spectrum archive. The sample is all of those except demo versions (176), plus 124
`.z80` snapshots of other games picked at random. Two in five of those were drawn from games marked
128K, because hardly any `.sna` files are 128K. A `.z80` file holds the same machine state as a
`.sna`; `snasurvey.py` reads both, versions 1-3 of `.z80`, 48K and 128K.

| | games |
|---|---|
| `.sna` / `.z80` | 176 / 124 |
| 48K images / 128K images | 240 / 60 (of the 60, ZXDB marks 21 as 128K, 18 as 48K/128K, and 21 as 48K or 16K) |
| classic WoS archive / later ZXDB additions | 109 / 191 |

## Results

| test | all (300) | `.sna` (176) | `.z80` (124) | 48K images (240) | 128K images (60) |
|---|---|---|---|---|---|
| **anywhere in RAM** | | | | | |
| A. one-value hole >= 1 KB | 286 (95%) | 173 (98%) | 113 (91%) | 226 (94%) | 60 (100%) |
| B. 1.5 KB window, RLE frees >= 1 KB | 296 (99%) | 174 (99%) | 122 (98%) | 236 (98%) | 60 (100%) |
| B. 1.5 KB window, ZX0 frees >= 1 KB | 300 (100%) | 176 (100%) | 124 (100%) | 240 (100%) | 60 (100%) |
| **A or B** | **300 (100%)** | 176 (100%) | 124 (100%) | 240 (100%) | 60 (100%) |
| A or B with RLE only | 296 (99%) | | | | |
| **uncontended only, for comparison** | | | | | |
| A. one-value hole >= 1 KB | 255 (85%) | 170 (97%) | 85 (69%) | 209 (87%) | 46 (77%) |
| A or B | 279 (93%) | 175 (99%) | 104 (84%) | 225 (94%) | 54 (90%) |
| **the final routine** | | | | | |
| at least 160 bytes of RAM below the snapshot's SP | 299 (100%) | | | | |

What the numbers show:

- **Every game in the sample has room.** 286 of them have a 1 KB hole somewhere, nearly always zeros
  (280; the others are 229 = `$E5`, 255 and 32). The other 14 each have a 1.5 KB window that ZX0 packs
  to free at least 1,254 bytes. ZX0 frees 1,254-1,529 bytes from the best 1.5 KB window in every game,
  so B with ZX0 alone would cover them all.
- **Allowing H anywhere matters most for classic games.** Of the 109 from the WoS archive, 98 (90%)
  have a 1 KB hole anywhere, but only 73 (67%) have one in uncontended memory; with B, 109 against 89.
  The later additions are smaller programs: 182 of 191 have an uncontended hole. Their median longest
  hole is 32 KB, against 11 KB for the classic games.
- **Four games need ZX0**, because RLE frees less than 1 KB in them and they have no 1 KB hole:
  *Steeplejack* (the best RLE window frees 983 bytes), *Slap Me Forum Troll* (836), *Zamonarr* (928),
  *Los Vientos de Yadhe* (999). The ZX0 windows for them free 1,288-1,386 bytes.
- **Tightest holes:** *Costa Capers* (176 bytes), *Harry the Magical* (256), *The Price of Magik* (386),
  *The Archers* (408). All four pass B with both packers.
- **In 128K images, whole banks are often empty:** 47 of the 60 have at least one bank of a single
  value, 25 of them four or more. Where H falls: banks 1, 3 and 7 often hold the largest holes. Those
  banks are contended on some models, which is fine for H.
- **One game has no room below its SP**, *Time Blaster* (SP = `$4000`). Its final routine needs
  another home, for example the attribute area for a frame.

## The 100 best-rated games of 1986-1988, loaded from their tapes

The sample above leans towards small, later programs. This one is the classics: the 100 best-rated
48K games released in 1986-1988, by World of Spectrum score with at least 20 votes (8.20 to 8.60;
45 games from 1986, 35 from 1987, 20 from 1988). Only one in ten of them has a snapshot in the archive,
so every one was loaded from its own tape. `tapesnap.py` plays the tape into ZEsarUX as a real tape on
a 48K and saves a snapshot about 5 s after loading ends, which is usually the title screen or the menu.
Every screen was checked by eye, and every snapshot holds at least 20 KB of non-zero RAM above `$5B00`.

To fill 100 places, 118 games were tried, from the top down:

- **No tape to download (12):** the rights holders refused: *R-Type*, *Ghosts 'n Goblins*,
  *Star Raiders II*, *Super Hang-On*, *Karnov*, *Spindizzy*, *Pentagram*, *Hijack*, *Rampage*,
  *Heartland*, *ATV Simulator* and *Enduro Racer*.
- **Would not load in ZEsarUX (6):**
  - *Star Wars*, *Mercenary*, *ATF* and *Tai-Pan*: their loaders get nothing past the BASIC part from
    ZEsarUX's 15,600 Hz copy of the tape.
  - *Gauntlet* and *Gauntlet II*: they stop at "press space" between parts while the tape runs on.

| test (1 KB needed) | 100 games |
|---|---|
| A. one-value hole >= 1 KB, anywhere | 62 |
| B. 1.5 KB window, RLE frees >= 1 KB, anywhere | 94 |
| **B. 1.5 KB window, ZX0 frees >= 1 KB, anywhere** | **100** |
| C. 2 KB window, ZX0 frees >= 1 KB, anywhere | 100 (each frees at least 1,480 bytes) |
| C. 4 KB window, ZX0 frees >= 1 KB, anywhere | 100 (each frees at least 2,350) |
| A. one-value hole >= 1 KB, uncontended only | 42 |
| A or B, uncontended only | 75 |
| at least 160 bytes of RAM below the snapshot's SP | 100 |

- **Every game passes with ZX0 when the place can be anywhere in RAM.** The best 1.5 KB window frees
  1,148 to 1,529 bytes; the median is 1,529, a window of nearly one value.
- **The margin is thinnest in** *Roller Coaster* (1,148 bytes), *Dusk over Elfinton* (1,161),
  *Sai Combat* (1,174), *Sir Fred* (1,233), *Rex* (1,247), *Green Beret* (1,248),
  *The Colour of Magic* (1,249) and *Firelord* (1,253).
- **Holes are rare in these games:** 38 have no 1 KB run of one value anywhere. *The Great Escape*
  has no run as long as 64 bytes.
- **Six games need ZX0**, because RLE frees less than 1 KB in them: *The Great Escape* (815 bytes),
  *Renegade* (445), *Dusk over Elfinton* (856), *Lancelot* (994), *Sai Combat* (1,011) and
  *Firelord* (1,021).
- **Allowing any spot matters here.** Only 75 pass in uncontended memory alone. The best window is in
  the screen in 32 games (blank parts of a title or menu screen), in the rest of contended RAM in 18,
  and above `$8000` in 50.
- **The final routine's spot:** in 7 games the best window overlaps the 160 bytes below SP. The best
  window clear of them still frees at least 1,133 bytes (*Roller Coaster*); in the other six it frees
  1,180 bytes or more.

Per-game figures are in [sna-survey-top100.jsonl](sna-survey-top100.jsonl).

## Built: `dig/sna2tape.py`

The scheme is now a tool: `sna2tape.py` makes a tape of a 48K snapshot that loads with the A1 loader
and starts the game ([dig/README.md](../../dig/README.md#snapshots-to-tape)). It differs from the
sketch above in three ways:

- The loader runs in X, 1 KB of uncontended RAM chosen where its own bytes pack best, and those bytes
  travel packed in a window W anywhere in RAM: the measurement's case B, with X and H apart.
- The finishing code needs its own place, R, about 160 bytes: a run of one value, which the last step
  fills back. Only the last 20-24 bytes, T, sit below SP, and they are all that is left.
- All of RAM comes packed with ZX0 where that is quicker, so the A1 stage is short.

On the Z80 core, all 100 games here and 268 of the first sample's 48K snapshots load and reach the
snapshot's PC with every register and all of RAM but T as saved; so do its 68 128K snapshots, with all
eight banks, the paging and the AY. A 128K tape loads the other five banks first and keeps X in bank
2. Three of them put R in the screen,
as none has a run of about 160 bytes of one value outside X: *The Great Escape* (a one-pixel gap in
the flagpole and the frame on six character rows), *Sir Fred* (4 pixels) and one more.

## Caveats

- These are snapshots taken at one moment, often a title screen. That is the right thing to measure,
  because it is the state the loader has to restore. But a hole here doesn't mean the game never uses
  that memory; it only has to be rebuilt.
- The sample leans small: 64% of it is later ZXDB additions, because that's where the `.sna` files
  are. Classic commercial games are tighter; the per-origin figures above separate the two.
- A window is the best one found on a grid: every 32 bytes for 1.5 KB. RLE is measured exactly at
  every point on the grid; for ZX0, the three best windows by deflate size are packed, plus the best
  RLE window. So B is a lower bound.
- Not modelled: the delta that in-place ZX0 unpacking needs (a few bytes), the final routine landing
  inside H (it then has to fill H in two parts), and timing on real machines.
- The final routine leaves its bytes below SP until the game's stack grows over them. It can wipe all
  but its last few instructions as it runs.

## Reproducing

```sh
curl -LO https://github.com/zxdb/ZXDB/raw/master/ZXDB_mysql.sql.zip && unzip ZXDB_mysql.sql.zip
python3 dig/snafetch.py ZXDB_mysql.sql snaps/ --n 340      # picks, then downloads from zxinfo.dk
ZX0=z88dk-zx0 python3 dig/snasurvey.py snaps/ > survey.jsonl   # a few minutes on 10 cores
python3 dig/snasurvey.py --summary survey.jsonl
```

For the 100 classics, `tapesnap.py` makes the snapshots from tapes downloaded the same way (the
`tape` of each line in [sna-survey-top100.jsonl](sna-survey-top100.jsonl)), and needs ZEsarUX 13:

```sh
python3 dig/tapesnap.py games.json zips/ snaps/            # 8 at a time, about 10 minutes
python3 dig/tapesnap.py games.json zips/ snaps/ --slow     # again, for any that stopped short
```

The 300 games measured here, with every figure for each, are in [sna-survey.jsonl](sna-survey.jsonl),
one game a line. A fresh pick draws a different random set of `.z80` files; to repeat this run
exactly, download the `link` of each line in that file.
