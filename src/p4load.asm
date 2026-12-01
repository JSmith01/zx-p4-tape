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
    IF @P4_REPAIR
    call build_jumps
    ENDIF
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
    IF @P4_REPAIR
    ld hl,NEARP                 ; no marks yet
    xor a
.clear_near:
    ld (hl),a
    inc l
    jr nz,.clear_near
    ld a,(resuming)
    or a
    jr nz,.recs_kept
    ld (nrecs),a                ; no bad chunks remembered yet
    ld (repaired),a
.recs_kept:
    ENDIF
    xor a
    ld (chunks_seen),a
    ld ix,0                     ; IX: timeouts since the last chunk
    ld hl,0
    ld (RESTARTS),hl            ; pilot restarts since then

.next:
    IF @P4_REPAIR
    ld h,HIGH NEARP             ; clear the marks of the last calibration
    ld a,(t1+1)                 ; (find_sync makes new ones)
    call unmark
    ld a,(t2+1)
    call unmark
    ld a,(t3+1)
    call unmark
    ENDIF
    ld hl,STAGE
    exx
    ld bc,261
    exx
    IF @P4_REPAIR
    push ix                     ; find_sync uses IX and IY
    call find_sync
    pop ix
    ELSE
    call find_sync
    ENDIF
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
    ld hl,0                     ; before the first chunk, wait for ever
    ld (RESTARTS),hl
    jr .next
.budget:
    ld a,(RESTARTS+1)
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
    ld hl,0
    ld (RESTARTS),hl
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
    IF @P4_REPAIR
    call mend_first
    jp z,verify
    ENDIF
    call tell
    jp .next
    ELSE
    jp verify
    ENDIF

.got:
    ld ix,0
    ld hl,0
    ld (RESTARTS),hl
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
    jp nz,.crc_bad
    inc hl
    ld a,(hl)
    cp e
    jp nz,.crc_bad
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
    IF @P4_REPAIR
    call mend_first
    jp z,verify
    ENDIF
    call tell
    jp .next
    ELSE
    ld a,(STAGE+1)
    ld hl,last_idx
    cp (hl)
    jp nz,.next
    jp verify
    ENDIF

.crc_bad:
    IF @P4_REPAIR
    call remember
    ld a,1                      ; this block is playing: quiet now means its end
    ld (chunks_seen),a
    ENDIF
    jp .next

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
    IF @P4_REPAIR
    call repair_all
    ENDIF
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

    IF @P4_REPAIR
; ---------------------------------------------------------------------------
; Repair. A misread symbol keeps its place (every symbol is one period), so a
; chunk whose CRC fails may be mended by trying its least certain symbols,
; those read within 1.5 counts of a threshold, at the value across it. While
; a chunk is read, SYMS gets a code from NEARP for every symbol (SYMS+1+j for
; symbol j): 0, or bit 0 set with bit 6 (the other value is the one above)
; and bit 7 (1.5 counts away rather than 0.5).
;
; A record in RECS: index, the CRC read (high, low), n (bit 7: tried since),
; then P4_REPAIR_NOTES notes of 2 bytes, the symbol number (11 bits) with the
; code's bits 6 and 7 on top, and last the change to the CRC that would mend
; the chunk (high, low): the CRC read xor the CRC of what was read, with the
; padding of the last chunk taken as zero.
; ---------------------------------------------------------------------------

; A chunk with a good header and a bad CRC, index C, is in STAGE, DE the CRC
; of what was read: remember its noted symbols and both CRCs, and keep its
; bytes where they belong. About 21,000 T, within the pilot that follows.
; Changes everything but IX.
remember:
    ld (rp_want),de
    ld h,HIGH OKT
    ld l,c
    ld a,(hl)
    or a
    ret nz                      ; held already
    ld hl,RECS                  ; its record from an earlier pass, if any
    ld de,P4_REPAIR_REC
    ld a,(nrecs)
    or a
    jr z,.new
    ld b,a
.find:
    ld a,(hl)
    cp c
    jr z,.this
    add hl,de
    djnz .find
.new:                           ; HL: just past the records in use
    ld a,(nrecs)
    cp P4_REPAIR_SLOTS
    jr c,.append
    ld hl,RECS                  ; all in use: take one whose chunk is held now
    ld b,P4_REPAIR_SLOTS
.reuse:
    ld a,(hl)
    push hl
    ld h,HIGH OKT
    ld l,a
    ld a,(hl)
    pop hl
    or a
    jr nz,.this
    add hl,de
    djnz .reuse
    ret                         ; no room
