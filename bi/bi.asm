; The simplest FM, Manchester and MFM tape savers and loaders: a demo for
; the experiment in docs/experiments/fm-manchester.md, not a part of P4.
; One source makes all three; BI_CODE picks one.
;
; The tape, in windows of BI_CELL T-states (half a bit):
;
;   pilot   BI_PILOT halves of 4 windows
;   sync    two halves of 1 window (FM, Manchester) or 2 (MFM)
;   data    the bytes, then their CRC-16 (XMODEM, high byte first), most
;           significant bit first, then one more bit, a 1, of which only
;           its two windows are sent. Each bit is two windows, each ending
;           in an edge or not, from the bit b and the one before it, p:
;
;     BI_CODE 0, FM          (b, 1)            gaps of 1 and 2 windows
;     BI_CODE 1, Manchester  (p == b, 1)       gaps of 1 and 2 windows
;     BI_CODE 2, MFM         (p == b == 0, b)  gaps of 2, 3 and 4 windows
;
;   p starts at 1. For Manchester and MFM the sync's last edge is the middle
;   of a preamble bit 1; for FM it is the boundary before the first bit.
;   tools/bitape.py writes the same tape in Python.
;
; No chunks, no repair, no parity: one block, read in one pass, checked by
; its CRC. The loader measures a bias for each level on the pilot, as the
; NRZ demo does (nrz/nrz.asm), and reads one gap at a time.
;
;   bi.save   IX = data, DE = length (1-65535). Returns carry set. Left
;             out with BI_SAVER 0, for a program that only loads.
;   bi.load   IX = where to load, DE = length (1-65535). Carry set: loaded
;             and the CRC matches. Carry clear: A = 1 the tape stopped inside
;             the data, 2 a gap the code cannot make, 3 the CRC does not
;             match, 4 SPACE was pressed while it looked for the pilot. It
;             looks for a pilot until a block loads or fails.
;
; Both turn interrupts off and turn them on before they return. They use
; BC', DE' and HL', and put HL' back, as BASIC needs after USR. Both must
; run from RAM the ULA never contends ($8000-$BFFF on every model), and the
; saver must read its data from there or from $C000-$FFFF on a 48K: they
; count every T-state between two edges.
;
; BI_WORK: 1024 bytes, page-aligned, for tables built at run time.
;
; How the loader times a gap: a sampling loop of 40 T counts passes in B.
; Every path from one edge back into a loop takes 40k + 8 T and starts the
; loop with B = k, so B always says how many 40 T passes since the edge,
; whatever the path did. tests/test_bi.py checks that on every edge.
; A gap's class (how many windows) comes from a table indexed by B, one
; for each level; it and the decoder's state pick a handler. A handler
; shifts 0, 1 or 2 bits into D, behind a marker 1; when the marker falls
; out, D is a byte.

    IF ! EXIST BI_CODE
BI_CODE     EQU 0
    ENDIF
    IF ! EXIST BI_CELL
        IF BI_CODE == 2
BI_CELL     EQU 499
        ELSE
BI_CELL     EQU 570
        ENDIF
    ENDIF
    IF ! EXIST BI_PILOT
BI_PILOT    EQU 1024
    ENDIF
    IF ! EXIST BI_WORK
BI_WORK     EQU $b000
    ENDIF
    IF ! EXIST BI_SAVER
BI_SAVER    EQU 1
    ENDIF

    ASSERT BI_CODE >= 0 && BI_CODE <= 2
    ASSERT (BI_WORK & 255) == 0

    MODULE bi

CELL    EQU BI_CELL
    IF BI_CODE == 2
SHORT   EQU 2 * CELL            ; the shortest gap
NCLASS  EQU 5                   ; classes of gap: under 1.5, 2, 3, 4, over 4.5 windows
    ELSE
SHORT   EQU CELL
NCLASS  EQU 3                   ; 1, 2, over 2.5 windows
    ENDIF
    ASSERT CELL >= 250 && CELL <= 1600     ; the saver's window paths; the pilot's DELAY
    ASSERT SHORT >= 480                    ; the loader's longest path after an edge
HALF    EQU 4 * CELL            ; a pilot half
MIC     EQU $08
LOCK_N  EQU 16                  ; pilot halves to lock on
HMIN    EQU HALF * 6 / 10 / 40  ; passes: shorter than this is not pilot
    IF SHORT * 42 / 100 > 108
DB      EQU (SHORT * 42 / 100 - 108) / 40  ; passes of debounce after an edge
    ELSE
DB      EQU 0
    ENDIF

TW      EQU BI_WORK             ; save: byte -> its 16 windows, in D (page 0) and
                                ; E (page 1) after a 0, pages 2 and 3 after a 1
