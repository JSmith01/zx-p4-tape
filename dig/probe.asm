; The probe tape's Z80 program, written by dig/probe.py: do not edit.
; Entry at the first byte; returns to BASIC. Runs in $8000-$BFFF, captures
; into $C000-$FFFF. See dig/probe.py and docs/experiments/digital-max-speed.md.

    module probe

BUF      equ $c000
TERMMIN  equ 1100
PILMIN   equ 560
SYNMIN   equ 200
RUNMIN   equ 16

; ---------------------------------------------------------------- entry
start:
    di
    push iy
    exx
    push hl
    exx
    ld (savesp),sp
    ld sp,stack_top
    call cls
    ld hl,statics
.st:
    ld a,(hl)
    cp $ff
    jr z,.go
    ld d,a
    inc hl
    ld e,(hl)
    inc hl
    call print_at
    inc hl
    jr .st
.go:
    ld hl,sections
sec_loop:
    ld a,(hl)
    or a
    jp z,finish
    ld (secptr),hl
    cp 1
    jp z,do_tone
    cp 2
    jp z,do_prbs
    jp do_loader
sec_next:
    ld hl,(secptr)
    ld de,8
    add hl,de
    jr sec_loop

finish:
    ld sp,(savesp)
    exx
    pop hl
    exx
    pop iy
    ei
    ld bc,0
    ret

brk_exit:
    ld sp,stack_top
    ld a,10
    ld (lstatus),a
    ld de,21*256
    ld hl,s_break
    call print_at
    jr finish

; ---------------------------------------------------------------- capture
; Waits for a change of level, then times every half until one takes NS
; samples (silence). Count n of half i at BUF+i; half 0 is not timed.
; Half i (i >= 1) was started by a handler of phase i mod 3, and lasted
; 8 * (3n + phase + 6) T from the IN that saw its first edge to the IN
; that saw its last. Carry: BREAK.
capture:
    ld (savesp2),sp
    ld bc,$fffe
    in a,(c)
    and $40
    ld e,a
.w:
    ld a,$7f
    in a,($fe)
    rra
    jr nc,.brk
    in a,(c)
    and $40
    cp e
    jr z,.w
    ld hl,BUF
    or a
    jr z,.low
    ld a,1
    ld (firstlvl),a
    ld sp,wlo1
    xor a
    jp chain_hi
.low:
    ld (firstlvl),a
    ld sp,whi1
    jp chain_lo
.brk:
    scf
    ret

cap_end:
    ld sp,(savesp2)
    ld (capend),hl
    or a
    ret

; Handlers: 72 + 8k T from the IN that saw the edge to the next IN
; (12 in, 11 ret, 7 + 6 + 10 + 7, 8k, 12 jr, 7 add).
start_hi0:
    ld (hl),a
    inc hl
    ld sp,wlo1
    ld a,0
    jr chain_hi
start_hi1:
    ld (hl),a
    inc hl
    ld sp,wlo2
    ld a,0
    nop
    nop
    jr chain_hi
start_hi2:
    ld (hl),a
    inc hl
    ld sp,wlo0
    ld a,0
    nop
    nop
    nop
    nop
    jr chain_hi
chain_hi:                       ; level high: wait for low
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    jp cap_end

start_lo0:
    ld (hl),a
    inc hl
    ld sp,whi1
    ld a,0
    jr chain_lo
start_lo1:
    ld (hl),a
    inc hl
    ld sp,whi2
    ld a,0
    nop
    nop
    jr chain_lo
start_lo2:
    ld (hl),a
    inc hl
    ld sp,whi0
    ld a,0
    nop
    nop
    nop
    nop
    jr chain_lo
chain_lo:                       ; level low: wait for high
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    jp cap_end

wlo0: dw start_lo0
wlo1: dw start_lo1
wlo2: dw start_lo2
whi0: dw start_hi0
whi1: dw start_hi1
whi2: dw start_hi2

; ---------------------------------------------------------------- one section
; Capture, find the sync and the terminator. status: 0 fine, 1 no sync,
; 2 the terminator came `edges` halves late (+) or early (-), 3 no end.
capture_sec:
    call capture
captured:
    jp c,brk_exit
    ld hl,(capend)
    ld de,BUF
    or a
    sbc hl,de
    ld de,40
    call cmp_hl_de
    jr c,capture_sec            ; a few edges in the silence
    call find_sync
    ld a,1
    jr c,.st
    call check_end
.st:
    ld (status),a
    ret

; HL < DE unsigned: carry. HL kept.
cmp_hl_de:
    or a
    sbc hl,de
    add hl,de
    ret

; it_ptr, it_ph, it_lvl for half HL
seek:
    push hl
    ld de,BUF
    add hl,de
    ld (it_ptr),hl
    pop hl
    ld a,l
    and 1
    ld b,a
    ld a,(firstlvl)
    xor b
    ld (it_lvl),a
    ld a,h
    add a,l
    adc a,0
