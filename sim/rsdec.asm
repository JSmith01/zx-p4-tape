; Reed-Solomon errors-and-erasures decoder over GF(256) for the Z80: the
; experiment in docs/experiments/reed-solomon.md. sim/rs.py is the reference.
;
; Field $11D, alpha = 2, roots alpha^0 .. alpha^(nsym-1). A codeword of
; n bytes (a shortened code, n up to 255) sits at RS_CW, message first; byte
; i is the coefficient of x^(n-1-i). nsym (2t) is 2 to 16.
;
; The includer defines:
;   RS_EXP   a 512-byte, 256-aligned area: EXP at RS_EXP, LOG at RS_EXP+256
;   RS_W     a 256-aligned work page (uses $E0 bytes)
;   RS_CW    the codeword buffer
;   RS_ERP   up to 16 erasure positions (indexes into RS_CW), distinct
;
; rs.init     builds EXP and LOG (once, about 25,000 T).
; rs.decode   in: (rs.n) = n, (rs.ns) = nsym, (rs.nf) = erasures at RS_ERP.
;             out: NC: corrected in place (or was clean), A = bytes changed.
;                  C: more errata than the code can take.
;             Uses AF, BC, DE, HL.

    MODULE rs

EXPT    equ RS_EXP
LOGT    equ RS_EXP + 256
SYN     equ RS_W + $00          ; S[0..15]
LAM     equ RS_W + $20          ; errata locator, low degree first, 17 bytes
BB      equ RS_W + $40          ; Berlekamp-Massey's previous locator
TT      equ RS_W + $60          ; scratch polynomial
OM      equ RS_W + $80          ; errata evaluator
CH      equ RS_W + $A0          ; Chien terms: (log, k) pairs, up to 16
ROOTS   equ RS_W + $C0          ; m = n-1-position of each root, up to 16
n       equ RS_W + $D0
ns      equ RS_W + $D1
nf      equ RS_W + $D2
bml     equ RS_W + $D3
bmr     equ RS_W + $D4
np      equ RS_W + $D5          ; nsym + 1: the length of every polynomial
dsc     equ RS_W + $D6
nroot   equ RS_W + $D7
deg     equ RS_W + $D8
any     equ RS_W + $D9
nch     equ RS_W + $DA
m       equ RS_W + $DB
fixed   equ RS_W + $DC
lomega  equ RS_W + $DD

; ---------------------------------------------------------------- tables
init:
    ld hl,EXPT
    ld d,HIGH LOGT
    ld a,1
    ld b,255
.l: ld (hl),a                   ; EXP[i] = alpha^i
    ld e,a
    ld c,l
    ex de,hl
    ld (hl),c                   ; LOG[alpha^i] = i
    ex de,hl
    inc l
    add a,a
    jr nc,.n
    xor $1d
.n: djnz .l
    ld (hl),a                   ; EXP[255] = 1: logs add mod 255 into 0..255
    ret

; A = A * E. Uses HL, D.
gmul:
    or a
    ret z
    ld h,HIGH LOGT
    ld l,a
    ld d,(hl)
    ld a,e
    or a
    ret z
    ld l,a
    ld a,(hl)
    add a,d
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
    ret

; A = A * alpha^C (C a log, 0..254). Uses HL.
mulc:
    or a
    ret z
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,c
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
    ret

; ---------------------------------------------------------------- syndromes
; S[j] = r(alpha^j) by Horner; (any) = OR of them all.
syndromes:
    xor a
    ld (any),a
    ld c,0                      ; j
.j: ld de,RS_CW
    ld a,(n)
    ld b,a
    xor a
    ld h,HIGH EXPT
.b: or a                        ; S = S * alpha^j xor byte
    jr z,.z
    ld l,a
    inc h
    ld a,(hl)                   ; log S
    dec h
    add a,c
    adc a,0
    ld l,a
    ld a,(hl)
.z: ex de,hl
    xor (hl)
    inc hl
    ex de,hl
    djnz .b
    ld h,HIGH SYN
    ld l,c                      ; LOW SYN = 0
    ld (hl),a
    ld hl,any
    or (hl)
    ld (hl),a
    inc c
    ld a,(ns)
    cp c
    jr nz,.j
    ret

; ---------------------------------------------------------------- decode
decode:
    ld a,(ns)
    inc a
    ld (np),a
    xor a
    ld (fixed),a
    call syndromes
    ld a,(any)
    or a
    ret z                       ; NC, A = 0: clean
    ; LAM = 1, then times (1 + X x) for each erasure, X = alpha^(n-1-pos)
    ld hl,LAM
    ld b,17
    xor a
