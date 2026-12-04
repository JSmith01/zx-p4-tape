; P4 tape loader, the part that times edges: find a pilot, calibrate on it,
; find the sync and read one chunk into STAGE. It must run from RAM that the
; ULA never contends: $8000-$BFFF on every Spectrum model. Everything here
; between two edges is counted in T-states by tools/gen_timing.py; don't
; change those paths without regenerating src/p4timing.inc and re-running
; tests/test_loader.py.
;
; Include it anywhere in $8000-$BFFF (or assemble it with DISP for that range
; and copy it there). p4load.asm is the rest of the loader and may go anywhere.

    INCLUDE "p4config.inc"

    MODULE p4

fast_start:

; Find a pilot, calibrate on it, wait for the sync and fall into the chunk.
; Z: timed out (no edge for twice a pilot half) or the chunk broke off.
; NZ: STAGE holds the chunk. Uses everything; HL' and BC' as read_bit says.
; With P4_REPAIR it also uses IX and IY, and NEARP must be clear on entry.
find_sync:
    in a,($fe)
    and $40
    IF @P4_LOAD_BORDER
    or 2                        ; the border red, MIC clear
    ENDIF
    ld e,a                      ; E: the level now, as bit 6
.restart:
    ld hl,(RESTARTS)            ; pilot restarts, a budget kept by the caller
    inc hl
    ld (RESTARTS),hl
    ld a,h
    cp RESTART_HI
    jr c,.lock_on
    xor a                       ; Z: let the caller look at the budget
    ret
.lock_on:
    ld c,LOCK_N
.lock:
    ld b,HP0
.s1:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.s1
    P4_EDGE
    ld a,b
    cp HMIN_B
    jr c,.restart
    ld a,DLYP
.d1:
    dec a
    jr nz,.d1
    dec c
    jr nz,.lock

    ld hl,0                     ; the sum of B over 64 pilot halves
    ld c,64
.cal:
    ld b,HP0
.s2:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.s2
    P4_EDGE
    ld a,b
    cp HMIN_B
    jr c,.restart
    add a,l
    ld l,a
    jr nc,.nc
    inc h
.nc:
    ld a,DLYP
.d2:
    dec a
    jr nz,.d2
    dec c
    jr nz,.cal

    push de                     ; keep E, the level
    ld de,-64*HP0
    add hl,de                   ; HL: 64 times the mean pilot count
    push hl
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    ex de,hl                    ; DE: X, 8 times the mean
    ld hl,0
    ld b,N0
.mul:
    add hl,de
    djnz .mul                   ; HL: X*N0, 128 times the lowest threshold
    ex de,hl
    add hl,hl
    add hl,hl
    ex de,hl                    ; DE: 4X, a quarter of a pilot half: one step
    P4_THRESHOLD R1, K1, t1
    add hl,de
    P4_THRESHOLD R2, K2, t2
    ld (t2b+1),a
    add hl,de
    P4_THRESHOLD R3, K3, t3
    IF @P4_TRACK
    ld c,a                      ; C: T3
    ld a,(t1+1)
    ld b,a                      ; B: T1
    ld a,c
    sub b
    srl a
    ld d,a                      ; D: one step in B units
    ld a,(t2+1)
    ld e,a                      ; E: T2
    ld a,b                      ; B >= T passes a threshold, so a boundary is
    add a,a                     ; at T - 1/2; the centres sit half a step
    dec a                       ; outside the outer ones and midway between
    sub d                       ; the inner ones
    ld (CENTRES),a
    ld a,b
    add a,e
    dec a
    ld (CENTRES+1),a
    ld a,e
    add a,c
    dec a
    ld (CENTRES+2),a
    ld a,c
    add a,a
    dec a
    add a,d
    ld (CENTRES+3),a
    IF @P4_REPAIR
    ; Mark NEARP, by 2*count: within 1.5 counts of a threshold (about 57 T)
    ; a symbol is worth trying across it if its chunk fails. Bit 6: the
    ; other symbol is the one above; bit 7: 1.5 counts away, not 0.5.
    ld h,HIGH NEARP
    ld a,b
    call .mark
    ld a,e
    call .mark
    ld a,c
    call .mark
    ld a,d                      ; a count 2 steps past T3 is pilot, not data:
    add a,a                     ; the sync was a glitch inside the pilot
    add a,c
    jr c,.never
    add a,a
    jr .fly_set
.never:
    ld a,$ff
.fly_set:
    ld (fly_cp+1),a
    ld ix,SYMS
    ld iy,NEARP
    ENDIF
    ld a,(CENTRES)              ; the first symbol has nothing to follow
    ex af,af'
    exx
    ld hl,CENTRES
    ld de,0                     ; E': the offset in eighths of a count
    exx
    ENDIF
    IF @P4_REPAIR
    jr .marked