.m3:
    cp 3
    jr c,.m3e
    sub 3
    jr .m3
.m3e:
    ld (it_ph),a
    ret

; HL = the length of the current half, T
cur_m:
    ld hl,(it_ptr)
    ld l,(hl)
    ld h,0
    ld d,h
    ld e,l
    add hl,hl
    add hl,de
    ld a,(it_ph)
    add a,6
    ld e,a
    ld d,0
    add hl,de
    add hl,hl
    add hl,hl
    add hl,hl
    ret

advance:
    ld hl,(it_ptr)
    inc hl
    ld (it_ptr),hl
    ld a,(it_lvl)
    xor 1
    ld (it_lvl),a
    ld a,(it_ph)
    inc a
    cp 3
    jr c,.s
    xor a
.s:
    ld (it_ph),a
    ret

; carry: the current half is the last one captured (or past it)
at_end:
    ld hl,(it_ptr)
    inc hl
    ld de,(capend)
    call cmp_hl_de
    ccf
    ret

find_sync:
    ld hl,1
    call seek
    xor a
    ld (run),a
.lp:
    call at_end
    ret c
    call cur_m
    ld de,PILMIN
    call cmp_hl_de
    jr c,.short
    ld de,TERMMIN
    call cmp_hl_de
    jr nc,.reset
    ld a,(run)
    inc a
    jr z,.nx
    ld (run),a
    jr .nx
.short:
    ld de,SYNMIN
    call cmp_hl_de
    jr c,.reset
    ld a,(run)
    cp RUNMIN
    jr c,.reset
    call advance
    call cur_m
    ld de,SYNMIN
    call cmp_hl_de
    jr c,.reset
    ld de,PILMIN
    call cmp_hl_de
    jr nc,.reset
    call at_end
    ret c
    call advance
    ld hl,(it_ptr)
    ld de,BUF
    or a
    sbc hl,de
    ld (cstart),hl
    or a
    ret
.reset:
    xor a
    ld (run),a
.nx:
    call advance
    jr .lp

check_end:
    ld hl,(cstart)
    call seek
.lp:
    ld hl,(it_ptr)
    ld de,(capend)
    call cmp_hl_de
    ld a,3
    ret nc
    call cur_m
    ld de,TERMMIN
    call cmp_hl_de
    jr nc,.found
    call advance
    jr .lp
.found:
    ld hl,(it_ptr)
    ld de,BUF
    or a
    sbc hl,de
    ld de,(cstart)
    or a
    sbc hl,de
    ld ix,(secptr)
    ld e,(ix+4)
    ld d,(ix+5)
    or a
    sbc hl,de
    ld (edges),hl
    ld a,h
    or l
    ret z
    ld a,2
    ret

; ---------------------------------------------------------------- tones
do_tone:
    call capture_sec
    ld ix,(secptr)
    ld a,(status)
    or a
    jp nz,tone_out
    ld hl,0
    ld (sum_hi),hl
    ld (sum_lo),hl
    ld hl,$5eed
    ld (lfsr),hl
    ld hl,(cstart)
    call seek
    ld bc,0
.lp:
    push bc
    ld c,3
    call bits
    push af
    call cur_m
    pop af
    ld e,a
    ld d,0
    or a
    sbc hl,de
    ld ix,(secptr)
    ld e,(ix+2)
    ld d,(ix+3)
    or a
    sbc hl,de                   ; the error, T
    ld de,255                   ; clamp to -255..255
    bit 7,h
    jr nz,.neg
    call cmp_hl_de
    jr c,.ok
    ex de,hl
    jr .ok
.neg:
    ld de,-255
    call cmp_hl_de
    jr nc,.ok
    ex de,hl
.ok:
    ex de,hl
    ld a,(it_lvl)
    or a
    jr z,.lo
    ld hl,(sum_hi)
    add hl,de
    ld (sum_hi),hl
    jr .nx
.lo:
    ld hl,(sum_lo)
    add hl,de
    ld (sum_lo),hl
.nx:
    call advance
    pop bc
    inc bc
    ld ix,(secptr)
    ld a,c
    cp (ix+4)
    jr nz,.lp
    ld a,b
    cp (ix+5)
    jr nz,.lp
    ld hl,(sum_hi)
    ld de,64
    add hl,de
    ld b,7
    call asr_hl
    ld (t_hi),hl
    ld hl,(sum_lo)
    ld de,64
    add hl,de
    ld b,7
    call asr_hl
    ld (t_lo),hl
    ld ix,(secptr)
    ld a,(ix+1)
    or a
    jr nz,tone_out
    ld hl,(sum_hi)              ; the reference tone: the offset
    ld de,(sum_lo)
    or a
    sbc hl,de
    push hl
    ld de,128
    add hl,de
    ld b,8
    call asr_hl
    ld (ofs),hl
    pop hl
    ld de,1024
    add hl,de
    ld b,11
    call asr_hl
    ld (vraw),hl
