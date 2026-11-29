; P4 tape loader: the entry points and everything that runs between chunks.
; It may sit anywhere in RAM, contended or not; p4fast.asm must be included
; too, in $8000-$BFFF. See docs/integration.md for the calling convention and
; docs/format.md for the tape format.

    INCLUDE "p4config.inc"

    MODULE p4

; ---------------------------------------------------------------------------
; load:   read one block.
; resume: the same, keeping the chunks an earlier load or resume of the same
;         block got (after the player has rewound, say).
;
; In:  IX = where the block goes (any address), DE = its length (1-32768),
;      A = its block id, C = the parity group size it was saved with (0: none).
; Out: carry, A = 0: the block is whole.
;      no carry, A = 1: the tape went quiet with chunks missing that parity
;                       can't rebuild (resume after rewinding)
;                    2: bad arguments
;                    3: P4_HOOK asked to stop
;      A guided loader returns only with 0 or 3.
; P4_HOOK, if defined, is called between chunks with A = 0 (a chunk of this
; block is in), 1 (guided: the hint changed), 2 (still waiting) or 3 (a
; chunk of another block went by: seen_id, seen_index); carry back stops.
; Keeps IX, IY, the alternate registers and the interrupt state (so a BASIC
; USR call can return); changes the rest. Interrupts are off while it runs.
; ---------------------------------------------------------------------------
load:
    ld b,0
    jr entry
resume:
    ld b,1
entry:
    ld (blk_id),a
    ld a,b
    ld (resuming),a
    ld (dest),ix
    ld (length),de
    ld a,c
    ld (group),a
    push ix
    push iy
    exx
    push bc
    push de
    push hl
    exx
    ex af,af'
    push af
    ex af,af'
    ld a,i                      ; P/V: interrupts were on
    push af
    di
    ld (saved_sp),sp
    jr run

; Leave with A = status: restore what the caller had.
finish:
    ld sp,(saved_sp)
    ld (status),a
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
    pop iy
    pop ix
    ld a,(status)
    cp 1                        ; carry only for 0
    ret

bad_args:
    ld a,2
    jp finish

run:
    ld hl,(length)              ; 1 to 32768 bytes
    ld a,h
    or l
    jr z,bad_args
    ld de,32769
    or a
    sbc hl,de
    jr nc,bad_args
    ld hl,(length)
    ld de,255
    add hl,de
    ld a,h
    ld (nchunks),a              ; 1 to 128 chunks
    ld hl,(length)
    dec hl
    ld h,0
    inc hl
    ld (last_len),hl            ; 1 to 256 bytes in the last
    ld a,(nchunks)
    dec a
    ld (last_idx),a
    ld (total),a
    xor a
    ld (ngroups),a
    ld a,(group)
    or a
    jr z,.sized
    IF @P4_PARITY
    jp m,bad_args               ; 1 to 127 chunks a group
    ld c,a                      ; ngroups = ceil(nchunks / group)
    ld a,(nchunks)
    ld b,0
.div:
    inc b
    sub c
    jr z,.divided
    jr nc,.div
.divided:
    ld a,b
    cp @P4_PARBUF_GROUPS+1
    jr nc,bad_args
    ld (ngroups),a
    add a,$7f
    ld (last_idx),a             ; the last parity chunk ends the tape
    ld a,(nchunks)
    add a,b
    jp c,bad_args               ; 255 chunks on the tape at most
    dec a
    ld (total),a
    ELSE
    jr bad_args                 ; built without P4_PARITY
    ENDIF
.sized:
    ld hl,total
    inc (hl)                    ; chunks on the tape, data and parity

    call crc_table
    IF @P4_GUIDED
    call build_layout
    ENDIF
    ld a,(resuming)
    or a
    jr nz,.kept
    ld hl,OKT
    xor a
    ld b,a
.clear:
    ld (hl),a
    inc l
    djnz .clear
    xor a
    ld (got),a
    IF @P4_GUIDED
    ld (hint),a
    ld (repeats),a
    dec a
    ld (last_target),a
    ENDIF
.kept:
    IF @P4_GUIDED
    xor a
    ld (paused),a
    ld (told),a
    ENDIF
    xor a
    ld (chunks_seen),a
    ld ix,0                     ; IX: timeouts since the last chunk
    ld iy,0                     ; IY: pilot restarts since then

