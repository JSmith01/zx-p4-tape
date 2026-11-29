"""The P4 tape format, as pulses: the reference every other part of this
repository is checked against. docs/format.md describes it in words.

All lengths are half-periods in T-states of a 3.5 MHz clock; the level flips
at the end of every pulse.

    block    = chunk, chunk, ...                 (tape order, see layout())
    chunk    = pilot, sync, frame
    pilot    = PILOT halves of 4*step T          (lead_pilot for a block's
                                                  first chunk, chunk_pilot after)
    sync     = two halves of h T
    frame    = block_id, index, index ^ $FF, 256 data bytes, CRC hi, CRC lo
    byte     = four symbols, bits 7-6 first
    symbol k = two halves of h + k*step/2 T      (k = 0..3)
    CRC      = CRC-16/CCITT-FALSE of block_id, index and the 256 data bytes

Data chunk i (index i, 0..127) holds bytes 256*i .. 256*i+255 of the block,
the last one padded with zeros. With a parity group size G > 0, the data
chunks of each group of G are followed by a parity chunk (index $80 + group
number) holding their XOR; the last group may be shorter.
"""

from dataclasses import dataclass

CLOCK = 3_500_000                   # the T-states every length is given in


@dataclass(frozen=True)
class Profile:
    """h: the shortest half-pulse; step: the period step between symbols."""
    name: str
    h: int
    step: int = 570

    @property
    def pilot_half(self):
        return 4 * self.step

    @property
    def halves(self):
        return [self.h + k * self.step // 2 for k in range(4)]


PROFILES = {
    '570': Profile('570', 570),     # the default: about 2x the ROM, ROM-like treble needs
    '855': Profile('855', 855),     # every pulse between the ROM's own 0 and 1
    '427': Profile('427', 427),     # fastest; wants a deck with good treble
}
DEFAULT_PROFILE = PROFILES['570']

LEAD_PILOT = 1500                   # halves before a block's first chunk, about 1 s
CHUNK_PILOT = 112                   # halves before every later chunk
MAX_CHUNKS = 128                    # data chunks per block: 32 KB


def crc16(data, crc=0xffff):
    """CRC-16/CCITT-FALSE: poly $1021, init $FFFF, MSB first, no final XOR."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xffff
    return crc


def chunk_count(length):
    return (length + 255) // 256


def chunks(data, group=0):
    """(index, 256 bytes) in tape order, parity chunks as $80 + group."""
    n = chunk_count(len(data))
    if not 1 <= n <= MAX_CHUNKS:
        raise ValueError(f'a block holds 1 to {MAX_CHUNKS * 256} bytes, not {len(data)}')
    padded = bytes(data) + bytes(n * 256 - len(data))
    body = [padded[i * 256:(i + 1) * 256] for i in range(n)]
    out = []
    for i in range(n):
        out.append((i, body[i]))
        if group and (i % group == group - 1 or i == n - 1):
            g = i // group
            parity = bytearray(256)
            for c in body[g * group:i + 1]:
                for k, v in enumerate(c):
                    parity[k] ^= v
            out.append((0x80 + g, bytes(parity)))
    return out


def layout(length, group=0):
    """Chunk index at each tape position, as the guided loader rebuilds it."""
    return [i for i, _ in chunks(bytes(length), group)]


def frame(block_id, index, body):
    """The 261 bytes of one chunk after its sync."""
    crc = crc16(bytes([block_id, index]) + body)
    return bytes([block_id, index, index ^ 0xff]) + body + crc.to_bytes(2, 'big')


def byte_pulses(b, profile):
    halves = profile.halves
    out = []
    for shift in (6, 4, 2, 0):
        p = halves[b >> shift & 3]
        out += (p, p)
    return out


def block_pulses(data, block_id, group=0, profile=DEFAULT_PROFILE,
                 lead_pilot=LEAD_PILOT, chunk_pilot=CHUNK_PILOT):
    """Every half-pulse of a block, in T-states."""
    if not 0 <= block_id <= 255:
        raise ValueError('block_id is a byte')
    out = []
    for k, (index, body) in enumerate(chunks(data, group)):
        out += [profile.pilot_half] * (lead_pilot if k == 0 else chunk_pilot)
        out += [profile.h, profile.h]
        for b in frame(block_id, index, body):
            out += byte_pulses(b, profile)
    return out


# The 48K ROM's own format, for standard blocks in a WAV or PZX.
ROM_PILOT, ROM_SYNC1, ROM_SYNC2, ROM_ZERO, ROM_ONE = 2168, 667, 735, 855, 1710


def rom_pulses(block):
    """A standard block as in a .tap (flag, data, checksum): ROM SAVE pulses."""
    pilot = 8063 if block[0] < 0x80 else 3223
    out = [ROM_PILOT] * pilot + [ROM_SYNC1, ROM_SYNC2]
    for b in block:
        for i in range(7, -1, -1):
            p = ROM_ONE if b >> i & 1 else ROM_ZERO
            out += (p, p)
    return out


def duration(pulses):
    return sum(pulses) / CLOCK