tone_out:
    ld ix,(secptr)              ; results: status, 0, hi, lo, edges
    ld l,(ix+1)
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,res_tone
    add hl,de
    ld a,(status)
    ld (hl),a
    inc hl
    inc hl
    ld de,(t_hi)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(t_lo)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(edges)
    ld (hl),e
    inc hl
    ld (hl),d
    ld d,(ix+6)
    ld e,(ix+7)
    ld a,(ix+1)
    or a
    jr z,.ref
    push de
    call set_at
    ld l,(ix+2)
    ld h,(ix+3)
    ld bc,$0400
    call putnum
    pop de
    ld a,e
    add a,5
    ld e,a
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,(t_hi)
    ld bc,$0401
    call putnum
    ld hl,(t_lo)
    ld bc,$0501
    call putnum
    jp sec_next
.bad:
    call put_status
    jp sec_next
.ref:
    ld e,10
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,s_hi
    call puts
    ld hl,(t_hi)
    ld bc,$0401
    call putnum
    ld hl,s_lo
    call puts
    ld hl,(t_lo)
    ld bc,$0401
    call putnum
    ld hl,s_ofs
    call puts
    ld hl,(ofs)
    ld bc,$0401
    call putnum
    jp sec_next

; HL >>= B, arithmetic
asr_hl:
    sra h
    rr l
    djnz asr_hl
    ret

; ---------------------------------------------------------------- profiles
do_prbs:
    call capture_sec
    ld ix,(secptr)
    ld l,(ix+1)
    ld h,0
    add hl,hl
    ld de,prof_ptrs
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (pptr),hl
    ld a,(status)
    or a
    jp nz,prof_out
    ld hl,mm                    ; 8 classes: min, max
    ld b,8
.init:
    ld (hl),$0f                 ; 9999
    inc hl
    ld (hl),$27
    inc hl
    ld (hl),$f1                 ; -9999
    inc hl
    ld (hl),$d8
    inc hl
    djnz .init
    ld hl,$ace1
    ld (lfsr),hl
    ld hl,(cstart)
    call seek
    ld ix,(secptr)
    ld c,(ix+4)
    ld b,(ix+5)
.lp:
    push bc
    ld c,2
    call bits
    ld (sym),a
    ld c,3
    call bits
    ld (dith),a
    call cur_m
    ld a,(dith)
    ld e,a
    ld d,0
    or a
    sbc hl,de
    push hl
    ld a,(sym)
    add a,a
    ld e,a
    ld d,0
    ld hl,(pptr)
    inc hl                      ; NOM
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    or a
    sbc hl,de
    ex de,hl                    ; DE = error
    ld a,(it_lvl)
    add a,a
    add a,a
    ld hl,sym
    add a,(hl)
    add a,a
    add a,a
    ld l,a
    ld h,0
    ld bc,mm
    add hl,bc
    ld c,(hl)
    inc hl
    ld b,(hl)
    push hl
    ld h,d
    ld l,e
    or a
    sbc hl,bc
    pop hl
    jp p,.nomin
    dec hl
    ld (hl),e
    inc hl
    ld (hl),d
.nomin:
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    push hl
    ld h,d
    ld l,e
    or a
    sbc hl,bc
    pop hl
    jp m,.nomax
    jr z,.nomax
    dec hl
    ld (hl),e
    inc hl
    ld (hl),d
.nomax:
    call advance
    pop bc
    dec bc
    ld a,b
    or c
    jr nz,.lp
    call margin
prof_out:
    ld ix,(secptr)              ; results: status, 0, margin, edges
    ld l,(ix+1)
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,res_prof
    add hl,de
    ld a,(status)
    ld (hl),a
    inc hl
    inc hl
    ld de,(marg)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(edges)
    ld (hl),e
    inc hl
    ld (hl),d
    ld d,(ix+6)
    ld e,14
    call set_at
    ld a,(status)
    or a
    jr nz,.bad
    ld hl,(marg)
    ld bc,$0401
    call putnum
    ld ix,(secptr)
    ld d,(ix+6)
    ld e,20
    call set_at
    ld hl,s_no
    ld a,(marg+1)
    bit 7,a
    jr nz,.v
    ld hl,(marg)
    ld de,10
    call cmp_hl_de
    ld hl,s_thin
    jr c,.v
    ld hl,s_yes
.v:
    call puts
    jp sec_next
.bad:
    call put_status
    ld ix,(secptr)
    ld d,(ix+6)
    ld e,24
    call set_at
    ld hl,s_no
    call puts
    jp sec_next

