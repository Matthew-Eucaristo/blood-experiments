// Same-algorithm port of blood-chess. Bulk-counts perft leaves at depth 1.
use std::env;
use std::io::{self, BufRead, Write};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Instant;

const WHITE: u8 = 0;
const BLACK: u8 = 1;
const PAWN: u8 = 0;
const KNIGHT: u8 = 1;
const BISHOP: u8 = 2;
const ROOK: u8 = 3;
const QUEEN: u8 = 4;
const KING: u8 = 5;
const EMPTY: u8 = 0;
const EP_NONE: u8 = 64;
const WK_CASTLE: u8 = 1;
const WQ_CASTLE: u8 = 2;
const BK_CASTLE: u8 = 4;
const BQ_CASTLE: u8 = 8;
const KIND_QUIET: u16 = 0;
const KIND_CAPTURE: u16 = 1;
const KIND_DOUBLE: u16 = 2;
const KIND_EP: u16 = 3;
const KIND_CASTLE: u16 = 4;
const KIND_N: u16 = 5;
const KIND_B: u16 = 6;
const KIND_R: u16 = 7;
const KIND_Q: u16 = 8;
const KIND_NC: u16 = 9;
const KIND_BC: u16 = 10;
const KIND_RC: u16 = 11;
const KIND_QC: u16 = 12;
const ROOK_MAGIC: [u64; 64] = [
    0x0080008040002010,
    0x0180200140008032,
    0x0880100220008881,
    0x0480040801100080,
    0x0480040102800800,
    0x5200010402001008,
    0x9280010012000080,
    0x08800140ba800100,
    0x0074800026804000,
    0x2048401000402000,
    0x0002801000802001,
    0x00020010200c4200,
    0x0009001100080005,
    0x0200800400800200,
    0x4004009002214408,
    0x400100004e228300,
    0x1100228000400380,
    0x007001c000200240,
    0x0020048020100480,
    0x0008210010000900,
    0x4008008004008008,
    0x1082008004000280,
    0x4224040001484210,
    0x0004020000412084,
    0x0040400080208004,
    0x0440200880400081,
    0x1081001100402000,
    0x8901000900100020,
    0x0988001100090500,
    0x2022000200040810,
    0x0804280400025081,
    0x0160050200044094,
    0x1000400082800024,
    0x6020201000c00040,
    0x0810002400200800,
    0x4100250009001000,
    0x0818000880800402,
    0x0900800200800400,
    0x000a100224008801,
    0x8900040846000081,
    0x0480008140018028,
    0x0840004100810022,
    0x00c0200011010040,
    0x23d0000800828010,
    0x50020020100a0004,
    0x1440401004080120,
    0x0021000200010004,
    0x4011035902820014,
    0x2010800040002080,
    0x0004211048820200,
    0x0200801000200880,
    0x8281782500100100,
    0x0402002010048a00,
    0x4422020080040080,
    0x0a000802a1100400,
    0x10f000804c090a00,
    0x00428200410015a2,
    0x2000241201024082,
    0x0802a0100a014082,
    0x1000100020080501,
    0x010b001048000403,
    0x000200283023040a,
    0x0100215000880204,
    0x40080402854110a2,
];

const BISHOP_MAGIC: [u64; 64] = [
    0x4010c20220420202,
    0x020d210a04150101,
    0x0441110921021202,
    0x0204040086080222,
    0x0446161000819a00,
    0x0401046004006000,
    0x0801010120200020,
    0x8400802908201408,
    0x10000a6004040040,
    0x4000108400808208,
    0x0000448404004208,
    0x040008c200300000,
    0x0420811040200010,
    0xc08028282410020c,
    0x0000008410021000,
    0x240c8d0241308800,
    0x4020001044012801,
    0x4044140810040451,
    0x0808004400440008,
    0x4080800802004100,
    0x0102100401040280,
    0x0400408e02422020,
    0x4000881108011040,
    0x01008222004d4800,
    0x1818200004609284,
    0x1004040021010400,
    0xa403480004080a30,
    0x000100418c040002,
    0x8400840008802008,
    0xb0010e0063080100,
    0x080208801c00b820,
    0x000a002800440220,
    0x2010048408101020,
    0x0008111101082200,
    0x1000403001020400,
    0x0000042008240100,
    0x2440004100401100,
    0x2004a40100019000,
    0x02024a4c00044404,
    0x0001040080102225,
    0x0014108405081020,
    0x80120110020988c0,
    0x0801016901003000,
    0x0000004200800800,
    0x0000012012000100,
    0x0044009002102500,
    0x0010040120500400,
    0x0202008106021108,
    0x0886009088090002,
    0x0000421090090001,
    0x0008210241300000,
    0x0103800084042228,
    0x4000022830a4104a,
    0x0080401022908008,
    0x0040024202020540,
    0x0028029812082040,
    0x0008450041104050,
    0x0008342101101000,
    0x080420042c020803,
    0xa0000040520a0200,
    0x18001004306a0220,
    0xc000000810108080,
    0x420020041020c900,
    0x0004045004002080,
];

const A_FILE: u64 = 0x0101010101010101;
const H_FILE: u64 = 0x8080808080808080;
const RANK_2: u64 = 0x000000000000FF00;
const RANK_3: u64 = 0x0000000000FF0000;
const RANK_6: u64 = 0x0000FF0000000000;
const RANK_7: u64 = 0x00FF000000000000;
const MATE: i32 = 30000;
const MATE_IN_MAX: i32 = 29000;
const DRAW: i32 = 0;
const TT_EXACT: u8 = 1;
const TT_LOWER: u8 = 2;
const TT_UPPER: u8 = 3;
const START_FEN: &str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const PIECE_VAL: [i32; 6] = [100, 320, 330, 500, 900, 0];
const PIECE_VAL_EG: [i32; 6] = [120, 300, 310, 520, 950, 0];

include!("pst.rs");

const CASTLE_MASK: [u8; 64] = [
    0xFD, 0xFF, 0xFF, 0xFF, 0xFC, 0xFF, 0xFF, 0xFE, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xF7, 0xFF, 0xFF, 0xFF, 0xF3, 0xFF, 0xFF, 0xFB,
];

#[inline]
fn other(c: u8) -> u8 {
    c ^ 1
}
#[inline]
fn piece_of(c: u8, pt: u8) -> u8 {
    c * 6 + pt + 1
}
#[inline]
fn piece_color(p: u8) -> u8 {
    if p == EMPTY || p <= 6 {
        WHITE
    } else {
        BLACK
    }
}
#[inline]
fn piece_type(p: u8) -> u8 {
    if p == EMPTY {
        PAWN
    } else {
        (p - 1) % 6
    }
}
#[inline]
fn bb_index(c: u8, pt: u8) -> usize {
    (c * 6 + pt) as usize
}
#[inline]
fn sq_bb(sq: u64) -> u64 {
    1u64 << sq
}
#[inline]
fn sq_file(sq: u64) -> u64 {
    sq & 7
}
#[inline]
fn sq_rank(sq: u64) -> u64 {
    sq >> 3
}
#[inline]
fn popc(b: u64) -> i32 {
    b.count_ones() as i32
}
#[inline]
fn pop_lsb(b: &mut u64) -> u64 {
    let s = b.trailing_zeros() as u64;
    *b &= *b - 1;
    s
}
#[inline]
fn pack_move(from: u64, to: u64, kind: u16) -> u16 {
    from as u16 | ((to as u16) << 6) | (kind << 12)
}
#[inline]
fn move_from(m: u16) -> u64 {
    (m & 63) as u64
}
#[inline]
fn move_to(m: u16) -> u64 {
    ((m >> 6) & 63) as u64
}
#[inline]
fn move_kind(m: u16) -> u16 {
    m >> 12
}
#[inline(always)]
fn kind_is_promo(k: u16) -> bool {
    k >= KIND_N
}
#[inline(always)]
fn kind_is_capture(k: u16) -> bool {
    k == KIND_CAPTURE || k == KIND_EP || k == KIND_NC || k == KIND_BC || k == KIND_RC || k == KIND_QC
}
#[inline]
fn promo_type(k: u16) -> u8 {
    if k == KIND_N || k == KIND_NC {
        KNIGHT
    } else if k == KIND_B || k == KIND_BC {
        BISHOP
    } else if k == KIND_R || k == KIND_RC {
        ROOK
    } else {
        QUEEN
    }
}

#[derive(Clone)]
struct MoveList {
    m: [u16; 256],
    n: u64,
}
impl MoveList {
    fn new() -> Self {
        Self { m: [0; 256], n: 0 }
    }
    fn push(&mut self, mv: u16) {
        if self.n < 256 {
            self.m[self.n as usize] = mv;
            self.n += 1;
        }
    }
}

#[derive(Clone, Copy)]
struct Undo {
    captured: u8,
    castle: u8,
    ep: u8,
    halfmove: u8,
    hash: u64,
}

