# P4 and the tape formats of the 8-bit era

How P4's ideas compare with the tape formats home computers used in the 1980s. It's based on a web search in November 2026 of English- and Russian-language sources, listed under each section. Where a claim couldn't be confirmed, this page says so.

## Summary

Each of P4's basic ideas has a period equivalent:

- 256-byte chunks with a CRC-16 on each: Amstrad CPC, Acorn.
- Timing taken from the pilot tone: BK-0010.

Three things have no 8-bit tape equivalent that the search found:

- **several bits per pulse;**
- **parity chunks that rebuild a lost chunk;**
- **speed tracking during a chunk** (wow tracking).

| Feature | P4 | Closest period equivalent |
|---|---|---|
| Block structure | 256-byte chunks, each with a CRC-16 | Amstrad CPC: 256-byte segments with a CRC-16/CCITT. Acorn System 2 / BBC Micro: blocks of up to 256 bytes with a CRC. |
| CRC | CRC-16/CCITT-FALSE (`$1021`, start value `$FFFF`) | Amstrad CPC: the same polynomial and start value, with the result inverted at the end. |
| Timing | Measured from the pilot of every chunk, then tracked during the chunk | BK-0010: measured once from the pilot tone at the start of a file. |
| Bits per pulse | Several (half-pulse lengths h + k·h/2) | None found. C64 ROM: three pulse lengths, but a pair of pulses for each bit. Turbo loaders: two lengths, one bit per pulse. |
| Recovery | Parity chunks, rewind and resume | None found beyond parity on each byte, which detects a bad byte but can't fix it. C64: every block recorded twice. |

## Amstrad CPC

The CPC firmware splits each tape block into segments of 256 data bytes, each followed by two CRC bytes. The CRC is a CRC-16/CCITT variant: polynomial `$1021`, start value `$FFFF`, and the result inverted at the end. P4 uses the same polynomial and start value but doesn't invert the result. The CPU does all the work in software: it reads the signal, tells ones from zeros and calculates the CRC, as the Spectrum does.