; The margin of the current profile from the classes' extremes: as the
; loader corrects the offset (v from the reference tone, within +-V), each
; extreme moved by -8v (high halves) or +8v (low); then the earliest half
; of symbol s against the threshold below it (EL), the latest against the
; one above (UL). marg = the smallest.
margin:
    ld hl,(pptr)
    ld b,(hl)                   ; V
    ld a,(vraw+1)
    bit 7,a
    ld a,(vraw)
    jr nz,.neg
    or a
    jp m,.big                   ; 128 or more
    cp b
    jr c,.vok
.big:
    ld a,b
    jr .vok
.neg:
    or a
    jp p,.small                 ; -129 or less
    neg
    cp b
    jr c,.negok
.small:
    ld a,b
.negok:
    neg
.vok:
    ld l,a
    ld h,0
    bit 7,a
    jr z,.p
    dec h
.p:
    add hl,hl
    add hl,hl
    add hl,hl
    ld (corr),hl
    ld hl,9999
    ld (marg),hl
    ld c,0
.cl:
    push bc
    ld a,c
    add a,a
    add a,a
    ld l,a
    ld h,0
    ld de,mm
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                      ; HL = max, DE = min
    push hl
    or a
    sbc hl,de
    pop hl
    jp m,.skip                  ; no halves of this class
    push hl
    ld hl,(corr)
    ld a,c
    cp 4
    jr nc,.hi
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
.hi:
    ld b,h
    ld c,l
    pop hl
    or a
    sbc hl,bc
    ld (emax),hl
    ex de,hl
    or a
    sbc hl,bc
    ld (emin),hl
    pop bc
    push bc
    ld a,c
    and 3
    add a,a
    ld e,a
    ld d,0
    ld hl,(pptr)
    add hl,de
    push hl
    ld de,9                     ; EL
    add hl,de
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld hl,(emin)
    add hl,bc
    call upd_marg
    pop hl
    ld de,17                    ; UL
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld bc,(emax)
    or a
    sbc hl,bc
    call upd_marg
.skip:
    pop bc
    inc c
    ld a,c
    cp 8
    jr nz,.cl
    ret

upd_marg:
    ld de,(marg)
    push hl
    or a
    sbc hl,de
    pop hl
    ret p
    ld (marg),hl
    ret

; A = the next C bits of the LFSR, first bit highest
bits:
    ld hl,(lfsr)
    ld b,0
.l:
    call lstep
    rl b
    dec c
    jr nz,.l
    ld (lfsr),hl
    ld a,b
    ret

lstep:
    srl h
    rr l
    ret nc
    ld a,h
    xor $b4
    ld h,a
    scf
    ret

; ---------------------------------------------------------------- the A1 block
do_loader:
    ld ix,BUF
    ld de,2048
    call dig.load
    di
    jr nc,.done
    ld hl,$1d0f
    ld (lfsr),hl
    ld ix,BUF
    ld de,2048
.v:
    push de
    ld c,8
    call bits
    pop de
    cp (ix+0)
    ld a,9
    jr nz,.done
    inc ix
    dec de
    ld a,d
    or e
    jr nz,.v
    xor a
.done:
    ld (lstatus),a
    ld de,21*256
    call set_at
    ld hl,s_ldr
    call puts
    ld a,(lstatus)
    or a
    jr nz,.e
    ld hl,s_ok
    call puts
    jr .pad
.e:
    cp 9
    jr nz,.code
    ld hl,s_wrong
    call puts
    jr .pad
.code:
    ld hl,s_err
    call puts
    ld a,(lstatus)
    ld l,a
    ld h,0
    ld bc,$0000
    call putnum
.pad:
    ld a,(cur)
    and 31
    jp z,sec_next
    ld a,' '
    call putc
    jr .pad

; ---------------------------------------------------------------- printing
cls:
    ld hl,$4000
    ld de,$4001
    ld bc,$17ff
    ld (hl),0
    ldir
    ld hl,$5800
    ld de,$5801
    ld bc,$02ff
    ld (hl),$38
    ldir
    ret

; D = row, E = column
set_at:
    ld a,d
    and $18
    or $40
    ld b,a
    ld a,d
    and 7
    rrca
    rrca
    rrca
    or e
    ld c,a
    ld (cur),bc
    ret

print_at:
    push hl
    call set_at
    pop hl
puts:
    ld a,(hl)
    or a
    ret z
    call putc
    inc hl
    jr puts

putc:
    push hl
    push de
    push bc
    sub 32
    cp 59
    jr c,.ok
    xor a
.ok:
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,font
    add hl,de
    ld de,(cur)
    ld b,8
.l:
    ld a,(hl)
    ld (de),a
    inc hl
    inc d
    djnz .l
    ld hl,(cur)
    inc l
    ld (cur),hl
    pop bc
    pop de
    pop hl
    ret

; HL signed, right-aligned in B columns, C bit 0: a + on positive numbers
putnum:
    push ix
    xor a
    ld (nsign),a
    bit 7,h
    jr z,.pos
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
    ld a,'-'
    ld (nsign),a
    jr .dig
