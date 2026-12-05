; The demo's boot, what the BASIC loader's REM line holds (packed; remstub.asm
; unpacks it to $8000): the P4 loader and the glue its loads need, the rewind
; prompt, the hook and print. It loads the demo code, the first block on the
; tape, to CODE_AT, just past itself, and jumps there; the code loads the
; screen and the 14 KB block through load_block. demo.asm includes this file
; and sets the constants it uses.
;
; With DEMO_ROM it is the baseline's boot: a wrapper for the ROM's LD-BYTES
; with the same rewind prompt, and print, and no P4 code.

    org $8000

boot:
    ld ix,CODE_AT
    ld de,CODE_LEN
    IFDEF DEMO_ROM
    call load_block                 ; LD-BYTES returns only with the block in
    jp CODE_AT
    ELSE
    ld a,CODE_ID
    ld c,GROUP
    call load_block
    jp c,CODE_AT
; SPACE stopped a load, here or in the code: say so and return to BASIC.
stopped:
    ld a,2
    call CHAN_OPEN
    ld hl,msg_stop                  ; and on into print
    ENDIF

; Print the string at HL, ended by $ff, through channel 2.
print:
    ld a,(hl)
    cp $ff
    ret z
    rst $10
    inc hl
    jr print

    IFDEF DEMO_ROM
; Load the headerless ROM block IX/DE (flag $FF) with the ROM's loader. A bad
; block can only be read again from its start: ask for a rewind and wait for
; it. BREAK stops it from inside the ROM, with report D. Carry: loaded.
load_block:
    ld (args_ix),ix
    ld (args_de),de
.again:
    ld ix,(args_ix)
    ld de,(args_de)
    ld a,$ff
    scf
    call LD_BYTES
    ret c
    ld a,2
    call CHAN_OPEN
    ld hl,msg_rewind
    call print
    jr .again

    ELSE
; Load the block IX/DE/A/C; on a failed pass ask for a rewind and resume.
; Carry: loaded. No carry: stopped with SPACE.
load_block:
    ld (args_ix),ix
    ld (args_de),de
    ld (args_a),a
    ld a,c
    ld (args_c),a
    ld a,(args_a)
    call p4.load
.again:
    ret c
    cp 3
    jr z,.break
    ld a,2
    call CHAN_OPEN
    ld hl,msg_rewind
    call print
    ld ix,(args_ix)
    ld de,(args_de)
    ld a,(args_c)
    ld c,a
    ld a,(args_a)
    call p4.resume
    jr .again
.break:
    or a
    ret

; Called by the loader between chunks with A = 0 (a chunk is in), 2 (still
; waiting). Uses no ROM routines and keeps to a few hundred T-states.
hook:
    cp 2
    jr z,.waiting
    IF !P4_LOAD_BORDER
    ld a,(p4.got)                   ; the border counts the chunks
    and 7
    out ($fe),a
    ENDIF                           ; (with stripes, the loader draws it)
    or a
    ret
.waiting:
    ld a,$7f                        ; SPACE stops the load
    in a,($fe)
    rra
    ccf
    ret
    ENDIF

msg_rewind: db 22, 21, 0, "Rewind a little and press PLAY", $ff
    IFNDEF DEMO_ROM
msg_stop:   db 22, 21, 0, "Stopped.                      ", $ff
    ENDIF

args_ix:    dw 0
args_de:    dw 0
    IFNDEF DEMO_ROM
args_a:     db 0
args_c:     db 0

    INCLUDE "../src/p4fast.asm"
    INCLUDE "../src/p4load.asm"
    ENDIF
boot_end:
