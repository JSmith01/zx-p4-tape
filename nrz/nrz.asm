; The simplest 4B5B NRZI tape saver and loader: a demo for the line-code
; experiment (docs/experiments/nrz-line-codes.md), not a part of P4.
;
; The tape, in cells of NRZ_CELL T-states (default 1000):
;
;   pilot   NRZ_PILOT halves of 4 cells
;   sync    two halves of 1 cell
;   data    the bytes, then their CRC-16 (XMODEM, high byte first), each byte
;           as two 4B5B code words, high nibble first, most significant bit
;           first; then one more 1. In NRZI a 1 is an edge at the end of its
;           cell and a 0 is no edge, so every half is 1 to 4 cells long.
;
; No markers, no repair, no parity: one block, read in one pass, checked
; by its CRC. The one refinement is a bias for each level, measured on the
; pilot: without it a worn deck fails (docs/experiments/nrz-line-codes.md).
;
;   nrz.save  IX = data, DE = length (1-65535). Returns carry set.
;   nrz.load  IX = where to load, DE = length (1-65535). Carry set: loaded
;             and the CRC matches. Carry clear: A = 1 the tape stopped inside
;             the data, 2 a bad code word or a half over 4.5 cells, 3 the CRC
;             does not match, 4 SPACE was pressed while it looked for the
;             pilot. It looks for a pilot until a block loads or fails.
;
; Both turn interrupts off and turn them on before they return. They use
; BC', DE' and HL', and put HL' back, as BASIC needs after USR. Both must
; run from RAM the ULA never contends ($8000-$BFFF on every model), and the
; saver must read its data from there or from $C000-$FFFF on a 48K: they
; count every T-state between two edges. The loader may write anywhere; a
; write to contended RAM can come late by a few T-states, well inside the
; margin.
;
; NRZ_WORK: 1024 bytes, page-aligned, for tables built at run time.
; NRZ_LOAD_ONLY = 1 leaves the saver out.
;
; How the loader times a half: a sampling loop of 40 T counts passes in B.
; Every path from one edge back into a loop takes 40k + 8 T and starts the
; loop with B = k, so B always says how many 40 T passes since the edge,
; whatever the path did. tests/test_nrz.py checks that on every edge. Each
; path ends with a debounce: EAR is not looked at again until about 0.4
; cells after an edge, or more on the long paths (at most 0.77 cells).

    IF ! EXIST NRZ_CELL
NRZ_CELL    EQU 1000
    ENDIF
    IF ! EXIST NRZ_PILOT
NRZ_PILOT   EQU 1024
    ENDIF
    IF ! EXIST NRZ_WORK
NRZ_WORK    EQU $b000
    ENDIF
    IF ! EXIST NRZ_LOAD_ONLY
NRZ_LOAD_ONLY EQU 0
    ENDIF

    ASSERT NRZ_CELL >= 400 && NRZ_CELL <= 1600
    ASSERT (NRZ_WORK & 255) == 0

    MODULE nrz

CELL    EQU NRZ_CELL
HALF    EQU 4 * CELL            ; a pilot half
MIC     EQU $08
LOCK_N  EQU 16                  ; pilot halves to lock on
HMIN    EQU HALF * 6 / 10 / 40  ; passes: shorter than this is not pilot
    IF CELL * 4 / 10 > 128
DB      EQU (CELL * 4 / 10 - 128 + 20) / 40   ; passes of debounce after an edge
    ELSE
DB      EQU 0
    ENDIF

CLASS   EQU NRZ_WORK            ; passes -> the low byte of a chain entry, a
                                ; page for a high half and one for a low
TD      EQU NRZ_WORK + 512      ; byte -> its 10 code bits, left-aligned in DE
TE      EQU NRZ_WORK + 768

; PAD cnt: exactly cnt T-states of nothing (R changes). Not 1-3, 5-7, 11, 15.
    MACRO PAD cnt
        ASSERT (cnt) >= 0 && (cnt) != 1 && (cnt) != 2 && (cnt) != 3 && (cnt) != 5 && (cnt) != 6 && (cnt) != 7 && (cnt) != 11 && (cnt) != 15
        IF (cnt) & 1
            ld r,a              ; 9
        ENDIF
        PADEVEN ((cnt) - ((cnt) & 1) * 9)
    ENDM

    MACRO PADEVEN even
        IF (even) % 4 == 2
            jp $+3              ; 10
        ENDIF
        IF (even) - ((even) % 4 / 2) * 10 > 0
            DUP ((even) - ((even) % 4 / 2) * 10) / 4
                nop
            EDUP
        ENDIF
    ENDM

