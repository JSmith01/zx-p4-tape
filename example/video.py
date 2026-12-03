#!/usr/bin/env python3
"""Film the demo (example/make_example.py) on the Z80 core: a 48K boots,
LOAD "" is typed, the tape plays to it, the show runs for a while, SPACE
ends it. The tape is the TZX's pulses, as an emulator plays them. --rom
films the baseline, the same demo with its screen and block in the ROM
format. Writes the frames and the sound for example/encode_video.swift:

    python3 example/video.py [--rom] [--show-seconds 30] [--out build/video/p4]
    swiftc -O example/encode_video.swift -o build/encode_video
    build/encode_video build/video/p4 build/videos/p4-570.mov

(make videos films both into build/videos/.) The experiment branches film their
formats with copies of this script.

OUT/frames.bin  360 x 270 pictures (the screen and its border), 16-colour
                indices, raw deflate, 50 a second; a picture equal to the one
                before is a 0 byte
OUT/sound.wav   48 kHz 16-bit stereo: the tape and the speaker

Time: one frame of the 48K (69888 T) is one video frame, 1/50 s, and the
sound uses the same clock, so they stay in step (the machine runs 0.16% slow,
which nobody hears).
"""

import argparse
import array
import json
import math
import os
from pathlib import Path
import struct
import sys
import wave
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools'), str(ROOT / 'example'),
                str(ROOT / 'example' / 'w87')]

import channel                                          # noqa: E402
import harness                                          # noqa: E402
import make_example                                     # noqa: E402
from z80 import Z80                                     # noqa: E402

TOOLS = Path(os.environ.get('TOOLS_PATH', ROOT.parent / 'zx3d' / '.tools'))
ROM = Path(os.environ.get('ZX_ROM48', TOOLS / 'zesarux' / '48.rom'))
SJASMPLUS = os.environ.get('SJASMPLUS', str(TOOLS / 'sjasmplus' / 'sjasmplus'))
ZX0 = os.environ.get('ZX0', str(TOOLS / 'z88dk' / 'bin' / 'z88dk-zx0'))
FRAME = 69888
FPS = 50
RATE = 48000
W, H = 360, 270                 # 256 x 192 and a border of 52 and 39
BX, BY = 52, 39
FIRST_LINE = 64 - BY            # the scan line at the top of the picture
LINE = 224
LAST_K, FLAGS = 23560, 23611
KEYS = [0xef, 0x22, 0x22, 0x0d]  # LOAD "" ENTER


def ink_paper_table():
    t = {}
    for b in range(256):
        for ink in range(16):
            for paper in range(16):
                t[b << 8 | ink << 4 | paper] = bytes(ink if b & (0x80 >> k) else paper for k in range(8))
    return t


ROWS = [(y & 0xc0) << 5 | (y & 7) << 8 | (y & 0x38) << 2 for y in range(192)]


def picture(mem, borders, flash, table):
    """borders: the border colour of each of the H lines."""
    out = bytearray()
    for line in range(BY):
        out += bytes([borders[line]]) * W
    for y in range(192):
        b = borders[BY + y]
        row = bytearray([b]) * BX
        base = 0x4000 + ROWS[y]
        abase = 0x5800 + (y >> 3) * 32
        for x in range(32):
            a = mem[abase + x]
            br = (a & 0x40) >> 3
            ink, paper = (a & 7) | br, ((a >> 3) & 7) | br
            if a & 0x80 and flash:
                ink, paper = paper, ink
            row += table[mem[base + x] << 8 | ink << 4 | paper]
        row += bytes([b]) * BX
        out += row
    for line in range(BY + 192, H):
        out += bytes([borders[line]]) * W
    return bytes(out)


def tape_pulses(tape):
    """The whole tape as one pulse list, each pause as one long pulse."""
    pulses = []
    for item in tape.items:
        pulses += item.pulses()
        if item.pause_ms:
            pulses.append(item.pause_ms * 3500)
    return pulses


