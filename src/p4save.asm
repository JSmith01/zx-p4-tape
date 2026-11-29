; p4save.asm - SAVE one block in the P4 tape format (tools/p4format.py).
;
; INCLUDE it anywhere in uncontended RAM ($8000-$BFFF is uncontended on every
; model); the stack and, ideally, the source should be there too. Code fetches,
; CALL/RET stack traffic and data reads in contended memory ($4000-$7FFF, or an
; odd/4-7 bank at $C000 on 128K/+3) would stretch the half-pulses.
;
; Configuration, as EQUs defined before the INCLUDE:
;   P4_PROFILE      570 (default), 855 or 427: h, the shortest half-pulse.
;                   Pilot halves 4*570, sync 2*h, symbol k halves h + k*285.
;   P4_SAVE_PARITY  address of a 256-byte buffer; without it parity is off
;                   and a non-zero group size is refused.
;   P4_SAVE_BORDER  0 (default): border black; 1: ROM-like red/cyan pilot and
;                   blue/yellow data stripes.
;   P4_LEAD_PILOT   pilot halves before a block's first chunk (1500).
;   P4_CHUNK_PILOT  pilot halves before every later chunk (112).
;                   Both 1..65535.
;
; p4.save   IX = source (any alignment), DE = length 1..32768, A = block id,
;           C = parity group size (0 = none, else 1..127).
;           Out: carry set when saved; NC (nothing sent) if an argument is out
;           of range. Keeps IX, IY, the alternate registers and the interrupt
;           state (interrupts are off while it runs); changes the rest.
;
; Output: bit 3 of port $FE (MIC), toggled by the OUT that ends each half.
; The work for a chunk (its CRC, the parity XOR) is done before its pilot with
; the MIC level held: a silence of 13-19 ms (44-65k T: CRC, parity XOR, the
; buffer clear at a group start) after each chunk, ended by the edge that
; starts the next pilot. A loader sees one long pulse before the pilot.
;
; Timing method: every delay is a compile-time constant, target minus the fixed
; T-states of the code path around it (see P4_DELAY). Only the symbol halves
; depend on the data: they wait 19*B T in a loop with B = B0 + 15*k, and
; 15*19 = 285 = step/2, so the four symbols share one padding. The OUT to $FE
; itself is I/O-contended on 48K/128K during the display (0-6 T jitter).

        IF !EXIST P4_PROFILE
P4_PROFILE      EQU 570
        ENDIF
        IF !EXIST P4_SAVE_BORDER
P4_SAVE_BORDER  EQU 0
        ENDIF
        IF !EXIST P4_LEAD_PILOT
P4_LEAD_PILOT   EQU 1500
        ENDIF
        IF !EXIST P4_CHUNK_PILOT
P4_CHUNK_PILOT  EQU 112
        ENDIF

        MODULE p4

H       EQU @P4_PROFILE         ; shortest half: sync and symbol 0
PILOT   EQU 4 * 570             ; pilot half
        ASSERT H == 570 || H == 855 || H == 427

        IF @P4_SAVE_BORDER
MIC     EQU $0F                 ; toggles MIC and blue<->yellow / red<->cyan
SWAP    EQU $03                 ; blue/yellow <-> red/cyan, MIC unchanged
PORT0   EQU $01                 ; blue, MIC low
        ELSE
MIC     EQU $08
SWAP    EQU $00
PORT0   EQU $00
        ENDIF

; ---------------------------------------------------------------------------
; P4_DELAY t: exactly t T-states, t = 0, 4, 7, 8, 10, 11, 12 or >= 14.
; Clobbers B. Long delays: LD B,n + DJNZ $ (15 + 13*(n-1) T), then 14..26 T
; of padding made of JP (10), LD B,0 (7), JR $+2 (12) and NOP (4).
; Its DEFL labels reset sjasmplus' local-label scope, so the code after the
; first use (chunk, sendbyte) has only global labels.

        MACRO P4_DELAY ticks
dlyt    = (ticks)
        IF dlyt >= 29
