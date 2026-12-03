; The program in the NRZ demo's REM line: the NRZ loader (nrz.asm, without
; the saver) and the few bytes that start it. Everything else comes off the
; tape in NRZ: first the demo's code (show.asm), which boot loads to CODE_AT
; and jumps to, then the screen and the 14 KB block, which the code loads
; with load_block.
;
; A block that fails to load stops with the ROM's own report, as LOAD does:
; R Tape loading error, or D BREAK - CONT repeats for SPACE while the loader
; waits for the pilot.
;
; remstub.asm unpacks this to $8000. Its layout does not depend on
; CODE_LEN: make_show.py assembles it once to give show.asm load_block's
; address, and again with the code's length, and checks that nothing moved.

    INCLUDE "boot.inc"              ; CODE_AT, CODE_LEN, NRZ_CELL

NRZ_WORK        equ $b000
NRZ_LOAD_ONLY   equ 1

BORDCR      equ $5c48               ; system variable: the border colour, in bits 3-5

    org $8000

boot:
    ld ix,CODE_AT                   ; the code, the first NRZ block
    ld de,CODE_LEN
    ld hl,CODE_AT
    push hl                         ; load_block's RET starts it
    ; fall through

; Load the NRZ block IX/DE, or stop with report R, or D for SPACE.
load_block:
    call nrz.load                   ; it leaves IY alone, gives HL' back and EIs
    ret c
    ld c,a                          ; nrz.load's error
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

    INCLUDE "nrz.asm"
boot_end:

    ASSERT boot_end <= CODE_AT
