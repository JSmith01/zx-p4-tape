"""Reed-Solomon over GF(256), the reference for the Z80 decoder
sim/rsdec.asm and the model sim/rsmodel.py
(docs/experiments/reed-solomon.md).

Field: x^8 + x^4 + x^3 + x^2 + 1 ($11D), alpha = 2. Generator roots
alpha^0 .. alpha^(2t-1) (first consecutive root 0). A codeword is a list of
bytes, message first, then 2t check bytes; byte i is the coefficient of
x^(n-1-i). Shortened codes (n < 255) are the same code with leading zeros.

decode() corrects errors and erasures (Berlekamp-Massey started from the
erasure locator, Chien search, Forney): 2*errors + erasures <= 2t.
"""

POLY = 0x11D
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= POLY
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def mul(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def inv(a):
    return EXP[255 - LOG[a]]


def generator(nsym):
    """Generator polynomial, highest degree first."""
    g = [1]
    for j in range(nsym):
        g = [a ^ mul(b, EXP[j]) for a, b in zip(g + [0], [0] + g)]
    return g


def encode(msg, nsym):
    """The nsym check bytes for msg."""
    g = generator(nsym)
    rem = [0] * nsym
    for m in msg:
        f = m ^ rem[0]
        rem = rem[1:] + [0]
        if f:
            for j in range(nsym):
                rem[j] ^= mul(g[j + 1], f)
    return rem


def syndromes(cw, nsym):
    out = []
    for j in range(nsym):
        s, a = 0, EXP[j]
        for c in cw:
            s = mul(s, a) ^ c
        out.append(s)
    return out


def _peval(p, x):
    """p low degree first, at x."""
    y = 0
    for c in reversed(p):
        y = mul(y, x) ^ c
    return y


def decode(cw, nsym, erasures=()):
    """(corrected codeword, number of bytes changed) or (None, reason).
    erasures: positions known to be unreliable."""
    n = len(cw)
    s = syndromes(cw, nsym)
    if not any(s):
        return list(cw), 0
    f = len(erasures)
    if f > nsym:
        return None, 'erasures'
    lam = [1]                                   # erasure locator, low first
    for pos in erasures:
        x = EXP[n - 1 - pos]
        lam = [a ^ mul(b, x) for a, b in zip(lam + [0], [0] + lam)]
    b = list(lam)
    L = f
    for r in range(f, nsym):
        d = 0
        for j in range(min(len(lam), r + 1)):
            d ^= mul(lam[j], s[r - j])
        xb = [0] + b
        if d == 0:
            b = xb
            continue
        t = [a ^ mul(d, c) for a, c in zip(lam + [0] * (len(xb) - len(lam)),
                                            xb + [0] * (len(lam) - len(xb)))]
        if 2 * L <= r + f:
            di = inv(d)
            b = [mul(c, di) for c in lam]
            L = r + 1 + f - L
        else:
            b = xb
        lam = t
    while len(lam) > 1 and lam[-1] == 0:
        lam.pop()
    deg = len(lam) - 1
    if deg != L or 2 * (L - f) + f > nsym:
        return None, 'too many'
    pos = [i for i in range(n) if _peval(lam, EXP[255 - (n - 1 - i) % 255]) == 0]
    if len(pos) != deg:
        return None, 'chien'
    omega = [0] * nsym
    for i, si in enumerate(s):
        for j, lj in enumerate(lam):
            if i + j < nsym:
                omega[i + j] ^= mul(si, lj)
    dlam = [lam[j] if j & 1 else 0 for j in range(1, len(lam))]  # formal derivative
    out = list(cw)
    for i in pos:
        x = EXP[n - 1 - i]
        xi = inv(x)
        den = _peval(dlam, xi)
        if den == 0:
            return None, 'forney'
        out[i] ^= mul(x, mul(_peval(omega, xi), inv(den)))
    if any(syndromes(out, nsym)):
        return None, 'check'
    return out, sum(a != b for a, b in zip(out, cw))


def self_test():
    import random
    rng = random.Random(5)
    for _ in range(3000):
        nsym = rng.choice([2, 4, 6, 8, 16])
        k = rng.randrange(1, 255 - nsym)
        msg = [rng.randrange(256) for _ in range(k)]
        cw = msg + encode(msg, nsym)
        assert not any(syndromes(cw, nsym))
        n = len(cw)
        f = rng.randrange(0, nsym + 1)
        e = rng.randrange(0, (nsym - f) // 2 + 1)
        where = rng.sample(range(n), min(n, e + f))
        bad = list(cw)
        for p in where:
            bad[p] ^= rng.randrange(1, 256)
        er = where[e:]                         # erasures: some changed, some not
        er = [p for p in er] + [p for p in rng.sample(range(n), 0)]
        got, _ = decode(bad, nsym, er)
        assert got == cw, (nsym, k, e, f)


if __name__ == '__main__':
    self_test()
    print('rs ok')
