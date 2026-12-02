# NRZ demo: the simplest 4B5B tape saver and loader

A demo for the line-code experiment ([docs/experiments/nrz-line-codes.md](../docs/experiments/nrz-line-codes.md)).
It is not part of P4. It is one block, read in one pass and checked by a CRC-16, with no chunks, parity
or repair.

| file | what |
|---|---|
| `nrz.asm` | `nrz.save` and `nrz.load` |
| `demo.asm` | loads a screen and shows it; then S saves it, L loads one |
| `make_demo.py` | builds `build/nrz/nrzdemo.tzx` |
| `../tools/nrztape.py` | the format in Python: pulses, decoding, TZX |
| `../tests/test_nrz.py` | the tests |

```sh
python3 nrz/make_demo.py          # build/nrz/nrzdemo.tzx: LOAD "" it
python3 tests/test_nrz.py         # about 30 s
```

## The routines

```
nrz.save   IX = data, DE = length            -> carry set
nrz.load   IX = where to load, DE = length   -> carry set: loaded, CRC good
                                                carry clear, A = 1 tape stopped in the data,
                                                2 bad code word or half, 3 CRC, 4 SPACE
```

Both turn interrupts off and turn them back on before returning. Both must run in `$8000-$BFFF`, and
the saver must read from uncontended RAM: they count every T-state. Before including `nrz.asm`, you
can set three things:

- `NRZ_CELL`: the cell in T-states, 1000 by default (400 to 1600).
- `NRZ_PILOT`: the pilot halves, 1024 by default.
- `NRZ_WORK`: 1 KB of tables, page-aligned, `$B000` by default.

## The tape

- **Pilot:** `NRZ_PILOT` halves of 4 cells.
- **Sync:** two halves of 1 cell.
- **Data:** the bytes and then their CRC-16/XMODEM, high byte first. Each byte is two 4B5B code words,
  high nibble first. They're written in NRZI: a 1 is an edge at the end of its cell. A closing 1
  follows the last word.

Every half is 1 to 4 cells long. At a cell of 1000 T, a 2 KB block takes 7 s, against about 12 s in
the ROM format.

## On the simulated decks

The tape loads on the good deck, and on the worn deck when it has no dropouts. With dropouts, it loses
blocks that a dropout hits. It fails the bad deck. The experiment doc gives the numbers and the
reasons.
