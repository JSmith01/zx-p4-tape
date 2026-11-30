#!/usr/bin/env python3
"""Build a whole tape of standard (ROM) blocks and P4 blocks, as TZX, PZX or WAV.

    p4tape.py OUT.(tzx|pzx|wav) [--profile 570] [--rate 44100] [--bits 8]
              [--invert] [--tzx-data pulses|generalized] ITEMS...

Items are processed in order:
    --tap FILE               every block of a .tap, as ROM blocks
    --basic NAME:FILE.bas[:AUTOSTART]
    --code NAME:START:FILE   START decimal, $hex or 0xhex
    --p4 ID:FILE[:GROUP]     a P4 block (ID decimal or hex, GROUP default 0)
    --pause MS               silence
    --lead-pilot N / --chunk-pilot N   pilot halves for the following --p4 items
"""

import argparse
import json
import itertools
import os
import struct
import sys
from array import array

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p4format                                     # noqa: E402
import zxtap                                        # noqa: E402

CLOCK = p4format.CLOCK
TSTATES_PER_MS = CLOCK // 1000                      # 3500; exact
WAV_AMPLITUDE = 0.8


class _Item:
    def __init__(self, kind, payload, pause_ms):
        self.kind, self.payload, self.pause_ms = kind, payload, pause_ms
        self._pulses = None

    def pulses(self):
        if self._pulses is None:
            if self.kind == 'rom':
                self._pulses = p4format.rom_pulses(self.payload)
            elif self.kind == 'p4':
                self._pulses = self.payload.pulses()
            else:
                self._pulses = []
        return self._pulses


class P4Block:
    def __init__(self, data, block_id, group, profile, lead_pilot, chunk_pilot):
        self.data, self.block_id, self.group = bytes(data), block_id, group
        self.profile = p4format.PROFILES[profile] if isinstance(profile, str) else profile
        self.lead_pilot = p4format.LEAD_PILOT if lead_pilot is None else lead_pilot
        self.chunk_pilot = p4format.CHUNK_PILOT if chunk_pilot is None else chunk_pilot
        self._pulses = None

    def pulses(self):
        if self._pulses is None:
            self._pulses = p4format.block_pulses(
                self.data, self.block_id, self.group, self.profile,
                self.lead_pilot, self.chunk_pilot)
        return self._pulses

    def chunk_pulses(self):
        """[(pilot_count, pilot_half, [sync, sync], frame_pulses)] per chunk,
        cut out of p4format.block_pulses (and checked against its structure)."""
        pulses = self.pulses()
        n = len(p4format.chunks(self.data, self.group))
        flen = 8 * len(p4format.frame(self.block_id, 0, bytes(256)))
        h, ph = self.profile.h, self.profile.pilot_half
        out, pos = [], 0
        for k in range(n):
            pilot = self.lead_pilot if k == 0 else self.chunk_pilot
            body = pos + pilot + 2
            sync, frame = pulses[pos + pilot:body], pulses[body:body + flen]
            if (pulses[pos:pos + pilot].count(ph) != pilot or sync != [h, h]
                    or len(frame) != flen):
                raise AssertionError('block_pulses layout is not pilot, sync, frame')
            out.append((pilot, ph, sync, frame))
            pos = body + flen
        if pos != len(pulses):
            raise AssertionError('block_pulses layout is not pilot, sync, frame')
        return out