.next:
    ld hl,STAGE
    exx
    ld bc,261
    exx
    call find_sync
    jr nz,.got
    inc ix                      ; nothing read: silence or a broken chunk
    IF EXIST @P4_HOOK
    ld a,ixl
    and 63
    jr nz,.no_tick
    ld a,2                      ; still waiting: let the hook look at the keys
    call hook
.no_tick:
    ENDIF
    ld a,(chunks_seen)
    or a
    jr nz,.budget
    ld iy,0                     ; before the first chunk, wait for ever
    jr .next
.budget:
    ld a,iyh
    cp RESTART_HI
    jr nc,.quiet                ; noise and no chunk for a long while
    push ix
    pop hl
    ld bc,SIL_LIMIT
    or a
    sbc hl,bc
    jr c,.next
.quiet:                         ; the tape has stopped or run out
    IF @P4_GUIDED
    ld ix,0
    ld iy,0
    ld a,1
    ld (paused),a
    ld a,(hint)
    and 1
    jr nz,.next                 ; already asked for a rewind
    ld a,(npos)                 ; as if at the end of the block
    dec a
    ld (cur_pos),a
    call evaluate
    jp z,verify
    call tell
    jp .next
    ELSE
    jp verify
    ENDIF

.got:
    ld ix,0
    ld iy,0
    ld hl,STAGE+1
    ld c,(hl)
    inc hl
    ld a,(hl)
    xor c
    inc a
    jp nz,.next                 ; index and its complement disagree
    ld a,(STAGE)
    ld (seen_id),a              ; where the tape is, for a program with a map
    ld a,c
    ld (seen_index),a
    ld a,(blk_id)
    ld hl,STAGE
    cp (hl)
    IF EXIST @P4_HOOK
    jr z,.ours
    ld a,3                      ; another block's chunk went by
    call hook
    jp .next
.ours:
    ELSE
    jp nz,.next                 ; another block's chunk
    ENDIF
    ld a,c
    bit 7,a
    jr nz,.parity
    ld hl,nchunks
    cp (hl)
    jp nc,.next
    jr .check
.parity:
    IF @P4_PARITY
    and $7f
    ld hl,ngroups
    cp (hl)
    jp nc,.next
    ELSE
    jp .next
    ENDIF
.check:
    ld de,$ffff                 ; CRC of block id, index and data
    ld a,(STAGE)
    call crc_update
    ld a,c
    call crc_update
    ld hl,STAGE+3
    ld b,0
.crc:
    ld a,(hl)
    call crc_update
    inc hl
    djnz .crc
    ld a,(hl)
    cp d
    jp nz,.next
    inc hl
    ld a,(hl)
    cp e
    jp nz,.next
    ld h,HIGH OKT
    ld l,c
    ld a,(hl)
    or a
    jr nz,.placed               ; had it already (a second pass)
    ld (hl),1
    ld a,c
    call chunk_at               ; HL: where it goes, BC: how many bytes
    ex de,hl
    ld hl,STAGE+3
    ldir
    ld hl,got
    inc (hl)
    IF EXIST @P4_HOOK
    xor a                       ; a chunk is in
    call hook
    ENDIF
.placed:
    ld a,1
    ld (chunks_seen),a
    IF @P4_GUIDED
    ld a,(paused)               ; the first chunk of a new pass: a later
    or a                        ; rewind request is a new one
    jr z,.going
    xor a
    ld (paused),a
    ld (hint),a
    call tell
.going:
    ld a,(STAGE+1)
    ld h,HIGH POS
    ld l,a
    ld a,(hl)
    ld (cur_pos),a
    call evaluate
    jp z,verify
    call tell
    jp .next
    ELSE
    ld a,(STAGE+1)
    ld hl,last_idx
    cp (hl)
    jp nz,.next
    jp verify
    ENDIF

; A: chunk index (data or $80+group). HL: where its bytes are kept, BC: how
; many (256, or what is left of the block for the last data chunk).
chunk_at:
    bit 7,a
    jr nz,.par
    ld c,a
    ld hl,(dest)
    add a,h
    ld h,a
    ld a,(nchunks)
    dec a
    cp c                        ; the last data chunk?
    ld bc,256
    ret nz
    ld bc,(last_len)
    ret
