"""Standard (ROM-format) tape blocks, .tap files and a minimal Sinclair BASIC
tokenizer, enough to build loader programs.

A "block" here is what a .tap stores after its 2-byte length: flag byte, data
bytes, XOR checksum of everything before it.
"""

import re
import struct
from decimal import Decimal
from fractions import Fraction

__all__ = ['tap_blocks', 'write_tap', 'checksum', 'header_block', 'data_block',
           'code_blocks', 'basic_program', 'basic_blocks']


# ---------------------------------------------------------------- blocks

def tap_blocks(path):
    """All blocks of a .tap file, each as flag + data + checksum."""
    with open(path, 'rb') as f:
        raw = f.read()
    out, i = [], 0
    while i < len(raw):
        if i + 2 > len(raw):
            raise ValueError(f'{path}: truncated block length at offset {i}')
        n = raw[i] | raw[i + 1] << 8
        i += 2
        if i + n > len(raw):
            raise ValueError(f'{path}: block at offset {i - 2} runs past the end')
        out.append(bytes(raw[i:i + n]))
        i += n
    return out


def write_tap(path, blocks):
    with open(path, 'wb') as f:
        for b in blocks:
            if len(b) > 0xffff:
                raise ValueError('a .tap block is at most 65535 bytes')
            f.write(struct.pack('<H', len(b)) + bytes(b))


def checksum(data):
    c = 0
    for b in data:
        c ^= b
    return c


def _name10(name):
    if isinstance(name, str):
        name = name.encode('latin-1')
    return bytes(name[:10]).ljust(10, b' ')


def header_block(kind, name, length, param1, param2):
    """The 19-byte header block. kind: 0 program, 1 number array, 2 character
    array, 3 code. For code, param1 is the start address and param2 is 32768;
    for a program, param1 is the autostart line (or >= 32768 for none) and
    param2 the program length without variables."""
    body = (bytes([0x00, kind]) + _name10(name)
            + struct.pack('<HHH', length, param1, param2))
    return body + bytes([checksum(body)])


def data_block(data, flag=0xff):
    body = bytes([flag]) + bytes(data)
    return body + bytes([checksum(body)])


def code_blocks(name, start, data):
    """[header, data] blocks of a CODE file."""
    return [header_block(3, name, len(data), start, 32768), data_block(data)]


# ---------------------------------------------------------------- BASIC

# Token codes 0xA5..0xFF, in order. (0xA3, 0xA4 are SPECTRUM and PLAY on a
# 128K only; they are not needed here.)
_TOKEN_NAMES = (
    'RND INKEY$ PI FN POINT SCREEN$ ATTR AT TAB VAL$ CODE VAL LEN SIN COS TAN '
    'ASN ACS ATN LN EXP INT SQR SGN ABS PEEK IN USR STR$ CHR$ NOT BIN OR AND '
    '<= >= <> LINE THEN TO STEP DEF~FN CAT FORMAT MOVE ERASE OPEN~# CLOSE~# '
    'MERGE VERIFY BEEP CIRCLE INK PAPER FLASH BRIGHT INVERSE OVER OUT LPRINT '
    'LLIST STOP READ DATA RESTORE NEW BORDER CONTINUE DIM REM FOR GO~TO GO~SUB '
    'INPUT LOAD LIST LET PAUSE NEXT POKE PRINT PLOT RUN SAVE RANDOMIZE IF CLS '
    'DRAW CLEAR RETURN COPY').split()
assert len(_TOKEN_NAMES) == 0xff - 0xa5 + 1

# canonical key: upper case, no spaces ("GOTO", "DEFFN", "OPEN#")
TOKENS = {n.replace('~', ''): 0xa5 + i for i, n in enumerate(_TOKEN_NAMES)}
assert TOKENS['BORDER'] == 0xe7 and TOKENS['REM'] == 0xea and TOKENS['COPY'] == 0xff

_KW_RE = re.compile('|'.join(
    r'\s*'.join(re.escape(w) for w in n.split('~'))
    for n in sorted(_TOKEN_NAMES, key=lambda n: -len(n.replace('~', ' ')))), re.I)
_NUM_RE = re.compile(r'(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?')
_BIN_RE = re.compile(r'[01]+')
_ID_RE = re.compile(r'[A-Za-z][A-Za-z0-9]*\$?')
_LINE_RE = re.compile(r'\s*(\d+)\s?(.*)$')


def _enc(text):
    out = bytearray()
    for ch in text:
        if ch == '£':
            out.append(0x60)                    # pound sign
        elif ch == '©':
            out.append(0x7f)                    # copyright sign
        elif ord(ch) < 0x80:
            out.append(ord(ch))
        else:
            raise ValueError(f'cannot encode {ch!r} in a Spectrum BASIC line')
    return bytes(out)