; DELAYA cnt: exactly cnt T-states with A, 34 <= cnt <= 4113. A = 0 after.
    MACRO DELAYA cnt
        ASSERT (cnt) >= 34 && (cnt) <= 4113
        ld a,((cnt) - 18) / 16
        dec a                   ; 16 a pass, 11 the last
        jr nz,$-1
        PAD ((cnt) - 2 - 16 * (((cnt) - 18) / 16))
    ENDM

; DEBOUNCE: 40 DB T-states and DB more passes in B, so the loader does not
; look at EAR again until about 0.4 cells after an edge. Uses A.
    MACRO DEBOUNCE
        IF DB > 0
            ld a,b              ; 4
            add a,DB            ; 7
            ld b,a              ; 4
            IF DB > 1
                DELAYA 40 * DB - 15
            ELSE
                PAD 25
            ENDIF
        ENDIF
    ENDM

; DELAY cnt: exactly cnt T-states, 31 <= cnt <= 3358. B = 0 after.
    MACRO DELAY cnt
        ASSERT (cnt) >= 31 && (cnt) <= 3358
        ld b,(((cnt) - 18) / 13) & 255
        djnz $                  ; 13 a pass, 8 the last
        PAD ((cnt) - 2 - 13 * (((cnt) - 18) / 13))
    ENDM

; ---------------------------------------------------------------- save

    IF ! NRZ_LOAD_ONLY

; One cell: the next bit of DE out, an edge if it is a 1. 53 T either way,
; the OUT starting 30 T in.
    MACRO EMIT
        sla e                   ; 8
        rl d                    ; 8    carry: the bit
        jr nc,$+8               ; 7/12  to the PAD
        xor MIC                 ; 7
        out ($fe),a             ; 11
        jr $+8                  ; 12   53   over the PAD
        PAD 25                  ;      53   6 bytes
    ENDM

; The next byte at IX into DE; A comes back from AF'. 69 T.
    MACRO NEXTBYTE
        ld a,(ix+0)             ; 19
        inc ix                  ; 10
        ld l,a                  ; 4
        ld h,high TD            ; 7
        ld d,(hl)               ; 7
        inc h                   ; 4
        ld e,(hl)               ; 7
        ex af,af'               ; 4
        ld c,9                  ; 7    69
    ENDM

save:
    di
    exx
    ld (saved_hl2),hl           ; BASIC wants HL' back
    exx
    push de
    push ix
    call crc16
    ld a,h
    ld (s_crc),a
    ld a,l
    ld (s_crc+1),a
    call build_td
    pop ix
    exx
    pop bc                      ; BC': bytes of this part still to send
    exx
    xor a
    ld (s_phase),a
    ld de,NRZ_PILOT
                                ; A: the port value, MIC low
.pilot:
    xor MIC                     ; 7
    out ($fe),a                 ; 11
    DELAY HALF / 2 - 25
    DELAY HALF / 2 - 25
    dec de                      ; 6
    ld b,a                      ; 4
    ld a,d                      ; 4
    or e                        ; 4
    ld a,b                      ; 4
    jp nz,.pilot                ; 10   4 cells a pass

    xor MIC                     ; 7
    out ($fe),a                 ; 11   the last pilot half ends
    ld b,a                      ; 4
    ld a,(ix+0)                 ; 19
    inc ix                      ; 10
    ld l,a                      ; 4
    ld h,high TD                ; 7
    ld d,(hl)                   ; 7
    inc h                       ; 4
    ld e,(hl)                   ; 7
    ld a,b                      ; 4
    ld c,9                      ; 7    73
    DELAY CELL - 91
    xor MIC                     ; 7
    out ($fe),a                 ; 11   first sync half ends
    DELAY CELL - 18
    xor MIC                     ; 7
    out ($fe),a                 ; 11   second sync half ends
    DELAY CELL - 51
    jp slot                     ; 10   the first cell starts 30 T before its OUT

; Cells 1-9 of a byte.
slot:
    EMIT                        ; 53
    DELAY CELL - 67
    dec c                       ; 4
    jp nz,slot                  ; 10   a cell
; Cell 10, then the next byte.
    EMIT                        ; 53
    ex af,af'                   ; 4    57
    exx                         ; 4    61
    dec bc                      ; 6    67
    ld a,b                      ; 4    71
    or c                        ; 4    75
    exx                         ; 4    79
    jp z,.part                  ; 10   89
    NEXTBYTE                    ; 69   158
    DELAY CELL - 168
    jp slot                     ; 10   a cell
