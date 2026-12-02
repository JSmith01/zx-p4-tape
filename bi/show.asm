; The P4 demo (example/demo.asm) with its tape in FM, Manchester or MFM
; instead of P4: the same BASIC loader, screen, block and show, loaded by
; bi.load (bi.asm). It runs at 32768, loads the screen straight into the
; display and a 14 KB block at $C000, then plays what the block holds
; (w87/play.asm) until a key is pressed.
;
; bi.asm has no chunks, parity or rewind prompts: a block that fails to
; load is loaded again from its pilot, after "rewind" is printed; SPACE
; stops.
;
; Memory: this code and the loader at $8000, the loader's tables at
; $B000-$B3FF, the block at $C000. Once the block is in, play.asm takes
; $A000-$B2B4 for its own tables.

BI_WORK         equ $b000

    INCLUDE "demo-data.inc"         ; EXPECTED_SUM, DATA_LEN, W87_*, BI_CODE, BI_CELL

DATA_AT     equ $c000

CHAN_OPEN   equ $1601               ; ROM: open channel A (2: the upper screen)
CLS         equ $0d6b

    org $8000

start:
    call CLS
    ld a,2
    call CHAN_OPEN
    ld hl,msg_title
    call print

    ld ix,$4000                     ; the screen, straight into the display
    ld de,6912
    call load_block
    jr nc,.stopped

    ld ix,DATA_AT
    ld de,DATA_LEN
    call load_block
    jr nc,.stopped

    ld hl,DATA_AT                   ; the 16-bit sum of the block, checked
    ld bc,DATA_LEN                  ; against the one make_example.py put in
    ld de,0
.sum:
    ld a,(hl)
    add a,e
    ld e,a
    jr nc,.nc
    inc d
.nc:
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,.sum
    ld hl,(expected_sum)
    or a
    sbc hl,de
    ld a,1
    jr nz,.done
    xor a
.done:
    ld (result),a                   ; 0: both blocks loaded and checked
    or a
    call z,w87.play                 ; until a key
    ld a,2
    call CHAN_OPEN
    ld hl,msg_ok
    ld a,(result)
    or a
    jr z,.say
    ld hl,msg_sum
.say:
    call print
    xor a
    out ($fe),a
    ret
.stopped:
    ld a,2
    ld (result),a
    ld a,2
    call CHAN_OPEN
    ld hl,msg_stop
    call print
    ret

; Load the block IX/DE; after a failed load say "rewind" and try again
; from the next pilot. Carry: loaded. No carry: stopped with SPACE.
load_block:
    ld (args_ix),ix
    ld (args_de),de
.again:
    ld ix,(args_ix)
    ld de,(args_de)
    call bi.load
    ret c
    cp 4
    jr z,.break
    ld a,2
    call CHAN_OPEN
    ld hl,msg_rewind
    call print
    jr .again
.break:
    or a
    ret

; Print the string at HL, ended by $ff, through channel 2.
print:
    ld a,(hl)
    cp $ff
    ret z
    rst $10
    inc hl
    jr print

    IF BI_CODE == 0
msg_title:  db 22, 0, 0, "FM tape demo", 13
    ELSEIF BI_CODE == 1
msg_title:  db 22, 0, 0, "Manchester tape demo", 13
    ELSE
msg_title:  db 22, 0, 0, "MFM tape demo", 13
    ENDIF
            db "Loading a screen and 14K...", 13, $ff
msg_rewind: db 22, 21, 0, "Load error: rewind, press PLAY", $ff
msg_ok:     db 22, 21, 0, "Loaded, checksum OK.          ", $ff
msg_sum:    db 22, 21, 0, "Loaded, but checksum BAD.     ", $ff
msg_stop:   db 22, 21, 0, "Stopped.                      ", $ff

args_ix:    dw 0
args_de:    dw 0
result:     db $ff                  ; for tests: 0 ok, 1 bad sum, 2 stopped
expected_sum: dw EXPECTED_SUM       ; from demo-data.inc, written by make_example.py

    INCLUDE "bi.asm"
    INCLUDE "../example/w87/play.asm"
demo_end:
    ASSERT demo_end <= $a000            ; remstub.asm unpacks from there
