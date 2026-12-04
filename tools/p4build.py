"""Build the P4 loader (and saver) as binaries, for programs not written for
sjasmplus: C with z88dk, other assemblers, BASIC.

    python3 tools/p4build.py --org 0x8000 --work 0xb000 --parbuf 0xa000 -o build/p4
    python3 tools/p4build.py --org 0x8000 --load-org 0x6000 --work 0xb000 --no-parity \\
        --guided --hook 0x7000 --save -o build/p4

Writes OUT.bin (everything from --org, contiguous) or, with --load-org,
OUT-fast.bin at --org and OUT-load.bin at --load-org; and OUT.inc (EQUs for
sjasmplus or z80asm), OUT.h (C defines) and OUT.json with the entry points,
state bytes and work-area size. See docs/integration.md.
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SJASMPLUS = ROOT.parent / 'zx3d' / '.tools' / 'sjasmplus' / 'sjasmplus'
EXPORT = ['load', 'resume', 'save', 'got', 'total', 'fixed', 'repaired', 'status', 'seen_id', 'seen_index',
          'hint', 'hint_dist', 'hint_chunk',
          'fast_start', 'fast_end']


def number(text):
    text = text.strip().lower()
    if text.startswith('$'):
        return int(text[1:], 16)
    return int(text, 0)


def config_lines(a):
    lines = [f'P4_WORK equ {a.work}', f'P4_PROFILE equ {a.profile}', f'P4_TRACK equ {int(a.track)}',
             f'P4_PARITY equ {int(a.parity)}', f'P4_GUIDED equ {int(a.guided)}',
             f'P4_REPEAT_LIMIT equ {a.repeat_limit}', f'P4_REPAIR equ {int(a.repair)}',
             f'P4_LOAD_BORDER equ {int(a.load_border)}']
    if a.parity:
        if a.parbuf is None:
            sys.exit('--parbuf is needed with parity (or pass --no-parity)')
        lines += [f'P4_PARBUF equ {a.parbuf}', f'P4_PARBUF_GROUPS equ {a.groups}']
    if a.hook is not None:
        lines.append(f'P4_HOOK equ {a.hook}')
    if a.save:
        if a.parity:
            lines.append(f'P4_SAVE_PARITY equ {a.save_parity if a.save_parity is not None else a.parbuf}')
        lines.append(f'P4_SAVE_BORDER equ {int(a.border)}')
    return lines


def assemble(source, tmp, sjasmplus):
    src = Path(tmp) / 'build.asm'
    src.write_text('\n'.join(source) + '\n')
    run = subprocess.run([str(sjasmplus), '--nologo', '--msg=war', f'-I{ROOT / "src"}',
                          f'--sym={tmp}/out.sym', str(src)], capture_output=True, text=True, cwd=tmp)
    if run.returncode:
        sys.exit(run.stdout + run.stderr)
    sym = {}
    for line in (Path(tmp) / 'out.sym').read_text().splitlines():
        m = re.match(r'(\S+):\s+EQU\s+0x([0-9A-Fa-f]+)', line)
        if m:
            sym[m.group(1)] = int(m.group(2), 16)
    return sym


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('-o', '--out', required=True, help='output path without extension')
    p.add_argument('--org', type=number, required=True, help='address of the timing part, $8000-$BFFF')
    p.add_argument('--load-org', type=number, help='put the rest here instead of right after it')
    p.add_argument('--work', type=number, required=True, help='256-aligned work area')
    p.add_argument('--parbuf', type=number, help='256-aligned parity buffers')
    p.add_argument('--groups', type=int, default=16, help='parity groups --parbuf holds')
    p.add_argument('--profile', type=int, default=570, choices=(570, 855, 427))
    p.add_argument('--no-track', dest='track', action='store_false')
    p.add_argument('--no-parity', dest='parity', action='store_false')
    p.add_argument('--guided', action='store_true')
    p.add_argument('--repeat-limit', type=int, default=2)
    p.add_argument('--repair', action='store_true',
                   help='mend chunks with a bad CRC from their least certain symbols (needs tracking, not guided)')
    p.add_argument('--hook', type=number, help='address of the program\'s hook routine')
    p.add_argument('--save', action='store_true', help='also include the saver, p4.save')
    p.add_argument('--save-parity', type=number, help='the saver\'s 256-byte parity buffer (default --parbuf)')
    p.add_argument('--border', action='store_true', help='the saver draws ROM-like border stripes')
    p.add_argument('--load-border', action='store_true', help='the loader draws ROM-like border stripes')
    p.add_argument('--sjasmplus', default=os.environ.get('SJASMPLUS', str(DEFAULT_SJASMPLUS)))
    a = p.parse_args()
    if Path(a.sjasmplus).exists():
        a.sjasmplus = str(Path(a.sjasmplus).resolve())   # the assembler runs in a temporary directory
    if not 0x8000 <= a.org < 0xc000:
        sys.exit('--org must be in $8000-$BFFF: the timing part breaks in contended RAM')
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cfg = config_lines(a)
    with tempfile.TemporaryDirectory() as tmp:
        if a.load_org is None:
            parts = [('', a.org, ['p4fast.asm', 'p4load.asm'] + (['p4save.asm'] if a.save else []))]
        else:
            parts = [('-fast', a.org, ['p4fast.asm'] + (['p4save.asm'] if a.save else [])),
                     ('-load', a.load_org, ['p4load.asm'])]
        src = list(cfg)
        for suffix, org, files in parts:
            src += [f'    org {org}', f'part{suffix.replace("-", "_")}_start:']
            src += [f'    INCLUDE "{f}"' for f in files]
            src += [f'part{suffix.replace("-", "_")}_end:']
            src += [f'    SAVEBIN "{tmp}/out{suffix}.bin", part{suffix.replace("-", "_")}_start, '
                    f'part{suffix.replace("-", "_")}_end - part{suffix.replace("-", "_")}_start']
        src.insert(0, '    DEVICE NOSLOT64K')
        sym = assemble(src, tmp, a.sjasmplus)
        files = {}
        for suffix, org, _ in parts:
            data = (Path(tmp) / f'out{suffix}.bin').read_bytes()
            path = out.with_name(out.name + suffix + '.bin')
            path.write_bytes(data)
            files[path.name] = {'org': org, 'size': len(data)}
    exported = {name: sym[f'p4.{name}'] for name in EXPORT if f'p4.{name}' in sym}
    work_size = sym.get('P4_WORK_SIZE', 0x800 if a.guided else 0x500)
    info = {'files': files, 'entries': exported, 'work': a.work, 'work_size': work_size,
            'parbuf': a.parbuf if a.parity else None, 'groups': a.groups if a.parity else 0,
            'profile': a.profile, 'track': a.track, 'parity': a.parity, 'guided': a.guided, 'repair': a.repair,
            'hook': a.hook, 'save': a.save}
    out.with_suffix('.json').write_text(json.dumps(info, indent=2) + '\n')
    inc = [f'; P4 loader built by tools/p4build.py: {" ".join(sys.argv[1:])}']
    inc += [f'P4_{k.upper():12s} equ ${v:04x}' for k, v in exported.items()]
    inc += [f'P4_WORK_AREA   equ ${a.work:04x}', f'P4_WORK_BYTES  equ ${work_size:04x}']
    out.with_suffix('.inc').write_text('\n'.join(inc) + '\n')
    h = ['/* P4 loader built by tools/p4build.py */', '#pragma once']
    h += [f'#define P4_{k.upper()} 0x{v:04x}' for k, v in exported.items()]
    h += [f'#define P4_WORK_AREA 0x{a.work:04x}', f'#define P4_WORK_BYTES 0x{work_size:04x}']
    out.with_suffix('.h').write_text('\n'.join(h) + '\n')
    for name, f in files.items():
        print(f'{name}: {f["size"]} bytes at ${f["org"]:04x}')
    print('entries: ' + ', '.join(f'{k} ${v:04x}' for k, v in exported.items()))


if __name__ == '__main__':
    main()