.par:
    IF @P4_PARITY
    and $7f
    add a,HIGH @P4_PARBUF
    ld h,a
    ld l,0
    ld bc,256
    ENDIF
    ret

    IF EXIST @P4_HOOK
; Call the program's hook with A = event; carry back from it stops the load.
hook:
    push ix
    push iy
    call @P4_HOOK
    pop iy
    pop ix
    ret nc
    ld a,3
    jp finish
    ENDIF

; The block is in, or the tape is quiet: rebuild what parity can and finish.
verify:
    IF @P4_PARITY
    ld a,(ngroups)
    or a
    jr z,.plain
    xor a
    ld (gnum),a
    ld c,0                      ; C: the group's first chunk
.group:
    ld a,c
    ld (gstart),a
    ld a,(group)
    ld e,a
    xor a
    ld (nbad),a
.scan:
    ld a,(nchunks)
    cp c
    jr z,.scanned
    ld h,HIGH OKT
    ld l,c
    ld a,(hl)
    or a
    jr nz,.good
    ld a,c
    ld (badidx),a
    ld hl,nbad
    inc (hl)
.good:
    inc c
    dec e
    jr nz,.scan
.scanned:
    ld a,c
    ld (gend),a
    ld a,(nbad)
    or a
    jr z,.gdone
    dec a
    jr nz,.fail                 ; parity rebuilds one chunk a group
    ld a,(gnum)
    add a,$80
    ld h,HIGH OKT
    ld l,a
    ld a,(hl)
    or a
    jr z,.fail
    call rebuild
.gdone:
    ld hl,gnum
    inc (hl)
    ld a,(gend)
    ld c,a
    ld hl,nchunks
    cp (hl)
    jr c,.group
    xor a
    jp finish
.plain:
    ENDIF
    ld hl,OKT
    ld a,(nchunks)
    ld b,a
.each:
    ld a,(hl)
    or a
    jr z,.fail
    inc l
    djnz .each
    xor a
    jp finish
.fail:
    ld a,1
    jp finish

    IF @P4_PARITY
; Rebuild chunk badidx of group gnum (gstart..gend-1): parity xor the others.
rebuild:
    ld a,(gnum)
    add a,HIGH @P4_PARBUF
    ld h,a
    ld l,0
    ld de,STAGE+3
    ld bc,256
    ldir
    ld a,(gstart)
.other:
    ld (gpos),a
    ld hl,badidx
    cp (hl)
    jr z,.skip
    call chunk_at
    ld de,STAGE+3
.xor:
    ld a,(de)
    xor (hl)
    ld (de),a
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,.xor
.skip:
    ld a,(gpos)
    inc a
    ld hl,gend
    cp (hl)
    jr nz,.other
    ld a,(badidx)
    ld h,HIGH OKT
    ld l,a
    ld (hl),1
    call chunk_at
    ex de,hl
    ld hl,STAGE+3
    ldir
    ld hl,fixed
    inc (hl)
    ret
    ENDIF

    IF @P4_GUIDED
; The chunk index at every tape position and the groups, from nchunks and
; group: data chunks in order, a parity chunk after each group.
build_layout:
    ld hl,POS
    ld b,0
.fill:
    ld (hl),$ff
    inc l
    djnz .fill
    xor a
    ld (gnum),a
    ld c,0                      ; C: data chunk
    ld e,0                      ; E: tape position
    ld d,0                      ; D: chunks into the group
.chunk:
    ld a,c
    call .put
    inc c
    ld a,(group)
    or a
    jr z,.more
    inc d
    cp d
    jr z,.par
    ld a,(nchunks)
    cp c
    jr nz,.chunk
.par:
    ld d,0
    ld a,(gnum)
    add a,$80
    call .put
    ld hl,gnum
    inc (hl)
.more:
    ld a,(nchunks)
    cp c
    jr nz,.chunk
    ld a,e
    ld (npos),a
    ld a,(group)                ; groups: data and parity chunks together,
    or a                        ; parity rebuilding one; or each chunk alone
    jr z,.single
    ld b,a
    inc b                       ; B: positions a group
    ld a,(ngroups)
    ld (ngt),a
    ld a,2
    ld (allowed1),a
    ld hl,GSTART
    ld de,GEND
    xor a
