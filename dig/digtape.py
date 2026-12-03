#!/usr/bin/env python3
"""Write a tape of standard (ROM) blocks and digital max-speed blocks, as a
WAV (44.1 or 48 kHz, 16 bits, band-limited), TZX or PZX.

    digtape.py OUT.(wav|tzx|pzx) [--profile A3] [--rom-timing F10] [--rate 44100]
               [--clock 48|128|HZ] [--no-precomp] ITEMS...

Items, in order:
    --tap FILE                every block of a .tap, as ROM blocks
    --basic NAME:FILE.bas[:AUTOSTART]
    --code NAME:START:FILE    a ROM code block (START decimal, $hex or 0xhex)
    --dig FILE                a digital block of the file's bytes
    --pause MS                silence

The WAV puts every edge at its exact time between samples (a windowed-sinc
step) and moves each one so that the wave crosses zero where the format
says (sim/digital.py's precompensation). TZX and PZX carry whole T-states
for emulators. --clock scales a WAV's timing for one machine: lengths are
written in T-states at 3.5 MHz, so --clock 128 makes them exact on a 128K
and 1.3% long on a 48K; the loader's thresholds sit midway, so the default
(3.5 MHz) is already within 0.7% of both.
"""

import argparse
import os
import struct
import sys
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'tools'), os.path.join(HERE, '..', 'sim')]
import digformat                                    # noqa: E402
import digital                                      # noqa: E402
import p4format                                     # noqa: E402
import p4tape                                       # noqa: E402
import romfast                                      # noqa: E402

CLOCK = digformat.CLOCK


class DigBlock:
    def __init__(self, data, profile=digformat.DEFAULT, pilot=digformat.PILOT):
        self.data = bytes(data)
        self.profile = digformat.profile(profile)
        self.pilot = pilot
        self._pulses = digformat.block_pulses(self.data, self.profile, pilot)

    def pulses(self):
        return self._pulses


class Tape(p4tape.Tape):
    """p4tape.Tape with digital blocks in place of P4 blocks, and its ROM
    blocks at one of dig/romfast.py's timings ('standard' is the ROM's own)."""

    def __init__(self, rom_timing='standard'):
        super().__init__()
        self.rom_timing = romfast.timing(rom_timing)

    def rom(self, block_bytes, pause_ms=1000):
        super().rom(block_bytes, pause_ms)
        self.items[-1]._pulses = romfast.block_pulses(self.items[-1].payload, self.rom_timing)

    def rom_basic(self, name, text, autostart=None, pause_ms=1000, rem_code=None, header_pause_ms=None):
        """header_pause_ms: the pause after the header, if not pause_ms."""
        super().rom_basic(name, text, autostart, pause_ms, rem_code)
        if header_pause_ms is not None:
            self.items[-2].pause_ms = header_pause_ms

    def dig(self, data, profile=digformat.DEFAULT, pause_ms=1000, pilot=digformat.PILOT):
        it = p4tape._Item('dig', DigBlock(data, profile, pilot), pause_ms)
        it._pulses = it.payload.pulses()
        self.items.append(it)

    def map(self):
        out, t = [], 0
        for it in self.items:
            n = sum(it.pulses())
            if it.kind == 'dig':
                out.append({'kind': 'dig', 'length': len(it.payload.data), 'profile': it.payload.profile.name,
                            'start': t / CLOCK, 'end': (t + n) / CLOCK})
            t += n + it.pause_ms * p4tape.TSTATES_PER_MS
        return out

    def pulse_list(self):
        """The whole tape as one pulse list, pauses as None."""
        out = []
        for it in self.items:
            out.append(it.pulses())
            if it.pause_ms:
                out.append(None)
        return out

    def write_tzx(self, path):
        out = bytearray(b'ZXTape!\x1a\x01\x14')
        for it in self.items:
            pause = it.pause_ms
            if it.kind == 'rom':
                # as a turbo block, so that emulators play it in real time
                # (and at this timing) and run on into the digital block
                t = self.rom_timing
                first = min(pause, 0xffff)
                out += b'\x11' + struct.pack('<HHHHHHBH', t.pilot, t.sync1, t.sync2, t.zero, t.one,
                                             t.pilot_count(it.payload[0]), 8, first)
                out += struct.pack('<I', len(it.payload))[:3] + it.payload
                pause -= first
            elif it.kind == 'dig':
                pulses = [int(round(p)) for p in it.pulses()]
                for i in range(0, len(pulses), 255):
                    p4tape._tzx_pulses(out, pulses[i:i + 255])
            while pause > 0:
                n = min(pause, 0xffff)
                out += b'\x20' + struct.pack('<H', n)
                pause -= n
        with open(path, 'wb') as f:
            f.write(out)

    def write_pzx(self, path):
        saved = [it._pulses for it in self.items]
        for it in self.items:
            if it.kind == 'dig':
                it._pulses = [int(round(p)) for p in it.pulses()]
        try:
            super().write_pzx(path)
        finally:
            for it, p in zip(self.items, saved):
                it._pulses = p

    def samples(self, rate=44100, clock=CLOCK, precomp=True, amplitude=0.5):
        """16-bit samples of the whole tape. Each item's pulses are rendered
        band-limited (whole samples for a W profile) and pauses are silence."""
        out = array('h')
        q = 32767
        for it in self.items:
            pulses = it.pulses()
            if pulses:
                bl = not (it.kind == 'dig' and not it.payload.profile.bandlimit)
                x = digital.render(pulses, rate, amplitude, clock=clock, lead=0.002, tail=0.002,
                                   bandlimit=bl, quantize=16, precomp=precomp and bl)
                out.extend(int(round(v * q)) for v in x)
            if it.pause_ms:
                out.extend([0] * int(it.pause_ms * rate / 1000))
        return out

    def write_wav(self, path, rate=44100, clock=CLOCK, precomp=True, invert=False):
        s = self.samples(rate, clock, precomp)
        if invert:
            s = array('h', (-v for v in s))
        if sys.byteorder == 'big':
            s.byteswap()
        pcm = s.tobytes()
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt '
                    + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16)
                    + b'data' + struct.pack('<I', len(pcm)) + pcm)