#[derive(Clone, Copy)]
struct Board {
    bb: [u64; 12],
    occ: [u64; 2],
    all: u64,
    mailbox: [u8; 64],
    king: [u8; 2],
    side: u8,
    castle: u8,
    ep: u8,
    halfmove: u8,
    fullmove: u16,
    hash: u64,
}
impl Board {
    fn empty() -> Self {
        Self {
            bb: [0; 12],
            occ: [0; 2],
            all: 0,
            mailbox: [0; 64],
            king: [0; 2],
            side: WHITE,
            castle: 0,
            ep: EP_NONE,
            halfmove: 0,
            fullmove: 1,
            hash: 0,
        }
    }
}

struct Rng64 {
    s: u64,
}
impl Rng64 {
    fn new(seed: u64) -> Self {
        Self {
            s: if seed == 0 { 0x9E3779B97F4A7C15 } else { seed },
        }
    }
    fn next(&mut self) -> u64 {
        self.s = self.s.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = self.s;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^ (z >> 31)
    }
    fn sparse(&mut self) -> u64 {
        self.next() & self.next() & self.next()
    }
}

fn shift_by(mut bb: u64, dfile: i64, drank: i64) -> u64 {
    let mut out = 0u64;
    while bb != 0 {
        let sq = pop_lsb(&mut bb);
        let f = sq_file(sq) as i64 + dfile;
        let r = sq_rank(sq) as i64 + drank;
        if (0..=7).contains(&f) && (0..=7).contains(&r) {
            out |= sq_bb((r * 8 + f) as u64);
        }
    }
    out
}
fn knight_from(sq: u64) -> u64 {
    let b = sq_bb(sq);
    shift_by(b, 1, 2)
        | shift_by(b, 1, -2)
        | shift_by(b, -1, 2)
        | shift_by(b, -1, -2)
        | shift_by(b, 2, 1)
        | shift_by(b, 2, -1)
        | shift_by(b, -2, 1)
        | shift_by(b, -2, -1)
}
fn king_from(sq: u64) -> u64 {
    let b = sq_bb(sq);
    shift_by(b, 1, 0)
        | shift_by(b, -1, 0)
        | shift_by(b, 0, 1)
        | shift_by(b, 0, -1)
        | shift_by(b, 1, 1)
        | shift_by(b, 1, -1)
        | shift_by(b, -1, 1)
        | shift_by(b, -1, -1)
}
fn pawn_from(sq: u64, color: u8) -> u64 {
    let b = sq_bb(sq);
    if color == WHITE {
        shift_by(b, -1, 1) | shift_by(b, 1, 1)
    } else {
        shift_by(b, -1, -1) | shift_by(b, 1, -1)
    }
}
fn ray_mask(sq: u64, dfile: i64, drank: i64) -> u64 {
    let mut mask = 0u64;
    let mut f = sq_file(sq) as i64 + dfile;
    let mut r = sq_rank(sq) as i64 + drank;
    while (0..=7).contains(&f) && (0..=7).contains(&r) {
        let nf = f + dfile;
        let nr = r + drank;
        if !(0..=7).contains(&nf) || !(0..=7).contains(&nr) {
            break;
        }
        mask |= sq_bb((r * 8 + f) as u64);
        f = nf;
        r = nr;
    }
    mask
}
fn slider_attacks_slow(sq: u64, occ: u64, bishop: bool) -> u64 {
    let mut att = 0u64;
    let dirs: [i64; 8] = if bishop {
        [1, 1, 1, -1, -1, 1, -1, -1]
    } else {
        [1, 0, -1, 0, 0, 1, 0, -1]
    };
    for i in 0..4 {
        let df = dirs[i * 2];
        let dr = dirs[i * 2 + 1];
        let mut f = sq_file(sq) as i64 + df;
        let mut r = sq_rank(sq) as i64 + dr;
        while (0..=7).contains(&f) && (0..=7).contains(&r) {
            let s = (r * 8 + f) as u64;
            att |= sq_bb(s);
            if occ & sq_bb(s) != 0 {
                break;
            }
            f += df;
            r += dr;
        }
    }
    att
}
fn nth_subset(mut mask: u64, n: u64) -> u64 {
    let mut occ = 0u64;
    let mut i = 0u64;
    while mask != 0 {
        let sq = pop_lsb(&mut mask);
        if n & (1u64 << i) != 0 {
            occ |= sq_bb(sq);
        }
        i += 1;
    }
    occ
}
#[inline]
fn magic_index(occ: u64, magic: u64, shift: u8) -> u64 {
    occ.wrapping_mul(magic) >> shift
}

#[allow(dead_code)]
fn find_magic(rng: &mut Rng64, sq: u64, mask: u64, bishop: bool) -> u64 {
    let bits = popc(mask) as u32;
    let n = 1u64 << bits;
    let mut occs = vec![0u64; n as usize];
    let mut atts = vec![0u64; n as usize];
    let mut used = vec![0u64; n as usize];
    let mut used_stamp = vec![0u64; n as usize];
    for i in 0..n {
        occs[i as usize] = nth_subset(mask, i);
        atts[i as usize] = slider_attacks_slow(sq, occs[i as usize], bishop);
    }
    let mut stamp = 1u64;
    loop {
        let magic = rng.sparse();
        if popc((mask.wrapping_mul(magic)) >> 56) < 6 {
            continue;
        }
        let mut ok = true;
        for j in 0..n {
            let idx = magic_index(occs[j as usize], magic, (64 - bits) as u8) as usize;
            if used_stamp[idx] != stamp {
                used[idx] = atts[j as usize];
                used_stamp[idx] = stamp;
            } else if used[idx] != atts[j as usize] {
                ok = false;
                break;
            }
        }
        stamp = stamp.wrapping_add(1);
        if stamp == 0 {
            stamp = 1;
            used_stamp.fill(0);
        }
        if ok {
            return magic;
        }
    }
}

struct Tables {
    knight: [u64; 64],
    king: [u64; 64],
    pawn: [u64; 128],
    rook_mask: [u64; 64],
    bishop_mask: [u64; 64],
    rook_magic: [u64; 64],
    bishop_magic: [u64; 64],
    rook_shift: [u8; 64],
    bishop_shift: [u8; 64],
    rook_off: [u32; 64],
    bishop_off: [u32; 64],
    rook_att: Vec<u64>,
    bishop_att: Vec<u64>,
    passed: [u64; 128],
    adj_file: [u64; 8],
    zob_piece: [u64; 768],
    zob_castle: [u64; 16],
    zob_ep: [u64; 8],
    zob_side: u64,
}

fn passed_mask_of(sq: u64, color: u8) -> u64 {
    let file = sq_file(sq);
    let mut mask = A_FILE << file;
    if file > 0 {
        mask |= A_FILE << (file - 1);
    }
    if file < 7 {
        mask |= A_FILE << (file + 1);
    }
    let mut ahead = 0u64;
    if color == WHITE {
        let mut i = sq_rank(sq) + 1;
        while i < 8 {
            ahead |= 0xFFu64 << (i * 8);
            i += 1;
        }
    } else {
        let mut i = 0u64;
        while i < sq_rank(sq) {
            ahead |= 0xFFu64 << (i * 8);
            i += 1;
        }
    }
    mask & ahead
}

fn make_tables() -> Tables {
    let mut t = Tables {
        knight: [0; 64],
        king: [0; 64],
        pawn: [0; 128],
        rook_mask: [0; 64],
        bishop_mask: [0; 64],
        rook_magic: [0; 64],
        bishop_magic: [0; 64],
        rook_shift: [0; 64],
        bishop_shift: [0; 64],
        rook_off: [0; 64],
        bishop_off: [0; 64],
        rook_att: Vec::new(),
        bishop_att: Vec::new(),
        passed: [0; 128],
        adj_file: [0; 8],
        zob_piece: [0; 768],
        zob_castle: [0; 16],
        zob_ep: [0; 8],
        zob_side: 0,
    };
    for sq in 0..64u64 {
        t.knight[sq as usize] = knight_from(sq);
        t.king[sq as usize] = king_from(sq);
        t.pawn[sq as usize] = pawn_from(sq, WHITE);
        t.pawn[64 + sq as usize] = pawn_from(sq, BLACK);
        t.rook_mask[sq as usize] =
            ray_mask(sq, 1, 0) | ray_mask(sq, -1, 0) | ray_mask(sq, 0, 1) | ray_mask(sq, 0, -1);
        t.bishop_mask[sq as usize] =
            ray_mask(sq, 1, 1) | ray_mask(sq, 1, -1) | ray_mask(sq, -1, 1) | ray_mask(sq, -1, -1);
        t.passed[sq as usize] = passed_mask_of(sq, WHITE);
        t.passed[64 + sq as usize] = passed_mask_of(sq, BLACK);
    }
    for f in 0..8u64 {
        let mut adj = 0u64;
        if f > 0 {
            adj |= A_FILE << (f - 1);
        }
        if f < 7 {
            adj |= A_FILE << (f + 1);
        }
        t.adj_file[f as usize] = adj;
    }
    let mut rng = Rng64::new(0xC0FFEE_F00D_BEEF);
    for sq in 0..64u64 {
        let rm = t.rook_mask[sq as usize];
        let rbits = popc(rm) as u32;
        t.rook_shift[sq as usize] = (64 - rbits) as u8;
        t.rook_magic[sq as usize] = ROOK_MAGIC[sq as usize];
        t.rook_off[sq as usize] = t.rook_att.len() as u32;
        let rn = 1u64 << rbits;
        t.rook_att.resize(t.rook_att.len() + rn as usize, 0);
        for k in 0..rn {
            let occ = nth_subset(rm, k);
            let idx = t.rook_off[sq as usize] as u64
                + magic_index(occ, t.rook_magic[sq as usize], t.rook_shift[sq as usize]);
            t.rook_att[idx as usize] = slider_attacks_slow(sq, occ, false);
        }
        let bm = t.bishop_mask[sq as usize];
        let bbits = popc(bm) as u32;
        t.bishop_shift[sq as usize] = (64 - bbits) as u8;
        t.bishop_magic[sq as usize] = BISHOP_MAGIC[sq as usize];
        t.bishop_off[sq as usize] = t.bishop_att.len() as u32;
        let bn = 1u64 << bbits;
        t.bishop_att.resize(t.bishop_att.len() + bn as usize, 0);
        for k in 0..bn {
            let occ = nth_subset(bm, k);
            let idx = t.bishop_off[sq as usize] as u64
                + magic_index(occ, t.bishop_magic[sq as usize], t.bishop_shift[sq as usize]);
            t.bishop_att[idx as usize] = slider_attacks_slow(sq, occ, true);
        }
    }
    for i in 0..768 {
        t.zob_piece[i] = rng.next();
    }
    for i in 0..16 {
        t.zob_castle[i] = rng.next();
    }
    for i in 0..8 {
        t.zob_ep[i] = rng.next();
    }
    t.zob_side = rng.next();
    t
}

