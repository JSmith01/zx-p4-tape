; The demo's show: a two-voice beeper tune and the dancing figure, until a
; key is pressed. Needs W87_FRAMES, W87_LOWER, W87_UPPER (from
; demo-data.inc) and figure.py's layout.
;
; The sound loop takes exactly one scan line a pass (224 T on the 48K and the
; Pentagon, 228 T on the 128K and +2A/+3) and runs a frame's worth of passes
; from the interrupt on. Each pass adds both voices' steps to their phases,
; sends voice 1 to the speaker, copies 4 bytes of the figure and sends voice
; 2. Those six accesses to the ULA's ports and memory fall in the part of the
; line the ULA leaves alone, so the pass never waits and the pitch stays
; true. Voice 1 holds the speaker for about a third of a pass and voice 2
; for the rest, so voice 2 is the louder.
;
; Where each pass copies to comes from a table of addresses, one per pass,
; that SP walks through. A new picture is copied top to bottom just ahead of
; the beam, so no frame shows half of it; passes with nothing to copy write
; to a scratch address. The table's last entry is outside $4000-$7FFF and
; $C000-$FFFF (bit 6 clear) and ends the frame.
;
; Between frames, interrupts on and HALT: the tune steps on, the next table
; is chosen, the keys are read. Memory: tables at $A000, the IM 2 vectors and
; handler in $B100-$B2B4, all of it free once the tape is in.

    MODULE w87

FIG_COL     equ 12              ; as figure.py
FIG_ROW     equ 10
FIG_W       equ 8
FIG_H       equ 12
FRAME_SIZE  equ FIG_W * FIG_H * 9
GROUPS      equ FRAME_SIZE / 4  ; passes that copy
LEAD        equ 4               ; passes before the first copy
FRAME_COUNT equ 16              ; pictures in the cycle

IDLE_TAB    equ $a000           ; up to 320 entries each
COPY_TAB    equ $a400
VEC         equ $b100           ; 257 bytes of HANDLER >> 8
HANDLER     equ $b2b2
SCRATCH     equ $fff0           ; bit 6 set: copy here when idle
LAST        equ $bff0           ; bit 6 clear: the frame's last pass

; voice record
V_PTR   equ 0                   ; next event
V_LEFT  equ 2                   ; frames left of this one
V_STEP  equ 3
V_DUTY  equ 5
V_START equ 6                   ; the stream, for the repeat
V_DUTY0 equ 8                   ; duty at the start of a note
V_DECAY equ 9                   ; taken off each frame
V_FLOOR equ 10                  ; down to this

play:
    ld (saved_sp),sp
    exx
    ld (saved_hl2),hl           ; BASIC wants HL' back
    exx
    di
    ld hl,VEC                   ; IM 2 through a full vector table
    ld de,VEC + 1
    ld bc,256
    ld (hl),HANDLER >> 8
    ldir
    ld a,$c3
    ld (HANDLER),a
    ld hl,isr
    ld (HANDLER + 1),hl
    ld a,VEC >> 8
    ld i,a
    im 2

    call detect
    call tables
    ld hl,lower_init
    ld de,lower
    ld bc,22
    ldir
    ld a,1
    ld (anim_wait),a
    ld a,FRAME_COUNT - 1
    ld (anim_n),a
    ld ix,0
    exx
    ld hl,0
    exx

frame:
    ld sp,(saved_sp)
    xor a                       ; any key stops it
    in a,($fe)
    cpl
    and $1f
    jr nz,quit
    ld iy,lower
    call voice
    ld (pass.duty1 + 1),a
    ld iy,upper
    call voice
    ld (pass.duty2 + 1),a
    call anim
    exx
    ld de,(lower + V_STEP)
    ld bc,(upper + V_STEP)
    exx
    ld hl,(src)
    ei
vsync:
    halt                        ; the handler returns with interrupts off
