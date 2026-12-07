TOOLS_PATH := $(abspath ../zx3d/.tools)
PYTHON ?= python3
SJASMPLUS ?= $(TOOLS_PATH)/sjasmplus/sjasmplus
ZESARUX ?= $(TOOLS_PATH)/zesarux/zesarux
ZX0 ?= $(TOOLS_PATH)/z88dk/bin/z88dk-zx0
CC ?= cc
export SJASMPLUS ZX0 TOOLS_PATH

# Default library build for programs that link binaries rather than INCLUDE
# the source: see docs/integration.md for every option.
P4BUILD_ARGS ?= --org 0x8000 --work 0xb000 --parbuf 0xa000 --save

.PHONY: all lib example tapes videos timing test test-quick test-dig test-probe test-digshow test-sna2tape sna2tape sna2tape-blobs test-romfast dig-sweep dig-probe dig-nrz dig-show dig-show-bt test-digshow-bt dig-romfast dig-video clean

all: lib example

lib:
	$(PYTHON) tools/p4build.py $(P4BUILD_ARGS) -o build/p4

example:
	$(PYTHON) example/make_example.py --sjasmplus "$(SJASMPLUS)" --zx0 "$(ZX0)"

# The demo tape kept at the top of the repository, and its ROM-format
# baseline in tapes/: rebuild and copy them after changing the demo or the
# loader. The other tapes in tapes/ come from the experiment branches.
tapes: example
	cp build/example/p4demo.tzx build/example/p4demo.pzx .
	$(PYTHON) example/make_example.py --border --sjasmplus "$(SJASMPLUS)" --zx0 "$(ZX0)"
	cp build/example-border/p4demo-border.tzx build/example-border/p4demo-border.pzx .
	$(PYTHON) example/make_example.py --rom --sjasmplus "$(SJASMPLUS)" --zx0 "$(ZX0)"
	cp build/example-rom/romdemo.tzx tapes/rom.tzx
	cp build/example-rom/romdemo.pzx tapes/rom.pzx

# Films of the demo loading in P4 and, for comparison, in the ROM format, on
# the Z80 core: 1080p50 movies and thumbnails in build/videos/. Needs macOS for
# swiftc and AVFoundation; about 5 minutes.
videos:
	$(PYTHON) example/video.py --out build/video/p4
	$(PYTHON) example/video.py --rom --out build/video/rom
	swiftc -O example/encode_video.swift -o build/encode_video
	mkdir -p build/videos
	build/encode_video build/video/p4 build/videos/p4-570.mov
	build/encode_video build/video/rom build/videos/rom.mov

# Only after changing src/p4fast.asm's timing paths: see tools/gen_timing.py.
timing:
	$(PYTHON) tools/gen_timing.py

test:
	$(PYTHON) sim/test_z80.py
	$(PYTHON) tests/test_p4tape.py
	$(PYTHON) tests/test_loader.py
	$(PYTHON) tests/test_p4save.py
	$(PYTHON) tests/test_roundtrip.py
	$(PYTHON) tests/test_build.py
	$(PYTHON) tests/test_example.py
	$(PYTHON) tests/test_show.py --no-build

test-quick:
	$(PYTHON) tests/test_p4tape.py
	$(PYTHON) tests/test_p4save.py --quick
	$(PYTHON) tests/test_roundtrip.py
	$(PYTHON) tests/test_build.py

# The digital max-speed loader (experiment): dig/README.md.
test-dig:
	$(PYTHON) tests/test_dig.py
	$(PYTHON) tests/test_probe.py --quick
	$(PYTHON) tests/test_nrz.py
	$(DIG_ENV) $(PYTHON) tests/test_romfast.py
	$(DIG_ENV) $(PYTHON) tests/test_digshow.py
	$(MAKE) test-sna2tape

# The probe tape, with its comparison against the loader on the player model
# (a few minutes).
test-probe:
	$(PYTHON) tests/test_probe.py

# The probe tape: build/dig/probe-44k.wav, probe-48k.wav, probe.tzx, probe.pzx.
dig-probe:
	$(PYTHON) dig/probe.py --out build/dig