.range:
    ld (hl),a
    add a,b
    push af
    ld c,a
    ld a,(npos)
    cp c
    jr nc,.end
    ld c,a
.end:
    ld a,c
    ld (de),a
    pop af
    inc l
    inc e
    ld c,a
    ld a,(npos)
    cp c
    ld a,c
    jr z,.ranged
    jr nc,.range
.ranged:
    ret
.single:
    ld a,(nchunks)
    ld (ngt),a
    ld b,a
    ld a,1
    ld (allowed1),a
    ld hl,GSTART
    ld de,GEND
    xor a
.one:
    ld (hl),a
    inc a
    ld (de),a
    inc l
    inc e
    djnz .one
    ret
.put:                           ; chunk A is at position E
    ld h,HIGH POS
    ld l,a
    ld (hl),e
    ld h,HIGH IDXAT
    ld l,e
    ld (hl),a
    inc e
    ret

; Decide what the player should do, from OKT and cur_pos (the tape position
; of the chunk just read). A group is bad while more of its chunks are
; missing than parity can rebuild. Z: nothing is bad, the block is whole.
; NZ: hint is set:
;   1  rewind: a bad group lies behind; hint_dist chunks back to its first gap
;   2  keep playing: the next gap is hint_dist chunks ahead, the rest skipped
;   3  the same chunk is still missing after P4_REPEAT_LIMIT rewinds: the tape
;      is probably damaged there (hint_dist as for 1)
; hint_chunk is the index of the chunk wanted.
evaluate:
    ld a,$ff
    ld (ev_rew),a
    ld (ev_wait),a
    ld a,(group)
    or a
    jr nz,.groups
    ; Without parity a group is one chunk, at the position of its index: the
    ; first missing chunk decides. About 40 T a chunk.
    ld hl,OKT
    ld a,(nchunks)
    ld b,a
.first:
    ld a,(hl)
    or a
    jr z,.found
    inc l
    djnz .first
    xor a                       ; Z: the block is whole
    ret
.found:
    ld a,(cur_pos)
    cp l
    ld a,l
    jr c,.later_one             ; it is still to come
    ld (ev_rew),a
    jp .bad
.later_one:
    ld (ev_wait),a
    jp .bad

    ; With parity: count each group's missing chunks, all of them and those
    ; already passed. About 75 T a position and 150 T a group, so a 32 KB
    ; block in groups of 8 takes some 13,000 T, within a chunk pilot.
.groups:
    xor a
    ld (ev_bad),a
    ld c,0                      ; C: group
.group:
    ld a,(ngt)
    cp c
    jp z,.all
    ld h,HIGH GSTART
    ld l,c
    ld b,(hl)                   ; B: its first position
    ld a,(ev_wait)              ; once a gap ahead is known, groups that are
    inc a                       ; still to come change nothing: stop there
    jr z,.scan
    ld a,(cur_pos)
    cp b
    jr c,.all
.scan:
    ld h,HIGH GSTART
    ld l,c
    set 7,l
    ld e,(hl)                   ; E: the position after it (GEND)
    ld d,0                      ; D: missing chunks in it
    ld a,$ff
    ld (ev_first),a
    ld (ev_ahead),a
    xor a
    ld (ev_mpass),a
.pos:
    ld a,e
    cp b
    jr z,.scanned
    ld h,HIGH IDXAT
    ld l,b
    ld l,(hl)
    ld h,HIGH OKT
    ld a,(hl)
    or a
    jr z,.miss
.held:
    inc b
    jr .pos
.miss:
    inc d
    ld a,(ev_first)
    inc a
    jr nz,.first_set
    ld a,b
    ld (ev_first),a
.first_set:
    ld a,(cur_pos)
    cp b
    jr c,.ahead                 ; b is past cur_pos: still to come
    ld hl,ev_mpass
    inc (hl)
    jr .held
.ahead:
    ld a,(ev_ahead)
    inc a
    jr nz,.held
    ld a,b
    ld (ev_ahead),a
    jr .held
.scanned:
    ld hl,allowed1
    ld a,d
    cp (hl)
    jr c,.fine
    ld a,1
    ld (ev_bad),a
    ld a,(ev_mpass)
    cp (hl)
    jr c,.later
    ld a,(ev_rew)               ; lost already: rewind to the group's first gap
    inc a
    jr nz,.fine
    ld a,(ev_first)
    ld (ev_rew),a
    jr .fine