coarse:
    ld b,1
    djnz $                      ; 13 T a step: puts the copies and OUTs
fine:
    jr $+2                      ; where the ULA is idle; 4 T a NOP skipped
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,(tab)

pass:                           ; 224 T (228 with .pad patched)
    exx                         ; 4
    add hl,de                   ; 11 voice 1
    ld a,h                      ; 4
.duty1:
    cp 0                        ; 7
    sbc a,a                     ; 4
    and $10                     ; 7
    ex af,af'                   ; 4
    add ix,bc                   ; 15 voice 2
    ld a,ixh                    ; 8
.duty2:
    cp 0                        ; 7
    sbc a,a                     ; 4
    and $10                     ; 7
    exx                         ; 4
    pop de                      ; 10 where to copy
    bit 6,d                     ; 8 Z: the last pass (LDI and OUT keep Z)
    ex af,af'                   ; 4
    out ($fe),a                 ; 11 voice 1
    ex af,af'                   ; 4
    ldi                         ; 16
    ldi                         ; 16
    ldi                         ; 16
    ldi                         ; 16
    out ($fe),a                 ; 11 voice 2
.pad:
    nop                         ; 8: 12 with JR $+2 here on 228-T machines
    nop
    nop                         ; 8
    nop
    jp nz,pass                  ; 10
    jp frame

quit:
    ld sp,(saved_sp)
    xor a
    out ($fe),a
    im 1
    ld iy,$5c3a
    exx
    ld hl,(saved_hl2)
    exx
    ei
    ret

isr:
    push hl
    ld hl,ticks
    inc (hl)
    pop hl
    ret

; Time a frame and set the pass for the machine: 48K, 128K and +2A/+3
; (228-T lines), or Pentagon.
detect:
    ld hl,ticks
    ei
.sync:
    halt
    ld a,(hl)
    ld bc,0
    ei
.count:
    inc bc                      ; 23 T a round
    cp (hl)
    jp z,.count
    ld hl,models
    ld de,6
.find:
    ld a,c                      ; BC < the model's limit?
    sub (hl)
    inc hl
    ld a,b
    sbc a,(hl)
    inc hl
    jr c,.found
    add hl,de
    jr .find
.found:
    ld e,(hl)                   ; passes a frame
    inc hl
    ld d,(hl)
    inc hl
    ld (passes),de
    ld a,(hl)
    ld (pass.pad),a
    inc hl
    ld a,(hl)
    ld (coarse + 1),a
    inc hl
    ld a,(hl)
    ld (fine + 1),a
    inc hl
    ld a,(hl)
    ld (model),a
    ret

; Fill IDLE_TAB and COPY_TAB for (passes).
tables:
    ld hl,IDLE_TAB
    ld bc,(passes)
    dec bc
    call scratch
    call last
    ld hl,COPY_TAB
    ld bc,LEAD
    call scratch
    ld ix,rows
    ld c,FIG_H
.row:
    ld e,(ix+0)
    ld d,(ix+1)
    ld b,8
.line:
    call two
    inc d
    djnz .line
    ld e,(ix+2)
    ld d,(ix+3)
    call two
    inc ix
    inc ix
    inc ix
    inc ix
    dec c
    jr nz,.row
    push hl
    ld hl,(passes)
    ld bc,-(LEAD + GROUPS + 1)
    add hl,bc
    ld b,h
    ld c,l
    pop hl
    call scratch
last:
    ld (hl),LAST & 255
    inc hl
    ld (hl),LAST >> 8
    inc hl
    ret
two:                            ; DE and DE+4
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld a,e
    add a,4
    ld (hl),a
    inc hl
    ld (hl),d
    inc hl
    ret
scratch:                        ; BC entries of SCRATCH
    ld a,b
    or c
    ret z
    ld (hl),SCRATCH & 255
    inc hl
    ld (hl),SCRATCH >> 8
    inc hl
    dec bc
    jr scratch