def read_wav(path):
    """(rate, samples as floats in [-1, 1]) of a 16-bit mono WAV."""
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
        raise ValueError('not a WAV')
    i, rate, data = 12, None, None
    while i + 8 <= len(raw):
        tag, n = raw[i:i + 4], struct.unpack('<I', raw[i + 4:i + 8])[0]
        body = raw[i + 8:i + 8 + n]
        if tag == b'fmt ':
            fmt, ch, rate, _, _, bits = struct.unpack('<HHIIHH', body[:16])
            if fmt != 1 or ch != 1 or bits != 16:
                raise ValueError('only 16-bit mono PCM')
        elif tag == b'data':
            data = array('h')
            data.frombytes(body)
            if sys.byteorder == 'big':
                data.byteswap()
        i += 8 + n + (n & 1)
    return rate, [v / 32767 for v in data]


def _clock(s):
    return {'48': digital.CLOCK_48, '128': digital.CLOCK_128}.get(s) or float(s)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('out')
    ap.add_argument('--profile', default=digformat.DEFAULT, choices=sorted(digformat.PROFILES))
    ap.add_argument('--rom-timing', default='standard', choices=list(romfast.TIMINGS),
                    help="the ROM blocks' timing (dig/romfast.py)")
    ap.add_argument('--rate', type=int, default=44100)
    ap.add_argument('--clock', type=_clock, default=CLOCK,
                    help='scale the WAV for this machine clock: 48, 128 or Hz (default 3.5 MHz)')
    ap.add_argument('--no-precomp', action='store_true')
    ap.add_argument('--invert', action='store_true')
    items = []

    class Item(argparse.Action):
        def __call__(self, parser, ns, value, opt=None):
            items.append((self.dest, value))
    for name in ('tap', 'basic', 'code', 'dig', 'pause'):
        ap.add_argument('--' + name, action=Item, dest=name)
    args = ap.parse_args(argv)
    tape = Tape(args.rom_timing)
    for kind, value in items:
        if kind == 'tap':
            tape.rom_tap(value)
        elif kind == 'basic':
            parts = value.split(':')
            with open(parts[1]) as f:
                text = f.read()
            tape.rom_basic(parts[0], text, int(parts[2]) if len(parts) > 2 else None)
        elif kind == 'code':
            name, start, path = value.split(':', 2)
            with open(path, 'rb') as f:
                tape.rom_code(name, p4tape._int(start), f.read())
        elif kind == 'dig':
            with open(value, 'rb') as f:
                tape.dig(f.read(), args.profile)
        elif kind == 'pause':
            tape.pause(int(value))
    ext = os.path.splitext(args.out)[1].lower()
    if ext == '.wav':
        tape.write_wav(args.out, args.rate, args.clock, not args.no_precomp, args.invert)
    elif ext == '.tzx':
        tape.write_tzx(args.out)
    elif ext == '.pzx':
        tape.write_pzx(args.out)
    else:
        ap.error('OUT must end in .wav, .tzx or .pzx')
    print(f'{args.out}: {tape.duration():.2f} s')


if __name__ == '__main__':
    main()