dlyn    = (dlyt - 29) / 13 + 1
        ASSERT dlyn <= 255
        ld b,dlyn
        djnz $
dlyt    = dlyt - 15 - 13 * (dlyn - 1)
        ENDIF
        IF dlyt == 10 || dlyt == 17
        jp $+3
dlyt    = dlyt - 10
        ENDIF
dly7    = (3 * dlyt) % 4        ; LD B,0s that leave a multiple of 4
        ASSERT dlyt >= 7 * dly7, "P4_DELAY: no exact padding"
        IF dly7
        DUP dly7
        ld b,0
        EDUP
        ENDIF
dlyt    = dlyt - 7 * dly7
        IF dlyt >= 12
        DUP dlyt / 12
        jr $+2
        EDUP
        ENDIF
        IF dlyt % 12
        DUP (dlyt % 12) / 4
        nop
        EDUP
        ENDIF
        ENDM

; ---------------------------------------------------------------------------
; Byte timing. sendbyte is CALLed exactly SB_IN T after the end of the OUT that
; ended the previous half (each call site pads itself to that); it returns 21 T
; after its own last OUT (DEC E, JR NZ not taken, RET).
;
;   symbol half 1 = SB_IN + 107 + PAD1 + 19*B   (entry or sb_next 19, lookup
;   symbol half 2 = 17 + PAD2 + 19*B             71, LD B,C 4, loop 19B-5,
;                                                XOR + OUT 18)
;
; SB_IN = 140 leaves room for the slowest call site (CRC high byte, 104 T).

SB_IN   EQU 140
SB_B0   EQU (H - SB_IN - 107 - 29) / 19        ; loop count of symbol 0
PAD1    EQU H - SB_IN - 107 - 19 * SB_B0       ; 29..47
PAD2    EQU H - 17 - 19 * SB_B0
        ASSERT SB_B0 >= 1 && SB_B0 + 45 <= 255

; ---------------------------------------------------------------------------
; The entry: keeps IX, IY, the alternate registers and the interrupt state,
; as p4.load does, so a BASIC USR call can return.
save:
        push ix
        exx
        push bc
        push de
        push hl
        exx
        ex af,af'
        push af
        ex af,af'
        ld b,a
        ld a,i                  ; P/V: interrupts were on
        push af
        ld a,b
        call save_body
        ld a,0
        rla
        ld (save_ok),a          ; the carry, past the restores
        pop af
        jp po,.off
        ei
.off:
        ex af,af'
        pop af
        ex af,af'
        exx
        pop hl
        pop de
        pop bc
        exx
        pop ix
        ld a,(save_ok)
        rra
        ret
save_ok: db 0

save_body:
        ld b,a
        ld a,d
        or e
        ret z                   ; length 0 (NC from OR)
        ld hl,$8000
        or a
        sbc hl,de
        ccf
        ret nc                  ; length > 32768
        ld a,c
        IF EXIST @P4_SAVE_PARITY
        cp 128
        ret nc                  ; group > 127
        ELSE
        or a
        ret nz                  ; no parity buffer configured
        ENDIF
        di
        push iy
        ld iy,vars
        ld (iy+V_ID),b
        ld (iy+V_GROUP),c
        ld (iy+V_GLEFT),c
        ld (iy+V_LEN),e
        ld (iy+V_LEN+1),d
        ld (iy+V_DIDX),0
        ld (iy+V_PIDX),$80
        ld (iy+V_PILOT),low @P4_LEAD_PILOT
        ld (iy+V_PILOT+1),high @P4_LEAD_PILOT
        ld (iy+V_PORT),PORT0

.next:  ; this chunk: B = bytes read from the source (0 = 256), C = zero padding
        ld l,(iy+V_LEN)
        ld h,(iy+V_LEN+1)
        ld a,h
        or a
        jr z,.short
        dec h                   ; a full chunk
        ld bc,0
        jr .split
.short: ld b,l                  ; the last, partial chunk
        xor a
        sub l
        ld c,a
        ld l,h                  ; HL = 0 left