CLASS   EQU BI_WORK             ; load: passes -> 3 * class, a page for a high
                                ; half and one for a low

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
; look at EAR again until about 0.42 of the shortest gap after an edge.
; Uses A.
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

; WAIT cnt: exactly cnt T-states, by DELAY or PAD. B = 0 after a DELAY.
    MACRO WAIT cnt
        IF (cnt) >= 31
            DELAY cnt
        ELSE
            PAD cnt
        ENDIF
    ENDM

; ---------------------------------------------------------------- save

    IF BI_SAVER

; One window: the next bit of DE out, an edge if it is a 1. 53 T either
; way, the OUT starting 30 T in.
    MACRO EMIT
        sla e                   ; 8
        rl d                    ; 8    carry: the window
        jr nc,$+8               ; 7/12  to the PAD
        xor MIC                 ; 7
        out ($fe),a             ; 11
        jr $+8                  ; 12   53   over the PAD
        PAD 25                  ;      53   6 bytes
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
    call build_tw
    pop ix
    exx
    pop bc                      ; BC': bytes of this part still to send
    exx
    xor a
    ld (s_phase),a
    ld de,BI_PILOT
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
    jp nz,.pilot                ; 10   4 windows a pass

    xor MIC                     ; 7
    out ($fe),a                 ; 11   the last pilot half ends
    ex af,af'                   ; 4    15
    exx                         ; 4    19
    ld l,(ix+0)                 ; 19   38   the first byte, after a 1
    inc ix                      ; 10   48
    ld h,(high TW) + 2          ; 7    55
    ld d,(hl)                   ; 7    62
    inc h                       ; 4    66
    ld e,(hl)                   ; 7    73
    ld a,l                      ; 4    77
    and 1                       ; 7    84
    add a,a                     ; 4    88
    add a,high TW               ; 7    95
    ld h,a                      ; 4    99   H': the page for the next byte
    push de                     ; 11   110
    exx                         ; 4    114
    pop de                      ; 10   124
    ex af,af'                   ; 4    128
    WAIT SHORT - 135
    xor MIC                     ; 7
    out ($fe),a                 ; 11   the first sync half ends
    WAIT SHORT - 18
    xor MIC                     ; 7
    out ($fe),a                 ; 11   the second sync half ends
    WAIT CELL - 51
    jp byte                     ; 10   the first window starts 30 T before its OUT

; A byte: 16 windows, CELL T each. Window 2 counts it, window 6 fetches
; the next byte's windows into DE', window 16 moves them into DE.
byte:
    EMIT                        ; window 1
    WAIT CELL - 53
    EMIT                        ; window 2
    ex af,af'                   ; 4
    exx                         ; 4
    dec bc                      ; 6
    ld a,b                      ; 4
    or c                        ; 4
    exx                         ; 4
    jp z,.part                  ; 10   36   this byte is the part's last
    ex af,af'                   ; 4    40
    WAIT CELL - 93
.w3:
    DUP 3
    EMIT                        ; windows 3-5
    WAIT CELL - 53
    EDUP
    EMIT                        ; window 6
    ex af,af'                   ; 4
    exx                         ; 4
    ld l,(ix+0)                 ; 19   the next byte
    inc ix                      ; 10
    ld d,(hl)                   ; 7    its windows, after this byte's last bit
    inc h                       ; 4
    ld e,(hl)                   ; 7
    ld a,l                      ; 4
    and 1                       ; 7
    add a,a                     ; 4
    add a,high TW               ; 7
    ld h,a                      ; 4    the page for the byte after
    exx                         ; 4
    ex af,af'                   ; 4    89
    WAIT CELL - 142
    DUP 9
    EMIT                        ; windows 7-15
    WAIT CELL - 53
    EDUP
    EMIT                        ; window 16
    ex af,af'                   ; 4
    ld a,(s_phase)              ; 13   17
    cp 2                        ; 7    24
    jp z,.tail                  ; 10   34
    exx                         ; 4    38
    push de                     ; 11   49
    exx                         ; 4    53
    pop de                      ; 10   63
    ex af,af'                   ; 4    67
    WAIT CELL - 130
    jp byte                     ; 10
.part:                          ;      36: the next byte is the CRC's, or the last bit
    ld a,(s_phase)              ; 13   49
    inc a                       ; 4    53
    ld (s_phase),a              ; 13   66
    dec a                       ; 4    70
    jr nz,.p2                   ; 7    77
    ld ix,s_crc                 ; 14   91
    exx                         ; 4    95
    ld bc,2                     ; 10   105
    exx                         ; 4    109
    ex af,af'                   ; 4    113
    WAIT CELL - 176
    jp .w3                      ; 10
.p2:                            ;      82
    ld ix,s_tail                ; 14   96
    ex af,af'                   ; 4    100
    WAIT CELL - 163
    jp .w3                      ; 10
