"""The demo's two-voice tune, as the streams play.asm reads.

Each voice is a list of events, 3 bytes each: length in frames (1-255),
then the 16-bit step the player adds to the voice's phase on every pass of
its loop (0 is a rest). A length of 0 ends the stream, which then starts
again.

The player's loop runs once per 224 T-states (a scan line of the 48K), so a
note of f Hz is a step of f * 65536 * 224 / 3546900.
"""

CLOCK, PASS = 3546900, 224
SIXTEENTH = 7                           # frames: 107 beats a minute

# Pitches as scale degrees of the key, 1 = the tonic; '+' an octave up.
TONIC = 68                              # MIDI note of degree 1 for the upper voice
DEGREE = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}

# Upper voice, a bar a line: (degree, start, length) in sixteenths.
UPPER = [
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), (6, 4, 3), (6, 7, 3), (5, 10, 6)],
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), (5, 4, 3), (5, 7, 3), (4, 10, 3), (3, 13, 1), (2, 14, 2)],
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), (4, 4, 3), (5, 7, 3), (3, 10, 3), (2, 13, 1), (1, 14, 2)],
    [(1, 2, 2), (5, 4, 4), (4, 8, 8)],
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), (6, 4, 3), (6, 7, 3), (5, 10, 6)],
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), ('8', 4, 3), (3, 7, 3), (4, 10, 3), (3, 13, 1), (2, 14, 2)],
    [(1, 0, 1), (2, 1, 1), (4, 2, 1), (2, 3, 1), (4, 4, 3), (5, 7, 3), (3, 10, 3), (2, 13, 1), (1, 14, 2)],
    [(1, 2, 2), (5, 4, 4), (4, 8, 8)],
]

# Lower voice: a root a half bar, as eighths that jump an octave.
LOWER_TONIC = 44                        # MIDI note of degree 1 for the lower voice
ROOTS = [4, 5, 3, 6] * 4                # IV V iii vi, round and round


def midi(degree, tonic):
    if degree == '8':
        return tonic + 12
    return tonic + DEGREE[degree]


def step(note):
    f = 440 * 2 ** ((note - 69) / 12)
    return round(f * 65536 * PASS / CLOCK)


def stream(events):
    out = bytearray()
    for frames, note in events:
        while frames:
            n = min(frames, 255)
            s = step(note) if note else 0
            out += bytes((n, s & 255, s >> 8))
            frames -= n
    return bytes(out + b'\0')


def upper():
    events, at = [], 0
    for bar, notes in enumerate(UPPER):
        for degree, start, length in notes:
            start += bar * 16
            if start > at:
                events.append(((start - at) * SIXTEENTH, 0))
            events.append((length * SIXTEENTH, midi(degree, TONIC)))
            at = start + length
    if at < 16 * len(UPPER):
        events.append(((16 * len(UPPER) - at) * SIXTEENTH, 0))
    return events


def lower():
    events = []
    for root in ROOTS:
        note = midi(root, LOWER_TONIC)
        for i in range(4):
            events.append((2 * SIXTEENTH, note + 12 * (i & 1)))
    return events


def frames_long():
    return 16 * len(UPPER) * SIXTEENTH


def streams():
    """(lower voice, upper voice) as bytes."""
    assert sum(f for f, _ in upper()) == frames_long() == sum(f for f, _ in lower())
    return stream(lower()), stream(upper())