.mark:                          ; A = a threshold T: mark T-2 .. T+1
    add a,a
    sub 4
    ld l,a
    ld (hl),$c1
    inc l
    inc l
    ld (hl),$41
    inc l
    inc l
    ld (hl),$01
    inc l
    inc l
    ld (hl),$81
    ret
.marked:
    ENDIF
    pop hl                      ; 64 times the mean again
    add hl,hl
    add hl,hl
    ld a,h                      ; the mean
    pop de
    ld c,a                      ; a sync half is shorter than 5/8 of a pilot half
    srl a
    srl c
    srl c
    srl c
    add a,c
    add a,HP0
    ld (.seek_min+1),a
    ld (.short_min+1),a
    ld hl,STAGE

.seek:
    ld b,HP0
.s3:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.s3
    P4_EDGE
    ld a,b
.seek_min:
    cp HMIN_B
    jr c,.short
    ld a,DLYP
.d3:
    dec a
    jr nz,.d3
    jr .seek
.short:                         ; the first sync half, or a glitch
    ld b,HP0
.s4:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.s4
    P4_EDGE
    ld a,b
.short_min:
    cp HMIN_B
    jp nc,.seek
    P4_DATA_COLOURS
    ld c,1
    ld a,DLYF
.d4:
    dec a
    jr nz,.d4
    ld b,BDF
    jp read_bit_h1

; Read the chunk into HL, BC' bytes. A full period is one symbol of two bits;
; C collects them behind a marker bit, E is the level, B the count. Every
; path from an edge to the next sample takes about the same time, and B's
; start makes up the rest. Tracking keeps 2*B in A', HL' at the centre of the
; symbol just read and the offset in E'.
read_bit:
    ld b,BD0
read_bit_h1:
.h1:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.h1
    P4_EDGE
    IF @P4_TRACK
    exx
    ex af,af'                   ; 2*B of the last symbol
    IF @P4_REPAIR
    ld d,a                      ; 81 T: note how near a threshold it came
    ld iyl,a
    ld a,(iy+0)
    ld (ix+0),a
    inc ix
    ld a,d
fly_cp:
    cp $ff                      ; pilot-length? (set at calibration)
    jp nc,flywheel
fly_ret:
    ENDIF
    sub (hl)                    ; e: its error, in half counts
    sra a
    add a,e
    ld e,a                      ; offset += e/8, in eighths
    add a,4
    sra a
    sra a
    sra a                       ; round(offset)
    neg
    exx
    add a,b
    ld b,a                      ; this count starts round(offset) lower
    ENDIF
    ld a,DLY1
.d1:
    dec a
    jr nz,.d1
.h2:
    inc b
    ret z
    in a,($fe)
    xor e
    add a,a
    jp p,.h2
    P4_EDGE
decide:
    ld a,b                      ; high bit: at or past the middle threshold
t2:
    cp 0
    ccf
    rl c
    ld a,b                      ; low bit: the parity of the thresholds passed
t1:
    cp 0
    sbc a,a
    ld d,a
    ld a,b
t2b:
    cp 0
    sbc a,a
    xor d
    ld d,a
    ld a,b
t3:
    cp 0
    sbc a,a
    xor d
    cpl
    rla
    rl c
    jr c,.byte
    IF @P4_TRACK
    P4_TRACK_SAVE
    ENDIF
    ld a,DLY2
.d2:
    dec a
    jr nz,.d2
    jp read_bit
.byte:
    ld (hl),c
    inc hl
    IF @P4_TRACK
    P4_TRACK_SAVE
    ENDIF
    ld c,1
    exx
    dec bc
    ld a,b
    or c
    exx
    jr z,.done
    ld a,DLY2B
.d3:
    dec a
    jr nz,.d3
    ld b,BDB
    jp read_bit_h1
.done:
    IF @P4_REPAIR
    ex af,af'                   ; note the last symbol too
    ld iyl,a
    ld a,(iy+0)
    ld (ix+0),a
    ENDIF
    or 1                        ; NZ: the chunk is in
    ret

    IF @P4_REPAIR
; A pilot-length symbol, in the alternate registers. In the first byte the
; sync was a hiss glitch inside the pilot: look for the sync again with the
; calibration in hand. Later the chunk is damaged anyway: read on.
flywheel:
    ld a,c                      ; BC': bytes still to read
    cp LOW 261
    jr nz,.damaged
    ld a,b
    cp HIGH 261
    jr nz,.damaged
    ld de,0
    ld hl,CENTRES
    ld a,(hl)
    ex af,af'
    ld ix,SYMS
    exx
    IF @P4_LOAD_BORDER
    ld a,e                      ; back to the pilot's colours
    xor 3
    ld e,a
    ENDIF
    ld hl,STAGE
    jp find_sync.seek
.damaged:
    ld a,d
    jp fly_ret
    ENDIF

fast_end:

    IF !@P4_FAST_ANYWHERE
    ASSERT fast_start >= $8000 && fast_end <= $c000 ; contended RAM breaks the timing
    ENDIF

    ENDMODULE
