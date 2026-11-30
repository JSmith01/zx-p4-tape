#!/usr/bin/env python3
"""Tests for tools/zxtap.py and tools/p4tape.py: python3 tests/test_p4tape.py

The readers below are written from the TZX 1.20, PZX 1.0 and WAV formats, not
from the writers, and recover the pulses of every block from the files.
"""

import math
import os
import random
import struct
import subprocess
import sys
import tempfile
import traceback
import wave
from array import array
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import p4format                                     # noqa: E402
import p4tape                                       # noqa: E402
import zxtap                                        # noqa: E402

CLOCK = p4format.CLOCK


# ---------------------------------------------------------------- readers

def read_tzx(path):
    """[('std', block_bytes, pause_ms) | ('pulses', [T...], pause_ms)]: pulse
    blocks pile up until a pause; a pause with nothing pending lengthens the
    previous event's."""
    raw = open(path, 'rb').read()
    assert raw[:8] == b'ZXTape!\x1a' and raw[8:10] == bytes([1, 20]), 'TZX header'
    i, events, acc, kinds = 10, [], [], []

    def pause(ms):
        nonlocal acc
        if acc:
            events.append(['pulses', acc, ms])
            acc = []
        elif events:
            events[-1][2] += ms
        else:
            raise AssertionError('pause before anything')

    while i < len(raw):
        bid = raw[i]
        kinds.append(bid)
        i += 1
        if bid == 0x10:
            ms, n = struct.unpack_from('<HH', raw, i)
            assert not acc, 'standard block in the middle of pulses'
            events.append(['std', raw[i + 4:i + 4 + n], ms])
            i += 4 + n
        elif bid == 0x11:
            # Only a ROM block at ROM timings is expected here.
            *timing, pilot, bits, ms = struct.unpack_from('<HHHHHHBH', raw, i)
            n = int.from_bytes(raw[i + 15:i + 18], 'little')
            data = raw[i + 18:i + 18 + n]
            assert not acc, 'turbo block in the middle of pulses'
            assert timing == [p4format.ROM_PILOT, p4format.ROM_SYNC1, p4format.ROM_SYNC2,
                              p4format.ROM_ZERO, p4format.ROM_ONE], 'turbo block timings'
            assert pilot == (8063 if data[0] < 0x80 else 3223) and bits == 8
            events.append(['std', data, ms])
            i += 18 + n
        elif bid == 0x12:
            length, count = struct.unpack_from('<HH', raw, i)
            acc += [length] * count
            i += 4
        elif bid == 0x13:
            n = raw[i]
            acc += struct.unpack_from(f'<{n}H', raw, i + 1)
            i += 1 + 2 * n
        elif bid == 0x19:
            (blen,) = struct.unpack_from('<I', raw, i)
            end = i + 4 + blen
            ms, totp, npp, asp, totd, npd, asd = struct.unpack_from('<HIBBIBB', raw, i + 4)
            assert totp == 0, 'this reader has no pilot/sync support'
            p = i + 4 + 14
            asd = asd or 256
            table = []
            for _ in range(asd):
                flags = raw[p]
                assert flags & 3 == 0, 'symbols should toggle'
                table.append([x for x in struct.unpack_from(f'<{npd}H', raw, p + 1) if x])
                p += 1 + 2 * npd
            nbits = max(1, math.ceil(math.log2(asd)))
            assert p + math.ceil(totd * nbits / 8) == end, 'block length'
            bitpos = 0
            for _ in range(totd):
                v = 0
                for _ in range(nbits):
                    v = v << 1 | raw[p + bitpos // 8] >> (7 - bitpos % 8) & 1
                    bitpos += 1
                acc += table[v]
            if ms:
                pause(ms)
            i = end
        elif bid == 0x20:
            (ms,) = struct.unpack_from('<H', raw, i)
            assert ms, 'stop-the-tape pause not expected'
            pause(ms)
            i += 2
        else:
            raise AssertionError(f'unexpected TZX block {bid:#x}')
    if acc:
        events.append(['pulses', acc, 0])
    return [tuple(e) for e in events], kinds


def pzx_decode_pulses(data):
    """PULS data as in the PZX spec."""
    out, i = [], 0
    while i < len(data):
        count = 1
        (duration,) = struct.unpack_from('<H', data, i)
        i += 2
        if duration > 0x8000:
            count = duration & 0x7fff
            (duration,) = struct.unpack_from('<H', data, i)
            i += 2
        if duration >= 0x8000:
            duration &= 0x7fff
            duration <<= 16
            duration |= struct.unpack_from('<H', data, i)[0]
            i += 2
        out += [duration] * count
    return out


def read_pzx(path):
    """[('pulses', [T...], pause_ms)]: PULS blocks pile up until a PAUS."""
    raw = open(path, 'rb').read()
    i, events, acc, tags = 0, [], [], []
    while i < len(raw):
        tag, size = raw[i:i + 4], struct.unpack_from('<I', raw, i + 4)[0]
        body = raw[i + 8:i + 8 + size]
        assert len(body) == size
        tags.append(tag)
        if i == 0:
            assert tag == b'PZXT' and body[:2] == bytes([1, 0]), 'PZXT header'
        elif tag == b'PULS':
            block = pzx_decode_pulses(body)
            acc += block
            last_low = len(block) % 2 == 1      # each PULS starts low
        elif tag == b'PAUS':
            (v,) = struct.unpack('<I', body)
            t = v & 0x7fffffff
            assert t % 3500 == 0
            if acc:
                # The pause level must differ from the last pulse's, or
                # nothing ends that pulse.
                assert bool(v >> 31) == last_low, 'PAUS level leaves the last pulse open'
                events.append(['pulses', acc, t // 3500])
                acc = []
            else:
                events[-1][2] += t // 3500
        else:
            raise AssertionError(f'unexpected PZX block {tag!r}')
        i += 8 + size
    if acc:
        events.append(['pulses', acc, 0])
    return [tuple(e) for e in events], tags


def read_wav(path):
    """(rate, bits, samples centred on zero) of a mono PCM file."""
    with wave.open(path, 'rb') as w:
        assert w.getnchannels() == 1 and w.getcomptype() == 'NONE'
        rate, width, n = w.getframerate(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        return rate, 8, [b - 128 for b in raw]
    a = array('h')
    a.frombytes(raw)
    if sys.byteorder == 'big':
        a.byteswap()
    return rate, 16, list(a)


def wav_regions(v):
    """Edges, in samples, of each stretch of signal between silences (4 or
    more exact zeros): the start of the first pulse, every sign change (linear
    interpolation between sample centres) and the end of the last pulse."""
    spans, start, zeros = [], None, 0
    for k, x in enumerate(v):
        if x:
            zeros = 0
            if start is None:
                start = k
        else:
            zeros += 1
            if zeros == 4 and start is not None:
                spans.append((start, k - 3))
                start = None
    if start is not None:
        spans.append((start, len(v)))
    out = []
    for s, e in spans:
        f = min(1.0, abs(v[s]) / abs(v[s + 1]))
        edges = [s + 1 - f]
        sign, signs = 0, []
        for x in v[s:e]:
            sign = (x > 0) - (x < 0) or sign
            signs.append(sign)
        for i in range(len(signs) - 1):
            if signs[i] != signs[i + 1]:
                a, b = abs(v[s + i]), abs(v[s + i + 1])
                edges.append(s + i + 0.5 + a / (a + b))
        f = min(1.0, abs(v[e - 1]) / abs(v[e - 2]))
        edges.append(e - 1 + f)
        out.append(edges)
    return out


# ---------------------------------------------------------------- the tape under test

def sample_tape():
    """(Tape, expected) with expected = [('std', block, pause_ms) | ('pulses',
    pulses, pause_ms)] as the format reader should find them."""
    rng = random.Random(4)
    a, b, c = (bytes(rng.randrange(256) for _ in range(n)) for n in (700, 300, 100))
    t = p4tape.Tape()
    hdr, dat = zxtap.code_blocks('P4LOAD', 32768, bytes(range(40)))
    t.rom_code('P4LOAD', 32768, bytes(range(40)), pause_ms=500)
    t.p4(a, 1, group=2, pause_ms=300)
    t.pause(200)
    t.p4(b, 0xa5, profile='855', pause_ms=0, lead_pilot=300, chunk_pilot=40)
    t.p4(c, 3, profile='427', pause_ms=100, lead_pilot=50)
    expected = [
        ('std', hdr, 500), ('std', dat, 500),
        ('pulses', p4format.block_pulses(a, 1, 2), 500),
        ('pulses', p4format.block_pulses(b, 0xa5, 0, p4format.PROFILES['855'], 300, 40)
         + p4format.block_pulses(c, 3, 0, p4format.PROFILES['427'], 50), 100)]
    return t, expected


def as_pulses(events):
    return [('pulses', p4format.rom_pulses(d), ms) if k == 'std' else (k, d, ms)
            for k, d, ms in events]


def long_pause_tape():
    t = p4tape.Tape()
    blk = zxtap.data_block(b'hello')
    t.rom(blk, pause_ms=70000)
    t.p4(bytes(range(256)) * 2, 9, pause_ms=70000)
    exp = [('std', blk, 70000), ('pulses', p4format.block_pulses(bytes(range(256)) * 2, 9), 70000)]
    return t, exp


# ---------------------------------------------------------------- tests

def test_tap_roundtrip(tmp):
    code = bytes(random.Random(1).randrange(256) for _ in range(300))
    blocks = (zxtap.code_blocks('MYCODE', 0x8000, code)
              + zxtap.basic_blocks('LOADER', '10 BORDER 0', autostart=10))
    path = os.path.join(tmp, 'a.tap')
    zxtap.write_tap(path, blocks)
    back = zxtap.tap_blocks(path)
    assert back == blocks
    for b in back:
        x = 0
        for byte in b:
            x ^= byte
        assert x == 0, 'checksum of a whole block is zero'
    path2 = os.path.join(tmp, 'b.tap')
    zxtap.write_tap(path2, back)
    assert open(path, 'rb').read() == open(path2, 'rb').read()
    hdr = blocks[0]
    assert len(hdr) == 19 and hdr[0] == 0 and hdr[1] == 3
    assert hdr[2:12] == b'MYCODE    ' and struct.unpack('<HHH', hdr[12:18]) == (300, 0x8000, 32768)
    assert blocks[1][0] == 0xff and blocks[1][1:-1] == code
    h = blocks[2]
    assert h[1] == 0 and struct.unpack('<HHH', h[12:18]) == (len(blocks[3]) - 2, 10, len(blocks[3]) - 2)
    assert zxtap.basic_blocks('X', '10 STOP')[0][14:16] == b'\x00\x80'      # no autostart


def test_basic_tokens():
    prog = zxtap.basic_program('10 CLEAR VAL "32767": LOAD "" CODE: RANDOMIZE USR VAL "32768"')
    body = (bytes([0xfd, 0xb0]) + b'"32767":' + bytes([0xef]) + b'""' + bytes([0xaf])
            + b':' + bytes([0xf9, 0xc0, 0xb0]) + b'"32768"' + b'\r')
    assert prog == bytes([0, 10, len(body), 0]) + body, prog.hex()

    # raw bytes in a REM line, CR and all, ahead of the text lines
    code = bytes([0x01, 0x0d, 0xea, 0xff])
    prog = zxtap.basic_program('2 RUN', rem_code={1: code})
    assert prog == bytes([0, 1, 6, 0, 0xea]) + code + b'\r' + bytes([0, 2, 2, 0, 0xf7]) + b'\r', prog.hex()
    try:
        zxtap.basic_program('1 RUN', rem_code={1: code})
    except ValueError:
        pass
    else:
        raise AssertionError('a REM code line and a text line with the same number accepted')

    text = ('20 PAPER 7: INK 0: POKE 23607, 255: LET a = 0.5: PRINT 1E3; 100000; BIN 101; PI\n'
            '30 REM  say "PRINT" 1.5\n'
            '40 IF a<>b THEN GO TO 10\n'
            '50 print "x""y"; at\n')
    l20 = (bytes([0xda]) + b'7' + bytes.fromhex('0e0000070000')
           + b':' + bytes([0xd9]) + b'0' + bytes.fromhex('0e0000000000')
           + b':' + bytes([0xf4]) + b'23607' + bytes.fromhex('0e0000375c00') + b',255'
           + bytes.fromhex('0e0000ff0000')
           + b':' + bytes([0xf1]) + b'a=0.5' + bytes.fromhex('0e8000000000')
           + b':' + bytes([0xf5]) + b'1E3' + bytes.fromhex('0e0000e80300') + b';100000'
           + bytes.fromhex('0e9143500000') + b';' + bytes([0xc4]) + b'101'
           + bytes.fromhex('0e0000050000') + b';' + bytes([0xa7]) + b'\r')
    l30 = bytes([0xea]) + b' say "PRINT" 1.5\r'
    l40 = (bytes([0xfa]) + b'a' + bytes([0xc9]) + b'b' + bytes([0xcb, 0xec]) + b'10'
           + bytes.fromhex('0e00000a0000') + b'\r')
    l50 = bytes([0xf5]) + b'"x""y";' + bytes([0xac]) + b'\r'
    expected = b''.join(struct.pack('>HH', n, 0)[:2] + struct.pack('<H', len(b)) + b
                        for n, b in ((20, l20), (30, l30), (40, l40), (50, l50)))
    got = zxtap.basic_program(text)
    assert got == expected, (got.hex(), expected.hex())
    assert zxtap.number5(Fraction(1, 3)).hex() == '7f2aaaaaab'
    assert zxtap.number5(65535).hex() == '00 00 ff ff 00'.replace(' ', '')
    assert zxtap.number5(65536).hex() == '9100000000'
    for kw, code in (('BORDER', 0xe7), ('PEEK', 0xbe), ('SCREEN$', 0xaa), ('POKE', 0xf4),
                     ('SGN', 0xbc), ('FLASH', 0xdb), ('BRIGHT', 0xdc), ('INVERSE', 0xdd),
                     ('OVER', 0xde), ('PAUSE', 0xf2), ('STOP', 0xe2), ('RUN', 0xf7)):
        assert zxtap.basic_program(f'1 {kw}')[4] == code, kw
    try:
        zxtap.basic_program('10 PRINT "open')
    except ValueError:
        pass
    else:
        raise AssertionError('unterminated string accepted')


def check_events(got, expected, what):
    assert len(got) == len(expected), f'{what}: {len(got)} events, expected {len(expected)}'
    for i, (g, e) in enumerate(zip(got, expected)):
        assert g[0] == e[0], f'{what} event {i}: kind {g[0]} vs {e[0]}'
        assert list(g[1]) == list(e[1]), f'{what} event {i}: payload differs'
        assert g[2] == e[2], f'{what} event {i}: pause {g[2]} vs {e[2]}'


def test_tzx(tmp):
    for mk in (sample_tape, long_pause_tape):
        t, expected = mk()
        for mode in ('pulses', 'generalized'):
            path = os.path.join(tmp, f'{mk.__name__}-{mode}.tzx')
            t.write_tzx(path, data_mode=mode)
            events, kinds = read_tzx(path)
            check_events(events, expected, f'TZX {mode}')
            assert (0x19 in kinds) == (mode == 'generalized')
            # the ROM block leading into P4 is the only turbo block
            data_kinds = [k for k in kinds if k != 0x20]
            turbo = [j for j, k in enumerate(data_kinds) if k == 0x11]
            assert len(turbo) == 1 and data_kinds[turbo[0] + 1] in (0x12, 0x19), 'turbo block placement'
            if mode == 'pulses':
                assert 0x12 in kinds and 0x13 in kinds
    # a lead pilot over 65535 splits into several pure tones
    t = p4tape.Tape()
    t.p4(b'x', 1, lead_pilot=70000)
    path = os.path.join(tmp, 'long-pilot.tzx')
    t.write_tzx(path)
    check_events(read_tzx(path)[0], [('pulses', p4format.block_pulses(b'x', 1, lead_pilot=70000), 1000)], 'TZX')


def test_pzx(tmp):
    for mk in (sample_tape, long_pause_tape):
        t, expected = mk()
        path = os.path.join(tmp, mk.__name__ + '.pzx')
        t.write_pzx(path)
        events, tags = read_pzx(path)
        check_events(events, as_pulses(expected), 'PZX')
        assert tags[0] == b'PZXT' and b'PULS' in tags and b'PAUS' in tags
    # the encoder's word forms, including counts, long pulses and the limits
    pulses = ([7] * 40000 + [100000, 100000, 40000, 0x7fffffff, 0x7fff, 0x8000, 0, 0, 1, 2, 2]
              + [0x8000] * 3 + [5] * 3)
    assert pzx_decode_pulses(p4tape._pzx_pulses(pulses)) == pulses
    assert pzx_decode_pulses(p4tape._pzx_pulses([5])) == [5]
    assert len(p4tape._pzx_pulses([9] * 100)) == 4          # count word + duration


def check_wav(path, expected, rate, bits, what):
    got_rate, got_bits, v = read_wav(path)
    assert (got_rate, got_bits) == (rate, bits)
    regions = wav_regions(v)
    exp_regions, t = [], 0
    for kind, payload, pause in as_pulses(expected):
        edges, x = [t], t
        for p in payload:
            x += p
            edges.append(x)
        exp_regions.append(edges)
        t = x + pause * 3500
    assert len(v) == -(-t * rate // CLOCK), f'{what}: length {len(v)} samples'
    assert len(regions) == len(exp_regions), f'{what}: {len(regions)} regions'
    worst = 0.0
    for got, exp in zip(regions, exp_regions):
        assert len(got) == len(exp), f'{what}: {len(got)} edges, expected {len(exp)}'
        for g, e in zip(got, exp):
            worst = max(worst, abs(g - e * rate / CLOCK))
    assert worst <= 1.0, f'{what}: an edge is {worst:.2f} samples off'
    return worst, v


def test_wav(tmp):
    t, expected = sample_tape()
    for rate, bits in ((44100, 8), (48000, 16), (22050, 8)):
        path = os.path.join(tmp, f'tape-{rate}-{bits}.wav')
        t.write_wav(path, rate=rate, bits=bits)
        worst, v = check_wav(path, expected, rate, bits, f'WAV {rate}/{bits}')
        peak = max(abs(x) for x in v) / (127 if bits == 8 else 32767)
        assert 0.75 <= peak <= 0.85, f'amplitude {peak}'
        print(f'    WAV {rate} Hz {bits} bit: worst edge error {worst:.2f} samples')
    # inverted polarity mirrors every sample around the mid level
    t.write_wav(os.path.join(tmp, 'inv.wav'), rate=44100, bits=8, invert=True)
    _, _, a = read_wav(os.path.join(tmp, 'tape-44100-8.wav'))
    _, _, b = read_wav(os.path.join(tmp, 'inv.wav'))
    assert b == [-x for x in a]
    # the first pulse after silence is high
    assert next(x for x in a if x) > 0
    assert math.isclose(t.duration(), len(a) / 44100, abs_tol=1 / 44100)


def test_cli(tmp):
    d = os.path.join(tmp, 'cli')
    os.mkdir(d)
    tap = os.path.join(d, 'x.tap')
    zxtap.write_tap(tap, [zxtap.data_block(b'tap data')])
    bas = os.path.join(d, 'l.bas')
    open(bas, 'w').write('10 BORDER 0: CLEAR VAL "32767"\n20 LOAD "" CODE: RANDOMIZE USR 32768\n')
    code = os.path.join(d, 'c.bin')
    open(code, 'wb').write(bytes(range(20)))
    f1, f2 = os.path.join(d, 'f1'), os.path.join(d, 'f2')
    rng = random.Random(9)
    d1, d2 = (bytes(rng.randrange(256) for _ in range(n)) for n in (600, 50))
    open(f1, 'wb').write(d1)
    open(f2, 'wb').write(d2)

    script = os.path.join(ROOT, 'tools', 'p4tape.py')
    outs = {}
    for ext, extra in (('tzx', []), ('tzx', ['--tzx-data', 'generalized']), ('pzx', []),
                       ('wav', ['--rate', '22050'])):
        out = os.path.join(d, f'out{len(outs)}.{ext}')
        cmd = [sys.executable, script, out, '--profile', '855'] + extra + [
            '--tap', tap, '--basic', f'LOADER:{bas}:10', '--code', f'CODE:$8000:{code}',
            '--lead-pilot', '200', '--chunk-pilot', '30', '--p4', f'0x12:{f1}:2',
            '--pause', '100', '--lead-pilot', '60', '--p4', f'7:{f2}']
        r = subprocess.run(cmd, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip().endswith(' s'), r.stdout
        outs[out] = r.stdout

    profile = p4format.PROFILES['855']
    std = zxtap.tap_blocks(tap) + zxtap.basic_blocks('LOADER', open(bas).read(), 10) \
        + zxtap.code_blocks('CODE', 0x8000, bytes(range(20)))
    p1 = p4format.block_pulses(d1, 0x12, 2, profile, 200, 30)
    p2 = p4format.block_pulses(d2, 7, 0, profile, 60, 30)
    expected = [('std', b, 1000) for b in std] + [('pulses', p1, 1100), ('pulses', p2, 1000)]
    tzx = [p for p in outs if p.endswith('.tzx')]
    for p in tzx:
        check_events(read_tzx(p)[0], expected, 'CLI TZX')
    check_events(read_pzx([p for p in outs if p.endswith('.pzx')][0])[0], as_pulses(expected), 'CLI PZX')
    wav = [p for p in outs if p.endswith('.wav')][0]
    check_wav(wav, expected, 22050, 8, 'CLI WAV')
    length = float(outs[tzx[0]].split(':')[-1].split()[0])
    assert abs(length - p4tape.Tape().duration() - sum(
        sum(e[1]) / CLOCK if e[0] == 'pulses' else sum(p4format.rom_pulses(e[1])) / CLOCK
        for e in expected) - sum(e[2] for e in expected) / 1000) < 0.06


# ---------------------------------------------------------------- runner

def main():
    tests = [test_tap_roundtrip, test_basic_tokens, test_tzx, test_pzx, test_wav, test_cli]
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for fn in tests:
            try:
                fn(tmp) if fn.__code__.co_argcount else fn()
                print('ok   ', fn.__name__)
            except Exception:
                failed += 1
                print('FAIL ', fn.__name__)
                traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