#[inline(always)]
fn rook_attacks(t: &Tables, sq: u64, occ: u64) -> u64 {
    let mask = t.rook_mask[sq as usize];
    let idx = t.rook_off[sq as usize] as u64
        + magic_index(occ & mask, t.rook_magic[sq as usize], t.rook_shift[sq as usize]);
    t.rook_att[idx as usize]
}
#[inline(always)]
fn bishop_attacks(t: &Tables, sq: u64, occ: u64) -> u64 {
    let mask = t.bishop_mask[sq as usize];
    let idx = t.bishop_off[sq as usize] as u64
        + magic_index(
            occ & mask,
            t.bishop_magic[sq as usize],
            t.bishop_shift[sq as usize],
        );
    t.bishop_att[idx as usize]
}
#[inline]
fn queen_attacks(t: &Tables, sq: u64, occ: u64) -> u64 {
    rook_attacks(t, sq, occ) | bishop_attacks(t, sq, occ)
}
#[inline]
fn pawn_attacks_sq(t: &Tables, sq: u64, color: u8) -> u64 {
    t.pawn[color as usize * 64 + sq as usize]
}
#[inline]
fn zob_piece(t: &Tables, piece: u8, sq: u64) -> u64 {
    t.zob_piece[(piece as usize - 1) * 64 + sq as usize]
}

fn place(b: &mut Board, t: &Tables, sq: u64, piece: u8) {
    if piece == EMPTY {
        return;
    }
    let color = piece_color(piece);
    let ptype = piece_type(piece);
    let bit = sq_bb(sq);
    b.bb[bb_index(color, ptype)] |= bit;
    b.occ[color as usize] |= bit;
    b.all |= bit;
    b.mailbox[sq as usize] = piece;
    if ptype == KING {
        b.king[color as usize] = sq as u8;
    }
    b.hash ^= zob_piece(t, piece, sq);
}
fn clear_sq(b: &mut Board, t: &Tables, sq: u64) -> u8 {
    let piece = b.mailbox[sq as usize];
    if piece == EMPTY {
        return EMPTY;
    }
    let color = piece_color(piece);
    let ptype = piece_type(piece);
    let bit = sq_bb(sq);
    b.bb[bb_index(color, ptype)] ^= bit;
    b.occ[color as usize] ^= bit;
    b.all ^= bit;
    b.mailbox[sq as usize] = EMPTY;
    b.hash ^= zob_piece(t, piece, sq);
    piece
}
fn hash_extras(b: &Board, t: &Tables) -> u64 {
    let mut h = t.zob_castle[b.castle as usize];
    if b.ep != EP_NONE {
        h ^= t.zob_ep[sq_file(b.ep as u64) as usize];
    }
    if b.side == BLACK {
        h ^= t.zob_side;
    }
    h
}
fn recompute_hash(b: &mut Board, t: &Tables) {
    b.hash = 0;
    for sq in 0..64u64 {
        if b.mailbox[sq as usize] != EMPTY {
            b.hash ^= zob_piece(t, b.mailbox[sq as usize], sq);
        }
    }
    b.hash ^= hash_extras(b, t);
}

fn piece_from_fen(ch: u8) -> u8 {
    match ch {
        b'P' => piece_of(WHITE, PAWN),
        b'N' => piece_of(WHITE, KNIGHT),
        b'B' => piece_of(WHITE, BISHOP),
        b'R' => piece_of(WHITE, ROOK),
        b'Q' => piece_of(WHITE, QUEEN),
        b'K' => piece_of(WHITE, KING),
        b'p' => piece_of(BLACK, PAWN),
        b'n' => piece_of(BLACK, KNIGHT),
        b'b' => piece_of(BLACK, BISHOP),
        b'r' => piece_of(BLACK, ROOK),
        b'q' => piece_of(BLACK, QUEEN),
        b'k' => piece_of(BLACK, KING),
        _ => EMPTY,
    }
}

fn parse_sq(text: &str) -> Option<u64> {
    let b = text.as_bytes();
    if b.len() < 2 {
        return None;
    }
    let f = b[0];
    let r = b[1];
    if !(b'a'..=b'h').contains(&f) || !(b'1'..=b'8').contains(&r) {
        return None;
    }
    Some((f - b'a') as u64 + (r - b'1') as u64 * 8)
}
fn sq_name(sq: u64) -> String {
    format!("{}{}", (b'a' + sq_file(sq) as u8) as char, (b'1' + sq_rank(sq) as u8) as char)
}
fn move_uci(m: u16) -> String {
    let mut s = sq_name(move_from(m)) + &sq_name(move_to(m));
    let k = move_kind(m);
    if kind_is_promo(k) {
        s.push(match promo_type(k) {
            KNIGHT => 'n',
            BISHOP => 'b',
            ROOK => 'r',
            _ => 'q',
        });
    }
    s
}

fn parse_fen(fen: &str, t: &Tables) -> Option<Board> {
    let mut b = Board::empty();
    let bytes = fen.as_bytes();
    let mut i = 0usize;
    let mut rank: i64 = 7;
    let mut file: i64 = 0;
    while i < bytes.len() {
        let ch = bytes[i];
        if ch == b' ' {
            break;
        }
        if ch == b'/' {
            if file != 8 || rank <= 0 {
                return None;
            }
            rank -= 1;
            file = 0;
            i += 1;
            continue;
        }
        if (b'1'..=b'8').contains(&ch) {
            file += (ch - b'0') as i64;
            if file > 8 {
                return None;
            }
            i += 1;
            continue;
        }
        let p = piece_from_fen(ch);
        if p == EMPTY || file < 0 || file > 7 || rank < 0 || rank > 7 {
            return None;
        }
        place(&mut b, t, (rank * 8 + file) as u64, p);
        file += 1;
        i += 1;
    }
    if rank != 0 || file != 8 {
        return None;
    }
    let rest = std::str::from_utf8(&bytes[i..]).ok()?;
    let mut toks = rest.split_whitespace();
    match toks.next()? {
        "w" => b.side = WHITE,
        "b" => b.side = BLACK,
        _ => return None,
    }
    b.castle = 0;
    match toks.next()? {
        "-" => {}
        s => {
            for c in s.bytes() {
                match c {
                    b'K' => b.castle |= WK_CASTLE,
                    b'Q' => b.castle |= WQ_CASTLE,
                    b'k' => b.castle |= BK_CASTLE,
                    b'q' => b.castle |= BQ_CASTLE,
                    _ => return None,
                }
            }
        }
    }
    match toks.next().unwrap_or("-") {
        "-" => b.ep = EP_NONE,
        s => b.ep = parse_sq(s)? as u8,
    }
    if let Some(hm) = toks.next() {
        b.halfmove = hm.parse().ok()?;
        b.fullmove = toks.next().unwrap_or("1").parse().ok()?;
        if b.fullmove == 0 {
            return None;
        }
    }
    if b.king[0] == 0 && b.mailbox[0] != piece_of(WHITE, KING) {
        let mut found = false;
        for s in 0..64u64 {
            if b.mailbox[s as usize] == piece_of(WHITE, KING) {
                b.king[0] = s as u8;
                found = true;
                break;
            }
        }
        if !found {
            return None;
        }
    }
    if b.mailbox[b.king[1] as usize] != piece_of(BLACK, KING) {
        let mut found = false;
        for s in 0..64u64 {
            if b.mailbox[s as usize] == piece_of(BLACK, KING) {
                b.king[1] = s as u8;
                found = true;
                break;
            }
        }
        if !found {
            return None;
        }
    }
    recompute_hash(&mut b, t);
    Some(b)
}

fn startpos(t: &Tables) -> Board {
    parse_fen(START_FEN, t).unwrap_or_else(Board::empty)
}