Sources: [CPC firmware manual](https://www.cpcwiki.eu/imgs/5/5d/S968se08.pdf), [pasmo `cpc.cpp`](https://sources.debian.org/src/pasmo/0.5.2-5/cpc.cpp), [CPCWiki: TAP format](https://cpcwiki.eu/index.php/Format:TAP_tape_image_file_format).

## Acorn System 2 and the BBC Micro

The BBC Micro's cassette filing system is based on the Kansas City standard (FSK, 300 or 1200 baud). Its MOS also reads and writes Acorn's System 1 and System 2 formats. System 2 uses blocks of up to 256 data bytes, each with a header carrying the file name, and a CRC on each block.

Not confirmed: that the BBC lets you rewind and carry on from a bad block, as P4's resume does.

Sources: [Acorn cassette filing systems](https://theoddys.com/acorn/acorn_system_filing_systems/cassette_filing_system/acorn_cassette_system_filing_system.html), [BBC MOS documentation](https://tobylobster.github.io/mos/mos/S-s18.html), [Wikipedia: cassette tape data storage formats](https://www.wikipedia.org/wiki/List_of_cassette_tape_data_storage_formats).

## Elektronika BK-0010 / BK-0011

- **Signal:** a two-level signal of long and short pulses, one data bit per pulse.
- **Sync pulses:** a short sync pulse follows every bit, and a single pulse three times the normal length marks the sync point.
- **Timing:** the ROM monitor measures the pilot tone's period, multiplies it by 1.5 and uses the result as the threshold: a longer pulse is a one, a shorter one a zero. So the timing adapts to the tape's speed, but only once per file.
- **File layout:** pilot tone, then a header with the address, length and name, then the data and a checksum. Bits go out least significant first.
- **Checksum:** a 16-bit unsigned sum with end-around carry over the data bytes, kept in system cell 312. It catches fewer errors than a CRC.

The sources disagree on which pulse length means a one.

Sources: [BK-0010 user manual](https://www.tiffe.de/Robotron/PDP-VAX/russisch/Elektronika-BK/doc/bk-0010-um.htm), [Emuverse](https://emuverse.ru/wiki/%D0%91%D0%9A-0010_-_%D0%A0%D1%83%D0%BA%D0%BE%D0%B2%D0%BE%D0%B4%D1%81%D1%82%D0%B2%D0%BE_%D0%BF%D0%BE%D0%BB%D1%8C%D0%B7%D0%BE%D0%B2%D0%B0%D1%82%D0%B5%D0%BB%D1%8F), [bkread](https://bk0010.narod.ru/readme.html), [Zaltsman, «Микро-ЭВМ БК-0010»](https://gid.pdp-11.net/books/Zaltsman.html), [zx-pk.ru: loading on the BK-0011M](https://zx-pk.ru/threads/30298-zagruzka-s-magnitofona-na-bk-0011(m).html).

## Commodore 64

The ROM format uses three pulse lengths (short, medium and long), with a pair of pulses for each bit, and records every block twice so that a bad copy can be replaced by the good one. Commercial turbo loaders such as Turbo Tape use two lengths and one pulse per bit. A CSDb thread asks why loaders didn't use four pulse widths for every two bits and works through the theory, and a Lemon64 thread says that more than two widths can go faster. Neither names a loader that did it.

Sources: [Wikipedia: Commodore Datasette](https://en.wikipedia.org/wiki/Commodore_Datasette), [wav2tapsp](https://github.com/anarkiwi/wav2tapsp), [CSDb: more than two pulse widths](https://csdb.dk/forums/?roomid=11&topicid=133521), [CSDb: Turbo Tape](https://csdb.dk/forums/index.php?roomid=11&topicid=62103&showallposts=1), [Lemon64](https://www.lemon64.com/forum/viewtopic.php?t=45181&start=75).

## ZX Spectrum

The ROM format and the well-known turbo loaders (Speedlock, Alkatraz and others) use two pulse lengths, with a pair of equal pulses for each bit. TZX's turbo data block (ID $11) stores just two bit lengths, so tapes with more pulse lengths, P4 among them, need the pure-tone (ID $12) and pulse-sequence (ID $13) blocks, or the generalized data block (ID $19).

Sources: [TZX 1.20 specification](https://worldofspectrum.net/features/TZXformat.html), [Hugi: how tape loaders work](https://hugi.scene.org/online/coding/hugi%2020%20-%20tadtape.htm).

## Japanese machines

- **Sharp MZ (MZ-80K, MZ-700):** the header and the file are each recorded twice, and each copy carries a 2-byte checksum. A long pulse comes before every byte. The leader is long, about 9.6 s on the MZ-700. This is the same kind of redundancy as the C64's double recording, not parity.
- **NEC PC-8001 and PC-8801:** 600 or 1200 baud. A modern decoder detects which one automatically.
- **Sharp X1:** it has no BASIC in ROM and loads Hu-BASIC from tape. The cassette deck is part of the machine and under its control, handled by an 80C49 microcontroller.
- **Fujitsu FM-7:** the search found nothing on its tape encoding.

Nothing found suggests these machines used several bits per pulse or parity recovery.

Sources: [Sharp MZ tape processing](https://sharpmz-org.pages.dev/mz-700/tapeproc.htm), [MAME `mz_cas.cpp`](https://git.redump.net/mame/tree/src/lib/formats/mz_cas.cpp?h=mame0226), [pc88_tape_tools](https://github.com/f-fix/pc88_tape_tools), [Sharp X1 specifications](https://eaw.app/sharpx1-specifications), [Wikipedia: Sharp X1](https://en.wikipedia.org/wiki/Sharp_X1).

## Error correction on cassettes

The search found no home computer cassette format with parity across blocks or Reed-Solomon codes. Formats had parity on each byte at most. Reed-Solomon appears only on later digital media such as DAT.

Sources: [Wikipedia: Compact Cassette data formats](https://en.wikipedia.org/wiki/List_of_Compact_Cassette_tape_data_storage_formats), [UC study of Philips cassettes](https://escholarship.org/content/qt7sk6659n/qt7sk6659n.pdf?t=lnriuk).

## Open questions

- Whether the Atari 8-bit measured the tape speed from the sync bytes of every record. The search found nothing either way.
- The FM-7's tape encoding. Turbo loaders from Eastern Europe and Japan, and loaders for the BK-0011 beyond the ROM's: the most likely place to find several bits per pulse or block recovery from the period.