.cl:
    ld (hl),a
    inc l
    djnz .cl
    inc a
    ld (LAM),a
    ld a,(nf)
    ld (bml),a
    or a
    jr z,.er_done
    ld b,a
    ld de,RS_ERP
.er:
    ld a,(n)
    dec a
    ex de,hl
    sub (hl)
    ex de,hl
    ld c,a                      ; log X
    push bc
    ld a,(np)
    dec a
    ld b,a                      ; j = np-1 .. 1: LAM[j] ^= X * LAM[j-1]
    add a,LOW LAM
    ld l,a
.erj:
    ld h,HIGH LAM
    dec l
    ld a,(hl)
    inc l
    push hl
    call mulc
    pop hl
    xor (hl)
    ld (hl),a
    dec l
    djnz .erj
    pop bc
    inc de
    djnz .er
.er_done:
    ld hl,LAM
    ld de,BB
    ld bc,17
    ldir
    ; Berlekamp-Massey, from r = f
    ld a,(nf)
    ld (bmr),a
.bm:
    ld a,(ns)
    ld c,a
    ld a,(bmr)
    cp c
    jp z,.bm_done
    ; d = sum over j = 0 .. min(np-1, r) of LAM[j] * S[r-j]
    ld c,a                      ; C = r - j
    inc a
    ld b,a                      ; terms
    ld a,(np)
    cp b
    jr nc,.dn
    ld b,a
.dn:
    ld hl,LAM
    ld a,0
    ld (dsc),a
.dl:
    ld a,(hl)
    or a
    jr z,.dz
    push hl
    ld h,HIGH SYN
    ld l,c
    ld e,(hl)
    call gmul
    ld hl,dsc
    xor (hl)
    ld (hl),a
    pop hl
.dz:
    inc l
    dec c
    djnz .dl
    ; BB = x * BB
    ld hl,BB + 15
    ld de,BB + 16
    ld bc,16
    lddr
    xor a
    ld (BB),a
    ld a,(dsc)
    or a
    jr z,.bm_next
    ; TT = LAM xor d * BB
    ld a,(np)
    ld b,a
    ld hl,BB
.tl:
    ld a,(dsc)
    ld e,a
    ld a,(hl)
    push hl
    call gmul
    pop hl
    ld e,l
    res 6,l                     ; BB ($40) -> LAM ($20): xor $60
    set 5,l
    xor (hl)
    set 6,l                     ; -> TT ($60)
    ld (hl),a
    ld l,e
    inc l
    djnz .tl
    ; 2L <= r + f ?
    ld a,(nf)
    ld c,a
    ld a,(bmr)
    add a,c
    ld c,a                      ; r + f
    ld a,(bml)
    add a,a
    ld b,a
    ld a,c
    sub b
    jr c,.keep
    ; BB = LAM / d, L = r + 1 + f - L
    ld a,(bml)
    ld b,a
    ld a,c
    inc a
    sub b
    ld (bml),a
    ld a,(dsc)
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    cpl
    ld c,a                      ; log (1/d)
    ld a,(np)
    ld b,a
    ld de,LAM
.bl:
    ld a,(de)
    call mulc
    set 6,e                     ; LAM ($20+j) -> BB ($40+j)
    res 5,e
    ld (de),a
    res 6,e
    set 5,e
    inc e
    djnz .bl
.keep:
    ld hl,TT                    ; LAM = TT
    ld de,LAM
    ld a,(np)
    ld c,a
    ld b,0
    ldir
.bm_next:
    ld hl,bmr
    inc (hl)
    jp .bm
.bm_done:
    ; deg LAM must be L, and 2L - f <= nsym
    ld a,(np)
    ld b,a
    ld hl,LAM + 16
.dg:
    ld a,(hl)
    or a
    jr nz,.dgf
    dec l
    jr .dg
.dgf:
    ld a,l
    sub LOW LAM
    ld (deg),a
    ld b,a
    ld a,(bml)
    cp b
    jp nz,.fail
    add a,a
    ld b,a
    ld a,(nf)
    ld c,a
    ld a,b
    sub c                       ; 2L - f
    ld b,a
    ld a,(ns)
    cp b
    jp c,.fail
    ; OM[i] = sum over j <= i of S[i-j] * LAM[j], i < nsym
    ld c,0                      ; i
.oi:
    xor a
    ld (dsc),a
    ld b,c
    inc b                       ; j = 0 .. i
    ld hl,LAM
    ld e,c                      ; E = i - j