fn square_attacked(b: &Board, t: &Tables, sq: u64, by: u8) -> bool {
    if b.bb[bb_index(by, PAWN)] & pawn_attacks_sq(t, sq, other(by)) != 0 {
        return true;
    }
    if b.bb[bb_index(by, KNIGHT)] & t.knight[sq as usize] != 0 {
        return true;
    }
    if b.bb[bb_index(by, KING)] & t.king[sq as usize] != 0 {
        return true;
    }
    let bishops = b.bb[bb_index(by, BISHOP)] | b.bb[bb_index(by, QUEEN)];
    if bishops & bishop_attacks(t, sq, b.all) != 0 {
        return true;
    }
    let rooks = b.bb[bb_index(by, ROOK)] | b.bb[bb_index(by, QUEEN)];
    if rooks & rook_attacks(t, sq, b.all) != 0 {
        return true;
    }
    false
}
fn in_check(b: &Board, t: &Tables) -> bool {
    square_attacked(b, t, b.king[b.side as usize] as u64, other(b.side))
}

fn make_move(b: &mut Board, t: &Tables, mv: u16) -> Undo {
    let from = move_from(mv);
    let to = move_to(mv);
    let kind = move_kind(mv);
    let us = b.side;
    let them = other(us);
    let mut undo = Undo {
        captured: EMPTY,
        castle: b.castle,
        ep: b.ep,
        halfmove: b.halfmove,
        hash: b.hash,
    };
    b.hash ^= hash_extras(b, t);
    if b.ep != EP_NONE {
        b.ep = EP_NONE;
    }
    let piece = b.mailbox[from as usize];
    if piece_type(piece) == PAWN || kind_is_capture(kind) {
        b.halfmove = 0;
    } else {
        b.halfmove = b.halfmove.wrapping_add(1);
    }
    if kind == KIND_EP {
        let cap_sq = if us == WHITE { to - 8 } else { to + 8 };
        undo.captured = clear_sq(b, t, cap_sq);
        clear_sq(b, t, from);
        place(b, t, to, piece);
    } else if kind == KIND_CASTLE {
        clear_sq(b, t, from);
        place(b, t, to, piece);
        if to == 6 {
            clear_sq(b, t, 7);
            place(b, t, 5, piece_of(WHITE, ROOK));
        } else if to == 2 {
            clear_sq(b, t, 0);
            place(b, t, 3, piece_of(WHITE, ROOK));
        } else if to == 62 {
            clear_sq(b, t, 63);
            place(b, t, 61, piece_of(BLACK, ROOK));
        } else {
            clear_sq(b, t, 56);
            place(b, t, 59, piece_of(BLACK, ROOK));
        }
    } else {
        if kind_is_capture(kind) {
            undo.captured = clear_sq(b, t, to);
        }
        clear_sq(b, t, from);
        if kind_is_promo(kind) {
            place(b, t, to, piece_of(us, promo_type(kind)));
        } else {
            place(b, t, to, piece);
        }
        if kind == KIND_DOUBLE {
            b.ep = if us == WHITE { (from + 8) as u8 } else { (from - 8) as u8 };
        }
    }
    b.castle &= CASTLE_MASK[from as usize];
    b.castle &= CASTLE_MASK[to as usize];
    if us == BLACK {
        b.fullmove = b.fullmove.wrapping_add(1);
    }
    b.side = them;
    b.hash ^= hash_extras(b, t);
    undo
}

fn unmake_move(b: &mut Board, t: &Tables, mv: u16, undo: Undo) {
    let from = move_from(mv);
    let to = move_to(mv);
    let kind = move_kind(mv);
    let us = other(b.side);
    if us == BLACK {
        b.fullmove = b.fullmove.wrapping_sub(1);
    }
    b.side = us;
    b.castle = undo.castle;
    b.ep = undo.ep;
    b.halfmove = undo.halfmove;
    if kind == KIND_CASTLE {
        let piece = b.mailbox[to as usize];
        clear_sq(b, t, to);
        place(b, t, from, piece);
        if to == 6 {
            clear_sq(b, t, 5);
            place(b, t, 7, piece_of(WHITE, ROOK));
        } else if to == 2 {
            clear_sq(b, t, 3);
            place(b, t, 0, piece_of(WHITE, ROOK));
        } else if to == 62 {
            clear_sq(b, t, 61);
            place(b, t, 63, piece_of(BLACK, ROOK));
        } else {
            clear_sq(b, t, 59);
            place(b, t, 56, piece_of(BLACK, ROOK));
        }
    } else if kind == KIND_EP {
        let piece = b.mailbox[to as usize];
        clear_sq(b, t, to);
        place(b, t, from, piece);
        place(
            b,
            t,
            if us == WHITE { to - 8 } else { to + 8 },
            undo.captured,
        );
    } else {
        let mover = b.mailbox[to as usize];
        clear_sq(b, t, to);
        if kind_is_promo(kind) {
            place(b, t, from, piece_of(us, PAWN));
        } else {
            place(b, t, from, mover);
        }
        if undo.captured != EMPTY {
            place(b, t, to, undo.captured);
        }
    }
    b.hash = undo.hash;
}

fn add_promos(list: &mut MoveList, from: u64, to: u64, cap: bool) {
    if cap {
        list.push(pack_move(from, to, KIND_NC));
        list.push(pack_move(from, to, KIND_BC));
        list.push(pack_move(from, to, KIND_RC));
        list.push(pack_move(from, to, KIND_QC));
    } else {
        list.push(pack_move(from, to, KIND_N));
        list.push(pack_move(from, to, KIND_B));
        list.push(pack_move(from, to, KIND_R));
        list.push(pack_move(from, to, KIND_Q));
    }
}

fn gen_pawns(b: &Board, list: &mut MoveList, us: u8, them_occ: u64, empty: u64) {
    let pawns = b.bb[bb_index(us, PAWN)];
    if us == WHITE {
        let single = (pawns << 8) & empty;
        let doubles = ((single & RANK_3) << 8) & empty;
        let west = ((pawns & !A_FILE) << 7) & them_occ;
        let east = ((pawns & !H_FILE) << 9) & them_occ;
        let mut bits = single;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to - 8;
            if sq_rank(to) == 7 {
                add_promos(list, from, to, false);
            } else {
                list.push(pack_move(from, to, KIND_QUIET));
            }
        }
        bits = doubles;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            list.push(pack_move(to - 16, to, KIND_DOUBLE));
        }
        bits = west;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to - 7;
            if sq_rank(to) == 7 {
                add_promos(list, from, to, true);
            } else {
                list.push(pack_move(from, to, KIND_CAPTURE));
            }
        }
        bits = east;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to - 9;
            if sq_rank(to) == 7 {
                add_promos(list, from, to, true);
            } else {
                list.push(pack_move(from, to, KIND_CAPTURE));
            }
        }
        if b.ep != EP_NONE {
            let to = b.ep as u64;
            let epb = sq_bb(to);
            if ((pawns & !A_FILE) << 7) & epb != 0 {
                list.push(pack_move(to - 7, to, KIND_EP));
            }
            if ((pawns & !H_FILE) << 9) & epb != 0 {
                list.push(pack_move(to - 9, to, KIND_EP));
            }
        }
    } else {
        let single = (pawns >> 8) & empty;
        let doubles = ((single & RANK_6) >> 8) & empty;
        let west = ((pawns & !A_FILE) >> 9) & them_occ;
        let east = ((pawns & !H_FILE) >> 7) & them_occ;
        let mut bits = single;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to + 8;
            if sq_rank(to) == 0 {
                add_promos(list, from, to, false);
            } else {
                list.push(pack_move(from, to, KIND_QUIET));
            }
        }
        bits = doubles;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            list.push(pack_move(to + 16, to, KIND_DOUBLE));
        }
        bits = west;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to + 9;
            if sq_rank(to) == 0 {
                add_promos(list, from, to, true);
            } else {
                list.push(pack_move(from, to, KIND_CAPTURE));
            }
        }
        bits = east;
        while bits != 0 {
            let to = pop_lsb(&mut bits);
            let from = to + 7;
            if sq_rank(to) == 0 {
                add_promos(list, from, to, true);
            } else {
                list.push(pack_move(from, to, KIND_CAPTURE));
            }
        }
        if b.ep != EP_NONE {
            let to = b.ep as u64;
            let epb = sq_bb(to);
            if ((pawns & !A_FILE) >> 9) & epb != 0 {
                list.push(pack_move(to + 9, to, KIND_EP));
            }
            if ((pawns & !H_FILE) >> 7) & epb != 0 {
                list.push(pack_move(to + 7, to, KIND_EP));
            }
        }
    }
}

fn gen_from_map(list: &mut MoveList, from: u64, mut targets: u64, them_occ: u64) {
    while targets != 0 {
        let to = pop_lsb(&mut targets);
        list.push(pack_move(
            from,
            to,
            if sq_bb(to) & them_occ != 0 {
                KIND_CAPTURE
            } else {
                KIND_QUIET
            },
        ));
    }
}