def film(show_seconds, out, rom):
    build = out / 'demo'
    tape = make_example.build(build, SJASMPLUS, ZX0, rom=rom)
    sym = {}
    for line in (build / 'demo.sym').read_text().splitlines():
        name, _, val = line.partition(': EQU ')
        if val:
            sym[name.strip()] = int(val, 16)
    pulses = tape_pulses(tape)

    outs = []                                           # (t, value) of every OUT to $FE

    def port_out(port, value, t):
        if port & 1 == 0:
            outs.append((t, value))

    cpu = Z80(machine='48k', port_out=port_out)
    cpu.mem[0:16384] = ROM.read_bytes()
    table = ink_paper_table()

    tape_edges, tape_first = [], False
    ear = None
    keys_at = [int(s * FPS) for s in (3.0, 3.5, 3.8, 5.0)]    # LOAD, ", ", a pause, ENTER
    show_from = end_at = None
    state = {'space': False}
    cpu.port_in = harness.Space(lambda port, t: ear(port, t) if ear else 0xff,
                                lambda: state['space'], FRAME)

    frames = open(out / 'frames.bin', 'wb')
    last_pic, border, out_i = None, 0, 0
    k = 0
    while True:
        start, end = k * FRAME, (k + 1) * FRAME
        if k in keys_at:                                # one key a time, as typed
            cpu.mem[LAST_K] = KEYS[keys_at.index(k)]
            cpu.mem[FLAGS] |= 0x20
            if KEYS[keys_at.index(k)] == 0x0d:          # the tape starts after ENTER
                edges, tape_first, _ = channel.ideal(pulses, clock=channel.CLOCK_48, lead=0.5)
                tape_edges = [e + cpu.t for e in edges]
                ear = harness.Ear(tape_edges, tape_first)
                cpu.mem[sym['result']] = 0xff           # the ROM's start-up cleared it; the code sets it
        cpu.run(frozenset(), end)
        # the picture as the frame ends, the border line by line from the OUTs
        borders, j = [], out_i
        for line in range(H):
            t = start + (FIRST_LINE + line) * LINE
            while j < len(outs) and outs[j][0] <= t:
                border = outs[j][1] & 7
                j += 1
            borders.append(border)
        while j < len(outs) and outs[j][0] <= end:
            border = outs[j][1] & 7
            j += 1
        out_i = j
        pic = picture(cpu.mem, borders, (k // 16) & 1, table)
        if pic == last_pic:
            frames.write(b'\0')
        else:
            deflate = zlib.compressobj(1, zlib.DEFLATED, -15)
            body = deflate.compress(pic) + deflate.flush()
            frames.write(b'\1' + struct.pack('<I', len(body)) + body)
            last_pic = pic
        if cpu.iff1:
            harness.interrupt(cpu)
        k += 1
        if show_from is None and ear is not None and cpu.mem[sym['result']] == 0:
            show_from = k
            print(f'show from {k / FPS:.1f} s', flush=True)
        if show_from is not None and k == show_from + show_seconds * FPS:
            state['space'] = True
            end_at = k + int(3 * FPS)
        if end_at is not None and k >= end_at:
            break
        if k > 300 * FPS:
            raise RuntimeError('the show never started')
        if k % (10 * FPS) == 0:
            print(f'{k / FPS:.0f} s', flush=True)
    frames.close()
    return k, outs, tape_edges, tape_first, show_from


# ---------------------------------------------------------------- sound

def render(events, first_level, n, t_per_sample):
    """Box-filtered levels (+1/-1) at each sample: events are the T-states
    where the level flips."""
    out = array.array('d', bytes(8 * n))
    level = first_level                                 # 1 or 0
    i, m = 0, len(events)
    for s in range(n):
        a, b = s * t_per_sample, (s + 1) * t_per_sample
        acc, t = 0.0, a
        while i < m and events[i] < b:
            e = max(events[i], a)
            acc += level * (e - t)
            t = e
            level = 1 - level
            i += 1
        acc += level * (b - t)
        out[s] = acc / t_per_sample
    return out


def biquad_lowpass(x, fc, q=0.7071):
    w = 2 * math.pi * fc / RATE
    alpha = math.sin(w) / (2 * q)
    c = math.cos(w)
    b0, b1, b2 = (1 - c) / 2, 1 - c, (1 - c) / 2
    a0, a1, a2 = 1 + alpha, -2 * c, 1 - alpha
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    y = array.array('d', bytes(8 * len(x)))
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x):
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        y[i] = o
    return y


def dc_block(x, fc=20.0):
    r = math.exp(-2 * math.pi * fc / RATE)
    y = array.array('d', bytes(8 * len(x)))
    px = py = 0.0
    for i, v in enumerate(x):
        py = v - px + r * py
        px = v
        y[i] = py
    return y


def sound(n_frames, outs, tape_edges, tape_first, path):
    n = n_frames * RATE // FPS
    tps = FRAME * FPS / RATE                            # T-states a sample
    speaker, level = [], 0
    for t, v in outs:                                   # bit 4 drives the speaker
        b = v >> 4 & 1
        if b != level:
            speaker.append(t)
            level = b
    print('sound: rendering', flush=True)
    tape = render(tape_edges, 1 if tape_first else 0, n, tps)
    beep = render(speaker, 0, n, tps)
    print('sound: filtering', flush=True)
    tape = dc_block(biquad_lowpass(tape, 9000))
    beep = dc_block(biquad_lowpass(biquad_lowpass(beep, 7000), 7000))
    mix = array.array('d', (0.5 * a + b for a, b in zip(tape, beep)))   # the tape a little quieter
    peak = max(max(mix), -min(mix))
    gain = 0.89 / peak                                  # -1 dBFS
    pcm = array.array('h', bytes(4 * n))
    for i, v in enumerate(mix):
        pcm[2 * i] = pcm[2 * i + 1] = int(round(v * gain * 32767))
    print(f'sound: peak before gain {peak:.3f}, gain {gain:.2f}', flush=True)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return peak


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--show-seconds', type=int, default=30)
    p.add_argument('--rom', action='store_true', help='film the baseline, the demo in the ROM format')
    p.add_argument('--out', help='build/video/p4, or build/video/rom with --rom')
    a = p.parse_args()
    out = Path(a.out or ROOT / 'build' / 'video' / ('rom' if a.rom else 'p4'))
    out.mkdir(parents=True, exist_ok=True)
    n, outs, tape_edges, tape_first, show_from = film(a.show_seconds, out, a.rom)
    peak = sound(n, outs, tape_edges, tape_first, out / 'sound.wav')
    (out / 'video.json').write_text(json.dumps({'width': W, 'height': H, 'fps': FPS, 'frames': n,
                                                'show_from_s': show_from / FPS, 'sound_peak': peak}) + '\n')
    print(f'{n} frames ({n / FPS:.1f} s), the show from {show_from / FPS:.1f} s, sound peak {peak:.2f}')


if __name__ == '__main__':
    main()