.pos:
    bit 0,c
    jr z,.dig
    ld a,'+'
    ld (nsign),a
.dig:
    push bc
    ld ix,numbuf
    ld de,0
    ld bc,10000
    call .dg
    ld bc,1000
    call .dg
    ld bc,100
    call .dg
    ld bc,10
    call .dg
    ld a,l
    add a,'0'
    ld (ix+0),a
    inc e
    pop bc
    ld a,(nsign)
    or a
    ld a,e
    jr z,.ns
    inc a
.ns:
    ld c,a
    ld a,b
    sub c
    jr c,.np
    jr z,.np
    ld b,a
.pad:
    ld a,' '
    call putc
    djnz .pad
.np:
    ld a,(nsign)
    or a
    call nz,putc
    ld b,e
    ld hl,numbuf
.pd:
    ld a,(hl)
    call putc
    inc hl
    djnz .pd
    pop ix
    ret
.dg:
    ld a,'0'-1
.dl:
    inc a
    or a
    sbc hl,bc
    jr nc,.dl
    add hl,bc
    cp '0'
    jr nz,.put
    bit 0,d
    ret z
.put:
    ld (ix+0),a
    inc ix
    inc e
    ld d,1
    ret

put_status:
    ld a,(status)
    ld hl,s_nosync
    cp 1
    jp z,puts
    ld hl,s_noend
    cp 3
    jp z,puts
    ld hl,s_edges
    call puts
    ld hl,(edges)
    ld bc,$0001
    jp putnum

; ---------------------------------------------------------------- data
s_hi: db "HI",0
s_lo: db " LO",0
s_ofs: db " OFS",0
s_yes: db "YES",0
s_thin: db "THIN",0
s_no: db "NO",0
s_nosync: db "NO SYNC",0
s_noend: db "NO END",0
s_edges: db "EDGES ",0
s_break: db "BREAK                           ",0
s_ldr: db "A1 LOADER: ",0
s_ok: db "OK, 2048 BYTES",0
s_wrong: db "WRONG BYTES",0
s_err: db "ERROR ",0

statics:
    db 0,0,"DIGITAL TAPE PROBE 1",0
    db 3,0," LEN   HI   LO   LEN   HI   LO",0
    db 11,0,"PROFILE KBPS MARGIN VERDICT",0
    db 1,0,"TONE 720",0
    db 21,0,"WAITING FOR THE PROBE SIGNAL",0
    db 12,1,"A1",0
    db 12,8,"27.8",0
    db 13,1,"A7",0
    db 13,8,"29.2",0
    db 14,1,"A5",0
    db 14,8,"30.7",0
    db 15,1,"A6",0
    db 15,8,"32.4",0
    db 16,1,"A2",0
    db 16,8,"32.4",0
    db 17,1,"A8",0
    db 17,8,"34.3",0
    db 18,1,"A3",0
    db 18,8,"36.5",0
    db 19,1,"A4",0
    db 19,8,"41.7",0
    db $ff

sections:                       ; type, index, length, count, row, column
    db 1,0
    dw 720,256
    db 1,0
    db 1,1
    dw 96,256
    db 4,0
    db 1,2
    dw 120,256
    db 5,0
    db 1,3
    dw 144,256
    db 6,0
    db 1,4
    dw 168,256
    db 7,0
    db 1,5
    dw 192,256
    db 8,0
    db 1,6
    dw 216,256
    db 9,0
    db 1,7
    dw 240,256
    db 4,16
    db 1,8
    dw 264,256
    db 5,16
    db 1,9
    dw 288,256
    db 6,16
    db 1,10
    dw 312,256
    db 7,16
    db 1,11
    dw 336,256
    db 8,16
    db 1,12
    dw 360,256
    db 9,16
    db 2,0
    dw 0,4096
    db 12,0
    db 2,1
    dw 0,4096
    db 13,0
    db 2,2
    dw 0,4096
    db 14,0
    db 2,3
    dw 0,4096
    db 15,0
    db 2,4
    dw 0,4096
    db 16,0
    db 2,5
    dw 0,4096
    db 17,0
    db 2,6
    dw 0,4096
    db 18,0
    db 2,7
    dw 0,4096
    db 19,0
    db 3,0
    dw 0,2048
    db 21,0
    db 0,0,0,0,0,0,0,0

prof_ptrs: dw prof0,prof1,prof2,prof3,prof4,prof5,prof6,prof7
prof0:
    db 5
    dw 145,217,290,362
    dw 9000,43,44,44
    dw 41,41,40,55
prof1:
    db 5
    dw 145,209,274,338
    dw 9000,35,36,36
    dw 41,41,40,50
prof2:
    db 2
    dw 121,193,266,338
    dw 9000,43,44,44
    dw 41,41,40,54
prof3:
    db 2
    dw 121,185,250,314
    dw 9000,35,36,36
    dw 41,41,40,50