fn gen_castles(b: &Board, t: &Tables, list: &mut MoveList, us: u8) {
    if square_attacked(b, t, b.king[us as usize] as u64, other(us)) {
        return;
    }
    if us == WHITE {
        if b.castle & WK_CASTLE != 0
            && b.all & 0x60 == 0
            && !square_attacked(b, t, 5, BLACK)
            && !square_attacked(b, t, 6, BLACK)
        {
            list.push(pack_move(4, 6, KIND_CASTLE));
        }
        if b.castle & WQ_CASTLE != 0
            && b.all & 0x0E == 0
            && !square_attacked(b, t, 3, BLACK)
            && !square_attacked(b, t, 2, BLACK)
        {
            list.push(pack_move(4, 2, KIND_CASTLE));
        }
    } else {
        if b.castle & BK_CASTLE != 0
            && b.all & 0x6000000000000000 == 0
            && !square_attacked(b, t, 61, WHITE)
            && !square_attacked(b, t, 62, WHITE)
        {
            list.push(pack_move(60, 62, KIND_CASTLE));
        }
        if b.castle & BQ_CASTLE != 0
            && b.all & 0x0E00000000000000 == 0
            && !square_attacked(b, t, 59, WHITE)
            && !square_attacked(b, t, 58, WHITE)
        {
            list.push(pack_move(60, 58, KIND_CASTLE));
        }
    }
}

fn gen_pseudo(b: &Board, t: &Tables, list: &mut MoveList) {
    let us = b.side;
    let them = other(us);
    let them_occ = b.occ[them as usize];
    let empty = !b.all;
    let not_us = !b.occ[us as usize];
    gen_pawns(b, list, us, them_occ, empty);
    let mut kn = b.bb[bb_index(us, KNIGHT)];
    while kn != 0 {
        let from = pop_lsb(&mut kn);
        gen_from_map(list, from, t.knight[from as usize] & not_us, them_occ);
    }
    let mut bi = b.bb[bb_index(us, BISHOP)];
    while bi != 0 {
        let from = pop_lsb(&mut bi);
        gen_from_map(list, from, bishop_attacks(t, from, b.all) & not_us, them_occ);
    }
    let mut ro = b.bb[bb_index(us, ROOK)];
    while ro != 0 {
        let from = pop_lsb(&mut ro);
        gen_from_map(list, from, rook_attacks(t, from, b.all) & not_us, them_occ);
    }
    let mut qu = b.bb[bb_index(us, QUEEN)];
    while qu != 0 {
        let from = pop_lsb(&mut qu);
        gen_from_map(list, from, queen_attacks(t, from, b.all) & not_us, them_occ);
    }
    let ks = b.king[us as usize] as u64;
    gen_from_map(list, ks, t.king[ks as usize] & not_us, them_occ);
    gen_castles(b, t, list, us);
}

fn gen_captures(b: &Board, t: &Tables, list: &mut MoveList) {
    let us = b.side;
    let them = other(us);
    let them_occ = b.occ[them as usize];
    gen_pawns(b, list, us, them_occ, 0);
    let mut kn = b.bb[bb_index(us, KNIGHT)];
    while kn != 0 {
        let from = pop_lsb(&mut kn);
        gen_from_map(list, from, t.knight[from as usize] & them_occ, them_occ);
    }
    let mut bi = b.bb[bb_index(us, BISHOP)];
    while bi != 0 {
        let from = pop_lsb(&mut bi);
        gen_from_map(
            list,
            from,
            bishop_attacks(t, from, b.all) & them_occ,
            them_occ,
        );
    }
    let mut ro = b.bb[bb_index(us, ROOK)];
    while ro != 0 {
        let from = pop_lsb(&mut ro);
        gen_from_map(list, from, rook_attacks(t, from, b.all) & them_occ, them_occ);
    }
    let mut qu = b.bb[bb_index(us, QUEEN)];
    while qu != 0 {
        let from = pop_lsb(&mut qu);
        gen_from_map(list, from, queen_attacks(t, from, b.all) & them_occ, them_occ);
    }
    let ks = b.king[us as usize] as u64;
    gen_from_map(list, ks, t.king[ks as usize] & them_occ, them_occ);
}

fn is_legal_move(b: &mut Board, t: &Tables, mv: u16) -> bool {
    let us = b.side;
    let them = other(us);
    let dest = b.mailbox[move_to(mv) as usize];
    if dest != EMPTY && piece_type(dest) == KING {
        return false;
    }
    let u = make_move(b, t, mv);
    let ksq = b.king[us as usize] as u64;
    let ok = b.mailbox[ksq as usize] == piece_of(us, KING) && !square_attacked(b, t, ksq, them);
    unmake_move(b, t, mv, u);
    ok
}

fn gen_legal(b: &mut Board, t: &Tables, list: &mut MoveList) {
    let mut raw = MoveList::new();
    gen_pseudo(b, t, &mut raw);
    for i in 0..raw.n {
        let mv = raw.m[i as usize];
        if is_legal_move(b, t, mv) {
            list.push(mv);
        }
    }
}

fn perft(b: &mut Board, t: &Tables, depth: u64) -> u64 {
    if depth == 0 {
        return 1;
    }
    let mut list = MoveList::new();
    gen_legal(b, t, &mut list);
    if depth == 1 {
        return list.n;
    }
    let mut nodes = 0u64;
    for i in 0..list.n {
        let mv = list.m[i as usize];
        let u = make_move(b, t, mv);
        nodes += perft(b, t, depth - 1);
        unmake_move(b, t, mv, u);
    }
    nodes
}

fn parse_uci_move(mut b: Board, t: &Tables, text: &str) -> Option<u16> {
    if text.len() < 4 {
        return None;
    }
    let f = parse_sq(&text[0..2])?;
    let dest = parse_sq(&text[2..4])?;
    let promo = text.as_bytes().get(4).copied().unwrap_or(0);
    let mut list = MoveList::new();
    gen_legal(&mut b, t, &mut list);
    for i in 0..list.n {
        let mv = list.m[i as usize];
        if move_from(mv) == f && move_to(mv) == dest {
            let k = move_kind(mv);
            if kind_is_promo(k) {
                let pt = promo_type(k);
                if promo == b'n' && pt == KNIGHT {
                    return Some(mv);
                }
                if promo == b'b' && pt == BISHOP {
                    return Some(mv);
                }
                if promo == b'r' && pt == ROOK {
                    return Some(mv);
                }
                if promo == b'q' && pt == QUEEN {
                    return Some(mv);
                }
                if promo == 0 && pt == QUEEN {
                    return Some(mv);
                }
            } else if promo == 0 {
                return Some(mv);
            }
        }
    }
    None
}

fn rel_sq(sq: u64, color: u8) -> u64 {
    if color == WHITE {
        sq ^ 56
    } else {
        sq
    }
}
fn phase_of(b: &Board) -> i32 {
    let n = popc(b.bb[bb_index(WHITE, KNIGHT)] | b.bb[bb_index(BLACK, KNIGHT)]);
    let bi = popc(b.bb[bb_index(WHITE, BISHOP)] | b.bb[bb_index(BLACK, BISHOP)]);
    let r = popc(b.bb[bb_index(WHITE, ROOK)] | b.bb[bb_index(BLACK, ROOK)]);
    let q = popc(b.bb[bb_index(WHITE, QUEEN)] | b.bb[bb_index(BLACK, QUEEN)]);
    let p = n + bi + r * 2 + q * 4;
    if p > 24 {
        24
    } else {
        p
    }
}
fn isolated(pawns: u64, t: &Tables, file: u64) -> bool {
    pawns & t.adj_file[file as usize] == 0
}
fn passed(enemy: u64, t: &Tables, sq: u64, color: u8) -> bool {
    enemy & t.passed[color as usize * 64 + sq as usize] == 0
}

fn eval_side(b: &Board, t: &Tables, color: u8) -> (i32, i32) {
    let mut mg = 0i32;
    let mut eg = 0i32;
    let ours_pawns = b.bb[bb_index(color, PAWN)];
    let theirs_pawns = b.bb[bb_index(other(color), PAWN)];
    for pt in 0..6u8 {
        let mut bits = b.bb[bb_index(color, pt)];
        while bits != 0 {
            let sq = pop_lsb(&mut bits);
            mg += PIECE_VAL[pt as usize];
            eg += PIECE_VAL_EG[pt as usize];
            let rs = rel_sq(sq, color);
            let idx = pt as usize * 64 + rs as usize;
            mg += PST_MG[idx];
            eg += PST_EG[idx];
            if pt == PAWN {
                let f = sq_file(sq);
                if isolated(ours_pawns, t, f) {
                    mg -= 12;
                    eg -= 18;
                }
                if ours_pawns & (A_FILE << f) & (sq_bb(sq).wrapping_sub(1)) != 0 {
                    mg -= 8;
                    eg -= 12;
                }
                if passed(theirs_pawns, t, sq, color) {
                    let rr = if color == WHITE {
                        sq_rank(sq)
                    } else {
                        7 - sq_rank(sq)
                    };
                    mg += (rr * 8) as i32;
                    eg += (rr * 14) as i32;
                }
            } else if pt == KING {
                let shield = if color == WHITE {
                    popc(ours_pawns & t.king[sq as usize] & RANK_2)
                } else {
                    popc(ours_pawns & t.king[sq as usize] & RANK_7)
                };
                mg += shield * 8;
                if ours_pawns & (A_FILE << sq_file(sq)) == 0 {
                    mg -= 16;
                }
                let mut eq = b.bb[bb_index(other(color), QUEEN)];
                while eq != 0 {
                    let qsq = pop_lsb(&mut eq);
                    let mut df = sq_file(sq) as i64 - sq_file(qsq) as i64;
                    let mut dr = sq_rank(sq) as i64 - sq_rank(qsq) as i64;
                    if df < 0 {
                        df = -df;
                    }
                    if dr < 0 {
                        dr = -dr;
                    }
                    let cheb = if df > dr { df } else { dr };
                    mg -= ((7 - cheb) * 4) as i32;
                }
            } else {
                let att = if pt == KNIGHT {
                    t.knight[sq as usize]
                } else if pt == BISHOP {
                    bishop_attacks(t, sq, b.all)
                } else if pt == ROOK {
                    rook_attacks(t, sq, b.all)
                } else {
                    queen_attacks(t, sq, b.all)
                };
                let mob = popc(att & !b.occ[color as usize]);
                mg += mob * 2;
                eg += mob;
            }
        }
    }
    if popc(b.bb[bb_index(color, BISHOP)]) >= 2 {
        mg += 28;
        eg += 42;
    }
    (mg, eg)
}

