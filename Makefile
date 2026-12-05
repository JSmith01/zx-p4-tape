TOOLS_PATH := $(abspath ../zx3d/.tools)
PYTHON ?= python3
SJASMPLUS ?= $(TOOLS_PATH)/sjasmplus/sjasmplus
ZESARUX ?= $(TOOLS_PATH)/zesarux/zesarux
ZX0 ?= $(TOOLS_PATH)/z88dk/bin/z88dk-zx0
export SJASMPLUS ZX0 TOOLS_PATH

# Default library build for programs that link binaries rather than INCLUDE
# the source: see docs/integration.md for every option.
P4BUILD_ARGS ?= --org 0x8000 --work 0xb000 --parbuf 0xa000 --save

.PHONY: all lib example tapes videos timing test test-quick clean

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

clean:
	rm -rf build