.tail:                          ;      34: two windows of a last bit 1, and stop
    exx                         ; 4    38
    push de                     ; 11   49
    exx                         ; 4    53
    pop de                      ; 10   63
    ex af,af'                   ; 4    67
    WAIT CELL - 120
    EMIT
    WAIT CELL - 53
    EMIT
    exx
    ld hl,(saved_hl2)
    exx
    ei
    scf
    ret

; TW: for each byte, and each last bit before it, its 16 windows.
build_tw:
    ld hl,TW
    ld c,0
    call .pages
    ld hl,TW + 512
    ld c,1
.pages:                         ; HL: a page pair, C: the bit before each byte
.byte:
    push bc
    ld a,l
    ld ixl,a                    ; the byte, shifted out from the top
    ld b,8
.bit:
    ld a,ixl
    add a,a
    ld ixl,a
    ld a,0
    rla                         ; A: the bit
    push af
    call wpair                  ; DE <<= 2, with the bit's two windows
    pop af
    ld c,a
    djnz .bit
    ld (hl),d
    inc h
    ld (hl),e
    dec h
    pop bc
    inc l
    jr nz,.byte
    ret

wpair:                          ; A: the bit, C: the one before
    IF BI_CODE == 0
        rra                     ; (b, 1)
        rl e
        rl d
        scf
        rl e
        rl d
    ELSEIF BI_CODE == 1
        xor c                   ; (p == b, 1)
        cp 1
        rl e
        rl d
        scf
        rl e
        rl d
    ELSE
        push af                 ; (p == b == 0, b)
        or c
        cp 1
        rl e
        rl d
        pop af
        rra
        rl e
        rl d
    ENDIF
    ret

s_crc:      dw 0
s_tail:     db $ff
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

; Sum the next 64 pilot halves in HL: 256 windows, in passes. Sum the 32
; low ones in IX too: the comparator's offset makes one level longer.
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
    jr c,cal_r                  ; 7    100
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

; Thresholds at 1.5, 2.5, 3.5 and 4.5 windows, rounded up, and a class
; table for each level from them. A low half is longer than the mean by
; Q / 256 passes, Q = 4 (2 IX - HL), and a high half shorter by as much.
; This takes a few pilot halves; the pilot is long.
thresholds:
    ld b,h
    ld c,l                      ; BC: S, 256 windows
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
    call both                   ; 1.5 windows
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
    xor a
    ld (phase),a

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
    cp 0                        ; 7    26   under 2.5 windows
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
    ld c,STATE0                 ; 7    69   C: the decoder's state
    ld d,1                      ; 7    76   D: bits after a marker 1
    ld a,e                      ; 4    80
    ld ixh,a                    ; 8    88   IXH: the level after the sync
    exx                         ; 4    92
    ld hl,(dest)                ; 16   108  HL': where the next byte goes
    ld bc,(len)                 ; 20   128  BC': bytes to go in this part
    exx                         ; 4    132
    ld b,4                      ; 7    139
    PAD 19                      ;      158
    DEBOUNCE
    jp data_s                   ; 10   168

; The data: each gap's class, with the state, picks a handler in jtab.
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
    ld a,(hl)                   ; 7    52   3 * class
    add a,c                     ; 4    56   + the state
    ld l,a                      ; 4    60
    ld h,high jtab              ; 7    67
    jp (hl)                     ; 4    71
                                ;      81 at the handler, after its JP

; HANDLER new, cost: the start of a handler, which moves to state `new`
; (-1: stays) and spends `cost` T on its bits. It sets B for the whole
; path; HEND ends it. A finished byte adds a multiple of 40 T and its
; passes to B.
    MACRO HANDLER new, cost
hu = 81 + 7 + (cost) + 10
        IF (new) >= 0
hu = hu + 7
        ENDIF
hk = (hu - 8 + 39) / 40
hp = 40 * hk + 8 - hu
        IF hp == 1 || hp == 2 || hp == 3 || hp == 5 || hp == 6 || hp == 7 || hp == 11 || hp == 15
hk = hk + 1
hp = hp + 40
        ENDIF
        ld b,hk                 ; 7
        IF (new) >= 0
            ld c,new            ; 7
        ENDIF
    ENDM

    MACRO HEND
        PAD hp
        DEBOUNCE
        jp data_s               ; 10
    ENDM

B0  EQU 18                      ; T for a bit 0, 1 or one read from the level
B1  EQU 22
BL  EQU 37

    MACRO BIT0
        sla d                   ; 8
        call c,byte_in          ; 10
    ENDM
    MACRO BIT1
        scf                     ; 4
        rl d                    ; 8
        call c,byte_in          ; 10
    ENDM
    MACRO BITL                  ; Manchester: a mid-bit edge to the level of
        ld a,e                  ; 4    the sync's last edge is a 1
        xor ixh                 ; 8
        sub 1                   ; 7    carry: the same level
        rl d                    ; 8
        call c,byte_in          ; 10
    ENDM

    IF BI_CODE == 0