.append:
    inc a
    ld (nrecs),a
.this:
    ld (hl),c
    inc hl
    ld a,(STAGE+259)
    ld (hl),a
    inc hl
    ld a,(STAGE+260)
    ld (hl),a
    inc hl
    ld (rp_rec),hl              ; where n goes
    xor a
    ld (hl),a
    inc hl
    ex de,hl                    ; DE: the next note
    push bc                     ; C: the index
    ld hl,SYMS                  ; 131 blocks of 8 codes, most of them all
    ld c,5                      ; zero: 4 pages of 32 blocks and 3 more
    ld b,32
.block:
    xor a
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)
    inc l
    or (hl)                     ; (the flag must come from OR, not INC L)
    jr nz,.look
    inc l
.next_block:
    djnz .block
    inc h
    ld b,32
    dec c
    jr z,.scanned
    ld a,c
    dec a
    jr nz,.block
    ld b,3                      ; the last page: 3 blocks (to SYMS+1047)
    jr .block
.scanned:
    pop bc
    ld hl,(rp_rec)              ; the change that would mend it
    ld de,1+2*P4_REPAIR_NOTES
    add hl,de
    ld (rp_addr),hl
    ld a,(STAGE+259)
    ld de,(rp_want)
    xor d
    ld (hl),a
    inc hl
    ld a,(STAGE+260)
    xor e
    ld (hl),a
    ld a,(nchunks)              ; the last data chunk, if short: its padding
    dec a                       ; is zero, so any of it read otherwise
    cp c                        ; changes the CRC as well
    jr nz,.copy
    ld a,(last_len+1)
    or a
    jr nz,.copy
    push bc
    ld a,(last_len)
    ld e,a
    ld d,0
    ld hl,STAGE+3
    add hl,de                   ; HL: the first padding byte
    neg
    ld b,a                      ; B: padding bytes left, this one included
.pad:
    ld a,(hl)
    or a
    jr z,.pad_ok
    push bc
    push hl
    dec b                       ; bytes after this one
    call crc_delta
    ld hl,(rp_addr)
    ld a,(hl)
    xor d
    ld (hl),a
    inc hl
    ld a,(hl)
    xor e
    ld (hl),a
    pop hl
    pop bc
.pad_ok:
    inc hl
    djnz .pad
    pop bc
.copy:
    ld a,c                      ; keep the bytes where the chunk belongs
    call chunk_at
    ex de,hl
    ld hl,STAGE+3
    ldir
    ret
.look:                          ; one of these 8 is a note
    push bc
    ld a,l
    sub 7
    ld l,a
    ld b,8
.code:
    ld a,(hl)
    or a
    jr z,.skip
    push hl
    push af
    ld a,(rp_rec)               ; n < P4_REPAIR_NOTES?
    ld l,a
    ld a,(rp_rec+1)
    ld h,a
    ld a,(hl)
    cp P4_REPAIR_NOTES
    jr nc,.full
    inc (hl)
    pop af
    pop hl
    push hl
    push af
    push bc
    ld bc,-(SYMS+1)             ; symbol number: offset - 1
    add hl,bc
    pop bc
    ld a,h
    cp HIGH 1044                ; past the last symbol: not a note
    jr c,.in
    jr nz,.out
    ld a,l
    cp LOW 1044
    jr nc,.out
.in:
    ld a,l
    ld (de),a
    inc de
    pop af
    and $c0
    or h
    ld (de),a
    inc de
    pop hl
    jr .skip
.out:
    ld a,(rp_rec)               ; take the count back
    ld l,a
    ld a,(rp_rec+1)
    ld h,a
    dec (hl)
.full:
    pop af
    pop hl
.skip:
    inc l
    djnz .code
    pop bc
    jp .next_block

; H: HIGH NEARP, A: a threshold T. Clear the marks at T-2 .. T+1.
unmark:
    add a,a
    sub 4
    ld l,a
    xor a
    ld (hl),a
    inc l
    inc l
    ld (hl),a
    inc l
    inc l
    ld (hl),a
    inc l
    inc l
    ld (hl),a
    ret

; Try to mend each remembered chunk that is still missing, that parity cannot
; rebuild, and that has not been tried since it was remembered. Keeps IX.
repair_all:
    ld a,(nrecs)
    or a
    ret z
    push ix
    ld hl,RECS
    ld b,a
.each:
    push bc
    push hl
    call repair_one
    pop hl
    ld de,P4_REPAIR_REC
    add hl,de
    pop bc
    djnz .each
    pop ix
    ret

