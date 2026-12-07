#!/usr/bin/env python3
"""Snapshots of games just loaded from their own tapes, for dig/snasurvey.py.

Most classic games have only tapes in the archive. This loads each tape in ZEsarUX (48K, as a real
tape, headless) and saves a .z80 snapshot and a PNG of the screen once the game has loaded. Two ways
to tell when that is:

  default   ZEsarUX runs faster than real time while a loader reads the tape (--accelerate-loading).
            Loading is over when it has run fast and then at real speed for 8 s.
  --slow    for loaders it does not accelerate: run at top speed (about 3x) until the emulated time
            passes the tape's length plus 10 s. The length comes from ZEsarUX's own copy of the
            tape as 15,600 Hz audio.

Five seconds after that, the snapshot. `--space` presses SPACE (up to three times) when loading
stalls, for games that stop at "press space" between parts. Each game's zip holds one tape or
several; the first side or part of the 48K version is chosen.

    python3 dig/tapesnap.py games.json zips/ snaps/      # games.json: [{"entry": n, "title": ...}]

The zips are named by ZXDB entry, `0002125.zip`. ZESARUX names the emulator binary (default:
$TOOLS_PATH/zesarux/zesarux). Parallel runs need distinct --port bases.
"""
import argparse, json, os, re, socket, struct, subprocess, sys, time, zipfile, zlib
import concurrent.futures as cf

TOOLS = os.environ.get('TOOLS_PATH', os.path.join(os.path.dirname(__file__), '..', '..', 'zx3d', '.tools'))
ZES = os.environ.get('ZESARUX', os.path.join(TOOLS, 'zesarux', 'zesarux'))
REAL = 7.0e6 * 1.2              # T-states in 2 s at real speed, with a margin


class Zrcp:
    """A minimal client for ZEsarUX's remote protocol."""

    def __init__(self, port):
        t0 = time.time()
        while True:
            try:
                self.s = socket.create_connection(('127.0.0.1', port), timeout=30)
                break
            except OSError:
                if time.time() - t0 > 20:
                    raise
                time.sleep(0.3)
        self.reply()

    def reply(self):
        buf = b''
        while not buf.endswith(b'command> '):
            d = self.s.recv(65536)
            if not d:
                break
            buf += d
        return buf[:-9].decode('latin1').strip()

    def cmd(self, c):
        self.s.sendall((c + '\n').encode())
        return self.reply()

    def mem(self, addr, n):
        out = bytearray()
        while n:
            k = min(n, 4096)
            out += bytes.fromhex(self.cmd('read-memory %d %d' % (addr, k)).replace('\n', '')[:2 * k])
            addr += k
            n -= k
        return bytes(out)

    def regs(self):
        return dict(kv.split('=', 1) for kv in self.cmd('get-registers').split() if '=' in kv)


PAL = [(0, 0, 0), (0, 0, 192), (192, 0, 0), (192, 0, 192), (0, 192, 0), (0, 192, 192), (192, 192, 0),
       (192, 192, 192), (0, 0, 0), (0, 0, 255), (255, 0, 0), (255, 0, 255), (0, 255, 0), (0, 255, 255),
       (255, 255, 0), (255, 255, 255)]


def scr_png(scr, path):
    rows = []
    for y in range(192):
        row = bytearray([0])
        for xb in range(32):
            b = scr[((y & 0xc0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | xb]
            a = scr[6144 + (y >> 3) * 32 + xb]
            br = 8 if a & 64 else 0
            for bit in range(7, -1, -1):
                row += bytes(PAL[(a & 7) + br] if b >> bit & 1 else PAL[((a >> 3) & 7) + br])
        rows.append(bytes(row))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 256, 192, 8, 2, 0, 0, 0))
                           + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


