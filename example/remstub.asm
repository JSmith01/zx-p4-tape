; The machine code in the demo's REM line: the ZX0-packed demo and the code
; that unpacks it. BASIC calls it with
;
;   2 CLEAR VAL "32767": RANDOMIZE USR (PEEK VAL "23635"+VAL "256"*PEEK VAL "23636"+VAL "5")
;
; that is PROG + 5, past line 1's number, length and REM token. PROG moves
; with Interface 1 and TR-DOS, so the code finds itself through BC, which
; USR sets to the address it calls. It copies the unpacker and the packed
; demo to RUN_AT, as the unpacker's calls are absolute, unpacks the demo to
; $8000 and jumps there; the demo's RET goes back to BASIC.
;
; demo.zx0 (from make_example.py) is demo.bin packed with ZX0 v2.

RUN_AT  equ $a000                   ; the demo's parity buffers, free until it loads
DEST    equ $8000

    org 0
stub:
    ld hl,payload - stub
    add hl,bc
    ld de,RUN_AT
    ld bc,payload_end - payload
    ldir
    jp RUN_AT

payload:
    DISP RUN_AT
    ld hl,packed
    ld de,DEST
    push de                         ; the unpacker's RET starts the demo
    INCLUDE "zx0/dzx0_standard.asm"
packed:
    INCBIN "demo.zx0"
run_end:
    ENT
payload_end:

    ASSERT RUN_AT >= DEST + DEMO_LEN    ; the unpacked demo stays clear of the copy
    ASSERT run_end <= $b000             ; and the copy of the loader's work area