fn eval_board(b: &Board, t: &Tables) -> i32 {
    let (wmg, weg) = eval_side(b, t, WHITE);
    let (bmg, beg) = eval_side(b, t, BLACK);
    let ph = phase_of(b);
    let mix = ((wmg - bmg) * ph + (weg - beg) * (24 - ph)) / 24;
    if b.side == WHITE {
        mix
    } else {
        -mix
    }
}

fn insufficient_material(b: &Board) -> bool {
    if b.bb[bb_index(WHITE, PAWN)]
        | b.bb[bb_index(BLACK, PAWN)]
        | b.bb[bb_index(WHITE, ROOK)]
        | b.bb[bb_index(BLACK, ROOK)]
        | b.bb[bb_index(WHITE, QUEEN)]
        | b.bb[bb_index(BLACK, QUEEN)]
        != 0
    {
        return false;
    }
    let wn = popc(b.bb[bb_index(WHITE, KNIGHT)]);
    let bn = popc(b.bb[bb_index(BLACK, KNIGHT)]);
    let wb = popc(b.bb[bb_index(WHITE, BISHOP)]);
    let bb_n = popc(b.bb[bb_index(BLACK, BISHOP)]);
    let minors = wn + bn + wb + bb_n;
    minors <= 1 || (minors == 2 && wn + bn == 2)
}

fn is_draw(b: &Board, hist: &[u64], hist_n: u64) -> bool {
    if b.halfmove >= 100 {
        return true;
    }
    if insufficient_material(b) {
        return true;
    }
    let mut reps = 0u64;
    for i in 0..hist_n {
        if hist[i as usize] == b.hash {
            reps += 1;
            if reps >= 2 {
                return true;
            }
        }
    }
    false
}

#[derive(Clone, Copy)]
struct TTEntry {
    key: u64,
    mv: u16,
    score: i16,
    depth: i8,
    flag: u8,
}
struct TT {
    entries: Vec<TTEntry>,
    mask: u64,
}
impl TT {
    fn new(mb: u64) -> Self {
        let bytes = if mb == 0 { 16 * 1024 * 1024 } else { mb * 1024 * 1024 };
        let n = bytes / 16;
        let mut p = 1u64;
        while p * 2 <= n {
            p *= 2;
        }
        Self {
            entries: vec![
                TTEntry {
                    key: 0,
                    mv: 0,
                    score: 0,
                    depth: 0,
                    flag: 0
                };
                p as usize
            ],
            mask: p - 1,
        }
    }
    fn clear(&mut self) {
        for e in self.entries.iter_mut() {
            *e = TTEntry {
                key: 0,
                mv: 0,
                score: 0,
                depth: 0,
                flag: 0,
            };
        }
    }
    fn size(&self) -> u64 {
        self.mask + 1
    }
    fn probe(&self, key: u64) -> TTEntry {
        self.entries[(key & self.mask) as usize]
    }
    fn store(&mut self, key: u64, mv: u16, score: i32, depth: i32, flag: u8) {
        let idx = (key & self.mask) as usize;
        let cur = self.entries[idx];
        if cur.flag != 0 && cur.key == key && cur.depth as i32 > depth {
            return;
        }
        let s = score.clamp(-32000, 32000);
        self.entries[idx] = TTEntry {
            key,
            mv,
            score: s as i16,
            depth: depth as i8,
            flag,
        };
    }
}

#[derive(Clone, Copy)]
struct SearchLimits {
    depth: u64,
    nodes: u64,
    movetime_ms: u64,
    time_ms: u64,
    inc_ms: u64,
    infinite: bool,
}

struct Search {
    nodes: u64,
    stop: bool,
    start: Instant,
    limit_ms: u64,
    node_limit: u64,
    ply: u64,
    killers: [u16; 128],
    history: [i32; 4096],
    stack: [u64; 512],
    stack_n: u64,
    best: u16,
}

fn make_search(limits: SearchLimits, hist: &[u64], hash: u64) -> Search {
    let mut budget_ms = 0u64;
    if limits.movetime_ms > 0 {
        budget_ms = limits.movetime_ms;
    } else if limits.time_ms > 0 {
        let share = limits.time_ms / 30 + limits.inc_ms * 3 / 4;
        budget_ms = if share + 15 >= limits.time_ms {
            limits.time_ms.saturating_sub(10)
        } else {
            share
        };
        if budget_ms < 5 {
            budget_ms = 5;
        }
    }
    let limit_ms = if limits.infinite && limits.movetime_ms == 0 && limits.time_ms == 0 {
        0
    } else {
        budget_ms
    };
    let mut s = Search {
        nodes: 0,
        stop: false,
        start: Instant::now(),
        limit_ms,
        node_limit: limits.nodes,
        ply: 0,
        killers: [0; 128],
        history: [0; 4096],
        stack: [0; 512],
        stack_n: 1,
        best: 0,
    };
    if hist.is_empty() {
        s.stack[0] = hash;
        s.stack_n = 1;
    } else {
        let keep = 448usize;
        let start = hist.len().saturating_sub(keep);
        let src = &hist[start..];
        s.stack[..src.len()].copy_from_slice(src);
        s.stack_n = src.len() as u64;
    }
    s
}

fn hist_push(s: &mut Search, h: u64) -> bool {
    if s.stack_n < 512 {
        s.stack[s.stack_n as usize] = h;
        s.stack_n += 1;
        true
    } else {
        false
    }
}
fn hist_pop(s: &mut Search, pushed: bool) {
    if pushed && s.stack_n > 0 {
        s.stack_n -= 1;
    }
}

fn time_up(s: &mut Search, flag: &AtomicBool) -> bool {
    if s.stop {
        return true;
    }
    if s.node_limit > 0 && s.nodes >= s.node_limit {
        s.stop = true;
        return true;
    }
    if s.nodes & 2047 != 0 {
        return false;
    }
    if flag.load(Ordering::Relaxed) {
        s.stop = true;
        return true;
    }
    if s.limit_ms == 0 {
        return false;
    }
    if s.start.elapsed().as_millis() as u64 >= s.limit_ms {
        s.stop = true;
        return true;
    }
    false
}

fn mvv_lva(b: &Board, mv: u16) -> i32 {
    let k = move_kind(mv);
    if !kind_is_capture(k) && !kind_is_promo(k) {
        return 0;
    }
    let victim = if k == KIND_EP {
        PIECE_VAL[0]
    } else {
        let p = b.mailbox[move_to(mv) as usize];
        if p == EMPTY {
            0
        } else {
            PIECE_VAL[piece_type(p) as usize]
        }
    };
    let av = PIECE_VAL[piece_type(b.mailbox[move_from(mv) as usize]) as usize];
    let promo = if kind_is_promo(k) {
        PIECE_VAL[promo_type(k) as usize]
    } else {
        0
    };
    victim * 10 - av + promo
}
fn score_move(b: &Board, mv: u16, tt_mv: u16, s: &Search) -> i32 {
    if mv == tt_mv && mv != 0 {
        return 1_000_000;
    }
    let k = move_kind(mv);
    if kind_is_capture(k) || kind_is_promo(k) {
        return 100_000 + mvv_lva(b, mv);
    }
    if s.ply < 64 {
        if s.killers[(s.ply * 2) as usize] == mv {
            return 90_000;
        }
        if s.killers[(s.ply * 2 + 1) as usize] == mv {
            return 80_000;
        }
    }
    s.history[(move_from(mv) * 64 + move_to(mv)) as usize]
}
fn pick_move(b: &Board, list: &mut MoveList, start: u64, tt_mv: u16, s: &Search) -> u16 {
    let mut best_i = start;
    let mut best_sc = score_move(b, list.m[start as usize], tt_mv, s);
    let mut i = start + 1;
    while i < list.n {
        let sc = score_move(b, list.m[i as usize], tt_mv, s);
        if sc > best_sc {
            best_sc = sc;
            best_i = i;
        }
        i += 1;
    }
    let mv = list.m[best_i as usize];
    list.m[best_i as usize] = list.m[start as usize];
    list.m[start as usize] = mv;
    mv
}
fn mate_score(ply: u64, score: i32) -> i32 {
    if score > MATE_IN_MAX {
        score - ply as i32
    } else if score < -MATE_IN_MAX {
        score + ply as i32
    } else {
        score
    }
}
fn mate_to_tt(ply: u64, score: i32) -> i32 {
    if score > MATE_IN_MAX {
        score + ply as i32
    } else if score < -MATE_IN_MAX {
        score - ply as i32
    } else {
        score
    }
}