prof4:
    db 5
    dw 145,193,242,290
    dw 9000,27,28,28
    dw 33,33,32,42
prof5:
    db 1
    dw 97,169,242,314
    dw 9000,43,44,44
    dw 41,41,40,54
prof6:
    db 4
    dw 121,169,217,266
    dw 9000,27,27,28
    dw 33,33,33,42
prof7:
    db 1
    dw 97,145,193,242
    dw 9000,27,27,28
    dw 33,33,33,42

font:
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $08,$10,$20,$20,$20,$10,$08,$00,$20,$10,$08,$08,$08,$10,$20,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$10,$10,$7c,$10,$10,$00,$00
    db $00,$00,$00,$00,$30,$10,$20,$00,$00,$00,$00,$7c,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$30,$30,$00,$04,$04,$08,$10,$20,$40,$40,$00
    db $38,$44,$4c,$54,$64,$44,$38,$00,$10,$30,$10,$10,$10,$10,$38,$00
    db $38,$44,$04,$08,$10,$20,$7c,$00,$7c,$08,$10,$08,$04,$44,$38,$00
    db $08,$18,$28,$48,$7c,$08,$08,$00,$7c,$40,$78,$04,$04,$44,$38,$00
    db $18,$20,$40,$78,$44,$44,$38,$00,$7c,$04,$08,$10,$20,$20,$20,$00
    db $38,$44,$44,$38,$44,$44,$38,$00,$38,$44,$44,$3c,$04,$08,$30,$00
    db $00,$30,$30,$00,$30,$30,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$7c,$00,$7c,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00
    db $00,$00,$00,$00,$00,$00,$00,$00,$38,$44,$44,$7c,$44,$44,$44,$00
    db $78,$44,$44,$78,$44,$44,$78,$00,$38,$44,$40,$40,$40,$44,$38,$00
    db $78,$44,$44,$44,$44,$44,$78,$00,$7c,$40,$40,$78,$40,$40,$7c,$00
    db $7c,$40,$40,$78,$40,$40,$40,$00,$38,$44,$40,$5c,$44,$44,$3c,$00
    db $44,$44,$44,$7c,$44,$44,$44,$00,$38,$10,$10,$10,$10,$10,$38,$00
    db $1c,$08,$08,$08,$08,$48,$30,$00,$44,$48,$50,$60,$50,$48,$44,$00
    db $40,$40,$40,$40,$40,$40,$7c,$00,$44,$6c,$54,$54,$44,$44,$44,$00
    db $44,$44,$64,$54,$4c,$44,$44,$00,$38,$44,$44,$44,$44,$44,$38,$00
    db $78,$44,$44,$78,$40,$40,$40,$00,$38,$44,$44,$44,$54,$48,$34,$00
    db $78,$44,$44,$78,$50,$48,$44,$00,$3c,$40,$40,$38,$04,$04,$78,$00
    db $7c,$10,$10,$10,$10,$10,$10,$00,$44,$44,$44,$44,$44,$44,$38,$00
    db $44,$44,$44,$44,$44,$28,$10,$00,$44,$44,$44,$54,$54,$54,$28,$00
    db $44,$44,$28,$10,$28,$44,$44,$00,$44,$44,$28,$10,$10,$10,$10,$00
    db $7c,$04,$08,$10,$20,$40,$7c,$00

; results, for the screen and for tests
res_tone: ds 8 * 13      ; status, 0, hi, lo, edges
res_prof: ds 8 * 8      ; status, 0, margin, edges
lstatus: db $ff                 ; the A1 block: 0 fine, 1-6 the loader's code, 9 wrong bytes, 10 BREAK
ofs: dw 0
vraw: dw 0

savesp: dw 0
savesp2: dw 0
secptr: dw 0
capend: dw 0
firstlvl: db 0
status: db 0
edges: dw 0
cstart: dw 0
run: db 0
it_ptr: dw 0
it_ph: db 0
it_lvl: db 0
sum_hi: dw 0
sum_lo: dw 0
t_hi: dw 0
t_lo: dw 0
pptr: dw 0
lfsr: dw 0
sym: db 0
dith: db 0
corr: dw 0
marg: dw 0
emin: dw 0
emax: dw 0
cur: dw 0
nsign: db 0
numbuf: ds 6
mm: ds 32
    ds 128
stack_top:
    endmodule

; Digital max-speed loader, profile A1: halves 144, 216, 288, 360 T
; Generated by dig/gen_loader.py; do not edit. Thresholds for a 3.5234 MHz clock.
; theta (last sample of each symbol): [168, 240, 312]; offset correction +-40 T in 8 T steps.

    MODULE dig

code_start:

; ---- entry
load:
    di
    ld (savesp),sp
    ld a,d
    or e
    jr z,.bad
    ld hl,65533
    or a
    sbc hl,de
    jr nc,.len_ok
.bad:
    ld a,2
    jp fail
