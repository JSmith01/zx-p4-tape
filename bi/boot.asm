; The program in the FM, Manchester or MFM demo's REM line: the loader
; (bi.load, bi.asm without its saver) and the few bytes that start it. The
; demo's code (show.asm) is the first bi block on the tape: boot loads it to
; CODE_AT and jumps there, and the code loads the screen and the 14 KB
; block through `load`.
;
;   load    IX = where to load, DE = length. Returns only when the block
;           has loaded. A block that fails stops with the ROM's own report,
;           as LOAD does: R Tape loading error, or D BREAK - CONT repeats
;           for SPACE while bi.load looks for the pilot.
;
; remstub.asm unpacks this to $8000. make_show.py assembles it twice: first
; for the address of `load`, which show.asm needs, then with the code's
; length; the second must keep every address.

    INCLUDE "boot.inc"              ; CODE_AT, CODE_LEN, BI_CODE, BI_CELL

BI_WORK     equ $b000
BI_SAVER    equ 0                   ; the demo only loads
BORDCR      equ $5c48               ; system variable: the border colour, in bits 3-5

    org $8000

boot:
    ld ix,CODE_AT
    ld de,CODE_LEN
    ld hl,CODE_AT
    push hl                         ; load's RET starts the code; the code's
                                    ; RET goes back to BASIC
load:
    call bi.load                    ; it leaves IY and the interrupts as BASIC has them
    ret c
    ld c,a                          ; bi.load's error
    ld a,(BORDCR)                   ; the border back, as the ROM's loader does
    and $38
    rrca
    rrca
    rrca
    out ($fe),a
    ld a,c
    cp 4                            ; SPACE
    jr z,.break
    rst 8
    db $1a                          ; R Tape loading error
.break:
    rst 8
    db $0c                          ; D BREAK - CONT repeats

    INCLUDE "bi.asm"
boot_end:

    ASSERT boot_end <= CODE_AT