fn qsearch(
    b: &mut Board,
    t: &Tables,
    s: &mut Search,
    tt: &mut TT,
    mut alpha: i32,
    beta: i32,
    flag: &AtomicBool,
) -> i32 {
    s.nodes += 1;
    if time_up(s, flag) {
        return 0;
    }
    if s.ply >= 64 {
        return eval_board(b, t);
    }
    if is_draw(b, &s.stack, s.stack_n) {
        return DRAW;
    }
    let stand = eval_board(b, t);
    if stand >= beta {
        return stand;
    }
    if stand > alpha {
        alpha = stand;
    }
    let mut list = MoveList::new();
    gen_captures(b, t, &mut list);
    let mut i = 0u64;
    while i < list.n {
        let mv = pick_move(b, &mut list, i, 0, s);
        if !is_legal_move(b, t, mv) {
            i += 1;
            continue;
        }
        if stand + mvv_lva(b, mv) + 200 < alpha {
            i += 1;
            continue;
        }
        let u = make_move(b, t, mv);
        let pushed = hist_push(s, b.hash);
        s.ply += 1;
        let sc = -qsearch(b, t, s, tt, -beta, -alpha, flag);
        s.ply -= 1;
        hist_pop(s, pushed);
        unmake_move(b, t, mv, u);
        if s.stop {
            return 0;
        }
        if sc >= beta {
            return sc;
        }
        if sc > alpha {
            alpha = sc;
        }
        i += 1;
    }
    alpha
}

fn search(
    b: &mut Board,
    t: &Tables,
    s: &mut Search,
    tt: &mut TT,
    mut depth: i32,
    mut alpha: i32,
    beta: i32,
    pv: bool,
    flag: &AtomicBool,
) -> i32 {
    s.nodes += 1;
    if time_up(s, flag) {
        return 0;
    }
    if s.ply >= 120 {
        return eval_board(b, t);
    }
    if is_draw(b, &s.stack, s.stack_n) {
        return DRAW;
    }
    let in_ck = in_check(b, t);
    if in_ck && depth < 12 {
        depth += 1;
    }
    if depth <= 0 {
        return qsearch(b, t, s, tt, alpha, beta, flag);
    }
    let tt_e = tt.probe(b.hash);
    let mut tt_mv = 0u16;
    if tt_e.flag != 0 && tt_e.key == b.hash {
        tt_mv = tt_e.mv;
        if !pv && tt_e.depth as i32 >= depth {
            let sc = mate_score(s.ply, tt_e.score as i32);
            if tt_e.flag == TT_EXACT {
                return sc;
            }
            if tt_e.flag == TT_LOWER && sc >= beta {
                return sc;
            }
            if tt_e.flag == TT_UPPER && sc <= alpha {
                return sc;
            }
        }
    }
    let static_eval = eval_board(b, t);
    if !pv && !in_ck && depth >= 3 && static_eval >= beta && popc(b.occ[b.side as usize]) > 3 {
        let old_ep = b.ep;
        b.hash ^= hash_extras(b, t);
        b.ep = EP_NONE;
        b.side = other(b.side);
        b.hash ^= hash_extras(b, t);
        let r = 3 + depth / 4;
        let pushed = hist_push(s, b.hash);
        s.ply += 1;
        let sc = -search(b, t, s, tt, depth - 1 - r, -beta, -beta + 1, false, flag);
        s.ply -= 1;
        hist_pop(s, pushed);
        b.hash ^= hash_extras(b, t);
        b.side = other(b.side);
        b.ep = old_ep;
        b.hash ^= hash_extras(b, t);
        if s.stop {
            return 0;
        }
        if sc >= beta {
            return sc;
        }
    }
    let mut list = MoveList::new();
    gen_legal(b, t, &mut list);
    if list.n == 0 {
        return if in_ck { -MATE + s.ply as i32 } else { DRAW };
    }
    let mut best_sc = -MATE;
    let mut best_mv = list.m[0];
    let mut tt_flag = TT_UPPER;
    let orig_alpha = alpha;
    let mut i = 0u64;
    while i < list.n {
        let mv = pick_move(b, &mut list, i, tt_mv, s);
        let u = make_move(b, t, mv);
        let pushed = hist_push(s, b.hash);
        s.ply += 1;
        let gives_ck = in_check(b, t);
        let quiet = !kind_is_capture(move_kind(mv)) && !kind_is_promo(move_kind(mv));
        let mut sc;
        if i == 0 {
            sc = -search(b, t, s, tt, depth - 1, -beta, -alpha, pv, flag);
        } else {
            let mut red = 0i32;
            if !pv && quiet && !in_ck && !gives_ck && depth >= 3 && i >= 3 {
                red = 1;
                if i >= 6 {
                    red = 2;
                }
            }
            sc = -search(b, t, s, tt, depth - 1 - red, -alpha - 1, -alpha, false, flag);
            if !s.stop && sc > alpha && (red > 0 || (sc < beta && pv)) {
                sc = -search(b, t, s, tt, depth - 1, -beta, -alpha, pv, flag);
            }
        }
        s.ply -= 1;
        hist_pop(s, pushed);
        unmake_move(b, t, mv, u);
        if s.stop {
            return 0;
        }
        if sc > best_sc {
            best_sc = sc;
            best_mv = mv;
        }
        if sc > alpha {
            alpha = sc;
            tt_flag = TT_EXACT;
            if s.ply == 0 {
                s.best = mv;
            }
            if quiet && s.ply < 64 {
                s.history[(move_from(mv) * 64 + move_to(mv)) as usize] += depth * depth;
                if s.killers[(s.ply * 2) as usize] != mv {
                    s.killers[(s.ply * 2 + 1) as usize] = s.killers[(s.ply * 2) as usize];
                    s.killers[(s.ply * 2) as usize] = mv;
                }
            }
        }
        if alpha >= beta {
            tt_flag = TT_LOWER;
            break;
        }
        i += 1;
    }
    let stored = if best_sc > orig_alpha && best_sc < beta {
        TT_EXACT
    } else {
        tt_flag
    };
    tt.store(b.hash, best_mv, mate_to_tt(s.ply, best_sc), depth, stored);
    best_sc
}

struct SearchResult {
    best: u16,
    nodes: u64,
    depth: u64,
}

fn search_root(
    b: &mut Board,
    t: &Tables,
    limits: SearchLimits,
    tt: &mut TT,
    hist: &[u64],
    flag: &AtomicBool,
    print_info: bool,
) -> SearchResult {
    let mut s = make_search(limits, hist, b.hash);
    let max_d = if limits.depth == 0 { 64 } else { limits.depth };
    let mut list = MoveList::new();
    gen_legal(b, t, &mut list);
    if list.n == 0 {
        return SearchResult {
            best: 0,
            nodes: 0,
            depth: 0,
        };
    }
    let mut best = list.m[0];
    s.best = best;
    let mut score = 0i32;
    let mut reached = 0u64;
    for d in 1..=max_d {
        if flag.load(Ordering::Relaxed) {
            s.stop = true;
            break;
        }
        let sc = search(b, t, &mut s, tt, d as i32, -MATE, MATE, true, flag);
        if s.stop && d > 1 {
            break;
        }
        if !s.stop {
            score = sc;
            if s.best != 0 {
                best = s.best;
            }
            reached = d;
            let ms = s.start.elapsed().as_millis().max(1) as u64;
            let nps = if ms == 0 { s.nodes } else { s.nodes * 1000 / ms };
            if print_info {
                println!(
                    "info depth {} score cp {} nodes {} nps {} time {} pv {}",
                    d,
                    score,
                    s.nodes,
                    nps,
                    ms,
                    move_uci(best)
                );
            }
        }
    }
    SearchResult {
        best,
        nodes: s.nodes,
        depth: reached,
    }
}

fn run_perft_go(b: &mut Board, t: &Tables, depth: u64) {
    let t0 = Instant::now();
    let mut list = MoveList::new();
    gen_legal(b, t, &mut list);
    let mut total = 0u64;
    for i in 0..list.n {
        let mv = list.m[i as usize];
        let u = make_move(b, t, mv);
        let n = if depth == 1 { 1 } else { perft(b, t, depth - 1) };
        unmake_move(b, t, mv, u);
        total += n;
        println!("{}: {}", move_uci(mv), n);
    }
    let ms = t0.elapsed().as_millis();
    println!("Nodes searched: {total}");
    println!("info string perft {depth} time {ms} bulk=true");
}