.part:                          ;      89: the data is out, or the CRC too
    ld a,(s_phase)              ; 13   102
    or a                        ; 4    106
    jp nz,.end                  ; 10   116
    inc a                       ; 4    120
    ld (s_phase),a              ; 13   133
    ld ix,s_crc                 ; 14   147
    exx                         ; 4    151
    ld bc,2                     ; 10   161
    exx                         ; 4    165
    NEXTBYTE                    ; 69   234
    DELAY CELL - 244
    jp slot                     ; 10   a cell
.end:                           ;      116
    ex af,af'                   ; 4    120
    DELAY CELL + 30 - 127
    xor MIC                     ; 7
    out ($fe),a                 ; 11   the closing 1, a cell after the last
    exx
    ld hl,(saved_hl2)
    exx
    ei
    scf
    ret

; TD and TE: for each byte, its two code words as 10 bits, left-aligned in
; D (TD) and E (TE).
build_td:
    ld hl,TD
.byte:
    ld a,l
    rrca
    rrca
    rrca
    rrca
    call .code                  ; the high word
    add a,a
    add a,a
    add a,a
    ld c,a
    ld a,l
    call .code                  ; the low word
    ld b,a
    rrca
    rrca
    and 7
    or c
    ld (hl),a
    ld a,b
    rrca
    rrca
    and $c0
    inc h
    ld (hl),a
    dec h
    inc l
    jr nz,.byte
    ret
.code:                          ; A: a nibble in the low 4 bits -> its word
    and 15
    push hl
    ld hl,codes
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a
    ld a,(hl)
    pop hl
    ret

codes:                          ; 4B5B, as in FDDI and 100BASE-X
    db %11110, %01001, %10100, %10101, %01010, %01011, %01110, %01111
    db %10010, %10011, %10110, %10111, %11010, %11011, %11100, %11101

s_crc:      dw 0
s_phase:    db 0
    ENDIF

; ---------------------------------------------------------------- load

load:
    di
    exx
    ld (saved_hl2),hl           ; BASIC wants HL' back
    exx
    ld (saved_sp),sp
    ld (dest),ix
    ld (len),de

; Lock on LOCK_N pilot halves.
restart:
    ld a,$7f
    in a,($fe)
    rra
    ld a,4
    jp nc,fail                  ; SPACE
    in a,($fe)
    and $40
    ld e,a                      ; E: the level now, as bit 6
    ld c,LOCK_N
    ld b,0
lock_s:
    inc b                       ; 4
    jr z,restart                ; 7
    in a,($fe)                  ; 11
    xor e                       ; 4
    add a,a                     ; 4
    jp p,lock_s                 ; 10   40 T a pass
lock_e:
    ld a,e                      ; 4
    xor $40                     ; 7
    ld e,a                      ; 4    15
    ld a,b                      ; 4    19
    cp HMIN                     ; 7    26
    jr c,restart                ; 7    33
    dec c                       ; 4    37
    jr z,.locked                ; 7    44
    ld b,2                      ; 7    51
    PAD 27                      ;      78
    DEBOUNCE
    jp lock_s                   ; 10   88
.locked:                        ;      49
    ld hl,0                     ; 10   59
    ld ix,0                     ; 14   73
    ld c,64                     ; 7    80
    ld b,3                      ; 7    87
    PAD 31                      ;      118
    DEBOUNCE
    jp cal_s                    ; 10   128

; Sum the next 64 pilot halves in HL: 256 times a cell, in passes. Sum the
; 32 low ones in IX too: the comparator's offset makes one level longer.
cal_r:
    jp restart
cal_s:
    inc b
    jr z,cal_r
    in a,($fe)
    xor e
    add a,a
    jp p,cal_s
cal_e:
    ld a,e                      ; 4
    xor $40                     ; 7
    ld e,a                      ; 4    15
    rlca                        ; 4    19
    rlca                        ; 4    23
    and 1                       ; 7    30
    neg                         ; 8    38   $FF: the half was low
    and b                       ; 4    42
    add a,ixl                   ; 8    50
    ld ixl,a                    ; 8    58
    adc a,ixh                   ; 8    66
    sub ixl                     ; 8    74
    ld ixh,a                    ; 8    82
    ld a,b                      ; 4    86
    cp HMIN                     ; 7    93
    jr c,cal_r                ; 7    100
    add a,l                     ; 4    104
    ld l,a                      ; 4    108
    adc a,h                     ; 4    112
    sub l                       ; 4    116
    ld h,a                      ; 4    120
    dec c                       ; 4    124
    jr z,thresholds             ; 7    131
    ld b,4                      ; 7    138
    PAD 20                      ;      158
    DEBOUNCE
    jp cal_s                    ; 10   168

