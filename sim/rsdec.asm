; Reed-Solomon errors-and-erasures decoder over GF(256) for the Z80: the
; experiment in docs/experiments/reed-solomon.md. sim/rs.py is the reference.
;
; Field $11D, alpha = 2, roots alpha^0 .. alpha^(nsym-1). A codeword of
; n bytes (a shortened code, n up to 255) sits at RS_CW, message first; byte
; i is the coefficient of x^(n-1-i). nsym (2t) is 2 to 16.
;
; The includer defines:
;   RS_EXP     a 512-byte, 256-aligned area: EXP at RS_EXP, LOG at RS_EXP+256
;   RS_W       a 256-aligned work page (uses $F1 bytes)
;   RS_CW      the codeword buffer (256-aligned when RS_TABLES > 0)
;   RS_ERP     up to 16 erasure positions (indexes into RS_CW), distinct
;   RS_TABLES  number of multiplication tables for speed, 0 to 15. Table j
;              (j = 1 .. RS_TABLES) holds x * alpha^j, one 256-aligned page
;              each from RS_MT. Syndrome j uses table j if there is one, and
;              a Chien search over up to 4 error positions uses tables 1-4.
;              nsym - 1 tables (7 for t = 4) make every step fast.
;
; rs.init     builds the tables (once).
; rs.decode   in: (rs.n) = n, (rs.ns) = nsym, (rs.nf) = erasures at RS_ERP.
;             out: NC: corrected in place (or was clean), A = bytes changed.
;                  C: more errata than the code can take.
;             Uses AF, BC, DE, HL, IX.
;
; Method: syndromes by Horner's rule; Berlekamp-Massey started from the
; erasure locator G(x); the errata locator L(x) = G(x) s(x) is divided by
; G(x) so that the Chien search looks only for the roots of s(x), the
; unknown errors (at most nsym/2 of them); Forney with L(x) gives every
; errata value.

    MODULE rs

EXPT    equ RS_EXP
LOGT    equ RS_EXP + 256
SYN     equ RS_W + $00          ; S[0..15]
LAM     equ RS_W + $20          ; errata locator, low degree first, 17 bytes
BB      equ RS_W + $40          ; Berlekamp-Massey's previous locator
TT      equ RS_W + $60          ; scratch polynomial
SIG     equ TT                  ; after BM: the error locator s(x)
OM      equ RS_W + $80          ; errata evaluator
CH      equ RS_W + $A0          ; Chien terms: (log, k) pairs, up to 16
ROOTS   equ RS_W + $C0          ; m = n-1-position of each root, up to 16
n       equ RS_W + $D0
ns      equ RS_W + $D1
nf      equ RS_W + $D2
bml     equ RS_W + $D3          ; Berlekamp-Massey's L: errata count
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
nu      equ RS_W + $DE          ; unknown errors: L - f
lt      equ RS_W + $DF          ; coefficients of the next locator to work out
GAM     equ RS_W + $E0          ; erasure locator G(x), 17 bytes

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
    IF RS_TABLES > 0
    ld de,RS_MT                 ; table 1: x * alpha
    ld c,RS_TABLES
.t1:
    ld a,e
    add a,a
    jr nc,$+4
    xor $1d
    ld (de),a
    inc e
    jr nz,.t1
    dec c
    ret z
.tp:                            ; table j: table j-1 times alpha
    ld h,d
    inc d
.tb:
    ld l,e
    ld a,(hl)
    add a,a
    jr nc,$+4
    xor $1d
    ld (de),a
    inc e
    jr nz,.tb
    dec c
    jr nz,.tp
    ENDIF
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
    ld hl,RS_CW                 ; S[0]: the xor of every byte
    ld a,(n)
    ld b,a
    xor a
.x0:
    xor (hl)
    inc hl
    djnz .x0
    ld (SYN),a
    ld (any),a
    ld c,1                      ; j
.j: ld a,(ns)
    cp c
    ret z
    IF RS_TABLES > 0
    ld a,c
    cp RS_TABLES + 1
    jr nc,.slow
    add a,HIGH RS_MT - 1
    ld h,a
    call sfast
    jr .store
.slow:
    ENDIF
    ld de,RS_CW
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
.store:
    ld h,HIGH SYN
    ld l,c                      ; LOW SYN = 0
    ld (hl),a
    ld hl,any
    or (hl)
    ld (hl),a
    inc c
    jr .j

    IF RS_TABLES > 0
    ASSERT LOW RS_CW == 0
; A = r(alpha^j), H = the page of table j: 22 T a byte. Uses B, DE, L.
sfast:
    push bc
    ld de,RS_CW
    ld a,(n)
    ld c,a
    and 7
    ld b,a
    inc b
    xor a
    jr .r1
