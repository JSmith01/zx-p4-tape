TOOLS_PATH := $(abspath ../zx3d/.tools)
PYTHON ?= python3
SJASMPLUS ?= $(TOOLS_PATH)/sjasmplus/sjasmplus
ZESARUX ?= $(TOOLS_PATH)/zesarux/zesarux
ZX0 ?= $(TOOLS_PATH)/z88dk/bin/z88dk-zx0
export SJASMPLUS ZX0

# Default library build for programs that link binaries rather than INCLUDE
# the source: see docs/integration.md for every option.
P4BUILD_ARGS ?= --org 0x8000 --work 0xb000 --parbuf 0xa000 --save

.PHONY: all lib example tapes timing test test-quick test-dig dig-sweep clean

all: lib example

lib:
	$(PYTHON) tools/p4build.py $(P4BUILD_ARGS) -o build/p4

example:
	$(PYTHON) example/make_example.py --sjasmplus "$(SJASMPLUS)" --zx0 "$(ZX0)"

# The demo tape kept at the top of the repository: rebuild and copy it after
# changing the demo or the loader.
tapes: example
	cp build/example/p4demo.tzx build/example/p4demo.pzx .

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

dig-sweep:
	mkdir -p build/dig
	$(PYTHON) dig/sweep.py --seeds 3 --json build/dig/sweep.json

clean:
	rm -rf build