class Tape:
    def __init__(self):
        self.items = []

    # ---- building
    def rom(self, block_bytes, pause_ms=1000):
        self.items.append(_Item('rom', bytes(block_bytes), pause_ms))

    def rom_tap(self, path, pause_ms=1000):
        for b in zxtap.tap_blocks(path):
            self.rom(b, pause_ms)

    def rom_code(self, name, start, data, pause_ms=1000):
        for b in zxtap.code_blocks(name, start, data):
            self.rom(b, pause_ms)

    def rom_basic(self, name, text, autostart=None, pause_ms=1000, rem_code=None):
        for b in zxtap.basic_blocks(name, text, autostart, rem_code):
            self.rom(b, pause_ms)

    def p4(self, data, block_id, group=0, profile='570', pause_ms=1000,
           lead_pilot=None, chunk_pilot=None):
        blk = P4Block(data, block_id, group, profile, lead_pilot, chunk_pilot)
        blk.pulses()                                 # validate now
        self.items.append(_Item('p4', blk, pause_ms))

    def pause(self, ms):
        self.items.append(_Item('pause', None, ms))

    # ---- measuring
    def total_tstates(self):
        return sum(sum(it.pulses()) + it.pause_ms * TSTATES_PER_MS for it in self.items)

    def duration(self):
        return self.total_tstates() / CLOCK

    # ---- the tape map
    def map(self):
        """Where everything is, in seconds from the start of the tape: for a
        program that turns the loader's seen_id/seen_index into "rewind N s"."""
        out, t = [], 0
        for it in self.items:
            pulses = it.pulses()
            start = t
            if it.kind == 'p4':
                blk = it.payload
                chunks, pos = [], t
                for (index, _), (pilot, ph, sync, frame) in zip(
                        p4format.chunks(blk.data, blk.group), blk.chunk_pulses()):
                    frame_at = pos + pilot * ph + sum(sync)
                    end = frame_at + sum(frame)
                    chunks.append({'index': index, 'start': pos / CLOCK, 'frame': frame_at / CLOCK,
                                   'end': end / CLOCK})
                    pos = end
                out.append({'kind': 'p4', 'id': blk.block_id, 'length': len(blk.data), 'group': blk.group,
                            'profile': blk.profile.name, 'start': start / CLOCK, 'end': pos / CLOCK,
                            'chunks': chunks})
            elif it.kind == 'rom':
                out.append({'kind': 'rom', 'flag': it.payload[0], 'start': start / CLOCK,
                            'end': (start + sum(pulses)) / CLOCK})
            t += sum(pulses) + it.pause_ms * TSTATES_PER_MS
        return out

    def write_map(self, path):
        """JSON, or with a .inc path an assembler table, one row per P4 block:
        db id, chunks on the tape / dw start, first frame (both in 1/50 s from
        the start of the tape), mean chunk length in 1/1000 s."""
        entries = self.map()
        path = str(path)
        if not path.endswith('.inc'):
            with open(path, 'w') as f:
                json.dump(entries, f, indent=1)
            return
        lines = ['; P4 tape map, written by tools/p4tape.py: one row a block',
                 ';   db id, chunks on the tape', ';   dw start, first frame: 1/50 s from the tape start',
                 ';   dw mean chunk length: 1/1000 s', 'p4_tape_map:']
        for e in entries:
            if e['kind'] != 'p4':
                continue
            c = e['chunks']
            mean = (c[-1]['end'] - c[0]['end']) / max(1, len(c) - 1) if len(c) > 1 else c[0]['end'] - c[0]['start']
            lines.append(f"    db ${e['id']:02x}, {len(c)}")
            lines.append(f"    dw {round(e['start'] * 50)}, {round(c[0]['frame'] * 50)}, {round(mean * 1000)}")
        lines.append('    db 0                        ; the end (block id 0 is not used)')
        with open(path, 'w') as f:
            f.write('\n'.join(lines) + '\n')

    # ---- TZX 1.20
    def write_tzx(self, path, data_mode='pulses'):
        if data_mode not in ('pulses', 'generalized'):
            raise ValueError("data_mode is 'pulses' or 'generalized'")
        out = bytearray(b'ZXTape!\x1a\x01\x14')
        # The ROM block that leads into a P4 block is written as a turbo data
        # block (0x11) with the ROM's own timings. It sounds the same, but
        # emulators that load 0x10 blocks instantly (Fuse's tape traps) stop
        # the tape after them, and nothing would start it again for P4; a
        # 0x11 block is played in real time, so the tape runs on into P4.
        next_kind, following = [None] * len(self.items), None
        for i in range(len(self.items) - 1, -1, -1):
            next_kind[i] = following
            if self.items[i].kind != 'pause':
                following = self.items[i].kind
        for it, nxt in zip(self.items, next_kind):
            pause = it.pause_ms
            if it.kind == 'rom':
                if len(it.payload) > 0xffff:
                    raise ValueError('a standard speed block is at most 65535 bytes')
                first = min(pause, 0xffff)
                if nxt == 'p4':
                    pilot = 8063 if it.payload[0] < 0x80 else 3223
                    out += b'\x11' + struct.pack(
                        '<HHHHHHBH', p4format.ROM_PILOT, p4format.ROM_SYNC1, p4format.ROM_SYNC2,
                        p4format.ROM_ZERO, p4format.ROM_ONE, pilot, 8, first)
                    out += struct.pack('<I', len(it.payload))[:3] + it.payload
                else:
                    out += b'\x10' + struct.pack('<HH', first, len(it.payload)) + it.payload
                pause -= first
            elif it.kind == 'p4':
                blk = it.payload
                for pilot, ph, sync, frame in blk.chunk_pulses():
                    _tzx_tone(out, ph, pilot)
                    _tzx_pulses(out, sync)
                    if data_mode == 'pulses':
                        for i in range(0, len(frame), 255):
                            _tzx_pulses(out, frame[i:i + 255])
                    else:
                        _tzx_generalized(out, frame, blk.profile.halves)
            while pause > 0:
                n = min(pause, 0xffff)
                out += b'\x20' + struct.pack('<H', n)
                pause -= n
        with open(path, 'wb') as f:
            f.write(out)

    # ---- PZX 1.0
    def write_pzx(self, path):
        # A PULS block starts low and each pulse toggles the level; a PAUS
        # block states its own level. Every pulse must end in an edge: a pause
        # takes the level opposite to the last pulse (a ROM block's last pulse
        # is low, and without the edge the ROM loses the block's last bit), and
        # a block that follows a low pulse directly starts with a zero-length
        # pulse, which makes its first real pulse high.
        out = bytearray(_pzx_block(b'PZXT', bytes([1, 0])))
        level, in_pause = None, False   # level of what was written last
        for it in self.items:
            pulses = it.pulses()
            if pulses:
                if level == 0 and not in_pause:
                    pulses = [0] + pulses
                out += _pzx_block(b'PULS', _pzx_pulses(pulses))
                level, in_pause = (len(pulses) - 1) % 2, False
            t = it.pause_ms * TSTATES_PER_MS
            if t > 0:
                if not in_pause:
                    level = 1 - level if level is not None else 0
                in_pause = True
            while t > 0:
                n = min(t, 0x7fffffff)
                out += _pzx_block(b'PAUS', struct.pack('<I', n | level << 31))
                t -= n
        with open(path, 'wb') as f:
            f.write(out)

    # ---- WAV
    def render(self, rate=44100):
        """Box-filtered square wave: one integer per sample, the time-weighted
        average of the level (-1, 0 silence, +1) scaled by CLOCK."""
        n = -(-self.total_tstates() * rate // CLOCK)
        acc = array('q', bytes(8 * n))
        pos = 0                                     # in T-states * rate
        level = 1                                   # the first pulse after silence is high
        for it in self.items:
            for p in it.pulses():
                end = pos + p * rate
                _paint(acc, level, pos, end)
                pos, level = end, -level
            if it.pause_ms:
                pos += it.pause_ms * TSTATES_PER_MS * rate
                level = 1
        return acc

    def write_wav(self, path, rate=44100, bits=8, invert=False):
        if bits not in (8, 16):
            raise ValueError('bits is 8 or 16')
        sign = -1 if invert else 1
        if bits == 8:
            class Table(dict):
                def __missing__(self, v):
                    self[v] = r = 128 + round(sign * WAV_AMPLITUDE * 127 * v / CLOCK)
                    return r
            pcm = bytes(map(Table().__getitem__, self.render(rate)))
        else:
            class Table(dict):
                def __missing__(self, v):
                    self[v] = r = round(sign * WAV_AMPLITUDE * 32767 * v / CLOCK)
                    return r
            samples = array('h', map(Table().__getitem__, self.render(rate)))
            if sys.byteorder == 'big':
                samples.byteswap()
            pcm = samples.tobytes()
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt '
                    + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * bits // 8,
                                  bits // 8, bits)
                    + b'data' + struct.pack('<I', len(pcm)) + pcm)