.len_ok:
    ld (dest_A+1),ix
    ld (dest_B+1),ix
    ex de,hl
    inc hl
    inc hl                      ; the check's two bytes come first
    ld a,l
    ld (count),a                ; E: low byte (0: 256), D: pages
    dec hl
    inc h
    ld a,h
    ld (count+1),a
    ld hl,16384
    ld (budget),hl
    ld bc,$fffe                 ; no key row: the parity of the port is EAR

; ---- find LOCK pilot halves in a row
search:
    ld a,32
    ld (runs),a
.half:
    ld a,$7f
    in a,($fe)
    rra
    ld a,3
    jp nc,fail                  ; BREAK
    ld hl,(budget)
    dec hl
    ld (budget),hl
    ld a,h
    or l
    ld a,1
    jp z,fail                   ; no pilot
    ld bc,$fffe
    call half
    ld a,d
    cp 8
    jr c,search
    cp 18+1
    jr nc,search
    ld hl,runs
    dec (hl)
    jr nz,.half

; ---- measure: sum of high counts minus low counts over 256 halves.
; Both kinds take the same T-states from one edge to the next count.
    ld hl,0
    ld a,256 & 255
    ld (runs),a
.m:
    call half
    ld e,d
    ld d,0
    jp nc,.mlo
    add hl,de
    jr .mchk
.mlo:
    or a
    sbc hl,de
    nop
.mchk:
    ld a,e
    cp 8
    jp c,search
    cp 18+1
    jp nc,search
    ld a,(runs)
    dec a
    ld (runs),a
    jp nz,.m

; ---- v = round(5 * S / 256): high halves are 8v T longer than they should be
    ld d,h
    ld e,l
    add hl,hl
    add hl,hl
    add hl,de
    ld de,128
    add hl,de
    ld a,h
    bit 7,a
    jr nz,.neg
    cp 5+1
    jr c,.vok
    ld a,5
    jr .vok
.neg:
    cp -5
    jr nc,.vok
    ld a,-5
.vok:
    ld (vcorr),a
    add a,a                     ; 2v: bytes of slide to skip less (high) or more (low)
    ld e,a
    ld a,5*2
    sub e
    ld (o_hi),a
    ld a,5*2
    add a,e
    ld (o_lo),a
    xor a
    ld (o_hi+1),a
    ld (o_lo+1),a

    ld de,(o_hi)
    ld hl,c2_A
    add hl,de
    ld (lista_A+2),hl
    ld hl,hs1_A
    add hl,de
    ld (lista_A+6),hl
    ld hl,c2_A
    add hl,de
    ld (listb_A+2),hl
    ld hl,hs2_A
    add hl,de
    ld (listb_A+6),hl
    ld hl,c2_A
    add hl,de
    ld (list_A+2),hl
    ld hl,h_A
    add hl,de
    ld (list_A+6),hl
    ld hl,hf_A
    add hl,de
    ld (fin_A+2),hl
    ld hl,hentry_A
    add hl,de
    ld (start_A+0),hl
    ld hl,c1_B
    add hl,de
    ld (lista_B+0),hl
    ld hl,c3_B
    add hl,de
    ld (lista_B+4),hl
    ld hl,c1_B
    add hl,de
    ld (listb_B+0),hl
    ld hl,c3_B
    add hl,de
    ld (listb_B+4),hl
    ld hl,c1_B
    add hl,de
    ld (list_B+0),hl
    ld hl,c3_B
    add hl,de
    ld (list_B+4),hl
    ld hl,c3_B
    add hl,de
    ld (fin_B+0),hl
    ld de,(o_lo)
    ld hl,c1_A
    add hl,de
    ld (lista_A+0),hl
    ld hl,c3_A
    add hl,de
    ld (lista_A+4),hl
    ld hl,c1_A
    add hl,de
    ld (listb_A+0),hl
    ld hl,c3_A
    add hl,de
    ld (listb_A+4),hl
    ld hl,c1_A
    add hl,de
    ld (list_A+0),hl
    ld hl,c3_A
    add hl,de
    ld (list_A+4),hl
    ld hl,c3_A
    add hl,de
    ld (fin_A+0),hl
    ld hl,c2_B
    add hl,de
    ld (lista_B+2),hl
    ld hl,hs1_B
    add hl,de
    ld (lista_B+6),hl
    ld hl,c2_B
    add hl,de
    ld (listb_B+2),hl
    ld hl,hs2_B
    add hl,de
    ld (listb_B+6),hl
    ld hl,c2_B
    add hl,de
    ld (list_B+2),hl
    ld hl,h_B
    add hl,de
    ld (list_B+6),hl
    ld hl,hf_B
    add hl,de
    ld (fin_B+2),hl
    ld hl,hentry_B
    add hl,de
    ld (start_B+0),hl

; ---- lists patched: wait for sync_a, a half of about half a pilot half
    ld bc,$fffe
    call half                   ; the rest of the half we are in
