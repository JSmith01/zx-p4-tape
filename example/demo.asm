; P4 demo: it loads its code, a screen and a 14 KB block in P4, with parity, a
; progress hook and rewind prompts, then plays what the block holds
; (w87/play.asm) until a key is pressed. Two parts, each its own file:
;
; boot.bin  boot.asm at 32768: the P4 loader, the glue its loads need, and a
;           few bytes that load the code and jump to it. It reaches the tape
;           packed in the BASIC loader's REM line, and remstub.asm unpacks it.
; code.bin  this file's code at CODE_AT, just past the boot: the title, the
;           screen and the block through the boot's load_block, the sum check
;           and the show. It is the first P4 block on the tape, id CODE_ID.
;
; With DEMO_ROM defined it is the baseline instead: the same demo, loading
; the code, the screen and the block as headerless ROM-format blocks through
; the ROM's own LD-BYTES, with no P4 code at all.
;
; Memory: the boot at $8000 and the code after it, parity buffers
; $A000-$AFFF, the loader's work area $B000-$B4FF, the block at $C000. Once
; the block is in, play.asm takes the buffers and the work area for its own
; tables.

P4_WORK          equ $b000
P4_PARBUF        equ $a000
P4_PARBUF_GROUPS equ 16
    IFNDEF DEMO_ROM
P4_HOOK          equ hook
    ENDIF

    INCLUDE "demo-data.inc"         ; EXPECTED_SUM, DATA_LEN, P4_PROFILE, W87_*

CODE_ID     equ 3
SCREEN_ID   equ 1
DATA_ID     equ 2
DATA_AT     equ $c000
GROUP       equ 8                   ; the tape has a parity chunk after every 8

CHAN_OPEN   equ $1601               ; ROM: open channel A (2: the upper screen)
CLS         equ $0d6b
LD_BYTES    equ $0556               ; ROM: load a block, A = flag, carry set

    OUTPUT "boot.bin"
    INCLUDE "boot.asm"

CODE_AT     equ boot_end
CODE_LEN    equ code_end - CODE_AT

    OUTPUT "code.bin"
    org CODE_AT

start:
    call CLS
    ld a,2
    call CHAN_OPEN
    ld hl,msg_title
    call print

    ld ix,$4000                     ; the screen, straight into the display
    ld de,6912
    ld a,SCREEN_ID
    ld c,GROUP
    call load_block
    IFNDEF DEMO_ROM
    jr nc,.stopped
    ENDIF

    ld ix,DATA_AT
    ld de,DATA_LEN
    ld a,DATA_ID
    ld c,GROUP
    call load_block
    IFNDEF DEMO_ROM
    jr nc,.stopped
    ENDIF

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
    IFNDEF DEMO_ROM
.stopped:
    ld a,2
    ld (result),a
    jp stopped                      ; the boot's: "Stopped." and back to BASIC
    ENDIF

    IFDEF DEMO_ROM
msg_title:  db 22, 0, 0, "ROM tape demo", 13, "Loading a screen and 14K...", 13, $ff
    ELSE
msg_title:  db 22, 0, 0, "P4 tape demo", 13, "Loading a screen and 14K...", 13, $ff
    ENDIF
msg_ok:     db 22, 21, 0, "Loaded, checksum OK.          ", $ff
msg_sum:    db 22, 21, 0, "Loaded, but checksum BAD.     ", $ff

result:     db $ff                  ; for tests: 0 ok, 1 bad sum, 2 stopped
expected_sum: dw EXPECTED_SUM       ; from demo-data.inc, written by make_example.py

    INCLUDE "w87/play.asm"
code_end:
    ASSERT code_end <= P4_PARBUF    ; clear of the parity buffers and the block
