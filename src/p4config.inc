; P4 tape loader: configuration, memory map and macros. Included by p4load.asm
; and p4fast.asm; define any of these before including them:
;
;   P4_WORK          (required) 256-aligned work area, P4_WORK_SIZE bytes
;   P4_PARBUF        256-aligned, 256 bytes per parity group (P4_PARITY only)
;   P4_PARBUF_GROUPS parity groups P4_PARBUF holds                     (16)
;   P4_PROFILE       570, 855 or 427: the shortest half-pulse, T      (570)
;   P4_TRACK         1: follow wow between pilots                       (1)
;   P4_PARITY        1: rebuild a lost chunk per group from parity      (1)
;   P4_GUIDED        1: tell the player when and how far to rewind      (0)
;   P4_REPEAT_LIMIT  guided: rewinds for one chunk before "damaged"     (2)
;   P4_REPAIR        1: mend chunks with a bad CRC from their least
;                    certain symbols, and resync after a false sync     (0)
;   P4_REPAIR_SLOTS  repair: bad chunks remembered for repair           (16)
;   P4_REPAIR_TRIES  repair: CRC checks spent on one chunk at most      (64)
;   P4_HOOK          address of a routine called between chunks    (none)
;   P4_FAST_ANYWHERE 1: allow p4fast.asm outside $8000-$BFFF           (0)
;   P4_LOAD_BORDER   1: ROM-like border stripes while loading            (0)
;
; See docs/integration.md.

    IFNDEF _P4_CONFIG_INC_
    DEFINE _P4_CONFIG_INC_

    IF !EXIST P4_PROFILE
P4_PROFILE equ 570
    ENDIF
    IF !EXIST P4_TRACK
P4_TRACK equ 1
    ENDIF
    IF !EXIST P4_PARITY
P4_PARITY equ 1
    ENDIF
    IF !EXIST P4_GUIDED
P4_GUIDED equ 0
    ENDIF
    IF !EXIST P4_REPEAT_LIMIT
P4_REPEAT_LIMIT equ 2
    ENDIF
    IF !EXIST P4_PARBUF_GROUPS
P4_PARBUF_GROUPS equ 16
    ENDIF
    IF !EXIST P4_FAST_ANYWHERE
P4_FAST_ANYWHERE equ 0
    ENDIF
    IF !EXIST P4_REPAIR
P4_REPAIR equ 0
    ENDIF
    IF !EXIST P4_REPAIR_SLOTS
P4_REPAIR_SLOTS equ 16
    ENDIF
    IF !EXIST P4_REPAIR_TRIES
P4_REPAIR_TRIES equ 64
    ENDIF
    IF !EXIST P4_LOAD_BORDER
P4_LOAD_BORDER equ 0
    ENDIF

    ASSERT EXIST P4_WORK                ; define P4_WORK: a 256-aligned work area
    ASSERT (P4_WORK & $ff) == 0
    ASSERT P4_PROFILE == 570 || P4_PROFILE == 855 || P4_PROFILE == 427
    IF P4_PARITY
    ASSERT EXIST P4_PARBUF              ; define P4_PARBUF, or set P4_PARITY 0
    ASSERT (P4_PARBUF & $ff) == 0
    ASSERT P4_PARBUF_GROUPS >= 1 && P4_PARBUF_GROUPS <= 128
    ENDIF

    IF P4_REPAIR
    ASSERT P4_TRACK                     ; repair reads the counts that tracking keeps
    ASSERT P4_REPAIR_SLOTS >= 1 && P4_REPAIR_SLOTS <= 64
    ASSERT P4_REPAIR_TRIES >= 1 && P4_REPAIR_TRIES <= 255
    ENDIF

P4_REPAIR_NOTES equ 16                  ; noted symbols kept for a bad chunk
P4_REPAIR_REC   equ 6 + 2*P4_REPAIR_NOTES ; bytes a remembered chunk takes

    IF P4_GUIDED
P4_REPAIR_AT equ $800                   ; repair's part of the work area
    ELSE
P4_REPAIR_AT equ $500
    ENDIF
    IF P4_REPAIR
P4_WORK_SIZE equ P4_REPAIR_AT + $920 + P4_REPAIR_SLOTS*P4_REPAIR_REC
    ELSE
    IF P4_GUIDED