# NRZ (run-length and byte-burst) in the player model: build/dig/nrz.json,
# nrz-lengths.json and the write-up's tables in nrz-report.md (about 5 minutes).
dig-nrz:
	mkdir -p build/dig
	$(PYTHON) dig/nrz.py --seeds 3 --json build/dig/nrz.json > build/dig/nrz.md
	$(PYTHON) dig/nrz.py --seeds 2 --lengths build/dig/nrz-lengths.json
	$(PYTHON) dig/nrz.py --report build/dig/nrz.json > build/dig/nrz-report.md

dig-sweep:
	mkdir -p build/dig
	$(PYTHON) dig/sweep.py --seeds 3 --json build/dig/sweep.json

# The demo with its screen and block in A1 (dig/show.asm): build/dig/show/
# digshow.tzx, digshow.pzx, digshow-44k.wav, digshow-48k.wav.
DIG_ENV = TOOLS_PATH="$(TOOLS_PATH)" ZX_ROM48="$(TOOLS_PATH)/zesarux/48.rom"
dig-show:
	$(DIG_ENV) $(PYTHON) dig/make_show.py --out build/dig/show

# The same demo for a Bluetooth link into a deck, in the slower BT1 (20.8 kbps)
# and BT2 (14.6 kbps) profiles, with the ROM's own timing and twice the pilot
# (docs/experiments/bluetooth-deck.md): build/dig/show-bt1/ and show-bt2/,
# with their WAVs, which a TZX-to-WAV tool can't make. The TZX and PZX are
# copied to tapes/.
dig-show-bt:
	$(DIG_ENV) $(PYTHON) dig/make_show.py --profile BT1 --layout bt --out build/dig/show-bt1
	$(DIG_ENV) $(PYTHON) dig/make_show.py --profile BT2 --layout bt --out build/dig/show-bt2
	for p in bt1 bt2; do \
	  cp build/dig/show-$$p/digshow.tzx tapes/digital-$$p.tzx; \
	  cp build/dig/show-$$p/digshow.pzx tapes/digital-$$p.pzx; \
	done

# Those tapes through SBC, AAC and deck filters as well as the player model
# (about a minute each).
test-digshow-bt:
	$(DIG_ENV) $(PYTHON) tests/test_digshow.py --profile BT1 --layout bt --bt
	$(DIG_ENV) $(PYTHON) tests/test_digshow.py --profile BT2 --layout bt --bt

# That tape loaded and played on the Z80 core: TZX pulses and both WAVs
# through the player model, 48K, 128K and +3 (about 20 s; also in test-dig).
test-digshow:
	$(DIG_ENV) $(PYTHON) tests/test_digshow.py

# Snapshots to tape (dig/sna2tape.py): made-up 48K and 128K snapshots loaded and
# started on the Z80 core, 48K, 128K and +3, each tape the same bytes from the C
# program as from the Python (about a minute; also in test-dig).
test-sna2tape: build/sna2tape
	$(DIG_ENV) $(PYTHON) tests/test_sna2tape.py --exe build/sna2tape

# The same tool as one program, build/sna2tape: it needs a C compiler and zlib,
# no assembler or packer. Copy it anywhere.
sna2tape: build/sna2tape

build/sna2tape: dig/sna2tape.c dig/sna2tape_blobs.h
	mkdir -p build
	$(CC) -O2 -Wall -o $@ dig/sna2tape.c -lz -lm -lpthread

# Its pre-assembled code, after a change to dig/digload.asm, dzx0_standard.asm or
# example/make_example.py's BASIC line (needs sjasmplus).
sna2tape-blobs:
	$(DIG_ENV) $(PYTHON) dig/gen_sna2tape_blobs.py

# The fast ROM stage (dig/romfast.py): LD-BYTES on the core against each
# timing (about 30 s; also in test-dig), and its margins swept through the
# player model into build/dig/romfast-sweep.md (about 10 minutes).
test-romfast:
	$(DIG_ENV) $(PYTHON) tests/test_romfast.py

dig-romfast:
	mkdir -p build/dig
	$(DIG_ENV) $(PYTHON) dig/romfast.py --sweep --seeds 2 --timings standard,F14,F10,F5 \
		--json build/dig/romfast-sweep.json > build/dig/romfast-sweep.md

# A video of it on the Z80 core (macOS): build/dig/digshow.mov and .png
# (a few minutes).
dig-video:
	$(DIG_ENV) $(PYTHON) dig/video.py --out build/dig/video
	swiftc -O dig/encode_video.swift -o build/dig/encode_video
	build/dig/encode_video build/dig/video build/dig/digshow.mov 40

clean:
	rm -rf build
