; P4 demo: it runs at 32768 and loads a screen and a 14 KB block in P4, with
; parity, a progress hook and rewind prompts, then plays what the block holds
; (w87/play.asm) until a key is pressed. It reaches the tape packed in the
; BASIC loader's REM line, and remstub.asm unpacks it here.
;
; With DEMO_ROM defined it is the baseline instead: the same demo, loading the
; screen and the block as headerless ROM-format blocks through the ROM's own
; LD-BYTES, with no P4 code at all.
;
; Memory: this code and the loader at $8000, parity buffers $A000-$AFFF,
; the loader's work area $B000-$B4FF, the block at $C000. Once the block is
; in, play.asm takes the buffers and the work area for its own tables.

P4_WORK          equ $b000
P4_PARBUF        equ $a000
P4_PARBUF_GROUPS equ 16
    IFNDEF DEMO_ROM
P4_HOOK          equ hook
    ENDIF

    INCLUDE "demo-data.inc"         ; EXPECTED_SUM, DATA_LEN, P4_PROFILE, W87_*

SCREEN_ID   equ 1
DATA_ID     equ 2
DATA_AT     equ $c000
GROUP       equ 8                   ; the tape has a parity chunk after every 8

CHAN_OPEN   equ $1601               ; ROM: open channel A (2: the upper screen)
CLS         equ $0d6b
LD_BYTES    equ $0556               ; ROM: load a block, A = flag, carry set

    org $8000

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
    jr nc,.stopped

    ld ix,DATA_AT
    ld de,DATA_LEN
    ld a,DATA_ID
    ld c,GROUP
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
; Carry: loaded. No carry: stopped with BREAK.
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
    ld a,(p4.got)                   ; the border counts the chunks
    and 7
    out ($fe),a
    or a
    ret
.waiting:
    ld a,$7f                        ; SPACE stops the load
    in a,($fe)
    rra
    ccf
    ret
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
msg_title:  db 22, 0, 0, "ROM tape demo", 13, "Loading a screen and 14K...", 13, $ff
    ELSE
msg_title:  db 22, 0, 0, "P4 tape demo", 13, "Loading a screen and 14K...", 13, $ff
    ENDIF
msg_rewind: db 22, 21, 0, "Rewind a little and press PLAY", $ff
msg_ok:     db 22, 21, 0, "Loaded, checksum OK.          ", $ff
msg_sum:    db 22, 21, 0, "Loaded, but checksum BAD.     ", $ff
msg_stop:   db 22, 21, 0, "Stopped.                      ", $ff

args_ix:    dw 0
args_de:    dw 0
args_a:     db 0
args_c:     db 0
result:     db $ff                  ; for tests: 0 ok, 1 bad sum, 2 stopped
expected_sum: dw EXPECTED_SUM       ; from demo-data.inc, written by make_example.py

    IFNDEF DEMO_ROM
    INCLUDE "../src/p4fast.asm"
    INCLUDE "../src/p4load.asm"
    ENDIF
    INCLUDE "w87/play.asm"
demo_end:
    ASSERT demo_end <= P4_PARBUF