.split: ld (iy+V_LEN),l
        ld (iy+V_LEN+1),h

        IF EXIST @P4_SAVE_PARITY
        ld a,(iy+V_GROUP)
        or a
        jr z,.nopar
        push bc
        cp (iy+V_GLEFT)
        jr nz,.xor
        ld hl,@P4_SAVE_PARITY   ; a group starts: clear the buffer
        xor a
        ld b,a
.clr:   ld (hl),a
        inc hl
        djnz .clr
.xor:   pop bc
        push bc
        push ix
        pop de
        ld hl,@P4_SAVE_PARITY   ; buffer ^= the real bytes (padding is 0)
.x:     ld a,(de)
        xor (hl)
        ld (hl),a
        inc de
        inc hl
        djnz .x
        pop bc
.nopar:
        ENDIF

        ld a,(iy+V_DIDX)
        inc (iy+V_DIDX)
        call chunk              ; IX moves on by the bytes read

        IF EXIST @P4_SAVE_PARITY
        ld a,(iy+V_GROUP)
        or a
        jr z,.more
        dec (iy+V_GLEFT)
        jr z,.par               ; the group is complete
        ld a,(iy+V_LEN)
        or (iy+V_LEN+1)
        jr nz,.more             ; or the block ends: a short last group
.par:   ld a,(iy+V_GROUP)
        ld (iy+V_GLEFT),a
        push ix
        ld ix,@P4_SAVE_PARITY
        ld a,(iy+V_PIDX)
        inc (iy+V_PIDX)
        ld bc,0                 ; 256 bytes, no padding
        call chunk
        pop ix
.more:
        ENDIF

        ld a,(iy+V_LEN)
        or (iy+V_LEN+1)
        jr nz,.next
        pop iy
        scf
        ret

; ---------------------------------------------------------------------------
; chunk: A = index, IX = data, B = bytes to read (0 = 256), C = zero padding.
; CRC first (the silence), then pilot, sync and the 261-byte frame.

chunk:
        ld (iy+V_IDX),a
        cpl
        ld (iy+V_NIDX),a
        push bc
        ld hl,$ffff
        ld a,(iy+V_ID)
        call crc8
        ld a,(iy+V_IDX)
        call crc8
        push ix
        pop de
ch_mem: ld a,(de)
        inc de
        call crc8
        djnz ch_mem
        pop bc
        push bc
        ld a,c
        or a
        jr z,ch_crc
        ld b,c
ch_zero:
        xor a
        call crc8
        djnz ch_zero
ch_crc: ld (iy+V_CRCH),h
        ld (iy+V_CRCL),l
        pop bc
        push bc
        exx
        pop bc                  ; B' = bytes to read, C' = padding
        exx

        ld l,(iy+V_PILOT)
        ld h,(iy+V_PILOT+1)
        ld (iy+V_PILOT),low @P4_CHUNK_PILOT
        ld (iy+V_PILOT+1),high @P4_CHUNK_PILOT
        ld de,-1
        ld a,(iy+V_PORT)
        xor SWAP
        ; HL+1 OUTs: the first ends the silence, then HL pilot halves of
        ; PILOT T: delay + XOR 7 + OUT 11 + ADD 11 + JR 12.
ch_pilot:
        P4_DELAY PILOT - 41
        xor MIC
        out ($fe),a
        add hl,de               ; carry until HL was 0
        jr c,ch_pilot
        ; sync: from the last pilot OUT, ADD 11 + JR 7 + XOR 7
        xor SWAP
        P4_DELAY H - 25 - 18
        xor MIC
        out ($fe),a
        P4_DELAY H - 18
        xor MIC
        out ($fe),a

        ; Frame. The comments give the T-states since the last OUT; each call
        ; site pads to SB_IN at the CALL (17 T).
        ld d,(iy+V_ID)          ; 19
        P4_DELAY SB_IN - 36
        call sendbyte
        ld d,(iy+V_IDX)         ; 21 + 19
        P4_DELAY SB_IN - 57
        call sendbyte
        ld d,(iy+V_NIDX)
        P4_DELAY SB_IN - 57
        call sendbyte
        P4_DELAY 24             ; 45, as the loop below arrives at ch_data