P4_WORK_SIZE equ $800
    ELSE
P4_WORK_SIZE equ $500
    ENDIF
    ENDIF

    INCLUDE "p4timing.inc"

    MODULE p4
OKT     equ @P4_WORK            ; by chunk index: 1 once it has passed its CRC
STAGE   equ @P4_WORK+$100       ; 261 bytes: the chunk being read
RESTARTS equ @P4_WORK+$2f8      ; pilot restarts since the last chunk (2 bytes)
CENTRES equ @P4_WORK+$2fc       ; 2 x the centre count of each symbol (tracking)
CRCT    equ @P4_WORK+$300       ; CRC table: high bytes, then low bytes
POS     equ @P4_WORK+$500       ; guided: tape position of each chunk index
IDXAT   equ @P4_WORK+$600       ; guided: chunk index at each position
GSTART  equ @P4_WORK+$700       ; guided: first position of each group
GEND    equ @P4_WORK+$780       ; guided: position after it
NEARP   equ @P4_WORK+@P4_REPAIR_AT        ; repair: by 2*count, how near a threshold it is
JTAB    equ @P4_WORK+@P4_REPAIR_AT+$100   ; repair: the CRC state 16 zero bytes on (4 pages)
SYMS    equ @P4_WORK+@P4_REPAIR_AT+$500   ; repair: that code for every symbol of the chunk
RECS    equ @P4_WORK+@P4_REPAIR_AT+$920   ; repair: the bad chunks remembered

HP0     equ @P4T_HP0            ; B's start for a pilot half
HMIN_B  equ @P4T_HMIN_B         ; shorter than this is no pilot half
LOCK_N  equ @P4T_LOCK_N         ; pilot halves in a row before calibrating
DLYP    equ @P4T_DLYP           ; debounce passes after a pilot half
DLYF    equ @P4T_DLYF           ; after the sync
DLY1    equ @P4T_DLY1           ; after a symbol's first edge
DLY2    equ @P4T_DLY2           ; after its second
DLY2B   equ @P4T_DLY2B          ; after its second, at the end of a byte
BD0     equ @P4T_BD0            ; B's start for a symbol
BDB     equ @P4T_BDB            ; after a byte
BDF     equ @P4T_BDF            ; after the sync
N0      equ @P4T_N0             ; lowest threshold in 16ths of a pilot half
K1      equ @P4T_K1             ; threshold offsets, B units
K2      equ @P4T_K2
K3      equ @P4T_K3
R1      equ @P4T_R1             ; and their rounding, 128ths
R2      equ @P4T_R2
R3      equ @P4T_R3
SIL_LIMIT  equ @P4T_SIL_LIMIT   ; timeouts in a row that mean the tape stopped
RESTART_HI equ @P4T_RESTART_HI  ; pilot restarts (x256) that mean noise only
    ENDMODULE

; An edge: flip the level in E (bit 6). With P4_LOAD_BORDER, E's bits 0-2
; are the border colour, flipped with it and sent to port $FE, MIC clear:
; red and cyan in the pilot, blue and yellow in the data, as the ROM's.
    MACRO P4_EDGE
    ld a,e
    IF @P4_LOAD_BORDER
    xor $47
    ld e,a
    out ($fe),a
    ELSE
    xor $40
    ld e,a
    ENDIF
    ENDM

; With P4_LOAD_BORDER: from the pilot's colours to the data's.
    MACRO P4_DATA_COLOURS
    IF @P4_LOAD_BORDER
    ld a,e
    xor 3
    ld e,a
    ENDIF
    ENDM

; A = (HL + rounding) / 128 + base, written into the cp at target.
    MACRO P4_THRESHOLD rounding, base, target
    push hl
    ld bc,rounding
    add hl,bc
    ld a,l
    rla
    ld a,h
    rla
    add a,base
    ld (target+1),a
    pop hl
    ENDM

; Tracking: park 2*B in A' and point HL' at the centre of the symbol in C.
    MACRO P4_TRACK_SAVE
    ld a,b
    add a,a
    ex af,af'
    ld a,c
    and 3
    or LOW CENTRES
    exx
    ld l,a
    exx
    ENDM

    ENDIF