; Thresholds at 1.5, 2.5, 3.5 and 4.5 cells, rounded up, and a class table
; for each level from them. A low half is longer than the mean by
; Q / 256 passes, Q = 4 (2 IX - HL), and a high half shorter by as much.
; This takes a few pilot halves; the pilot is long.
thresholds:
    ld b,h
    ld c,l                      ; BC: S, 256 cells
    push ix
    pop hl
    add hl,hl
    or a
    sbc hl,bc
    add hl,hl
    add hl,hl
    ld (q),hl
    ld h,b
    ld l,c
    srl h
    rr l
    ld ix,thr
    add hl,bc
    call both                   ; 1.5 cells
    add hl,bc
    call both                   ; 2.5
    call ceil
    ld (hunt_t2+1),a
    add hl,bc
    call both                   ; 3.5
    add hl,bc
    call both                   ; 4.5
    ld hl,CLASS                 ; the page for a half that was high
    ld ix,thr
    call fill_page
    inc h                       ; and for one that was low
    ld ix,thr+4
    call fill_page

; Wait for two short halves in a row: the sync.
    in a,($fe)
    and $40
    ld e,a
    ld d,0                      ; D: short halves in a row
    ld b,0
    jr hunt_s
hunt_r:
    jp restart
hunt_s:
    inc b
    jr z,hunt_r
    in a,($fe)
    xor e
    add a,a
    jp p,hunt_s
hunt_e:
    ld a,e                      ; 4
    xor $40                     ; 7
    ld e,a                      ; 4    15
    ld a,b                      ; 4    19
hunt_t2:
    cp 0                        ; 7    26   under 2.5 cells
    jr c,.short                 ; 7    33
    ld d,0                      ; 7    40
    ld b,2                      ; 7    47
    PAD 31                      ;      78
    DEBOUNCE
    jp hunt_s                   ; 10   88
.short:                         ;      38
    inc d                       ; 4    42
    bit 1,d                     ; 8    50
    jr nz,.synced               ; 7    57
    ld b,2                      ; 7    64
    PAD 14                      ;      78
    DEBOUNCE
    jp hunt_s                   ; 10   88
.synced:                        ;      62
    ld c,$ff                    ; 7    69   C: $FF, or a high nibble << 4
    ld d,1                      ; 7    76   D: code bits after a marker 1
    exx                         ; 4    80
    ld hl,(dest)                ; 16   96   HL': where the next byte goes
    ld bc,(len)                 ; 20   116  BC': bytes to go in this part
    exx                         ; 4    120
    xor a                       ; 4    124
    ld (phase),a                ; 13   137
    ld b,4                      ; 7    144
    PAD 14                      ;      158
    DEBOUNCE
    jp data_s                   ; 10   168

; The data: each half of n cells is n-1 zeros and a one.
    jr data_s
data_r:
    jp data_stop
data_s:
    inc b
    jr z,data_r
    in a,($fe)
    xor e
    add a,a
    jp p,data_s
data_e:
    ld a,e                      ; 4
    xor $40                     ; 7
    ld e,a                      ; 4    15
    rlca                        ; 4    19
    rlca                        ; 4    23
    and 1                       ; 7    30   1: the half was low
    add a,high CLASS            ; 7    37
    ld h,a                      ; 4    41
    ld l,b                      ; 4    45
    ld l,(hl)                   ; 7    52
    ld h,high page              ; 7    59
    ld b,3                      ; 7    66
    PAD 18                      ;      84
    jp (hl)                     ; 4    88   then 40 T a bit; a high nibble
                                ;           +120, a byte +160, the switch to
                                ;           the CRC +240; the debounce +40 DB

; A finished code word: its nibble into C, or a byte out. Each path takes
; a multiple of 40 T, counted in B, from the CALL to the RET.
word:                           ;      7    (CALL NZ taken: 7 over not taken)
    ld l,d                      ; 4    11
    ld h,high page              ; 7    18
    ld a,(hl)                   ; 7    25
    ld d,1                      ; 7    32
    or a                        ; 4    36
    jp m,bad_code               ; 10   46
    inc c                       ; 4    50
    jr nz,.low                  ; 7    57
    rlca                        ; 16   73
    rlca
    rlca
    rlca
    ld c,a                      ; 4    77
    inc b                       ; 12   89
    inc b
    inc b
    PAD 21                      ;      110
    ret                         ; 10   120
