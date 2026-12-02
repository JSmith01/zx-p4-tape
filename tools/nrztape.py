#!/usr/bin/env python3
"""The tape format of the NRZ demo (nrz/nrz.asm) in Python: the pulses of a
block, and a TZX with ROM blocks and NRZ blocks.

    pulses(data, cell=1000, pilot=1024)
        every half of a block, in T-states: the pilot, the sync, the data

A block is NRZ_PILOT halves of 4 cells, two halves of 1 cell, then the data
and its CRC-16/XMODEM (high byte first) as 4B5B code words, high nibble
first, in NRZI (a 1 is an edge at the end of its cell), then one more 1.
"""

import binascii
import struct

CODES = ['11110', '01001', '10100', '10101', '01010', '01011', '01110', '01111',
         '10010', '10011', '10110', '10111', '11010', '11011', '11100', '11101']
DECODE = {c: i for i, c in enumerate(CODES)}


def crc(data):
    return binascii.crc_hqx(bytes(data), 0)


def bits(data):
    stream = bytes(data) + crc(data).to_bytes(2, 'big')
    return ''.join(CODES[b >> 4] + CODES[b & 15] for b in stream) + '1'


def runs(bit_string):
    """NRZI: the length in cells of every half. The string must end in 1."""
    assert bit_string.endswith('1')
    out, n = [], 0
    for b in bit_string:
        n += 1
        if b == '1':
            out.append(n)
            n = 0
    return out


def pulses(data, cell=1000, pilot=1024):
    return [4 * cell] * pilot + [cell, cell] + [r * cell for r in runs(bits(data))]


def decode(halves, cell, length):
    """Undo pulses() from the sync on, for tests: bytes and whether the CRC
    matches, or None."""
    s = ''.join('0' * (round(h / cell) - 1) + '1' for h in halves)
    need = 10 * (length + 2)
    if len(s) < need:
        return None
    out = bytearray()
    for i in range(0, need, 10):
        hi, lo = DECODE.get(s[i:i + 5]), DECODE.get(s[i + 5:i + 10])
        if hi is None or lo is None:
            return None
        out.append(hi << 4 | lo)
    data = bytes(out[:length])
    return data, crc(data) == int.from_bytes(out[length:], 'big')


# ---------------------------------------------------------------- TZX

ROM_PILOT, ROM_SYNC1, ROM_SYNC2, ROM_ZERO, ROM_ONE = 2168, 667, 735, 855, 1710


class Tape:
    def __init__(self):
        self.out = bytearray(b'ZXTape!\x1a\x01\x14')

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

    def nrz(self, data, cell=1000, pilot=1024, pause_ms=1000):
        p = pulses(data, cell, pilot) + [cell]      # a last pulse, so the closing edge is there
        head, rest = p[:pilot], p[pilot:]
        self.out += b'\x12' + struct.pack('<HH', head[0], len(head))
        for i in range(0, len(rest), 255):
            part = rest[i:i + 255]
            self.out += b'\x13' + bytes([len(part)]) + struct.pack(f'<{len(part)}H', *part)
        self.pause(pause_ms)

    def pause(self, ms):
        if ms:
            self.out += b'\x20' + struct.pack('<H', ms)

    def write(self, path):
        with open(path, 'wb') as f:
            f.write(self.out)