def tape_of(zpath, entry, out):
    """The tape to load, under a name of its own: ZEsarUX converts it to a temp file named after it."""
    d = os.path.join(out, 'tape%07d' % entry)
    os.makedirs(d, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if n.lower().endswith(('.tzx', '.tap'))]

        def key(n):
            b = n.lower()
            first = re.search(r'side ?(a|1)\b|part ?1\b|side1|sidea|part1', b)
            return ('128' in b, not first, not b.endswith('.tzx'), b)
        n = sorted(names, key=key)[0]
        p = os.path.join(d, 'g%07d' % entry + n[-4:].lower())
        open(p, 'wb').write(z.read(n))
        return p, n


def run(x, slot, a):
    e = x['entry']
    port = a.port + slot % 64
    snap = os.path.join(a.out, '%07d.z80' % e)
    if os.path.exists(snap):
        return dict(entry=e, status='cached')
    try:
        tape, name = tape_of(os.path.join(a.zips, '%07d.zip' % e), e, a.out)
    except Exception as ex:
        return dict(entry=e, status='no tape: %s' % ex)
    speed = ['--emulatorspeed', '1000'] if a.slow else ['--accelerate-loading']
    proc = subprocess.Popen([ZES, '--noconfigfile', '--vo', 'null', '--ao', 'null', '--machine', '48k',
                             '--nowelcomemessage', '--quickexit'] + speed +
                            ['--enable-remoteprotocol', '--remoteprotocol-port', str(port), '--realtape', tape],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=os.path.dirname(ZES))
    log, status, r = [], 'timeout', {}
    try:
        z = Zrcp(port)
        t0 = time.time()
        if a.slow:
            time.sleep(2)
            rwa = '/tmp/zesarux-%d/tmp_%s.rwa' % (os.getuid(), os.path.basename(tape))
            need, done = (os.path.getsize(rwa) / 15600 + 10) * 3.5e6, 0
            while time.time() - t0 < 400 and done < need:
                z.cmd('reset-tstates-partial')
                time.sleep(2)
                p = int(z.cmd('get-tstates-partial'))
                log.append(p)
                done += p
            status = 'tape end' if done >= need else 'timeout'
        else:
            fast, real, presses = False, 0, 0
            while time.time() - t0 < 300:
                z.cmd('reset-tstates-partial')
                time.sleep(2)
                p = int(z.cmd('get-tstates-partial'))
                log.append(p)
                if p > 2 * REAL:
                    fast, real = True, 0
                elif fast and p < REAL:
                    real += 1
                if real >= 4 and a.space and presses < 3:
                    z.cmd('send-keys-ascii 32')
                    presses, real, fast = presses + 1, 0, False
                    continue
                if real >= 4:
                    status = 'loaded'
                    break
                if not fast and time.time() - t0 > (120 if presses else 60):
                    status = 'never accelerated'
                    break
        time.sleep(5)
        z.cmd('snapshot-save ' + snap)
        scr_png(z.mem(16384, 6912), os.path.join(a.out, '%07d.png' % e))
        r = z.regs()
        try:
            z.cmd('exit-emulator')
        except Exception:
            pass
    except Exception as ex:
        status = 'error: %s' % ex
    finally:
        time.sleep(0.5)
        proc.kill()
    return dict(entry=e, title=x.get('title'), status=status, tape=name, secs=2 * len(log),
                log=[round(v / 1e6) for v in log], pc=r.get('PC'), sp=r.get('SP'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('games', help='JSON list of {"entry": ZXDB id, "title": ...}')
    ap.add_argument('zips', help='directory of the tapes, as <entry>.zip')
    ap.add_argument('out', help='directory for the snapshots and screens')
    ap.add_argument('--slow', action='store_true', help='run at top speed to the end of the tape')
    ap.add_argument('--space', action='store_true', help='press SPACE when loading stalls')
    ap.add_argument('--port', type=int, default=10300, help='first ZRCP port')
    ap.add_argument('-j', type=int, default=8)
    a = ap.parse_args()
    a.zips, a.out = os.path.abspath(a.zips), os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    games = json.load(open(a.games))
    with cf.ThreadPoolExecutor(a.j) as ex:
        for res in ex.map(lambda ix: run(ix[1], ix[0], a), enumerate(games)):
            print(json.dumps(res), flush=True)


if __name__ == '__main__':
    main()
