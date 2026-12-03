; The P4 demo (example/demo.asm) with its tape in the digital max-speed
; format, profile A1: the same BASIC loader, screen, block and show. The REM
; line holds only the A1 loader and boot.asm, which loads this code, the
; first A1 block, to CODE_AT and jumps here. This loads the screen straight
; into the display and a 14 KB block at $C000 with boot's `load`, checks the
; block's sum, then plays what the block holds (w87/play.asm) until a key is
; pressed.
;
; A block that fails to load stops with the ROM's report, as LOAD does
; (boot.asm): R Tape loading error, or D BREAK for SPACE while the loader
; waits for the pilot.
;
; Memory: boot and the loader at $8000 (the loader keeps its state in its
; own code), this code at CODE_AT, the block at $C000. Once the block is in,
; play.asm takes $A000-$B2B4 for its own tables.

    INCLUDE "demo-data.inc"         ; EXPECTED_SUM, DATA_LEN, W87_*, CODE_AT, and
                                    ; boot_load: boot.asm's load, from its first pass

DATA_AT     equ $c000

CHAN_OPEN   equ $1601               ; ROM: open channel A (2: the upper screen)
CLS         equ $0d6b

    org CODE_AT

start:
    call CLS
    ld a,2
    call CHAN_OPEN
    ld hl,msg_title
    call print

    ld ix,$4000                     ; the screen, straight into the display
    ld de,6912
    call boot_load                  ; returns only if it loaded
    ld ix,DATA_AT
    ld de,DATA_LEN
    call boot_load

    ld hl,DATA_AT                   ; the 16-bit sum of the block, checked
    ld bc,DATA_LEN                  ; against the one make_show.py put in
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

; Print the string at HL, ended by $ff, through channel 2.
print:
    ld a,(hl)
    cp $ff
    ret z
    rst $10
    inc hl
    jr print

msg_title:  db 22, 0, 0, "Digital tape demo (A1, 28 kbps)", 13, "Loading a screen and 14K...", 13, $ff
msg_ok:     db 22, 21, 0, "Loaded, checksum OK.          ", $ff
msg_sum:    db 22, 21, 0, "Loaded, but checksum BAD.     ", $ff

result:     db $ff                  ; for tests: 0 ok, 1 bad sum
expected_sum: dw EXPECTED_SUM       ; from demo-data.inc, written by make_show.py

    INCLUDE "../example/w87/play.asm"
show_end:
    ASSERT show_end <= $a000            ; play.asm's tables