; HL: a record. The CRC is linear: flipping bits of one byte changes it by an
; amount that depends only on those bits and on how far the byte is from the
; end. The change that would mend the chunk was kept when it was remembered,
; each candidate's change takes about 1,000 T (JTAB jumps 16 bytes at a time),
; and every try is a compare. About 25,000 T for 16 candidates.
repair_one:
    ld (rp_rec),hl
    inc hl
    inc hl
    inc hl
    bit 7,(hl)
    ret nz                      ; tried already since it was remembered
    ld hl,(rp_rec)
    ld c,(hl)
    ld h,HIGH OKT
    ld l,c
    ld a,(hl)
    or a
    ret nz                      ; held now
    call needed
    ret z
    ld a,c                      ; where its bytes are, and how many
    call chunk_at
    ld (rp_home),hl
    ld (rp_len),bc
    ld hl,(rp_rec)              ; the change the flips must make
    ld de,4+2*P4_REPAIR_NOTES
    add hl,de
    ld d,(hl)
    inc hl
    ld e,(hl)
    ld (rp_want),de
    ld a,d
    or e
    jp z,.right                 ; none: only the padding was misread
    call candidates
    ld a,(rp_n)
    or a
    jr z,.give_up
    ld a,P4_REPAIR_TRIES
    ld (rp_tries),a
    ld ix,rp_cand               ; one symbol at a time
    ld a,(rp_n)
    ld b,a
.single:
    ld a,(rp_want+1)
    cp (ix+3)
    jr nz,.s_no
    ld a,(rp_want)
    cp (ix+4)
    jr z,.one
.s_no:
    ld hl,rp_tries
    dec (hl)
    jr z,.give_up
    ld de,8
    add ix,de
    djnz .single
    ld a,(rp_n)                 ; then two: IX the first, IY the second
    dec a
    jr z,.give_up
    ld c,a
    ld ix,rp_cand
.first:
    push ix
    pop iy
    ld b,c
.second:
    ld de,8
    add iy,de
    ld a,(ix+3)
    xor (iy+3)
    ld hl,rp_want+1
    cp (hl)
    jr nz,.p_no
    ld a,(ix+4)
    xor (iy+4)
    ld hl,rp_want
    cp (hl)
    jr z,.two
.p_no:
    ld hl,rp_tries
    dec (hl)
    jr z,.give_up
    djnz .second
    ld de,8
    add ix,de
    dec c
    jr nz,.first
.give_up:
    ld hl,(rp_rec)
    inc hl
    inc hl
    inc hl
    set 7,(hl)                  ; tried: not again until heard again
    ret
.two:
    push ix
    push iy
    pop ix
    call flip
    pop ix
.one:
    call flip
.right:
    ld hl,(rp_rec)
    ld a,(hl)                   ; the index
    ld h,HIGH OKT
    ld l,a
    ld (hl),1
    ld hl,got
    inc (hl)
    ld hl,repaired
    inc (hl)
    ret

; IX: a candidate. Flip its symbol where it is.
flip:
    ld l,(ix+0)
    ld h,(ix+1)
    ld a,(hl)
    xor (ix+2)
    ld (hl),a
    ret

; C: a missing chunk. NZ: parity cannot do without it.
needed:
    ld a,(group)
    or a
    jr nz,.grouped
    inc a                       ; NZ: no parity on this tape
    ret
.grouped:
    ld e,a
    ld a,c
    and $7f
    bit 7,c
    jr nz,.gnum                 ; a parity chunk: A is its group
    ld b,-1
.div:
    inc b
    sub e
    jr nc,.div
    ld a,b
.gnum:
    ld d,a                      ; D: the group
    add a,$80
    ld h,HIGH OKT
    ld l,a
    ld a,(hl)
    ld (rp_p),a
    ld a,d                      ; its first data chunk: D * group
    ld b,a
    xor a
    inc b
    jr .mul_go
.mul:
    add a,e
.mul_go:
    djnz .mul
    ld l,a                      ; L: first, E: size, count those missing
    ld h,HIGH OKT
    ld b,0
.count:
    ld a,(nchunks)
    cp l
    jr z,.counted
    ld a,(hl)
    or a
    jr nz,.held
    inc b
.held:
    inc l
    dec e
    jr nz,.count
.counted:
    ld a,b
    ld (rp_m),a
    bit 7,c
    jr nz,.parity
    dec a                       ; data: needed unless it is the only one
    jr nz,.yes                  ; missing and parity is held
    ld a,(rp_p)
    or a
    jr z,.yes
    xor a
    ret