ch_data:
        ld d,(ix+0)             ; 64
        inc ix                  ; 74
        P4_DELAY SB_IN - 91
        call sendbyte
        exx                     ; 25
        dec b                   ; 29
        exx                     ; 33
        jr nz,ch_data           ; 45 (not taken: 40)
        exx
        inc c
        dec c
        exx                     ; 56
        jr z,ch_tail            ; 68 (not taken: 63)
        ld d,0                  ; 70
ch_pad: P4_DELAY SB_IN - 87
        call sendbyte           ; D is 0 again on return
        exx
        dec c
        exx                     ; 33
        jr nz,ch_padloop        ; 45 (not taken: 40)
        P4_DELAY 28             ; 68
ch_tail:
        ld d,(iy+V_CRCH)        ; 87
        P4_DELAY SB_IN - 104
        call sendbyte
        ld d,(iy+V_CRCL)        ; 40
        P4_DELAY SB_IN - 57
        call sendbyte
        ld (iy+V_PORT),a
        ret
ch_padloop:
        P4_DELAY 15             ; 60
        jp ch_pad               ; 70

; ---------------------------------------------------------------------------
; sendbyte: D = byte, A = port value. Four symbols, bits 7-6 first, each two
; halves of 19*(SB_B0 + 15*k) + constant T. Clobbers BC, DE, HL, F, AF'.

sendbyte:
        ld e,4                  ; 7
        jr sb_sym               ; 12: SB_IN + 19 at sb_sym
sb_next:
        P4_DELAY SB_IN + 3      ; 16 + SB_IN + 3, the same
sb_sym: ex af,af'
        xor a
        sla d
        rla
        sla d
        rla                     ; A = k
        ld c,a
        add a,a
        add a,a
        add a,a
        add a,a
        sub c
        add a,SB_B0
        ld c,a                  ; C = SB_B0 + 15*k
        ex af,af'               ; 71 T
        P4_DELAY PAD1
        ld b,c
sb_w1:  inc hl                  ; 19 T a turn (HL is a dummy)
        djnz sb_w1
        xor MIC
        out ($fe),a             ; end of half 1
        P4_DELAY PAD2
        ld b,c
sb_w2:  inc hl
        djnz sb_w2
        xor MIC
        out ($fe),a             ; end of half 2
        dec e
        jr nz,sb_next
        ret

; ---------------------------------------------------------------------------
; crc8: HL = CRC-16/CCITT-FALSE updated with byte A, without a table:
;   x = H ^ A, x ^= x >> 4, HL = (L << 8) ^ (x << 12) ^ (x << 5) ^ x
; Clobbers A, C, F. 116 T + CALL/RET.

crc8:   xor h
        ld c,a
        rrca
        rrca
        rrca
        rrca
        and $0f
        xor c
        ld c,a                  ; C = x
        rrca
        rrca
        rrca
        ld h,a                  ; H = x rotated right 3
        and $1f
        xor l
        ld l,a                  ; L = L ^ (x >> 3)
        ld a,h
        and $e0
        xor c
        ld c,a                  ; C = x ^ (x << 5): the new low byte
        ld a,h
        rrca
        and $f0                 ; x << 4
        xor l
        ld h,a
        ld l,c
        ret

; ---------------------------------------------------------------------------
V_ID    EQU 0
V_IDX   EQU 1
V_NIDX  EQU 2
V_CRCH  EQU 3
V_CRCL  EQU 4
V_PORT  EQU 5
V_GROUP EQU 6
V_GLEFT EQU 7
V_DIDX  EQU 8
V_PIDX  EQU 9
V_LEN   EQU 10                  ; 2 bytes: still to read
V_PILOT EQU 12                  ; 2 bytes: halves of the next pilot
vars:   ds 14

        ENDMODULE