.oj:
    ld a,(hl)
    or a
    jr z,.oz
    push hl
    push de
    ld d,HIGH SYN
    ld a,(de)
    ld e,a                      ; S[i-j]
    ld a,(hl)                   ; LAM[j]
    call gmul
    ld hl,dsc
    xor (hl)
    ld (hl),a
    pop de
    pop hl
.oz:
    inc l
    dec e
    djnz .oj
    ld a,(dsc)
    ld b,a
    ld a,c
    add a,LOW OM
    ld l,a
    ld h,HIGH OM
    ld (hl),b
    inc c
    ld a,(ns)
    cp c
    jr nz,.oi
    ; Chien: terms (log LAM[k], k) for k = 1 .. deg with LAM[k] != 0
    ld de,CH
    ld hl,LAM + 1
    ld a,(deg)
    ld b,a
    ld c,1
    xor a
    ld (nch),a
.ct:
    ld a,(hl)
    or a
    jr z,.cz
    push hl
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    pop hl
    ld (de),a
    inc e
    ld a,c
    ld (de),a
    inc e
    ld a,(nch)
    inc a
    ld (nch),a
.cz:
    inc l
    inc c
    djnz .ct
    xor a
    ld (nroot),a
    ld (m),a
.cm:                            ; m = 0 .. n-1: LAM(alpha^-m) = 0 ?
    ld a,(nch)
    ld b,a
    ld c,1                      ; LAM[0]
    ld hl,CH
    ld d,HIGH EXPT
.cterm:
    ld a,(hl)                   ; log of the term at this m
    ld e,a
    inc l
    sub (hl)                    ; next m: minus k, mod 255
    jr nc,.cnb
    dec a
.cnb:
    dec l
    ld (hl),a
    inc l
    inc l
    ld a,(de)
    xor c
    ld c,a
    djnz .cterm
    ld a,c
    or a
    jr nz,.cnext
    ld a,(nroot)                ; a root at m
    ld e,a
    inc a
    ld (nroot),a
    ld d,HIGH ROOTS
    ld a,e
    add a,LOW ROOTS
    ld e,a
    ld a,(m)
    ld (de),a
    ld a,(deg)
    ld b,a
    ld a,(nroot)
    cp b
    jr z,.forney                ; found them all
.cnext:
    ld a,(n)
    ld b,a
    ld a,(m)
    inc a
    ld (m),a
    cp b
    jr nz,.cm
    jp .fail                    ; fewer roots than the degree
.forney:
    ; each root m: X = alpha^m, e = X * OM(1/X) / LAM'(1/X)
    ld hl,ROOTS
.fr:
    ld a,(hl)
    ld (m),a
    push hl
    neg                         ; log (1/X) = 255 - m, or 0
    jr z,.f0
    dec a
.f0:
    ld c,a
    ; OM(1/X), Horner from OM[ns-1]
    ld a,(ns)
    ld b,a
    add a,LOW OM - 1
    ld e,a
    ld d,HIGH OM
    xor a
.fo:
    call mulc
    ex de,hl
    xor (hl)
    ex de,hl
    dec e
    djnz .fo
    or a
    jr z,.fnext                 ; an erasure that was right
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    ld (lomega),a
    ; LAM'(1/X): coefficient of x^p is LAM[p+1] for even p, p = deg-1 .. 0
    ld a,(deg)
    ld b,a
    add a,LOW LAM
    ld e,a                      ; DE -> LAM[deg] = coefficient of x^(deg-1)
    ld d,HIGH LAM
    xor a
.fd:
    call mulc
    bit 0,b                     ; B = p + 1: odd for even p
    jr z,.fde
    ex de,hl
    xor (hl)
    ex de,hl
.fde:
    dec e
    djnz .fd
    or a
    jr z,.ffail                 ; LAM' = 0: not a proper root
    ld h,HIGH LOGT
    ld l,a
    ld b,(hl)                   ; log LAM'
    ld a,(lomega)
    ld hl,m
    add a,(hl)
    adc a,0
    sub b
    jr nc,.fnb
    dec a
.fnb:
    ld l,a
    ld h,HIGH EXPT
    ld c,(hl)                   ; the error value
    ld a,(n)                    ; position n-1-m
    dec a
    ld hl,m
    sub (hl)
    ld l,a
    ld h,0
    ld de,RS_CW
    add hl,de
    ld a,(hl)
    xor c
    ld (hl),a
    ld hl,fixed
    inc (hl)
.fnext:
    pop hl
    inc l
    ld a,(nroot)
    add a,LOW ROOTS
    cp l
    jr nz,.fr
    ld a,(fixed)
    or a                        ; NC
    ret
.ffail:
    pop hl
.fail:
    scf
    ret

    ENDMODULE