.parity:
    or a                        ; parity: needed if data is missing
    ret
.yes:
    or 1
    ret

; From the record's notes, the candidates, the nearest (0.5 counts) first.
; Each takes 8 bytes in rp_cand: where its byte is now, the xor that turns
; the symbol into the value across its threshold, and the change that makes
; to the CRC (high, low). Notes in the header or the padding are left out:
; the header passed its checks, and the padding is zero.
candidates:
    xor a
    ld (rp_n),a
    ld c,$00                    ; this pass: 0.5 counts away
    call .pass
    ld c,$80                    ; then 1.5
.pass:
    ld hl,(rp_rec)
    inc hl
    inc hl
    inc hl
    ld a,(hl)
    and $7f                     ; n
    ret z
    ld b,a
    inc hl
.note:
    push bc
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ld a,d
    and $80
    cp c
    jp nz,.next                 ; not this pass
    ld a,d
    ld (rp_j),a                 ; keep the flags
    and 7
    ld d,a                      ; DE: the symbol number
    ld a,e
    and 3
    xor 3
    ld (rp_sh),a                ; 2-bit places above the bottom (3 for bits 7-6)
    srl d
    rr e
    srl d
    rr e
    ld (rp_f),de                ; the frame offset
    call frame_byte             ; HL: where that byte is now; NC: leave it out
    jp nc,.next
    ld (rp_addr),hl
    ld a,(rp_sh)
    ld b,a
    ld a,(hl)
    inc b
    jr .down_go
.down:
    rrca
    rrca
.down_go:
    djnz .down
    and 3
    ld d,a                      ; D: the symbol as read
    ld a,(rp_j)
    bit 6,a
    ld a,d
    jr nz,.above
    or a
    jp z,.next                  ; nothing below 0
    dec a
    jr .other
.above:
    cp 3
    jp z,.next                  ; nothing above 3
    inc a
.other:
    xor d                       ; the bits that change
    ld d,a
    ld a,(rp_sh)
    ld b,a
    ld a,d
    inc b
    jr .up_go
.up:
    rlca
    rlca
.up_go:
    djnz .up
    ld (rp_x),a                 ; the xor, in place
    ld a,(rp_n)
    cp P4_REPAIR_NOTES
    jp nc,.next
    inc a
    ld (rp_n),a
    dec a
    add a,a
    add a,a
    add a,a
    ld e,a
    ld d,0
    ld hl,rp_cand
    add hl,de
    push hl                     ; the entry
    ld hl,258                   ; message bytes after this one: 258 - offset
    ld de,(rp_f)                ; (the CRC covers id, index and the body;
    or a                        ; offset 2, the complement, is not in it)
    sbc hl,de
    jr c,.in_crc
    ld b,l
    ld a,(rp_x)
    call crc_delta
    jr .store
.in_crc:                        ; a symbol of the CRC itself: offset 259 is
    ld a,(rp_x)                 ; its high byte, 260 its low byte
    ld d,a
    ld e,0
    ld a,(rp_f)
    cp LOW 259
    jr z,.store
    ld e,d
    ld d,0
.store:
    pop hl
    ld bc,(rp_addr)
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
    ld a,(rp_x)
    ld (hl),a
    inc hl
    ld (hl),d
    inc hl
    ld (hl),e
.next:
    pop hl
    pop bc
    dec b
    jp nz,.note
    ret

; DE: the change to the CRC from xoring A into a message byte with B bytes
; after it: the CRC, from zero, of that byte and B zero bytes. Single steps for
; B mod 16, then jumps of 16 through JTAB: at most about 1,800 T.
crc_delta:
    ld l,a
    ld h,HIGH CRCT
    ld d,(hl)
    inc h
    ld e,(hl)
    ld a,b
    and 15
    jr z,.jumps
    push bc
    ld b,a
    call zero_steps
    pop bc
.jumps:
    ld a,b
    rrca
    rrca
    rrca
    rrca
    and 15
    ret z
    ld b,a
.jump:
    ld l,d
    ld h,HIGH JTAB
    ld a,(hl)
    inc h
    ld c,(hl)
    ld l,e
    inc h
    xor (hl)
    ld d,a
    inc h
    ld a,c
    xor (hl)
    ld e,a
    djnz .jump
    ret

; DE: a CRC state, B (1-255) zero bytes on.
zero_steps:
    ld h,HIGH CRCT