def _paint(acc, level, s, e):
    """Add `level` over [s, e) (T-states * rate) to the per-sample sums."""
    ks, rs = divmod(s, CLOCK)
    ke, re_ = divmod(e, CLOCK)
    if ks == ke:
        acc[ks] += level * (e - s)
        return
    if rs:
        acc[ks] += level * (CLOCK - rs)
        ks += 1
    if ke > ks:
        acc[ks:ke] = array('q', [level * CLOCK]) * (ke - ks)
    if re_:
        acc[ke] += level * re_


# ---------------------------------------------------------------- TZX helpers

def _tzx_tone(out, length, count):
    while count > 0:
        n = min(count, 0xffff)
        out += b'\x12' + struct.pack('<HH', length, n)
        count -= n


def _tzx_pulses(out, pulses):
    if not 1 <= len(pulses) <= 255 or max(pulses) > 0xffff:
        raise ValueError('a TZX pulse sequence holds 1..255 pulses of up to 65535 T')
    out += b'\x13' + bytes([len(pulses)]) + struct.pack(f'<{len(pulses)}H', *pulses)


def _tzx_generalized(out, frame, halves):
    """ID 0x19 with no pilot/sync table and 4 data symbols, each two pulses of
    the symbol's half length, 2 bits per symbol, MSB first."""
    syms = []
    for a, b in zip(frame[0::2], frame[1::2]):
        if a != b or a not in halves:
            raise ValueError('frame is not made of symbol pulse pairs')
        syms.append(halves.index(a))
    stream = bytearray((len(syms) + 3) // 4)
    for i, s in enumerate(syms):
        stream[i // 4] |= s << (6 - 2 * (i % 4))
    table = b''.join(struct.pack('<BHH', 0, h, h) for h in halves)  # flags 0: toggle
    body = (struct.pack('<HIBBIBB', 0,              # pause after
                        0, 0, 0,                    # TOTP, NPP, ASP: no pilot/sync
                        len(syms), 2, len(halves))  # TOTD, NPD, ASD
            + table + bytes(stream))
    out += b'\x19' + struct.pack('<I', len(body)) + body


# ---------------------------------------------------------------- PZX helpers

def _pzx_block(tag, data):
    return tag + struct.pack('<I', len(data)) + data


def _pzx_pulses(pulses):
    """PULS data. A pulse is [count word, 0x8000|n] [duration]; a duration of
    0x8000 or more is two words, 0x8000|high 15 bits then low 16 bits, and
    always follows a count word so the first word is not taken for a duration
    that is really a count."""
    words = []
    for d, run in itertools.groupby(pulses):
        n = len(list(run))
        if not 0 <= d <= 0x7fffffff:
            raise ValueError('PZX pulse duration out of range')
        while n > 0:
            c = min(n, 0x7fff)
            if c > 1 or d >= 0x8000:
                words.append(0x8000 | c)
            if d >= 0x8000:
                words += [0x8000 | d >> 16, d & 0xffff]
            else:
                words.append(d)
            n -= c
    return struct.pack(f'<{len(words)}H', *words)


# ---------------------------------------------------------------- CLI

def _int(s):
    s = s.strip()
    if s.startswith('$'):
        return int(s[1:], 16)
    return int(s, 0)


class _Ordered(argparse.Action):
    def __call__(self, parser, ns, values, option_string=None):
        ns.items.append((self.dest, values))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build a TZX, PZX or WAV tape of ROM and P4 blocks.')
    ap.add_argument('output', help='OUTPUT.tzx, .pzx or .wav')
    ap.add_argument('--profile', default='570', choices=sorted(p4format.PROFILES))
    ap.add_argument('--rate', type=int, default=44100, help='WAV sample rate')
    ap.add_argument('--bits', type=int, default=8, choices=(8, 16), help='WAV sample size')
    ap.add_argument('--invert', action='store_true', help='WAV: flip polarity')
    ap.add_argument('--tzx-data', default='pulses', choices=('pulses', 'generalized'))
    ap.add_argument('--map', metavar='FILE', help='also write the tape map: .json, or .inc for an assembler table')
    ap.add_argument('--tap', action=_Ordered, metavar='FILE')
    ap.add_argument('--basic', action=_Ordered, metavar='NAME:FILE.bas[:AUTOSTART]')
    ap.add_argument('--code', action=_Ordered, metavar='NAME:START:FILE')
    ap.add_argument('--p4', action=_Ordered, metavar='ID:FILE[:GROUP]')
    ap.add_argument('--pause', action=_Ordered, metavar='MS')
    ap.add_argument('--lead-pilot', action=_Ordered, metavar='N')
    ap.add_argument('--chunk-pilot', action=_Ordered, metavar='N')
    ap.set_defaults(items=[])
    args = ap.parse_args(argv)

    ext = os.path.splitext(args.output)[1].lower()
    if ext not in ('.tzx', '.pzx', '.wav'):
        ap.error('output must end in .tzx, .pzx or .wav')

    tape = Tape()
    lead = chunk = None
    for kind, val in args.items:
        if kind == 'tap':
            tape.rom_tap(val)
        elif kind == 'basic':
            parts = val.split(':')
            if len(parts) not in (2, 3):
                ap.error('--basic wants NAME:FILE.bas[:AUTOSTART]')
            with open(parts[1]) as f:
                tape.rom_basic(parts[0], f.read(), _int(parts[2]) if len(parts) == 3 else None)
        elif kind == 'code':
            parts = val.split(':', 2)
            if len(parts) != 3:
                ap.error('--code wants NAME:START:FILE')
            with open(parts[2], 'rb') as f:
                tape.rom_code(parts[0], _int(parts[1]), f.read())
        elif kind == 'p4':
            parts = val.split(':')
            if len(parts) not in (2, 3):
                ap.error('--p4 wants ID:FILE[:GROUP]')
            with open(parts[1], 'rb') as f:
                tape.p4(f.read(), _int(parts[0]), _int(parts[2]) if len(parts) == 3 else 0,
                        args.profile, lead_pilot=lead, chunk_pilot=chunk)
        elif kind == 'pause':
            tape.pause(_int(val))
        elif kind == 'lead_pilot':
            lead = _int(val)
        elif kind == 'chunk_pilot':
            chunk = _int(val)

    if ext == '.tzx':
        tape.write_tzx(args.output, args.tzx_data)
    elif ext == '.pzx':
        tape.write_pzx(args.output)
    else:
        tape.write_wav(args.output, args.rate, args.bits, args.invert)
    if args.map:
        tape.write_map(args.map)
    print(f'{args.output}: {tape.duration():.1f} s')
    return 0


if __name__ == '__main__':
    sys.exit(main())