fn hist_record(hist: &mut Vec<u64>, hash: u64, reset: bool) {
    if reset {
        hist.clear();
    }
    if hist.len() >= 512 {
        hist.remove(0);
    }
    hist.push(hash);
}

fn apply_position(line: &str, t: &Tables) -> Option<(Board, Vec<u64>)> {
    let parts: Vec<&str> = line.split_whitespace().collect();
    if parts.len() < 2 {
        return None;
    }
    let mut i = 1usize;
    let mut b = if parts[1] == "startpos" {
        i = 2;
        startpos(t)
    } else if parts[1] == "fen" {
        i = 2;
        let mut fen = String::new();
        let mut n = 0;
        while i < parts.len() && parts[i] != "moves" && n < 6 {
            if n > 0 {
                fen.push(' ');
            }
            fen.push_str(parts[i]);
            i += 1;
            n += 1;
        }
        parse_fen(&fen, t)?
    } else {
        return None;
    };
    let mut hist = Vec::new();
    hist_record(&mut hist, b.hash, false);
    if i < parts.len() && parts[i] == "moves" {
        i += 1;
        while i < parts.len() {
            let mv = parse_uci_move(b, t, parts[i])?;
            make_move(&mut b, t, mv);
            hist_record(&mut hist, b.hash, b.halfmove == 0);
            i += 1;
        }
    }
    Some((b, hist))
}

fn parse_u64(s: &str, fb: u64) -> u64 {
    s.parse().unwrap_or(fb)
}

fn parse_go(line: &str, side: u8) -> (u64, SearchLimits) {
    let parts: Vec<&str> = line.split_whitespace().collect();
    let mut depth = 0u64;
    let mut nodes = 0u64;
    let mut movetime = 0u64;
    let mut wtime = 0u64;
    let mut btime = 0u64;
    let mut winc = 0u64;
    let mut binc = 0u64;
    let mut perft_d = 0u64;
    let mut i = 1usize;
    while i < parts.len() {
        let p = parts[i];
        let take = |dst: &mut u64, i: &mut usize| {
            if *i + 1 < parts.len() {
                *dst = parse_u64(parts[*i + 1], 0);
            }
            *i += 2;
        };
        if p == "depth" {
            take(&mut depth, &mut i);
        } else if p == "nodes" {
            take(&mut nodes, &mut i);
        } else if p == "movetime" {
            take(&mut movetime, &mut i);
        } else if p == "wtime" {
            take(&mut wtime, &mut i);
        } else if p == "btime" {
            take(&mut btime, &mut i);
        } else if p == "winc" {
            take(&mut winc, &mut i);
        } else if p == "binc" {
            take(&mut binc, &mut i);
        } else if p == "perft" {
            take(&mut perft_d, &mut i);
        } else {
            i += 1;
        }
    }
    let lim = SearchLimits {
        depth: if depth == 0 { 64 } else { depth },
        nodes,
        movetime_ms: movetime,
        time_ms: if side == WHITE { wtime } else { btime },
        inc_ms: if side == WHITE { winc } else { binc },
        infinite: depth == 0 && nodes == 0 && movetime == 0 && wtime == 0 && btime == 0,
    };
    (perft_d, lim)
}

fn run_bench(t: &Tables) {
    let flag = AtomicBool::new(false);
    let fens = [
        START_FEN,
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    ];
    let mut total = 0u64;
    let t0 = Instant::now();
    let mut tt = TT::new(16);
    for fen in fens {
        let mut b = parse_fen(fen, t).unwrap_or_else(|| startpos(t));
        let lim = SearchLimits {
            depth: 6,
            nodes: 0,
            movetime_ms: 0,
            time_ms: 0,
            inc_ms: 0,
            infinite: false,
        };
        tt.clear();
        let h0 = [b.hash];
        let res = search_root(&mut b, t, lim, &mut tt, &h0, &flag, false);
        total += res.nodes;
    }
    let ms = t0.elapsed().as_millis().max(1) as u64;
    let nps = total * 1000 / ms;
    println!("{total} nodes {nps} nps");
}

fn uci_loop(t: Arc<Tables>) {
    let mut b = startpos(&t);
    let mut game_hist = vec![b.hash];
    let mut hash_mb = 16u64;
    let tt = Arc::new(Mutex::new(TT::new(16)));
    let stop = Arc::new(AtomicBool::new(false));
    let mut handle: Option<thread::JoinHandle<()>> = None;
    let stdin = io::stdin();
    eprintln!("blood-chess-rs is a same-algorithm port of blood-chess");
    for line in stdin.lock().lines() {
        let Ok(mut line) = line else { break };
        if line.ends_with('\r') {
            line.pop();
        }
        if line == "quit" {
            stop.store(true, Ordering::Relaxed);
            if let Some(h) = handle.take() {
                let _ = h.join();
            }
            break;
        }
        if line == "uci" {
            println!("id name blood-chess-rs 0.1.0");
            println!("option name Hash type spin default 16 min 1 max 1024");
            println!("uciok");
            continue;
        }
        if line == "eval" {
            let (wmg, weg) = eval_side(&b, &t, WHITE);
            let (bmg, beg) = eval_side(&b, &t, BLACK);
            println!(
                "info string eval {} hash {} wmg {} weg {} bmg {} beg {} ph {}",
                eval_board(&b, &t),
                b.hash,
                wmg,
                weg,
                bmg,
                beg,
                phase_of(&b)
            );
            continue;
        }
        if line == "isready" {
            let n = tt.lock().unwrap().size();
            println!("info string hash_entries {n}");
            println!("info string hash {}", b.hash);
            println!("readyok");
            continue;
        }
        if line == "ucinewgame" {
            stop.store(true, Ordering::Relaxed);
            if let Some(h) = handle.take() {
                let _ = h.join();
            }
            b = startpos(&t);
            game_hist = vec![b.hash];
            tt.lock().unwrap().clear();
            continue;
        }
        if line.starts_with("position") {
            if let Some((nb, hist)) = apply_position(&line, &t) {
                b = nb;
                game_hist = hist;
            }
            continue;
        }
        if line.starts_with("go") {
            stop.store(true, Ordering::Relaxed);
            if let Some(h) = handle.take() {
                let _ = h.join();
            }
            stop.store(false, Ordering::Relaxed);
            let parsed = parse_go(&line, b.side);
            if parsed.0 > 0 {
                run_perft_go(&mut b, &t, parsed.0);
            } else {
                let mut bb = b;
                let lim = parsed.1;
                let hist_copy = game_hist.clone();
                let st = stop.clone();
                let ts = t.clone();
                let tts = tt.clone();
                handle = Some(thread::spawn(move || {
                    let mut guard = tts.lock().unwrap();
                    let res = search_root(&mut bb, &ts, lim, &mut guard, &hist_copy, &st, true);
                    let mv = if res.best == 0 {
                        "0000".to_string()
                    } else {
                        move_uci(res.best)
                    };
                    println!("bestmove {mv}");
                    let _ = io::stdout().flush();
                }));
            }
            continue;
        }
        if line == "stop" {
            stop.store(true, Ordering::Relaxed);
            continue;
        }
        if line.starts_with("setoption") {
            if let Some(pos) = line.find("value") {
                let mut v = parse_u64(line[pos + 5..].trim(), hash_mb);
                if v < 1 {
                    v = 1;
                }
                if v > 1024 {
                    v = 1024;
                }
                if v != hash_mb {
                    stop.store(true, Ordering::Relaxed);
                    if let Some(h) = handle.take() {
                        let _ = h.join();
                    }
                    hash_mb = v;
                    *tt.lock().unwrap() = TT::new(v);
                }
            }
            continue;
        }
        if line == "bench" || line.starts_with("bench ") {
            run_bench(&t);
        }
    }
    stop.store(true, Ordering::Relaxed);
    if let Some(h) = handle.take() {
        let _ = h.join();
    }
}

fn main() {
    let t = Arc::new(make_tables());
    let args: Vec<String> = env::args().collect();
    if args.get(1).map(|s| s.as_str()) == Some("perft") {
        let depth = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(1);
        let mut b = if args.len() >= 4 {
            parse_fen(&args[3..].join(" "), &t).unwrap_or_else(|| startpos(&t))
        } else {
            startpos(&t)
        };
        let t0 = Instant::now();
        let n = perft(&mut b, &t, depth);
        let ms = t0.elapsed().as_millis();
        println!("{n} nodes {ms} ms bulk=true");
        return;
    }
    if args.get(1).map(|s| s.as_str()) == Some("search") {
        let depth = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(6);
        let mut b = if args.len() >= 4 {
            parse_fen(&args[3..].join(" "), &t).unwrap_or_else(|| startpos(&t))
        } else {
            startpos(&t)
        };
        let lim = SearchLimits {
            depth,
            nodes: 0,
            movetime_ms: 0,
            time_ms: 0,
            inc_ms: 0,
            infinite: false,
        };
        let flag = AtomicBool::new(false);
        let mut tt = TT::new(16);
        let h0 = [b.hash];
        let res = search_root(&mut b, &t, lim, &mut tt, &h0, &flag, true);
        println!("bestmove {} nodes {}", move_uci(res.best), res.nodes);
        return;
    }
    uci_loop(t);
}