.step:
    ld l,d
    ld a,(hl)
    xor e
    ld d,a
    inc h
    ld e,(hl)
    dec h
    djnz .step
    ret

; JTAB: a CRC state 16 zero bytes on, as A[high byte] xor B[low byte]: pages
; 0, 1 hold A's high and low bytes, pages 2, 3 B's. The state moves linearly,
; so each table is the xor of 8 basis states. About 32,000 T, once a load.
build_jumps:
    ld h,HIGH JTAB
    ld de,$0100
    call .table
    ld h,HIGH JTAB+2
    ld de,$0001
.table:
    ld a,h
    ld (bj_page),a
    xor a
    ld l,a
    ld (hl),a
    inc h
    ld (hl),a
    inc a
    ld (bj_n),a                 ; 2^bit: entries done so far
.bit:
    push de                     ; this bit's state
    ld b,16
    call zero_steps
    ld a,(bj_page)
    ld h,a
    ld a,(bj_n)
    ld c,a
    ld l,0
.fill:                          ; entry 2^bit + i = entry i xor the basis
    ld a,(hl)
    xor d
    ld b,a
    ld a,l
    add a,c
    ld l,a
    ld (hl),b
    sub c
    ld l,a
    inc h
    ld a,(hl)
    xor e
    ld b,a
    ld a,l
    add a,c
    ld l,a
    ld (hl),b
    sub c
    ld l,a
    dec h
    inc l
    ld a,l
    cp c
    jr nz,.fill
    pop de
    sla e                       ; the next bit
    rl d
    ld a,(bj_n)
    add a,a
    ld (bj_n),a
    jr nz,.bit
    ret

; DE: a frame offset. C and HL: where that byte is now (at home, or the CRC in
; the record); NC: the header, the padding or past the frame.
frame_byte:
    ld hl,-3
    add hl,de
    ret nc                      ; the header
    ld a,h
    or a
    jr nz,.crc                  ; 256 or more: the CRC
    ld a,(rp_len+1)
    or a
    jr nz,.home                 ; 256 bytes at home: all of the body
    ld a,(rp_len)
    cp l
    jr z,.out                   ; at or past the length: the padding
    jr c,.out
.home:
    ld de,(rp_home)
    add hl,de
    scf
    ret
.crc:
    ld a,l
    cp 2
    ret nc                      ; past the frame
    ld de,(rp_rec)
    inc de
    add a,e
    ld l,a
    ld a,d
    adc a,0
    ld h,a
    scf
    ret
.out:
    or a
    ret

    IF @P4_GUIDED
; Guided: before asking for a rewind, mend what can be mended (the tape is
; about to be stopped anyway). Z: the block is whole now.
mend_first:
    ld a,(hint)
    cp 2
    jr z,.no                    ; keep playing: nothing is lost yet
    call untried
    jr z,.no
    call repair_all
    jp evaluate
.no:
    or 1
    ret

; NZ: a remembered chunk is still missing and has not been tried.
untried:
    ld a,(nrecs)
    or a
    ret z
    ld b,a
    ld hl,RECS
.rec:
    ld c,(hl)
    push hl
    inc hl
    inc hl
    inc hl
    bit 7,(hl)
    jr nz,.done
    ld h,HIGH OKT
    ld l,c
    ld a,(hl)
    or a
    jr z,.found
.done:
    pop hl
    ld de,P4_REPAIR_REC
    add hl,de
    djnz .rec
    xor a
    ret
.found:
    pop hl
    inc a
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
    IF @P4_REPAIR
repaired:   db 0                ; chunks mended from their least certain symbols
    ENDIF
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
    IF @P4_REPAIR
nrecs:      db 0                ; bad chunks remembered in RECS
rp_rec:     dw 0                ; the record being tried
rp_len:     dw 0                ; its bytes at home
rp_home:    dw 0                ; and where they are
rp_n:       db 0                ; candidates
rp_tries:   db 0                ; CRC checks left
rp_j:       db 0                ; a note's flags
rp_sh:      db 0                ; its 2-bit places above the bottom of its byte
rp_f:       dw 0                ; its frame offset
rp_addr:    dw 0                ; where its byte is
rp_x:       db 0                ; the xor that flips it
rp_want:    dw 0                ; the change to the CRC that would mend the chunk
bj_page:    db 0
bj_n:       db 0
rp_m:       db 0                ; missing data chunks in the group
rp_p:       db 0                ; its parity chunk is held
rp_cand:    ds 8*P4_REPAIR_NOTES ; the candidates
    ENDIF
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