.r: ld l,a                      ; n mod 8 bytes first
    ld a,(de)
    xor (hl)
    inc e
.r1:
    djnz .r
    ld b,a
    ld a,c
    rrca
    rrca
    rrca
    and $1f
    ld c,a
    ld a,b
    jr z,.end
.blk:                           ; then 8 at a time
    REPT 8
    ld l,a
    ld a,(de)
    xor (hl)
    inc e
    ENDR
    dec c
    jr nz,.blk
.end:
    pop bc
    ret
    ENDIF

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
    ld hl,LAM
    ld de,GAM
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
    ; d = sum over j = 0 .. min(r, L) of LAM[j] * S[r-j] (deg LAM <= L)
    ld c,a                      ; C = r - j
    inc a
    ld b,a                      ; terms: r + 1 ..
    ld a,(bml)
    inc a
    cp b
    jr nc,.d1
    ld b,a                      ; .. or L + 1 ..
.d1:
    ld a,(np)
    cp b
    jr nc,.dn
    ld b,a                      ; .. and never past the arrays
.dn:
    xor a
    ld (dsc),a
    ld hl,LAM
.dl:
    ld a,(hl)                   ; LAM[j]
    or a
    jr z,.dz
    ld e,l
    ld l,a
    ld h,HIGH LOGT
    ld d,(hl)                   ; log LAM[j]
    ld h,HIGH SYN
    ld l,c
    ld a,(hl)                   ; S[r-j]
    or a
    jr z,.dr
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,d
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
    ld h,HIGH dsc
    ld l,LOW dsc
    xor (hl)
    ld (hl),a
.dr:
    ld h,HIGH LAM
    ld l,e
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
    jp z,.bm_next
    ; TT = LAM xor d * BB, up to the next locator's degree bound,
    ; max(L, r + 1 + f - L): past it both sides are zero
    ld a,(nf)
    ld c,a
    ld a,(bmr)
    add a,c
    inc a
    ld hl,bml
    sub (hl)
    jr c,.lt1
    cp (hl)
    jr nc,.lt2
.lt1:
    ld a,(hl)
.lt2:
    inc a
    ld b,a
    ld a,(np)
    cp b
    jr nc,.lt3
    ld b,a
.lt3:
    ld a,b
    ld (lt),a
    ld a,(dsc)
    ld h,HIGH LOGT
    ld l,a
    ld c,(hl)                   ; log d
    ld hl,BB
.tl:
    ld e,l
    ld a,(hl)
    or a
    jr z,.tz
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,c
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
    ld h,HIGH BB
.tz:
    ld l,e
    res 6,l                     ; BB ($40+j) -> LAM ($20+j)
    set 5,l
    xor (hl)
    set 6,l                     ; -> TT ($60+j)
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
    or a
    jr z,.bz
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,c
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
.bz:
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
    ld a,(lt)
    ld c,a
    ld b,0
    ldir
.bm_next:
    ld hl,bmr
    inc (hl)
    jp .bm
.bm_done:
    ; deg LAM must be L, and 2L - f <= nsym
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
    ; OM[i] = sum over j <= min(i, deg) of S[i-j] * LAM[j], i < nsym
    ld c,0                      ; i
.oi:
    xor a
    ld (dsc),a
    ld a,(deg)
    cp c
    jr c,.ob
    ld a,c
.ob:
    inc a
    ld b,a
    ld hl,LAM
    ld e,c                      ; E = i - j
.oj:
    ld a,(hl)
    or a
    jr z,.oz
    push hl
    ld l,a
    ld h,HIGH LOGT
    ld d,(hl)                   ; log LAM[j]
    ld h,HIGH SYN
    ld l,e
    ld a,(hl)                   ; S[i-j]
    or a
    jr z,.oy
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,d
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
    ld hl,dsc
    xor (hl)
    ld (hl),a
.oy:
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
    ; the erasures are roots: m = n-1-pos
    ld a,(nf)
    ld (nroot),a
    or a
    jr z,.rp_done
    ld b,a
    ld de,RS_ERP
    ld hl,ROOTS
.rp:
    ld a,(n)
    dec a
    ex de,hl
    sub (hl)
    ex de,hl
    ld (hl),a
    inc l
    inc de
    djnz .rp
.rp_done:
    ; s(x) = LAM(x) / G(x): s[i] = LAM[i] xor sum over j = 1 .. min(i, f)
    ; of G[j] s[i-j]
    ld a,(nf)
    ld b,a
    ld a,(bml)
    sub b
    ld (nu),a
    jp z,.forney                ; erasures only: every root is known
    ld hl,SIG
    ld b,17
    xor a
.sc:
    ld (hl),a
    inc l
    djnz .sc
    inc a
    ld (SIG),a
    ld c,1                      ; i