.s:
    ld hl,(budget)
    dec hl
    ld (budget),hl
    ld a,h
    or l
    ld a,1
    jp z,fail
    call half
    rl e                        ; E bit 0: that half was high
    ld a,d
    cp 1
    jp c,search
    cp 6+1
    jr c,.sync
    cp 8
    jp c,search
    cp 18+1
    jp nc,search
    jr .s
.sync:
    xor a
    ex af,af'                   ; A' = 0: nothing to add for the first byte
    exx
    ld de,0                     ; the check's two sums
    exx
    ld hl,scratch               ; the check bytes land here
    bit 0,e
    ld de,(count)
    jr z,.sync_lo
    ld sp,start_A               ; sync_a high: position 0 is high
    xor a
    jp sync_A
.sync_lo:
    ld sp,start_B
    xor a
    jp sync_B

; ---- count until the level changes, 40 T a count.
; D = count (0: no edge in 256 counts), carry: the half was high.
half:
    ld d,0
    in f,(c)
    jp po,.lo
.hi:
    inc d
    jp z,.out
    nop
    in f,(c)
    jp pe,.hi
    scf
    ret
.lo:
    inc d
    jp z,.out
    nop
    in f,(c)
    jp po,.lo
    or a
    ret
.out:
    ld d,0
    ret

; ---- set A: position 0 is high
hentry_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,lista_A
    ex af,af'
    xor a
    jr $+2
    jp $+3
    jp $+3
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
hs1_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,listb_A
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
hs2_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,list_A
    nop
    ld (hl),a
dest_A:
    ld hl,0
    ex af,af'
    xor a
    cp 0
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
h_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,list_A
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
hf_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,fin_A+4
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,64
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp finish
c1_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ex af,af'
    exx
    add a,e
    ld e,a
    add a,d
    ld d,a
    exx
    ex af,af'
    jp $+3
    nop
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,16
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,16
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,16
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
c2_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    dec e
    jr nz,c2_A_n
    dec d
    jp nz,c2_A_p
    ld sp,fin_A
    cp 0
c2_A_s:
    nop
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,4
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,4
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,4
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
c2_A_n:
    jr $+2
    nop
    jp c2_A_s
c2_A_p:
    cp 0
    jp c2_A_s
c3_A:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    jr $+2
    jr $+2
    jr $+2
    jp $+3
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,1
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
sync_A:
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    ld sp,(savesp)
    jp search
; ---- set B: position 0 is low
hentry_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,lista_B
    ex af,af'
    xor a
    jr $+2
    jp $+3
    jp $+3
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
hs1_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,listb_B
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
hs2_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,list_B
    nop
    ld (hl),a
dest_B:
    ld hl,0
    ex af,af'
    xor a
    cp 0
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
h_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,list_B
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
hf_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ld sp,fin_B+4
    nop
    ld (hl),a
    inc hl
    ex af,af'
    xor a
    cp 0
    nop
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,64
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp finish
c1_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    ex af,af'
    exx
    add a,e
    ld e,a
    add a,d
    ld d,a
    exx
    ex af,af'
    jp $+3
    nop
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,16
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,16
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,16
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
c2_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    dec e
    jr nz,c2_B_n
    dec d
    jp nz,c2_B_p
    ld sp,fin_B
    cp 0
c2_B_s:
    nop
    nop
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,4
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,4
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,4
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    add a,0
    in f,(c)
    ret pe
    jp err_short
c2_B_n:
    jr $+2
    nop
    jp c2_B_s
c2_B_p:
    cp 0
    jp c2_B_s
c3_B:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    jr $+2
    jr $+2
    jr $+2
    jp $+3
    nop
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,1
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    jp err_short
sync_B:
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    add a,0
    in f,(c)
    ret po
    ld sp,(savesp)
    jp search

; ---- the end
finish:                         ; no edge where the terminator is: the length is right
    ld sp,(savesp)
    ex af,af'                   ; the last byte still has to go into the check
    exx
    add a,e
    ld e,a
    add a,d
    or e                        ; s2 + s1 and s1 both zero?
    exx
    ld a,6
    jr nz,fail
    xor a
    scf
    ei
    ret
err_short:
    ld a,4
    jr fail
err_long:
    ld a,5
fail:
    ld sp,(savesp)
    or a
    ei
    ret

savesp: dw 0
budget: dw 0
count: dw 0
runs: db 0
vcorr: db 0
o_hi: dw 0
o_lo: dw 0
scratch: ds 2

start_A: dw 0
lista_A: dw 0,0,0,0
listb_A: dw 0,0,0,0
list_A: dw 0,0,0,0
fin_A: dw 0,0,err_long
start_B: dw 0
lista_B: dw 0,0,0,0
listb_B: dw 0,0,0,0
list_B: dw 0,0,0,0
fin_B: dw 0,0,err_long
code_end:
    ENDMODULE