; FM. A: at a boundary, M: mid-bit, after a bit 1's middle edge.
ST_A    EQU 0
ST_M    EQU 3 * NCLASS
STATE0  EQU ST_A
h_a1:                           ; a 1-window gap: the middle of a 1
    HANDLER ST_M, 0
    HEND
h_a2:                           ; 2 windows: a 0
    HANDLER -1, B0
    BIT0
    HEND
h_m1:                           ; 1 window from the middle: the 1 ends
    HANDLER ST_A, B1
    BIT1
    HEND
    ELSEIF BI_CODE == 1
; Manchester. M: mid-bit, A: at a boundary between equal bits.
ST_M    EQU 0
ST_A    EQU 3 * NCLASS
STATE0  EQU ST_M
h_m1:                           ; 1 window from the middle: a boundary
    HANDLER ST_A, 0
    HEND
h_m2:                           ; 2 windows: the next middle, the bit flips
    HANDLER -1, BL
    BITL
    HEND
h_a1:                           ; 1 window from a boundary: the next middle
    HANDLER ST_M, BL
    BITL
    HEND
    ELSE
; MFM. M: mid-bit, after a 1; A: at a boundary between two 0s.
ST_M    EQU 0
ST_A    EQU 3 * NCLASS
STATE0  EQU ST_M
h_m2:                           ; 2 windows from a middle: a 1
    HANDLER -1, B1
    BIT1
    HEND
h_m3:                           ; 3: a 0, then a boundary
    HANDLER ST_A, B0
    BIT0
    HEND
h_m4:                           ; 4: a 0 and a 1
    HANDLER -1, B0 + B1
    BIT0
    BIT1
    HEND
h_a2:                           ; 2 from a boundary: a 0, then a boundary
    HANDLER -1, B0
    BIT0
    HEND
h_a3:                           ; 3: a 0 and a 1
    HANDLER ST_M, B0 + B1
    BIT0
    BIT1
    HEND
    ENDIF

; A finished byte: store it, or switch to the CRC, or finish. Each path
; takes a multiple of 40 T, counted in B, from the CALL to the RET.
byte_in:                        ;      7    (CALL C taken: 7 over not taken)
    ld a,d                      ; 4    11
    ld d,1                      ; 7    18
    exx                         ; 4    22
    ld (hl),a                   ; 7    29
    inc hl                      ; 6    35
    dec bc                      ; 6    41
    ld a,b                      ; 4    45
    or c                        ; 4    49
    exx                         ; 4    53
    jp z,.part                  ; 10   63
    inc b                       ; 12   75
    inc b
    inc b
    PAD 35                      ;      110
    ret                         ; 10   120
.part:                          ;      63
    ld a,(phase)                ; 13   76
    or a                        ; 4    80
    jp nz,finish                ; 10   90
    inc a                       ; 4    94
    ld (phase),a                ; 13   107
    exx                         ; 4    111
    ld hl,crc                   ; 10   121
    ld bc,2                     ; 10   131
    exx                         ; 4    135
    inc b                       ; 20   155
    inc b
    inc b
    inc b
    inc b
    PAD 35                      ;      190
    ret                         ; 10   200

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
bad_gap:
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
    ld c,0
    call fill                   ; under 1.5 windows: class 0
    ld b,(ix+1)
    ld c,3
    call fill                   ; under 2.5: class 1
    IF BI_CODE == 2
        ld b,(ix+2)
        ld c,6
        call fill               ; under 3.5: class 2
        ld b,(ix+3)
        ld c,9
        call fill               ; under 4.5: class 3
    ENDIF
    ld b,0
    ld c,3 * (NCLASS - 1)       ; the rest: too long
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

; The handlers by state and class, 3 bytes each.
    ALIGN 256
jtab:
    IF BI_CODE == 0
        jp h_a1                 ; A: 1, 2, too long
        jp h_a2
        jp bad_gap
        jp h_m1                 ; M
        jp bad_gap
        jp bad_gap
    ELSEIF BI_CODE == 1
        jp h_m1                 ; M: 1, 2, too long
        jp h_m2
        jp bad_gap
        jp h_a1                 ; A
        jp bad_gap
        jp bad_gap
    ELSE
        jp bad_gap              ; M: too short, 2, 3, 4, too long
        jp h_m2
        jp h_m3
        jp h_m4
        jp bad_gap
        jp bad_gap              ; A
        jp h_a2
        jp h_a3
        jp bad_gap
        jp bad_gap
    ENDIF

    ENDMODULE