.low:                           ;      62
    dec c                       ; 4    66
    or c                        ; 4    70
    ld c,$ff                    ; 7    77
    exx                         ; 4    81
    ld (hl),a                   ; 7    88
    inc hl                      ; 6    94
    dec bc                      ; 6    100
    ld a,b                      ; 4    104
    or c                        ; 4    108
    exx                         ; 4    112
    jp z,.part                  ; 10   122
    inc b                       ; 16   138
    inc b
    inc b
    inc b
    PAD 12                      ;      150
    ret                         ; 10   160
.part:                          ;      122
    ld a,(phase)                ; 13   135
    or a                        ; 4    139
    jp nz,finish                ; 10   149
    inc a                       ; 4    153
    ld (phase),a                ; 13   166
    exx                         ; 4    170
    ld hl,crc                   ; 10   180
    ld bc,2                     ; 10   190
    exx                         ; 4    194
    inc b                       ; 24   218
    inc b
    inc b
    inc b
    inc b
    inc b
    PAD 12                      ;      230
    ret                         ; 10   240

finish:
    ld sp,(saved_sp)
    ld ix,(dest)
    ld de,(len)
    call crc16
    ld a,(crc)
    cp h
    jr nz,.bad
    ld a,(crc+1)
    cp l
    jr nz,.bad
    exx
    ld hl,(saved_hl2)
    exx
    xor a
    scf
    ei
    ret
.bad:
    ld a,3
    jr fail
data_stop:
    ld a,1
    jr fail
bad_code:
    ld a,2
fail:                           ; A: why
    ld sp,(saved_sp)
    exx
    ld hl,(saved_hl2)
    exx
    or a
    ei
    ret

ceil:                           ; A = HL / 256 rounded up
    push hl
    push de
    ld de,255
    add hl,de
    ld a,h
    pop de
    pop hl
    ret

both:                           ; HL = f S -> (IX) its threshold for a high half,
    push hl                     ; (IX+4) for a low one; IX + 1
    push de
    ld de,(q)
    or a
    sbc hl,de
    call ceil
    ld (ix+0),a
    pop de
    pop hl
    push hl
    push de
    ld de,(q)
    add hl,de
    call ceil
    ld (ix+4),a
    pop de
    pop hl
    inc ix
    ret

fill_page:                      ; a class table at HL from the thresholds at IX
    ld b,(ix+0)
    ld c,low n1
    call fill
    ld b,(ix+1)
    ld c,low n2
    call fill
    ld b,(ix+2)
    ld c,low n3
    call fill
    ld b,(ix+3)
    ld c,low n4
    call fill
    ld b,0
    ld c,low bad_gap
fill:                           ; (HL) = C up to L = B
    ld a,l
    cp b
    ret z
    ld (hl),c
    inc l
    jr fill

; IX = data, DE = length -> HL = its CRC-16/XMODEM. Uses A, B.
crc16:
    ld hl,0
.byte:
    ld a,d
    or e
    ret z
    ld a,(ix+0)
    inc ix
    dec de
    xor h
    ld h,a
    ld b,8
.bit:
    add hl,hl
    jr nc,.next
    ld a,h
    xor $10
    ld h,a
    ld a,l
    xor $21
    ld l,a
.next:
    djnz .bit
    jr .byte

saved_sp:   dw 0
saved_hl2:  dw 0
dest:       dw 0
len:        dw 0
phase:      db 0
crc:        dw 0
q:          dw 0
thr:        ds 8

; One page: the code words at +32..+63 (D with its marker), then the chain
; of bits that a half's class jumps into.
    ALIGN 256
page:
    ds 32
    ;  x0   x1   x2   x3   x4   x5   x6   x7   x8   x9   xA   xB   xC   xD   xE   xF
    db $ff, $ff, $ff, $ff, $ff, $ff, $ff, $ff, $ff, $01, $04, $05, $ff, $ff, $06, $07  ; 0x
    db $ff, $ff, $08, $09, $02, $03, $0a, $0b, $ff, $ff, $0c, $0d, $0e, $0f, $00, $ff  ; 1x
n4:                             ; a zero: 40 T
    sla d                       ; 8
    bit 5,d                     ; 8
    call nz,word                ; 10
    inc b                       ; 4
    jp $+3                      ; 10
n3:
    sla d
    bit 5,d
    call nz,word
    inc b
    jp $+3
n2:
    sla d
    bit 5,d
    call nz,word
    inc b
    jp $+3
n1:                             ; the one: 40 T with the jump
    scf                         ; 4
    rl d                        ; 8
    bit 5,d                     ; 8
    call nz,word                ; 10
    DEBOUNCE
    jp data_s                   ; 10
bad_gap:
    jp bad_code
    ASSERT high bad_gap == high page

    ENDMODULE
