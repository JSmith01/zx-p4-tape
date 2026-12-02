; NRZ demo: load a screen in 4B5B NRZI (nrz.asm) and show it. Then S saves
; the screen in the same format and L loads one again.
;
; The border: black while it works, green after a good load or save, red
; after a failed load (or SPACE, which stops a load). The code runs at
; $8000, the tables at $B000, the screen goes through a buffer at $C000:
; none of it contended on a 48K, so nothing upsets the timing.

NRZ_WORK    equ $b000
SCREEN      equ $4000
BUF         equ $c000
LEN         equ 6912
GREEN       equ 4
RED         equ 2

    org $8000

start:
    xor a
    out ($fe),a
load:
    ld ix,BUF
    ld de,LEN
    call nrz.load
    ld (result),a                   ; 0: loaded, else nrz.load's reason
    ld a,RED
    jr nc,shown
    ld hl,BUF
    ld de,SCREEN
    ld bc,LEN
    ldir
    ld a,GREEN
shown:
    out ($fe),a

ready:                              ; wait for no key, then S or L
    xor a
    in a,($fe)
    cpl
    and $1f
    jr nz,ready
.key:
    ld a,$fd                        ; A S D F G
    in a,($fe)
    bit 1,a
    jr z,save
    ld a,$bf                        ; ENTER L K J H
    in a,($fe)
    bit 1,a
    jr nz,.key
    xor a
    out ($fe),a
    jr load

save:
    xor a
    out ($fe),a
    ld hl,SCREEN
    ld de,BUF
    ld bc,LEN
    ldir
    ld ix,BUF
    ld de,LEN
    call nrz.save
    ld a,GREEN
    out ($fe),a
    jr ready

result:     db $ff

    INCLUDE "nrz.asm"

    ASSERT $ <= NRZ_WORK