; Step the voice at IY by a frame. A: its duty for this frame (0 silent).
voice:
    dec (iy+V_LEFT)
    jr nz,.held
    ld l,(iy+V_PTR)
    ld h,(iy+V_PTR+1)
    ld a,(hl)
    or a
    jr nz,.event
    ld l,(iy+V_START)           ; the end: round again
    ld h,(iy+V_START+1)
    ld a,(hl)
.event:
    ld (iy+V_LEFT),a
    inc hl
    ld a,(hl)
    ld (iy+V_STEP),a
    inc hl
    or (hl)
    ld a,(hl)
    ld (iy+V_STEP+1),a
    inc hl
    ld (iy+V_PTR),l
    ld (iy+V_PTR+1),h
    ld a,(iy+V_DUTY0)
    jr nz,.set
    xor a                       ; a rest
.set:
    ld (iy+V_DUTY),a
    ret
.held:
    ld a,(iy+V_LEFT)
    dec a
    ret z                       ; the note's last frame: a gap before the next
    ld a,(iy+V_DUTY)
    or a
    ret z
    sub (iy+V_DECAY)
    jr c,.floor
    cp (iy+V_FLOOR)
    jr nc,.keep
.floor:
    ld a,(iy+V_FLOOR)
.keep:
    ld (iy+V_DUTY),a
    ret

; Choose the next frame's table: a new picture every 4 and 3 frames in
; turn, 16 to two beats.
anim:
    ld hl,anim_wait
    dec (hl)
    jr nz,.idle
    ld a,(anim_alt)
    xor 7
    ld (anim_alt),a
    ld (hl),a
    ld a,(anim_n)
    inc a
    and FRAME_COUNT - 1
    ld (anim_n),a
    add a,a
    ld l,a
    ld h,0
    ld de,pictures
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (src),hl
    ld hl,COPY_TAB
    ld (tab),hl
    ret
.idle:
    ld hl,0                     ; copy the ROM to SCRATCH
    ld (src),hl
    ld hl,IDLE_TAB
    ld (tab),hl
    ret

; detect's limits: (rounds of 23 T below, passes, .pad, coarse, fine, id).
; coarse and fine put the first OUT 96 T after the ISR's return, which
; tests/test_show.py --sweep finds to be in the middle of the window that
; works: 87-104 T on the 48K, 71-106 on the 128K, 75-106 on the +2A/+3.
models:
    dw 3060, 305
    db $00, 8, 2, 0             ; 48K: 69,888 T
    dw 3100, 304
    db $18, 8, 2, 1             ; 128K, +2A/+3: 70,908 T
    dw $ffff, 313
    db $00, 8, 2, 2             ; Pentagon: 71,680 T, no contention

rows:                           ; each row's first bitmap byte and attribute
.r = FIG_ROW
    DUP FIG_H
    dw $4000 | (.r & $18) << 8 | (.r & 7) << 5 | FIG_COL
    dw $5800 + .r * 32 + FIG_COL
.r = .r + 1
    EDUP

pictures:                       ; where each frame's copy starts reading
.i = 0
    DUP FRAME_COUNT
    dw W87_FRAMES + .i * FRAME_SIZE - LEAD * 4
.i = .i + 1
    EDUP

lower_init:                     ; ptr, left, step, duty, start, duty0, decay, floor
    dw W87_LOWER
    db 1
    dw 0
    db 0
    dw W87_LOWER
    db 96, 3, 40
upper_init:
    dw W87_UPPER
    db 1
    dw 0
    db 0
    dw W87_UPPER
    db 128, 5, 36

lower:      ds 11
upper:      ds 11
saved_sp:   dw 0
saved_hl2:  dw 0
passes:     dw 0
model:      db 0
ticks:      db 0
src:        dw 0
tab:        dw 0
anim_wait:  db 0
anim_alt:   db 4
anim_n:     db 0

    ENDMODULE