.later:
    ld a,(ev_wait)
    inc a
    jr nz,.fine
    ld a,(ev_ahead)
    ld (ev_wait),a
.fine:
    inc c
    jp .group
.all:
    ld a,(ev_bad)
    or a
    ret z
.bad:
    ld a,(ev_rew)
    inc a
    jr z,.wait
    dec a
    ld b,a
    ld h,HIGH IDXAT
    ld l,a
    ld a,(hl)
    ld (hint_chunk),a
    ld d,a
    ld a,(hint)                 ; still asking for the same rewind?
    cp 1
    jr z,.same
    cp 3
    jr z,.same
    ld hl,last_target           ; a new request: count it if it is for the
    ld a,d                      ; chunk the last one was for
    cp (hl)
    ld (hl),a
    ld a,0
    jr nz,.new
    ld a,(repeats)
    inc a
.new:
    ld (repeats),a
.same:
    ld c,1
    ld a,(repeats)
    cp @P4_REPEAT_LIMIT
    jr c,.rewind
    ld c,3
.rewind:
    ld a,(cur_pos)
    sub b
    inc a
    ld (hint_dist),a
    ld a,c
    ld (hint),a
    or 1
    ret
.wait:
    ld a,(ev_wait)
    ld b,a
    ld h,HIGH IDXAT
    ld l,a
    ld a,(hl)
    ld (hint_chunk),a
    ld a,(cur_pos)
    ld c,a
    ld a,b
    sub c
    ld (hint_dist),a
    ld a,2
    ld (hint),a
    or 1
    ret

; Tell the hook when the hint changes.
tell:
    IF EXIST @P4_HOOK
    ld a,(told)
    ld hl,hint
    cp (hl)
    ret z
    ld a,(hl)
    ld (told),a
    ld a,1
    jp hook
    ELSE
    ret
    ENDIF
    ENDIF

; CRC-16/CCITT-FALSE: DE = crc, A = byte. Keeps BC, HL.
crc_update:
    xor d
    push hl
    ld l,a
    ld h,HIGH CRCT
    ld a,(hl)
    xor e
    ld d,a
    inc h
    ld e,(hl)
    pop hl
    ret

; The CRC table: CRCT high bytes, CRCT+$100 low bytes.
crc_table:
    ld c,0
.entry:
    ld d,c
    ld e,0
    ld b,8
.bit:
    sla e
    rl d
    jr nc,.no
    ld a,d
    xor $10
    ld d,a
    ld a,e
    xor $21
    ld e,a
.no:
    djnz .bit
    ld h,HIGH CRCT
    ld l,c
    ld (hl),d
    inc h
    ld (hl),e
    inc c
    jr nz,.entry
    ret

; State a program may read (from P4_HOOK, say):
got:        db 0                ; chunks held, data and parity
total:      db 0                ; chunks on the tape for this block
fixed:      db 0                ; chunks rebuilt from parity
status:     db 0                ; the last result
seen_id:    db 0                ; block id and index of the last chunk heard,
seen_index: db 0                ; whichever block it belonged to
    IF @P4_GUIDED
hint:       db 0                ; 0 loading, 1 rewind, 2 keep playing, 3 damaged
hint_dist:  db 0                ; chunks to rewind, or to wait
hint_chunk: db 0                ; index of the chunk wanted
    ENDIF

; Internal.
blk_id:     db 0
resuming:   db 0
group:      db 0
ngroups:    db 0
nchunks:    db 0
last_idx:   db 0
chunks_seen: db 0
dest:       dw 0
length:     dw 0
last_len:   dw 0
saved_sp:   dw 0
gnum:       db 0
gstart:     db 0
gend:       db 0
gpos:       db 0
nbad:       db 0
badidx:     db 0
    IF @P4_GUIDED
npos:       db 0
ngt:        db 0
allowed1:   db 0
repeats:    db 0
paused:     db 0
told:       db 0
last_target: db 0
cur_pos:    db 0
ev_rew:     db 0
ev_wait:    db 0
ev_bad:     db 0
ev_mpass:   db 0
ev_first:   db 0
ev_ahead:   db 0
    ENDIF

    ENDMODULE
