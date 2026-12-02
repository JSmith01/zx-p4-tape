#!/usr/bin/env python3
"""The tape format of bi/bi.asm (FM, Manchester, MFM) in Python: the pulses
of a block, decoding for tests, and a TZX and PZX writer.

    pulses(data, code, cell, pilot=1024)
        every half of a block, in T-states: the pilot, the sync, the data

A block is `pilot` halves of 4 windows, two sync halves (1 window for FM
and Manchester, 2 for MFM), then the data and its CRC-16/XMODEM (high byte
first), most significant bit first, and one more bit, a 1, of which only
the first bit time is sent. Each bit is two windows of `cell` T-states,
each window ending in an edge or not:

    fm          (b, 1)              an edge mid-bit for a 1, one at every boundary
    manchester  (prev == b, 1)      an edge mid-bit always, one at a boundary
                                    between equal bits
    mfm         (prev == b == 0, b) an edge mid-bit for a 1, one at a boundary
                                    between two 0s

`prev` starts at 1: for Manchester and MFM the sync's last edge is the
middle of a preamble bit 1. For FM it is the boundary before the first bit.
"""

import binascii
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p4format                                     # noqa: E402
import p4tape                                       # noqa: E402

CODES = ('fm', 'manchester', 'mfm')
DEFAULT_CELL = {'fm': 570, 'manchester': 570, 'mfm': 499}


def crc(data):
    return binascii.crc_hqx(bytes(data), 0)


def window_pair(code, prev, b):
    if code == 'fm':
        return b, 1
    if code == 'manchester':
        return int(prev == b), 1
    return int(prev == 0 and b == 0), b


def windows(code, data):
    stream = bytes(data) + crc(data).to_bytes(2, 'big')
    bits = [int(c) for c in ''.join(f'{x:08b}' for x in stream)] + [1]
    out, prev = [], 1
    for b in bits:
        out += window_pair(code, prev, b)
        prev = b
    return out


def runs(w):
    assert w[-1] == 1
    out, n = [], 0
    for x in w:
        n += 1
        if x:
            out.append(n)
            n = 0
    return out


def sync_half(code, cell):
    return cell * (2 if code == 'mfm' else 1)


def pulses(data, code, cell=None, pilot=1024):
    cell = cell or DEFAULT_CELL[code]
    s = sync_half(code, cell)
    return [4 * cell] * pilot + [s, s] + [n * cell for n in runs(windows(code, data))]


def decode(halves, code, cell, length):
    """Undo pulses() from the first data half on, for tests: the bytes and
    whether the CRC matches, or None."""
    w = []
    for h in halves:
        n = round(h / cell)
        w += [0] * (n - 1) + [1]
    nbits = 8 * (length + 2)
    if len(w) < 2 * nbits:
        return None
    if code == 'fm':
        bits = w[0:2 * nbits:2]
    elif code == 'mfm':
        bits = w[1:2 * nbits:2]
    else:
        bits, b = [], 1
        for i in range(nbits):
            b = b if w[2 * i] else 1 - b
            bits.append(b)
    out = bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, nbits, 8))
    data = out[:length]
    return data, crc(data) == int.from_bytes(out[length:], 'big')


ROM_PILOT, ROM_SYNC1, ROM_SYNC2, ROM_ZERO, ROM_ONE = 2168, 667, 735, 855, 1710


class Tape:
    """A tape of ROM blocks and bi blocks, written as TZX or PZX."""

    def __init__(self):
        self.out = bytearray(b'ZXTape!\x1a\x01\x14')
        self.items = []                 # (pulses, pause in ms), for PZX

    def rom(self, block, pause_ms=1000, realtime=False):
        """A standard-speed block. realtime: as a turbo block (0x11) with the
        ROM's timings, so an emulator plays it in real time and keeps the
        tape running into what follows (some load 0x10 blocks instantly and
        stop the tape)."""
        if realtime:
            pilot = 8063 if block[0] < 0x80 else 3223
            self.out += b'\x11' + struct.pack('<HHHHHHBH', ROM_PILOT, ROM_SYNC1, ROM_SYNC2,
                                              ROM_ZERO, ROM_ONE, pilot, 8, pause_ms)
            self.out += struct.pack('<I', len(block))[:3] + bytes(block)
        else:
            self.out += b'\x10' + struct.pack('<HH', pause_ms, len(block)) + bytes(block)
        self.items.append((p4format.rom_pulses(bytes(block)), pause_ms))

    def bi(self, data, code, cell=None, pilot=1024, pause_ms=1000):
        cell = cell or DEFAULT_CELL[code]
        p = pulses(data, code, cell, pilot) + [cell]    # a last pulse, so the closing edge is there
        self.out += b'\x12' + struct.pack('<HH', p[0], pilot)
        rest = p[pilot:]
        for i in range(0, len(rest), 255):
            part = rest[i:i + 255]
            self.out += b'\x13' + bytes([len(part)]) + struct.pack(f'<{len(part)}H', *part)
        if pause_ms:
            self.out += b'\x20' + struct.pack('<H', pause_ms)
        self.items.append((p, pause_ms))

    def write(self, path):
        with open(path, 'wb') as f:
            f.write(self.out)

    def write_pzx(self, path):
        """PZX 1.0, as p4tape.Tape.write_pzx writes it: a PULS block starts
        low and each pulse toggles the level; a pause takes the level
        opposite to the last pulse, so that pulse ends in an edge."""
        out = bytearray(p4tape._pzx_block(b'PZXT', bytes([1, 0])))
        level, in_pause = None, False
        for pulses, pause_ms in self.items:
            if level == 0 and not in_pause:
                pulses = [0] + pulses
            out += p4tape._pzx_block(b'PULS', p4tape._pzx_pulses(pulses))
            level, in_pause = (len(pulses) - 1) % 2, False
            if pause_ms:
                level, in_pause = 1 - level, True
                out += p4tape._pzx_block(b'PAUS', struct.pack('<I', pause_ms * 3500 | level << 31))
        with open(path, 'wb') as f:
            f.write(out)


def tzx(path, data, code, cell=None, pilot=1024):
    """A TZX (or, for a .pzx path, a PZX) with one block: a pure tone for
    the pilot, pulse sequences for the rest, and a last pulse so the
    closing edge is there."""
    t = Tape()
    t.bi(data, code, cell, pilot)
    if str(path).endswith('.pzx'):
        t.write_pzx(path)
    else:
        t.write(path)


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5):
        sys.exit('usage: bitape.py out.tzx|out.pzx data.bin fm|manchester|mfm [cell]')
    tzx(sys.argv[1], open(sys.argv[2], 'rb').read(), sys.argv[3],
        int(sys.argv[4]) if len(sys.argv) == 5 else None)
