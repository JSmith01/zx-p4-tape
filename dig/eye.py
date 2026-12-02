"""The margin at every decision of a load on the Z80 core.

For each data half, the loader timed the half from the IN that saw the
previous edge (the anchor) and decided by which sample first saw the next
edge. Given the edge times the loader was fed, the anchor from the Z80's
own log of IN reads, and the chains' sample times from gen_loader's
metadata, this module says how far each edge could have moved, earlier and
later, before that decision would change. The smallest of these over a
load is its margin; a negative one is a wrong symbol.

A symbol 0 can't come too early and a symbol 3's late side ends at the
fall-off (a half too long for any symbol), so those sides are measured
against the fall-off and, for symbol 0, left out.
"""

import bisect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import digformat                                        # noqa: E402

NONE = 10 ** 9


def match(edges, nominal, window=60):
    """For each nominal edge the nearest real one (within window T), or None."""
    out = []
    for t in nominal:
        i = bisect.bisect_left(edges, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(edges) and abs(edges[j] - t) <= window:
                if best is None or abs(edges[j] - t) < abs(edges[best] - t):
                    best = j
        out.append(None if best is None else edges[best])
    return out


def chain_windows(meta, name, shift):
    """[(low, high, c)]: an edge at x after the anchor is decided c when
    low < x <= high."""
    smp = meta['chains'][name]['samples']
    out = []
    lo = -NONE
    for i, (t, c) in enumerate(smp):
        if i + 1 < len(smp) and smp[i + 1][1] == c:
            continue
        out.append((lo, t + shift, c))
        lo = t + shift
    return out


def margins(run, edges, data_symbols, data_edge0, set_name):
    """[(position, symbol, early margin, late margin)] for every data half.

    edges: the edge times fed to the loader, matched so that edges[data_edge0]
    is the sync_b edge and edges[data_edge0 + 1 + i] ends data half i.
    set_name: 'A' or 'B', which set of chains read it."""
    meta = run.meta
    log_t = [t for t, _ in run.log]
    out = []
    names = {0: None, 1: f'c1_{set_name}', 2: f'c2_{set_name}', 3: f'c3_{set_name}'}
    nbytes = len(data_symbols) // 4
    for i, sym in enumerate(data_symbols):
        pos = i % 4
        rnd = i // 4                 # 0: check 1, 1: check 2, ...
        if pos == 0:
            name = (f'hentry_{set_name}' if rnd == 0 else f'hs1_{set_name}' if rnd == 1 else
                    f'hs2_{set_name}' if rnd == 2 else f'h_{set_name}')
        else:
            name = names[pos]
        a, b = edges[data_edge0 + i], edges[data_edge0 + i + 1]
        if a is None or b is None:
            out.append((pos, sym, -NONE, -NONE))
            continue
        k = bisect.bisect_left(log_t, a)          # the anchor: first IN at or after a
        m = bisect.bisect_left(log_t, b)          # the IN that saw b
        if m >= len(log_t) or k >= m:
            out.append((pos, sym, -NONE, -NONE))
            continue
        smp = meta['chains'][name]['samples']
        j = m - k - 1                             # b was seen by sample j of the chain
        if j >= len(smp):
            out.append((pos, sym, -NONE, -NONE))
            continue
        # The samples the chain really took are in the log, contention and
        # all; the ones after the edge it never took are its own pace on
        # from the last.
        t_act = [log_t[k + 1 + i] - log_t[k] for i in range(j + 1)]
        last = t_act[-1]
        t_all = t_act + [last + smp[i][0] - smp[j][0] for i in range(j + 1, len(smp))]
        x = b - log_t[k]
        cs = [c for _, c in smp]
        lo = max((t_all[i] for i in range(len(smp)) if cs[i] < sym), default=None)
        hi_ = max(t_all[i] for i in range(len(smp)) if cs[i] == sym) if sym in cs else None
        early = x - lo if (sym and lo is not None) else NONE
        late = hi_ - x if hi_ is not None else -NONE
        if cs[j] != sym:                          # decided wrong: say by how much
            early = min(early, x - lo) if lo is not None and x <= lo else early
            late = min(late, hi_ - x) if hi_ is not None else late
        out.append((pos, sym, early, late))
    # the terminator: H_f must not see an edge before its fall-off
    return out


def summary(ms):
    """Worst early and late margins, overall and per symbol."""
    worst = min(min(e, l) for _, _, e, l in ms)
    per = {}
    for _, s, e, l in ms:
        w = per.setdefault(s, [NONE, NONE])
        w[0], w[1] = min(w[0], e), min(w[1], l)
    return worst, per
