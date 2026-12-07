#!/usr/bin/env python3
"""Pick game snapshots from a ZXDB dump and download them, for dig/snasurvey.py.

Every game in ZXDB with a .sna download (one file a game, demo versions left out), then .z80 snapshots
of other games in random order, two in five of them for the 128K, up to N. The files come from the
zxinfo.dk mirror of the archive, two at a time.

    curl -LO https://github.com/zxdb/ZXDB/raw/master/ZXDB_mysql.sql.zip && unzip ZXDB_mysql.sql.zip
    python3 dig/snafetch.py ZXDB_mysql.sql snaps/ --n 340 --seed 1
"""
import argparse, concurrent.futures as cf, json, os, random, re, sys, urllib.parse, urllib.request

MIRROR = 'https://zxinfo.dk/media'
GAMES = set(range(1, 34))      # genretypes 1-33: adventure, arcade, casual, game, puzzle, sport, strategy
MACHINES = {1: '16K', 2: '16K/48K', 3: '48K', 4: '48K/128K', 5: '128K', 7: '+2', 8: '+3', 9: '+2A/+3',
            10: '+2B'}
BIG = ('128K', '48K/128K', '+2', '+3', '+2A/+3', '+2B')
TUPLE = re.compile(r"^\t\((.*)\),?$", re.M)
FIELD = re.compile(r"(')((?:[^'\\]|\\.)*)'|(NULL)|(-?[\d.]+)")


def table(sql, name):
    for m in re.finditer(r"INSERT INTO `%s` [^\n]*VALUES\n(.*?);\n" % name, sql, re.S):
        for t in TUPLE.finditer(m.group(1)):
            yield [a if a or q else (b or c) for q, a, b, c in FIELD.findall(t.group(1))]


def pick(sql, n, seed):
    rnd = random.Random(seed)
    entries = {int(f[0]): f for f in table(sql, 'entries')}
    cands = {'sna': {}, 'z80': {}}
    for f in table(sql, 'downloads'):     # id, entry_id, release_seq, file_link, ..., is_demo (10)
        link = f[3]
        kind = link.lower().removesuffix('.zip')[-3:]
        if kind not in cands or f[10] == '1':
            continue
        e = entries.get(int(f[1]))
        if not e or e[5] == 'NULL' or int(e[5]) not in GAMES or e[3] == 'NULL' or int(e[3]) not in MACHINES:
            continue
        cands[kind].setdefault(e[0], []).append(dict(entry=int(e[0]), title=e[1], machine=MACHINES[int(e[3])],
                                                     link=link, kind=kind))
    sna = [rnd.choice(v) for v in cands['sna'].values()]
    z80 = [rnd.choice(v) for k, v in cands['z80'].items() if k not in cands['sna']]
    rnd.shuffle(sna)
    rnd.shuffle(z80)
    need = max(0, n - len(sna))
    big = [c for c in z80 if c['machine'] in BIG][:need * 2 // 5]
    small = [c for c in z80 if c['machine'] not in BIG][:need - len(big)]
    return sna[:n] + big + small


def fetch(c, out):
    dst = os.path.join(out, '%07d.zip' % c['entry'])
    if os.path.exists(dst) and os.path.getsize(dst):
        return None
    req = urllib.request.Request(MIRROR + urllib.parse.quote(c['link']), headers={'User-Agent': 'snafetch/1.0'})
    try:
        data = urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        return '%s: %s' % (c['link'], e)
    open(dst, 'wb').write(data)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('zxdb', help='ZXDB_mysql.sql')
    ap.add_argument('out', help='directory for the zips, and pick.json')
    ap.add_argument('--n', type=int, default=340)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    chosen = pick(open(a.zxdb, encoding='utf-8', errors='replace').read(), a.n, a.seed)
    json.dump(chosen, open(os.path.join(a.out, 'pick.json'), 'w'), indent=0)
    with cf.ThreadPoolExecutor(2) as ex:
        errors = [e for e in ex.map(lambda c: fetch(c, a.out), chosen) if e]
    print('%d picked, %d failed' % (len(chosen), len(errors)), file=sys.stderr)
    for e in errors:
        print(e, file=sys.stderr)


if __name__ == '__main__':
    main()