def number5(value):
    """The 5-byte floating-point number form: integers 0..65535 in the short
    form 00 00 lo hi 00, everything else exponent + 4-byte mantissa (sign bit
    clear). Non-integers are rounded to nearest, which can differ from the
    ROM's own conversion in the last mantissa bit."""
    x = Fraction(value)
    if x < 0:
        raise ValueError('numbers in program text are never negative')
    if x.denominator == 1 and x <= 0xffff:
        v = int(x)
        return bytes([0x00, 0x00, v & 0xff, v >> 8, 0x00])
    e = x.numerator.bit_length() - x.denominator.bit_length()
    while x >= Fraction(2) ** e:
        e += 1
    while x < Fraction(2) ** (e - 1):
        e -= 1
    mant = int(x / Fraction(2) ** e * 2 ** 32 + Fraction(1, 2))   # in [2^31, 2^32]
    if mant == 2 ** 32:
        mant, e = 2 ** 31, e + 1
    if not 1 <= e + 128 <= 255:
        raise ValueError(f'number {value} is out of range')
    return bytes([e + 128]) + (mant & 0x7fffffff).to_bytes(4, 'big')


def _tokenize(body):
    out = bytearray()
    i, n = 0, len(body)
    after_bin = False
    while i < n:
        c = body[i]
        if c in ' \t':
            i += 1
            continue
        if after_bin:
            m = _BIN_RE.match(body, i)
            if not m:
                raise ValueError('BIN needs binary digits')
            out += m.group().encode() + b'\x0e' + number5(int(m.group(), 2))
            i, after_bin = m.end(), False
            continue
        if c == '"':
            j = i + 1
            while True:
                k = body.find('"', j)
                if k < 0:
                    raise ValueError('unterminated string')
                if body[k + 1:k + 2] == '"':    # "" inside a string is one quote
                    j = k + 2
                    continue
                break
            out += _enc(body[i:k + 1])
            i = k + 1
            continue
        if c.isdigit() or (c == '.' and body[i + 1:i + 2].isdigit()):
            m = _NUM_RE.match(body, i)
            out += m.group().encode() + b'\x0e' + number5(Fraction(Decimal(m.group())))
            i = m.end()
            continue
        if c.isalpha() or c in '<>':
            m = _KW_RE.match(body, i)
            if m and m.group()[-1].isalpha() and body[m.end():m.end() + 1].isalpha():
                m = None                        # a longer identifier, not a keyword
            if m:
                key = re.sub(r'\s+', '', m.group()).upper()
                out.append(TOKENS[key])
                i = m.end()
                if key == 'REM':                # the rest is a comment, verbatim
                    rest = body[i:]
                    out += _enc(rest[1:] if rest.startswith(' ') else rest)
                    break
                after_bin = key == 'BIN'
                continue
            if c.isalpha():
                m = _ID_RE.match(body, i)
                out += _enc(m.group())
                i = m.end()
                continue
        out += _enc(c)
        i += 1
    return bytes(out)


def basic_program(text, rem_code=None):
    """Tokenize lines like `10 CLEAR VAL "32767": LOAD "" CODE` into the
    program bytes of a BASIC file (no variables).

    Spaces outside strings and REM text are dropped, as keywords are tokens;
    one space after REM is the separator and is dropped, the rest is kept.
    Keywords are matched case-insensitively as whole words.

    rem_code maps line numbers to raw bytes: each becomes a line `REM` and
    those bytes, often machine code. Its first byte is 5 bytes after the
    start of the line: line number, length, REM token."""
    lines = {}
    for num, code in (rem_code or {}).items():
        if not 1 <= num <= 9999:
            raise ValueError(f'line number {num} out of range')
        lines[num] = bytes([TOKENS['REM']]) + bytes(code) + b'\x0d'
        if len(lines[num]) > 0xffff:
            raise ValueError(f'line {num} is too long')
    for raw in text.splitlines():
        if not raw.strip():
            continue
        m = _LINE_RE.match(raw)
        if not m:
            raise ValueError(f'no line number: {raw!r}')
        num = int(m.group(1))
        if not 1 <= num <= 9999:
            raise ValueError(f'line number {num} out of range')
        if num in lines:
            raise ValueError(f'line {num} given twice')
        lines[num] = _tokenize(m.group(2)) + b'\x0d'
    out = bytearray()
    for num in sorted(lines):
        out += struct.pack('>H', num) + struct.pack('<H', len(lines[num])) + lines[num]
    return bytes(out)


def basic_blocks(name, text, autostart=None, rem_code=None):
    """[header, data] blocks of a BASIC program that starts at line `autostart`
    (or does not autostart). rem_code as for basic_program."""
    prog = basic_program(text, rem_code)
    return [header_block(0, name, len(prog),
                         0x8000 if autostart is None else autostart, len(prog)),
            data_block(prog)]