.si:
    ld a,c
    add a,LOW LAM
    ld l,a
    ld h,HIGH LAM
    ld a,(hl)
    ld (dsc),a
    ld a,(nf)                   ; B = min(i, f)
    cp c
    jr c,.sm
    ld a,c
.sm:
    or a
    jr z,.sst
    ld b,a
    ld e,1                      ; j
.sj:
    push de
    ld h,HIGH SIG
    ld a,c
    sub e
    add a,LOW SIG
    ld l,a
    ld d,(hl)                   ; s[i-j]
    ld a,e
    add a,LOW GAM
    ld l,a
    ld a,(hl)                   ; G[j]
    ld e,d
    call gmul
    ld hl,dsc
    xor (hl)
    ld (hl),a
    pop de
    inc e
    djnz .sj
.sst:
    ld a,(dsc)
    ld b,a
    ld a,c
    add a,LOW SIG
    ld l,a
    ld h,HIGH SIG
    ld (hl),b
    inc c
    ld a,(nu)
    cp c
    jr nc,.si
    IF RS_TABLES >= 4
    ; Chien over s(x), nu <= 4: the terms s[k] alpha^(k (i + 256 - n)) as
    ; values in B, C, D, E, each multiplied by alpha^k per position i
    ld a,(nu)
    cp 5
    jp nc,.chien_log
    ld a,(n)
    cpl
    ld c,a                      ; 255 - n: position i = -1
    ld e,0                      ; k (255 - n), mod 255
    ld b,4
    ld ix,CH
.cv:
    ld a,e
    add a,c
    adc a,0
    ld e,a
    ld a,(ix + SIG - CH + 1)     ; s[k]
    or a
    jr z,.cv0
    ld h,HIGH LOGT
    ld l,a
    ld a,(hl)
    add a,e
    adc a,0
    ld l,a
    dec h
    ld a,(hl)
.cv0:
    ld (ix+0),a                 ; CH[k-1] = term k at i = -1
    inc ix
    djnz .cv
    ld a,(nu)                   ; enter for nu terms
    ld hl,.c1
    dec a
    jr z,.ce
    ld hl,.c2
    dec a
    jr z,.ce
    ld hl,.c3
    dec a
    jr z,.ce
    ld hl,.c4
.ce:
    ld (.cj + 1),hl
    ld a,(n)
    ld ixl,a                    ; n - i
    ld bc,(CH)                  ; C = term 1, B = term 2
    ld de,(CH + 2)              ; E = term 3, D = term 4
    ld a,c                      ; B, C, D, E = terms 1, 2, 3, 4
    ld c,b
    ld b,a
    ld a,e
    ld e,d
    ld d,a
    jp (hl)
.c4:
    ld h,HIGH RS_MT + 3
    ld l,e
    ld e,(hl)
.c3:
    ld h,HIGH RS_MT + 2
    ld l,d
    ld d,(hl)
.c2:
    ld h,HIGH RS_MT + 1
    ld l,c
    ld c,(hl)
.c1:
    ld h,HIGH RS_MT
    ld l,b
    ld b,(hl)
    ld a,b
    xor c
    xor d
    xor e
    dec a                       ; s = 1 + terms = 0 ?
    jr z,.croot
.cnx:
    dec ixl
.cj:
    jp nz,0                     ; patched: the entry for nu terms
    jp .fail                    ; fewer roots than nu
.croot:
    ld hl,nroot
    ld a,(hl)
    inc (hl)
    add a,LOW ROOTS
    ld l,a
    ld a,ixl
    dec a
    ld (hl),a                   ; m = n-1-i
    ld l,LOW nroot
    ld a,(hl)
    ld l,LOW bml
    cp (hl)
    jp z,.forney                ; found them all
    jr .cnx
.chien_log:
    ENDIF
    ; Chien over s(x) with logs: terms (log s[k], k) for k = 1 .. nu
    ld de,CH
    ld hl,SIG + 1
    ld a,(nu)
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
    ld (m),a
.cm:                            ; m = 0 .. n-1: s(alpha^-m) = 0 ?
    ld a,(nch)
    ld b,a
    ld c,1                      ; s[0]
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
    ld hl,nroot                 ; a root at m
    ld a,(hl)
    inc (hl)
    add a,LOW ROOTS
    ld l,a
    ld a,(m)
    ld (hl),a
    ld l,LOW nroot
    ld a,(hl)
    ld l,LOW bml
    cp (hl)
    jr z,.forney                ; found them all
.cnext:
    ld a,(n)
    ld b,a
    ld a,(m)
    inc a
    ld (m),a
    cp b
    jr nz,.cm
    jp .fail                    ; fewer roots than nu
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
