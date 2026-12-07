; The program in the A1 demo's REM line: the A1 loader (digload.asm) and the
; few bytes that start it. remstub.asm unpacks it to $8000. It loads the
; demo's code (show.asm), the first A1 block on the tape, to CODE_AT and
; jumps there; the code's RET goes back to BASIC.
;
; `load` is also what the code calls for the screen and the block: dig.load
; for the block IX/DE, which returns only if the block loaded. A block that
; fails stops with the ROM's own report, as LOAD does: R Tape loading error,
; or D BREAK - CONT repeats for SPACE while the loader waits for the pilot.
;
; make_show.py assembles this twice: first with any CODE_LEN, for the
; addresses show.asm needs, then with the code's length. Nothing here moves
; with CODE_LEN, and make_show.py checks that.

    INCLUDE "boot.inc"              ; CODE_AT, CODE_LEN

BORDCR      equ $5c48               ; system variable: the border colour, in bits 3-5

    org $8000

boot:
    ld ix,CODE_AT
    ld de,CODE_LEN
    call load
    jp CODE_AT

; Load the block IX/DE with dig.load (which gives IY and the interrupts
; back). Returns with carry if it loaded; otherwise stops with a report.
load:
    call dig.load
    ret c
    ld c,a                          ; dig.load's error
    ld a,(BORDCR)                   ; the border back, as the ROM's loader does
    and $38
    rrca
    rrca
    rrca
    out ($fe),a
    ld a,c
    cp 3                            ; BREAK
    jr z,.break
    rst 8
    db $1a                          ; R Tape loading error
.break:
    rst 8
    db $0c                          ; D BREAK - CONT repeats

    INCLUDE "digload.asm"
boot_end:

    ASSERT boot_end <= CODE_AT
