// Same-algorithm port of blood-chess. Bulk-counts perft leaves at depth 1.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;
using i32 = int32_t;
using i64 = int64_t;

static constexpr u8 WHITE = 0, BLACK = 1;
static constexpr u8 PAWN = 0, KNIGHT = 1, BISHOP = 2, ROOK = 3, QUEEN = 4, KING = 5, EMPTY = 0;
static constexpr u8 EP_NONE = 64;
static constexpr u8 WK_CASTLE = 1, WQ_CASTLE = 2, BK_CASTLE = 4, BQ_CASTLE = 8;
static constexpr u16 KIND_QUIET = 0, KIND_CAPTURE = 1, KIND_DOUBLE = 2, KIND_EP = 3, KIND_CASTLE = 4;
static constexpr u16 KIND_N = 5, KIND_B = 6, KIND_R = 7, KIND_Q = 8;
static constexpr u16 KIND_NC = 9, KIND_BC = 10, KIND_RC = 11, KIND_QC = 12;
static constexpr u64 A_FILE = 0x0101010101010101ULL;
static constexpr u64 H_FILE = 0x8080808080808080ULL;
static constexpr u64 RANK_1 = 0x00000000000000FFULL;
static constexpr u64 RANK_2 = 0x000000000000FF00ULL;
static constexpr u64 RANK_3 = 0x0000000000FF0000ULL;
static constexpr u64 RANK_6 = 0x0000FF0000000000ULL;
static constexpr u64 RANK_7 = 0x00FF000000000000ULL;
static constexpr u64 RANK_8 = 0xFF00000000000000ULL;
static constexpr i32 MATE = 30000, MATE_IN_MAX = 29000, DRAW = 0;
static constexpr u8 TT_EXACT = 1, TT_LOWER = 2, TT_UPPER = 3;
static const char* START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

static constexpr i32 PIECE_VAL[6] = {100, 320, 330, 500, 900, 0};
static constexpr i32 PIECE_VAL_EG[6] = {120, 300, 310, 520, 950, 0};

static constexpr i32 PST_MG[384] = {
    0, 0, 0, 0, 0, 0, 0, 0, 50, 50, 50, 50, 50, 50, 50, 50, 10, 10, 20, 30, 30, 20, 10, 10, 5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0, 5, -5, -10, 0, 0, -10, -5, 5, 5, 10, 10, -20, -20, 10, 10, 5, 0, 0, 0, 0, 0, 0, 0, 0,
    -50, -40, -30, -30, -30, -30, -40, -50, -40, -20, 0, 0, 0, 0, -20, -40, -30, 0, 10, 15, 15, 10, 0, -30, -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30, -30, 5, 10, 15, 15, 10, 5, -30, -40, -20, 0, 5, 5, 0, -20, -40, -50, -40, -30, -30, -30, -30, -40, -50,
    -20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 10, 10, 5, 0, -10, -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10, -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -10, -10, -10, -10, -10, -20,
    0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 5, 5, 0, 0, 0,
    -20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 5, 5, 5, 0, -10, -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, 0, -10, 5, 5, 5, 5, 5, 0, -10, -10, 0, 5, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20,
    -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20, -10, -20, -20, -20, -20, -20, -20, -10, 20, 20, 0, 0, 0, 0, 20, 20, 20, 30, 10, 0, 0, 10, 30, 20,
};
static constexpr i32 PST_EG[384] = {
    0, 0, 0, 0, 0, 0, 0, 0, 80, 80, 80, 80, 80, 80, 80, 80, 30, 30, 40, 50, 50, 40, 30, 30, 20, 20, 20, 30, 30, 20, 20, 20,
    10, 10, 10, 20, 20, 10, 10, 10, 5, 5, 5, 10, 10, 5, 5, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    -40, -30, -20, -20, -20, -20, -30, -40, -30, -10, 0, 5, 5, 0, -10, -30, -20, 0, 10, 15, 15, 10, 0, -20, -20, 5, 15, 20, 20, 15, 5, -20,
    -20, 0, 15, 20, 20, 15, 0, -20, -20, 5, 10, 15, 15, 10, 5, -20, -30, -10, 0, 5, 5, 0, -10, -30, -40, -30, -20, -20, -20, -20, -30, -40,
    -20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 10, 10, 5, 0, -10, -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10, -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -10, -10, -10, -10, -10, -20,
    0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 5, 5, 0, 0, 0,
    -20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 5, 5, 5, 5, 0, -10, -10, 5, 5, 10, 10, 5, 5, -10, 0, 0, 10, 15, 15, 10, 0, 0,
    -5, 0, 10, 15, 15, 10, 0, -5, -10, 0, 5, 10, 10, 5, 0, -10, -10, 0, 0, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20,
    -50, -40, -30, -20, -20, -30, -40, -50, -30, -20, -10, 0, 0, -10, -20, -30, -30, -10, 20, 30, 30, 20, -10, -30, -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30, -30, -10, 10, 20, 20, 10, -10, -30, -30, -30, 0, 0, 0, 0, -30, -30, -50, -30, -30, -30, -30, -30, -30, -50,
};

static constexpr u64 ROOK_MAGIC[64] = {
    0x0080008040002010ULL,
    0x0180200140008032ULL,
    0x0880100220008881ULL,
    0x0480040801100080ULL,
    0x0480040102800800ULL,
    0x5200010402001008ULL,
    0x9280010012000080ULL,
    0x08800140ba800100ULL,
    0x0074800026804000ULL,
    0x2048401000402000ULL,
    0x0002801000802001ULL,
    0x00020010200c4200ULL,
    0x0009001100080005ULL,
    0x0200800400800200ULL,
    0x4004009002214408ULL,
    0x400100004e228300ULL,
    0x1100228000400380ULL,
    0x007001c000200240ULL,
    0x0020048020100480ULL,
    0x0008210010000900ULL,
    0x4008008004008008ULL,
    0x1082008004000280ULL,
    0x4224040001484210ULL,
    0x0004020000412084ULL,
    0x0040400080208004ULL,
    0x0440200880400081ULL,
    0x1081001100402000ULL,
    0x8901000900100020ULL,
    0x0988001100090500ULL,
    0x2022000200040810ULL,
    0x0804280400025081ULL,
    0x0160050200044094ULL,
    0x1000400082800024ULL,
    0x6020201000c00040ULL,
    0x0810002400200800ULL,
    0x4100250009001000ULL,
    0x0818000880800402ULL,
    0x0900800200800400ULL,
    0x000a100224008801ULL,
    0x8900040846000081ULL,
    0x0480008140018028ULL,
    0x0840004100810022ULL,
    0x00c0200011010040ULL,
    0x23d0000800828010ULL,
    0x50020020100a0004ULL,
    0x1440401004080120ULL,
    0x0021000200010004ULL,
    0x4011035902820014ULL,
    0x2010800040002080ULL,
    0x0004211048820200ULL,
    0x0200801000200880ULL,
    0x8281782500100100ULL,
    0x0402002010048a00ULL,
    0x4422020080040080ULL,
    0x0a000802a1100400ULL,
    0x10f000804c090a00ULL,
    0x00428200410015a2ULL,
    0x2000241201024082ULL,
    0x0802a0100a014082ULL,
    0x1000100020080501ULL,
    0x010b001048000403ULL,
    0x000200283023040aULL,
    0x0100215000880204ULL,
    0x40080402854110a2ULL,
};

static constexpr u64 BISHOP_MAGIC[64] = {
    0x4010c20220420202ULL,
    0x020d210a04150101ULL,
    0x0441110921021202ULL,
    0x0204040086080222ULL,
    0x0446161000819a00ULL,
    0x0401046004006000ULL,
    0x0801010120200020ULL,
    0x8400802908201408ULL,
    0x10000a6004040040ULL,
    0x4000108400808208ULL,
    0x0000448404004208ULL,
    0x040008c200300000ULL,
    0x0420811040200010ULL,
    0xc08028282410020cULL,
    0x0000008410021000ULL,
    0x240c8d0241308800ULL,
    0x4020001044012801ULL,
    0x4044140810040451ULL,
    0x0808004400440008ULL,
    0x4080800802004100ULL,
    0x0102100401040280ULL,
    0x0400408e02422020ULL,
    0x4000881108011040ULL,
    0x01008222004d4800ULL,
    0x1818200004609284ULL,
    0x1004040021010400ULL,
    0xa403480004080a30ULL,
    0x000100418c040002ULL,
    0x8400840008802008ULL,
    0xb0010e0063080100ULL,
    0x080208801c00b820ULL,
    0x000a002800440220ULL,
    0x2010048408101020ULL,
    0x0008111101082200ULL,
    0x1000403001020400ULL,
    0x0000042008240100ULL,
    0x2440004100401100ULL,
    0x2004a40100019000ULL,
    0x02024a4c00044404ULL,
    0x0001040080102225ULL,
    0x0014108405081020ULL,
    0x80120110020988c0ULL,
    0x0801016901003000ULL,
    0x0000004200800800ULL,
    0x0000012012000100ULL,
    0x0044009002102500ULL,
    0x0010040120500400ULL,
    0x0202008106021108ULL,
    0x0886009088090002ULL,
    0x0000421090090001ULL,
    0x0008210241300000ULL,
    0x0103800084042228ULL,
    0x4000022830a4104aULL,
    0x0080401022908008ULL,
    0x0040024202020540ULL,
    0x0028029812082040ULL,
    0x0008450041104050ULL,
    0x0008342101101000ULL,
    0x080420042c020803ULL,
    0xa0000040520a0200ULL,
    0x18001004306a0220ULL,
    0xc000000810108080ULL,
    0x420020041020c900ULL,
    0x0004045004002080ULL,
};

static constexpr u8 CASTLE_MASK[64] = {
    0xFD, 0xFF, 0xFF, 0xFF, 0xFC, 0xFF, 0xFF, 0xFE, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xF7, 0xFF, 0xFF, 0xFF, 0xF3, 0xFF, 0xFF, 0xFB,
};

inline u8 other(u8 c) { return c ^ 1; }
inline u8 piece_of(u8 c, u8 pt) { return c * 6 + pt + 1; }
inline u8 piece_color(u8 p) { return p == EMPTY || p <= 6 ? WHITE : BLACK; }
inline u8 piece_type(u8 p) { return p == EMPTY ? PAWN : (u8)((p - 1) % 6); }
inline int bb_index(u8 c, u8 pt) { return c * 6 + pt; }
inline u64 sq_bb(u64 sq) { return 1ULL << sq; }
inline u64 sq_file(u64 sq) { return sq & 7; }
inline u64 sq_rank(u64 sq) { return sq >> 3; }
inline int popc(u64 b) { return __builtin_popcountll(b); }
inline u64 lsb(u64 b) { return (u64)__builtin_ctzll(b); }
inline u64 pop_lsb(u64& b) {
    u64 s = lsb(b);
    b &= b - 1;
    return s;
}
inline u16 pack_move(u64 from, u64 to, u16 kind) { return (u16)from | ((u16)to << 6) | (kind << 12); }
inline u64 move_from(u16 m) { return m & 63; }
inline u64 move_to(u16 m) { return (m >> 6) & 63; }
inline u16 move_kind(u16 m) { return m >> 12; }
inline bool kind_is_promo(u16 k) { return k >= KIND_N; }
inline bool kind_is_capture(u16 k) {
    return k == KIND_CAPTURE || k == KIND_EP || k == KIND_NC || k == KIND_BC || k == KIND_RC || k == KIND_QC;
}
inline u8 promo_type(u16 k) {
    if (k == KIND_N || k == KIND_NC) return KNIGHT;
    if (k == KIND_B || k == KIND_BC) return BISHOP;
    if (k == KIND_R || k == KIND_RC) return ROOK;
    return QUEEN;
}

struct MoveList {
    u16 m[256];
    u64 n = 0;
    void push(u16 mv) {
        if (n < 256) m[n++] = mv;
    }
};

struct Undo {
    u8 captured, castle, ep, halfmove;
    u64 hash;
};

struct Board {
    u64 bb[12]{};
    u64 occ[2]{};
    u64 all = 0;
    u8 mailbox[64]{};
    u8 king[2]{};
    u8 side = WHITE, castle = 0, ep = EP_NONE, halfmove = 0;
    u16 fullmove = 1;
    u64 hash = 0;
};

struct Rng64 {
    u64 s;
    explicit Rng64(u64 seed) : s(seed == 0 ? 0x9E3779B97F4A7C15ULL : seed) {}
    u64 next() {
        s += 0x9E3779B97F4A7C15ULL;
        u64 z = s;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }
    u64 sparse() { return next() & next() & next(); }
};

u64 shift_by(u64 bb, i64 dfile, i64 drank) {
    u64 out = 0;
    while (bb) {
        u64 sq = pop_lsb(bb);
        i64 f = (i64)sq_file(sq) + dfile;
        i64 r = (i64)sq_rank(sq) + drank;
        if (f >= 0 && f <= 7 && r >= 0 && r <= 7) out |= sq_bb((u64)(r * 8 + f));
    }
    return out;
}
u64 knight_from(u64 sq) {
    u64 b = sq_bb(sq);
    return shift_by(b, 1, 2) | shift_by(b, 1, -2) | shift_by(b, -1, 2) | shift_by(b, -1, -2) | shift_by(b, 2, 1) |
           shift_by(b, 2, -1) | shift_by(b, -2, 1) | shift_by(b, -2, -1);
}
u64 king_from(u64 sq) {
    u64 b = sq_bb(sq);
    return shift_by(b, 1, 0) | shift_by(b, -1, 0) | shift_by(b, 0, 1) | shift_by(b, 0, -1) | shift_by(b, 1, 1) |
           shift_by(b, 1, -1) | shift_by(b, -1, 1) | shift_by(b, -1, -1);
}
u64 pawn_from(u64 sq, u8 color) {
    u64 b = sq_bb(sq);
    return color == WHITE ? (shift_by(b, -1, 1) | shift_by(b, 1, 1)) : (shift_by(b, -1, -1) | shift_by(b, 1, -1));
}
u64 ray_mask(u64 sq, i64 dfile, i64 drank) {
    u64 mask = 0;
    i64 f = (i64)sq_file(sq) + dfile;
    i64 r = (i64)sq_rank(sq) + drank;
    while (f >= 0 && f <= 7 && r >= 0 && r <= 7) {
        i64 nf = f + dfile, nr = r + drank;
        if (nf < 0 || nf > 7 || nr < 0 || nr > 7) break;
        mask |= sq_bb((u64)(r * 8 + f));
        f = nf;
        r = nr;
    }
    return mask;
}
u64 slider_attacks_slow(u64 sq, u64 occ, bool bishop) {
    u64 att = 0;
    i64 dirs[8];
    if (bishop) {
        i64 d[8] = {1, 1, 1, -1, -1, 1, -1, -1};
        memcpy(dirs, d, sizeof d);
    } else {
        i64 d[8] = {1, 0, -1, 0, 0, 1, 0, -1};
        memcpy(dirs, d, sizeof d);
    }
    for (int i = 0; i < 4; i++) {
        i64 df = dirs[i * 2], dr = dirs[i * 2 + 1];
        i64 f = (i64)sq_file(sq) + df, r = (i64)sq_rank(sq) + dr;
        while (f >= 0 && f <= 7 && r >= 0 && r <= 7) {
            u64 s = (u64)(r * 8 + f);
            att |= sq_bb(s);
            if (occ & sq_bb(s)) break;
            f += df;
            r += dr;
        }
    }
    return att;
}
u64 nth_subset(u64 mask, u64 n) {
    u64 occ = 0, i = 0;
    while (mask) {
        u64 sq = pop_lsb(mask);
        if (n & (1ULL << i)) occ |= sq_bb(sq);
        i++;
    }
    return occ;
}
inline u64 magic_index(u64 occ, u64 magic, u8 shift) { return (occ * magic) >> shift; }

u64 passed_mask_of(u64 sq, u8 color) {
    u64 file = sq_file(sq);
    u64 mask = A_FILE << file;
    if (file > 0) mask |= A_FILE << (file - 1);
    if (file < 7) mask |= A_FILE << (file + 1);
    u64 ahead = 0;
    if (color == WHITE) {
        for (u64 i = sq_rank(sq) + 1; i < 8; i++) ahead |= 0xFFULL << (i * 8);
    } else {
        for (u64 i = 0; i < sq_rank(sq); i++) ahead |= 0xFFULL << (i * 8);
    }
    return mask & ahead;
}

u64 find_magic(Rng64& rng, u64 sq, u64 mask, bool bishop) {
    int bits = popc(mask);
    u64 n = 1ULL << bits;
    std::vector<u64> occs(n), atts(n), used(n), used_stamp(n);
    for (u64 i = 0; i < n; i++) {
        occs[i] = nth_subset(mask, i);
        atts[i] = slider_attacks_slow(sq, occs[i], bishop);
    }
    u64 stamp = 1;
    for (;;) {
        u64 magic = rng.sparse();
        if (popc((mask * magic) >> 56) < 6) continue;
        bool ok = true;
        for (u64 j = 0; j < n; j++) {
            u64 idx = magic_index(occs[j], magic, (u8)(64 - bits));
            if (used_stamp[idx] != stamp) {
                used[idx] = atts[j];
                used_stamp[idx] = stamp;
            } else if (used[idx] != atts[j]) {
                ok = false;
                break;
            }
        }
        stamp++;
        if (stamp == 0) {
            stamp = 1;
            std::fill(used_stamp.begin(), used_stamp.end(), 0);
        }
        if (ok) return magic;
    }
}

struct Tables {
    u64 knight[64], king[64], pawn[128];
    u64 rook_mask[64], bishop_mask[64], rook_magic[64], bishop_magic[64];
    u8 rook_shift[64], bishop_shift[64];
    u32 rook_off[64], bishop_off[64];
    std::vector<u64> rook_att, bishop_att;
    u64 passed[128], adj_file[8];
    u64 zob_piece[768], zob_castle[16], zob_ep[8], zob_side;
};

Tables make_tables() {
    Tables t;
    for (u64 sq = 0; sq < 64; sq++) {
        t.knight[sq] = knight_from(sq);
        t.king[sq] = king_from(sq);
        t.pawn[sq] = pawn_from(sq, WHITE);
        t.pawn[64 + sq] = pawn_from(sq, BLACK);
        t.rook_mask[sq] = ray_mask(sq, 1, 0) | ray_mask(sq, -1, 0) | ray_mask(sq, 0, 1) | ray_mask(sq, 0, -1);
        t.bishop_mask[sq] = ray_mask(sq, 1, 1) | ray_mask(sq, 1, -1) | ray_mask(sq, -1, 1) | ray_mask(sq, -1, -1);
        t.passed[sq] = passed_mask_of(sq, WHITE);
        t.passed[64 + sq] = passed_mask_of(sq, BLACK);
    }
    for (u64 f = 0; f < 8; f++) {
        u64 adj = 0;
        if (f > 0) adj |= A_FILE << (f - 1);
        if (f < 7) adj |= A_FILE << (f + 1);
        t.adj_file[f] = adj;
    }
    Rng64 rng(0xC0FFEEF00DBEEFULL);
    for (u64 sq = 0; sq < 64; sq++) {
        u64 rm = t.rook_mask[sq];
        int rbits = popc(rm);
        t.rook_shift[sq] = (u8)(64 - rbits);
        t.rook_magic[sq] = ROOK_MAGIC[sq];
        t.rook_off[sq] = (u32)t.rook_att.size();
        u64 rn = 1ULL << rbits;
        t.rook_att.resize(t.rook_att.size() + rn);
        for (u64 k = 0; k < rn; k++) {
            u64 occ = nth_subset(rm, k);
            t.rook_att[t.rook_off[sq] + magic_index(occ, t.rook_magic[sq], t.rook_shift[sq])] =
                slider_attacks_slow(sq, occ, false);
        }
        u64 bm = t.bishop_mask[sq];
        int bbits = popc(bm);
        t.bishop_shift[sq] = (u8)(64 - bbits);
        t.bishop_magic[sq] = BISHOP_MAGIC[sq];
        t.bishop_off[sq] = (u32)t.bishop_att.size();
        u64 bn = 1ULL << bbits;
        t.bishop_att.resize(t.bishop_att.size() + bn);
        for (u64 k = 0; k < bn; k++) {
            u64 occ = nth_subset(bm, k);
            t.bishop_att[t.bishop_off[sq] + magic_index(occ, t.bishop_magic[sq], t.bishop_shift[sq])] =
                slider_attacks_slow(sq, occ, true);
        }
    }
    for (int i = 0; i < 768; i++) t.zob_piece[i] = rng.next();
    for (int i = 0; i < 16; i++) t.zob_castle[i] = rng.next();
    for (int i = 0; i < 8; i++) t.zob_ep[i] = rng.next();
    t.zob_side = rng.next();
    return t;
}

inline u64 rook_attacks(const Tables& t, u64 sq, u64 occ) {
    u64 mask = t.rook_mask[sq];
    u64 idx = t.rook_off[sq] + magic_index(occ & mask, t.rook_magic[sq], t.rook_shift[sq]);
    return t.rook_att[idx];
}
inline u64 bishop_attacks(const Tables& t, u64 sq, u64 occ) {
    u64 mask = t.bishop_mask[sq];
    u64 idx = t.bishop_off[sq] + magic_index(occ & mask, t.bishop_magic[sq], t.bishop_shift[sq]);
    return t.bishop_att[idx];
}
inline u64 queen_attacks(const Tables& t, u64 sq, u64 occ) { return rook_attacks(t, sq, occ) | bishop_attacks(t, sq, occ); }
inline u64 pawn_attacks_sq(const Tables& t, u64 sq, u8 color) { return t.pawn[color * 64 + sq]; }
inline u64 zob_piece(const Tables& t, u8 piece, u64 sq) { return t.zob_piece[(piece - 1) * 64 + sq]; }

void place(Board& b, const Tables& t, u64 sq, u8 piece) {
    if (piece == EMPTY) return;
    u8 color = piece_color(piece), ptype = piece_type(piece);
    u64 bit = sq_bb(sq);
    b.bb[bb_index(color, ptype)] |= bit;
    b.occ[color] |= bit;
    b.all |= bit;
    b.mailbox[sq] = piece;
    if (ptype == KING) b.king[color] = (u8)sq;
    b.hash ^= zob_piece(t, piece, sq);
}
u8 clear_sq(Board& b, const Tables& t, u64 sq) {
    u8 piece = b.mailbox[sq];
    if (piece == EMPTY) return EMPTY;
    u8 color = piece_color(piece), ptype = piece_type(piece);
    u64 bit = sq_bb(sq);
    b.bb[bb_index(color, ptype)] ^= bit;
    b.occ[color] ^= bit;
    b.all ^= bit;
    b.mailbox[sq] = EMPTY;
    b.hash ^= zob_piece(t, piece, sq);
    return piece;
}
u64 hash_extras(const Board& b, const Tables& t) {
    u64 h = t.zob_castle[b.castle];
    if (b.ep != EP_NONE) h ^= t.zob_ep[sq_file(b.ep)];
    if (b.side == BLACK) h ^= t.zob_side;
    return h;
}
void recompute_hash(Board& b, const Tables& t) {
    b.hash = 0;
    for (u64 sq = 0; sq < 64; sq++)
        if (b.mailbox[sq] != EMPTY) b.hash ^= zob_piece(t, b.mailbox[sq], sq);
    b.hash ^= hash_extras(b, t);
}

u8 piece_from_fen(char ch) {
    switch (ch) {
        case 'P': return piece_of(WHITE, PAWN);
        case 'N': return piece_of(WHITE, KNIGHT);
        case 'B': return piece_of(WHITE, BISHOP);
        case 'R': return piece_of(WHITE, ROOK);
        case 'Q': return piece_of(WHITE, QUEEN);
        case 'K': return piece_of(WHITE, KING);
        case 'p': return piece_of(BLACK, PAWN);
        case 'n': return piece_of(BLACK, KNIGHT);
        case 'b': return piece_of(BLACK, BISHOP);
        case 'r': return piece_of(BLACK, ROOK);
        case 'q': return piece_of(BLACK, QUEEN);
        case 'k': return piece_of(BLACK, KING);
        default: return EMPTY;
    }
}
char fen_char(u8 p) {
    const char* s = " PNBRQKpnbrqk";
    return p < 13 ? s[p] : ' ';
}

bool parse_sq(const std::string& text, u64& out) {
    if (text.size() < 2) return false;
    char f = text[0], r = text[1];
    if (f < 'a' || f > 'h' || r < '1' || r > '8') return false;
    out = (u64)(f - 'a') + (u64)(r - '1') * 8;
    return true;
}
std::string sq_name(u64 sq) {
    std::string s;
    s += (char)('a' + sq_file(sq));
    s += (char)('1' + sq_rank(sq));
    return s;
}
std::string move_uci(u16 m) {
    std::string s = sq_name(move_from(m)) + sq_name(move_to(m));
    u16 k = move_kind(m);
    if (kind_is_promo(k)) {
        u8 p = promo_type(k);
        s += p == KNIGHT ? 'n' : p == BISHOP ? 'b' : p == ROOK ? 'r' : 'q';
    }
    return s;
}

bool parse_fen(const std::string& fen, const Tables& t, Board& b) {
    b = Board{};
    size_t i = 0;
    i64 rank = 7, file = 0;
    while (i < fen.size()) {
        char ch = fen[i];
        if (ch == ' ') break;
        if (ch == '/') {
            if (file != 8 || rank <= 0) return false;
            rank--;
            file = 0;
            i++;
            continue;
        }
        if (ch >= '1' && ch <= '8') {
            file += ch - '0';
            if (file > 8) return false;
            i++;
            continue;
        }
        u8 p = piece_from_fen(ch);
        if (p == EMPTY || file < 0 || file > 7 || rank < 0 || rank > 7) return false;
        place(b, t, (u64)(rank * 8 + file), p);
        file++;
        i++;
    }
    if (rank != 0 || file != 8) return false;
    auto token = [&](std::string& tok) {
        while (i < fen.size() && fen[i] == ' ') i++;
        size_t s = i;
        while (i < fen.size() && fen[i] != ' ') i++;
        tok = fen.substr(s, i - s);
    };
    std::string side_tok, cast_tok, ep_tok, hm_tok, fm_tok;
    token(side_tok);
    if (side_tok == "w")
        b.side = WHITE;
    else if (side_tok == "b")
        b.side = BLACK;
    else
        return false;
    token(cast_tok);
    b.castle = 0;
    if (cast_tok != "-") {
        for (char c : cast_tok) {
            if (c == 'K')
                b.castle |= WK_CASTLE;
            else if (c == 'Q')
                b.castle |= WQ_CASTLE;
            else if (c == 'k')
                b.castle |= BK_CASTLE;
            else if (c == 'q')
                b.castle |= BQ_CASTLE;
            else
                return false;
        }
    }
    token(ep_tok);
    if (ep_tok == "-" || ep_tok.empty())
        b.ep = EP_NONE;
    else {
        u64 sq;
        if (!parse_sq(ep_tok, sq)) return false;
        b.ep = (u8)sq;
    }
    token(hm_tok);
    if (hm_tok.empty()) {
        b.halfmove = 0;
        b.fullmove = 1;
    } else {
        unsigned long hm = strtoul(hm_tok.c_str(), nullptr, 10);
        if (hm > 255) return false;
        b.halfmove = (u8)hm;
        token(fm_tok);
        if (fm_tok.empty())
            b.fullmove = 1;
        else {
            unsigned long fm = strtoul(fm_tok.c_str(), nullptr, 10);
            if (fm == 0 || fm > 65535) return false;
            b.fullmove = (u16)fm;
        }
    }
    if (b.king[0] == 0 && b.mailbox[0] != piece_of(WHITE, KING)) {
        bool found = false;
        for (u64 s = 0; s < 64; s++)
            if (b.mailbox[s] == piece_of(WHITE, KING)) {
                b.king[0] = (u8)s;
                found = true;
                break;
            }
        if (!found) return false;
    }
    if (b.mailbox[b.king[1]] != piece_of(BLACK, KING)) {
        bool found = false;
        for (u64 s = 0; s < 64; s++)
            if (b.mailbox[s] == piece_of(BLACK, KING)) {
                b.king[1] = (u8)s;
                found = true;
                break;
            }
        if (!found) return false;
    }
    recompute_hash(b, t);
    return true;
}

Board startpos(const Tables& t) {
    Board b;
    parse_fen(START_FEN, t, b);
    return b;
}

std::string to_fen(const Board& b) {
    std::string out;
    for (i64 rank = 7; rank >= 0; rank--) {
        int empty = 0;
        for (i64 file = 0; file < 8; file++) {
            u8 p = b.mailbox[rank * 8 + file];
            if (p == EMPTY)
                empty++;
            else {
                if (empty) {
                    out += (char)('0' + empty);
                    empty = 0;
                }
                out += fen_char(p);
            }
        }
        if (empty) out += (char)('0' + empty);
        if (rank > 0) out += '/';
    }
    out += b.side == WHITE ? " w " : " b ";
    if (!b.castle)
        out += '-';
    else {
        if (b.castle & WK_CASTLE) out += 'K';
        if (b.castle & WQ_CASTLE) out += 'Q';
        if (b.castle & BK_CASTLE) out += 'k';
        if (b.castle & BQ_CASTLE) out += 'q';
    }
    out += ' ';
    out += b.ep == EP_NONE ? std::string("-") : sq_name(b.ep);
    out += ' ';
    out += std::to_string(b.halfmove);
    out += ' ';
    out += std::to_string(b.fullmove);
    return out;
}

bool square_attacked(const Board& b, const Tables& t, u64 sq, u8 by) {
    if (b.bb[bb_index(by, PAWN)] & pawn_attacks_sq(t, sq, other(by))) return true;
    if (b.bb[bb_index(by, KNIGHT)] & t.knight[sq]) return true;
    if (b.bb[bb_index(by, KING)] & t.king[sq]) return true;
    u64 bishops = b.bb[bb_index(by, BISHOP)] | b.bb[bb_index(by, QUEEN)];
    if (bishops & bishop_attacks(t, sq, b.all)) return true;
    u64 rooks = b.bb[bb_index(by, ROOK)] | b.bb[bb_index(by, QUEEN)];
    if (rooks & rook_attacks(t, sq, b.all)) return true;
    return false;
}
bool in_check(const Board& b, const Tables& t) { return square_attacked(b, t, b.king[b.side], other(b.side)); }

Undo make_move(Board& b, const Tables& t, u16 mv) {
    u64 from = move_from(mv), to = move_to(mv);
    u16 kind = move_kind(mv);
    u8 us = b.side, them = other(us);
    Undo undo{EMPTY, b.castle, b.ep, b.halfmove, b.hash};
    b.hash ^= hash_extras(b, t);
    if (b.ep != EP_NONE) b.ep = EP_NONE;
    u8 piece = b.mailbox[from];
    if (piece_type(piece) == PAWN || kind_is_capture(kind))
        b.halfmove = 0;
    else
        b.halfmove++;
    if (kind == KIND_EP) {
        u64 cap_sq = us == WHITE ? to - 8 : to + 8;
        undo.captured = clear_sq(b, t, cap_sq);
        clear_sq(b, t, from);
        place(b, t, to, piece);
    } else if (kind == KIND_CASTLE) {
        clear_sq(b, t, from);
        place(b, t, to, piece);
        if (to == 6) {
            clear_sq(b, t, 7);
            place(b, t, 5, piece_of(WHITE, ROOK));
        } else if (to == 2) {
            clear_sq(b, t, 0);
            place(b, t, 3, piece_of(WHITE, ROOK));
        } else if (to == 62) {
            clear_sq(b, t, 63);
            place(b, t, 61, piece_of(BLACK, ROOK));
        } else {
            clear_sq(b, t, 56);
            place(b, t, 59, piece_of(BLACK, ROOK));
        }
    } else {
        if (kind_is_capture(kind)) undo.captured = clear_sq(b, t, to);
        clear_sq(b, t, from);
        if (kind_is_promo(kind))
            place(b, t, to, piece_of(us, promo_type(kind)));
        else
            place(b, t, to, piece);
        if (kind == KIND_DOUBLE) b.ep = (u8)(us == WHITE ? from + 8 : from - 8);
    }
    b.castle &= CASTLE_MASK[from];
    b.castle &= CASTLE_MASK[to];
    if (us == BLACK) b.fullmove++;
    b.side = them;
    b.hash ^= hash_extras(b, t);
    return undo;
}

void unmake_move(Board& b, const Tables& t, u16 mv, Undo undo) {
    u64 from = move_from(mv), to = move_to(mv);
    u16 kind = move_kind(mv);
    u8 us = other(b.side);
    if (us == BLACK) b.fullmove--;
    b.side = us;
    b.castle = undo.castle;
    b.ep = undo.ep;
    b.halfmove = undo.halfmove;
    if (kind == KIND_CASTLE) {
        u8 piece = b.mailbox[to];
        clear_sq(b, t, to);
        place(b, t, from, piece);
        if (to == 6) {
            clear_sq(b, t, 5);
            place(b, t, 7, piece_of(WHITE, ROOK));
        } else if (to == 2) {
            clear_sq(b, t, 3);
            place(b, t, 0, piece_of(WHITE, ROOK));
        } else if (to == 62) {
            clear_sq(b, t, 61);
            place(b, t, 63, piece_of(BLACK, ROOK));
        } else {
            clear_sq(b, t, 59);
            place(b, t, 56, piece_of(BLACK, ROOK));
        }
    } else if (kind == KIND_EP) {
        u8 piece = b.mailbox[to];
        clear_sq(b, t, to);
        place(b, t, from, piece);
        place(b, t, us == WHITE ? to - 8 : to + 8, undo.captured);
    } else {
        u8 mover = b.mailbox[to];
        clear_sq(b, t, to);
        if (kind_is_promo(kind))
            place(b, t, from, piece_of(us, PAWN));
        else
            place(b, t, from, mover);
        if (undo.captured != EMPTY) place(b, t, to, undo.captured);
    }
    b.hash = undo.hash;
}

void add_promos(MoveList& list, u64 from, u64 to, bool cap) {
    if (cap) {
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

void gen_pawns(const Board& b, MoveList& list, u8 us, u64 them_occ, u64 empty) {
    u64 pawns = b.bb[bb_index(us, PAWN)];
    if (us == WHITE) {
        u64 single = (pawns << 8) & empty;
        u64 doubles = ((single & RANK_3) << 8) & empty;
        u64 west = ((pawns & ~A_FILE) << 7) & them_occ;
        u64 east = ((pawns & ~H_FILE) << 9) & them_occ;
        u64 bits = single;
        while (bits) {
            u64 to = pop_lsb(bits), from = to - 8;
            if (sq_rank(to) == 7)
                add_promos(list, from, to, false);
            else
                list.push(pack_move(from, to, KIND_QUIET));
        }
        bits = doubles;
        while (bits) {
            u64 to = pop_lsb(bits);
            list.push(pack_move(to - 16, to, KIND_DOUBLE));
        }
        bits = west;
        while (bits) {
            u64 to = pop_lsb(bits), from = to - 7;
            if (sq_rank(to) == 7)
                add_promos(list, from, to, true);
            else
                list.push(pack_move(from, to, KIND_CAPTURE));
        }
        bits = east;
        while (bits) {
            u64 to = pop_lsb(bits), from = to - 9;
            if (sq_rank(to) == 7)
                add_promos(list, from, to, true);
            else
                list.push(pack_move(from, to, KIND_CAPTURE));
        }
        if (b.ep != EP_NONE) {
            u64 to = b.ep, epb = sq_bb(to);
            if (((pawns & ~A_FILE) << 7) & epb) list.push(pack_move(to - 7, to, KIND_EP));
            if (((pawns & ~H_FILE) << 9) & epb) list.push(pack_move(to - 9, to, KIND_EP));
        }
    } else {
        u64 single = (pawns >> 8) & empty;
        u64 doubles = ((single & RANK_6) >> 8) & empty;
        u64 west = ((pawns & ~A_FILE) >> 9) & them_occ;
        u64 east = ((pawns & ~H_FILE) >> 7) & them_occ;
        u64 bits = single;
        while (bits) {
            u64 to = pop_lsb(bits), from = to + 8;
            if (sq_rank(to) == 0)
                add_promos(list, from, to, false);
            else
                list.push(pack_move(from, to, KIND_QUIET));
        }
        bits = doubles;
        while (bits) {
            u64 to = pop_lsb(bits);
            list.push(pack_move(to + 16, to, KIND_DOUBLE));
        }
        bits = west;
        while (bits) {
            u64 to = pop_lsb(bits), from = to + 9;
            if (sq_rank(to) == 0)
                add_promos(list, from, to, true);
            else
                list.push(pack_move(from, to, KIND_CAPTURE));
        }
        bits = east;
        while (bits) {
            u64 to = pop_lsb(bits), from = to + 7;
            if (sq_rank(to) == 0)
                add_promos(list, from, to, true);
            else
                list.push(pack_move(from, to, KIND_CAPTURE));
        }
        if (b.ep != EP_NONE) {
            u64 to = b.ep, epb = sq_bb(to);
            if (((pawns & ~A_FILE) >> 9) & epb) list.push(pack_move(to + 9, to, KIND_EP));
            if (((pawns & ~H_FILE) >> 7) & epb) list.push(pack_move(to + 7, to, KIND_EP));
        }
    }
}

void gen_from_map(MoveList& list, u64 from, u64 targets, u64 them_occ) {
    while (targets) {
        u64 to = pop_lsb(targets);
        list.push(pack_move(from, to, (sq_bb(to) & them_occ) ? KIND_CAPTURE : KIND_QUIET));
    }
}

void gen_castles(const Board& b, const Tables& t, MoveList& list, u8 us) {
    if (square_attacked(b, t, b.king[us], other(us))) return;
    if (us == WHITE) {
        if ((b.castle & WK_CASTLE) && (b.all & 0x60) == 0 && !square_attacked(b, t, 5, BLACK) &&
            !square_attacked(b, t, 6, BLACK))
            list.push(pack_move(4, 6, KIND_CASTLE));
        if ((b.castle & WQ_CASTLE) && (b.all & 0x0E) == 0 && !square_attacked(b, t, 3, BLACK) &&
            !square_attacked(b, t, 2, BLACK))
            list.push(pack_move(4, 2, KIND_CASTLE));
    } else {
        if ((b.castle & BK_CASTLE) && (b.all & 0x6000000000000000ULL) == 0 && !square_attacked(b, t, 61, WHITE) &&
            !square_attacked(b, t, 62, WHITE))
            list.push(pack_move(60, 62, KIND_CASTLE));
        if ((b.castle & BQ_CASTLE) && (b.all & 0x0E00000000000000ULL) == 0 && !square_attacked(b, t, 59, WHITE) &&
            !square_attacked(b, t, 58, WHITE))
            list.push(pack_move(60, 58, KIND_CASTLE));
    }
}

void gen_pseudo(const Board& b, const Tables& t, MoveList& list) {
    u8 us = b.side, them = other(us);
    u64 them_occ = b.occ[them], empty = ~b.all, not_us = ~b.occ[us];
    gen_pawns(b, list, us, them_occ, empty);
    u64 kn = b.bb[bb_index(us, KNIGHT)];
    while (kn) {
        u64 from = pop_lsb(kn);
        gen_from_map(list, from, t.knight[from] & not_us, them_occ);
    }
    u64 bi = b.bb[bb_index(us, BISHOP)];
    while (bi) {
        u64 from = pop_lsb(bi);
        gen_from_map(list, from, bishop_attacks(t, from, b.all) & not_us, them_occ);
    }
    u64 ro = b.bb[bb_index(us, ROOK)];
    while (ro) {
        u64 from = pop_lsb(ro);
        gen_from_map(list, from, rook_attacks(t, from, b.all) & not_us, them_occ);
    }
    u64 qu = b.bb[bb_index(us, QUEEN)];
    while (qu) {
        u64 from = pop_lsb(qu);
        gen_from_map(list, from, queen_attacks(t, from, b.all) & not_us, them_occ);
    }
    u64 ks = b.king[us];
    gen_from_map(list, ks, t.king[ks] & not_us, them_occ);
    gen_castles(b, t, list, us);
}

void gen_captures(const Board& b, const Tables& t, MoveList& list) {
    u8 us = b.side, them = other(us);
    u64 them_occ = b.occ[them];
    gen_pawns(b, list, us, them_occ, 0);
    u64 kn = b.bb[bb_index(us, KNIGHT)];
    while (kn) {
        u64 from = pop_lsb(kn);
        gen_from_map(list, from, t.knight[from] & them_occ, them_occ);
    }
    u64 bi = b.bb[bb_index(us, BISHOP)];
    while (bi) {
        u64 from = pop_lsb(bi);
        gen_from_map(list, from, bishop_attacks(t, from, b.all) & them_occ, them_occ);
    }
    u64 ro = b.bb[bb_index(us, ROOK)];
    while (ro) {
        u64 from = pop_lsb(ro);
        gen_from_map(list, from, rook_attacks(t, from, b.all) & them_occ, them_occ);
    }
    u64 qu = b.bb[bb_index(us, QUEEN)];
    while (qu) {
        u64 from = pop_lsb(qu);
        gen_from_map(list, from, queen_attacks(t, from, b.all) & them_occ, them_occ);
    }
    u64 ks = b.king[us];
    gen_from_map(list, ks, t.king[ks] & them_occ, them_occ);
}

bool is_legal_move(Board& b, const Tables& t, u16 mv) {
    u8 us = b.side, them = other(us);
    u8 dest = b.mailbox[move_to(mv)];
    if (dest != EMPTY && piece_type(dest) == KING) return false;
    Undo u = make_move(b, t, mv);
    u64 ksq = b.king[us];
    bool ok = b.mailbox[ksq] == piece_of(us, KING) && !square_attacked(b, t, ksq, them);
    unmake_move(b, t, mv, u);
    return ok;
}

void gen_legal(Board& b, const Tables& t, MoveList& list) {
    MoveList raw;
    gen_pseudo(b, t, raw);
    for (u64 i = 0; i < raw.n; i++)
        if (is_legal_move(b, t, raw.m[i])) list.push(raw.m[i]);
}

u64 perft(Board& b, const Tables& t, u64 depth) {
    if (depth == 0) return 1;
    MoveList list;
    gen_legal(b, t, list);
    if (depth == 1) return list.n;
    u64 nodes = 0;
    for (u64 i = 0; i < list.n; i++) {
        Undo u = make_move(b, t, list.m[i]);
        nodes += perft(b, t, depth - 1);
        unmake_move(b, t, list.m[i], u);
    }
    return nodes;
}

bool parse_uci_move(Board b, const Tables& t, const std::string& text, u16& out) {
    if (text.size() < 4) return false;
    u64 f, dest;
    if (!parse_sq(text.substr(0, 2), f) || !parse_sq(text.substr(2, 2), dest)) return false;
    char promo = text.size() >= 5 ? text[4] : 0;
    MoveList list;
    gen_legal(b, t, list);
    for (u64 i = 0; i < list.n; i++) {
        u16 mv = list.m[i];
        if (move_from(mv) == f && move_to(mv) == dest) {
            u16 k = move_kind(mv);
            if (kind_is_promo(k)) {
                u8 pt = promo_type(k);
                if (promo == 'n' && pt == KNIGHT) {
                    out = mv;
                    return true;
                }
                if (promo == 'b' && pt == BISHOP) {
                    out = mv;
                    return true;
                }
                if (promo == 'r' && pt == ROOK) {
                    out = mv;
                    return true;
                }
                if (promo == 'q' && pt == QUEEN) {
                    out = mv;
                    return true;
                }
                if (promo == 0 && pt == QUEEN) {
                    out = mv;
                    return true;
                }
            } else if (promo == 0) {
                out = mv;
                return true;
            }
        }
    }
    return false;
}

u64 rel_sq(u64 sq, u8 color) { return color == WHITE ? sq ^ 56 : sq; }
i32 phase_of(const Board& b) {
    int n = popc(b.bb[bb_index(WHITE, KNIGHT)] | b.bb[bb_index(BLACK, KNIGHT)]);
    int bi = popc(b.bb[bb_index(WHITE, BISHOP)] | b.bb[bb_index(BLACK, BISHOP)]);
    int r = popc(b.bb[bb_index(WHITE, ROOK)] | b.bb[bb_index(BLACK, ROOK)]);
    int q = popc(b.bb[bb_index(WHITE, QUEEN)] | b.bb[bb_index(BLACK, QUEEN)]);
    int p = n + bi + r * 2 + q * 4;
    return p > 24 ? 24 : p;
}
bool isolated(u64 pawns, const Tables& t, u64 file) { return (pawns & t.adj_file[file]) == 0; }
bool passed(u64 enemy, const Tables& t, u64 sq, u8 color) { return (enemy & t.passed[color * 64 + sq]) == 0; }

void eval_side(const Board& b, const Tables& t, u8 color, i32& mg, i32& eg) {
    mg = 0;
    eg = 0;
    u64 ours_pawns = b.bb[bb_index(color, PAWN)];
    u64 theirs_pawns = b.bb[bb_index(other(color), PAWN)];
    for (u8 pt = 0; pt < 6; pt++) {
        u64 bits = b.bb[bb_index(color, pt)];
        while (bits) {
            u64 sq = pop_lsb(bits);
            mg += PIECE_VAL[pt];
            eg += PIECE_VAL_EG[pt];
            u64 rs = rel_sq(sq, color);
            u64 idx = pt * 64 + rs;
            mg += PST_MG[idx];
            eg += PST_EG[idx];
            if (pt == PAWN) {
                u64 f = sq_file(sq);
                if (isolated(ours_pawns, t, f)) {
                    mg -= 12;
                    eg -= 18;
                }
                if (ours_pawns & (A_FILE << f) & (sq_bb(sq) - 1)) {
                    mg -= 8;
                    eg -= 12;
                }
                if (passed(theirs_pawns, t, sq, color)) {
                    u64 rr = color == WHITE ? sq_rank(sq) : 7 - sq_rank(sq);
                    mg += (i32)(rr * 8);
                    eg += (i32)(rr * 14);
                }
            } else if (pt == KING) {
                i32 shield = 0;
                if (color == WHITE)
                    shield = popc(ours_pawns & t.king[sq] & RANK_2);
                else
                    shield = popc(ours_pawns & t.king[sq] & RANK_7);
                mg += shield * 8;
                if ((ours_pawns & (A_FILE << sq_file(sq))) == 0) mg -= 16;
                u64 eq = b.bb[bb_index(other(color), QUEEN)];
                while (eq) {
                    u64 qsq = pop_lsb(eq);
                    i64 df = (i64)sq_file(sq) - (i64)sq_file(qsq);
                    i64 dr = (i64)sq_rank(sq) - (i64)sq_rank(qsq);
                    if (df < 0) df = -df;
                    if (dr < 0) dr = -dr;
                    i64 cheb = df > dr ? df : dr;
                    mg -= (i32)((7 - cheb) * 4);
                }
            } else {
                u64 att = pt == KNIGHT ? t.knight[sq]
                                       : pt == BISHOP ? bishop_attacks(t, sq, b.all)
                                                      : pt == ROOK ? rook_attacks(t, sq, b.all) : queen_attacks(t, sq, b.all);
                i32 mob = popc(att & ~b.occ[color]);
                mg += mob * 2;
                eg += mob;
            }
        }
    }
    if (popc(b.bb[bb_index(color, BISHOP)]) >= 2) {
        mg += 28;
        eg += 42;
    }
}

i32 eval_board(const Board& b, const Tables& t) {
    i32 wmg, weg, bmg, beg;
    eval_side(b, t, WHITE, wmg, weg);
    eval_side(b, t, BLACK, bmg, beg);
    i32 ph = phase_of(b);
    i32 mix = ((wmg - bmg) * ph + (weg - beg) * (24 - ph)) / 24;
    return b.side == WHITE ? mix : -mix;
}

bool insufficient_material(const Board& b) {
    if (b.bb[bb_index(WHITE, PAWN)] | b.bb[bb_index(BLACK, PAWN)] | b.bb[bb_index(WHITE, ROOK)] | b.bb[bb_index(BLACK, ROOK)] |
        b.bb[bb_index(WHITE, QUEEN)] | b.bb[bb_index(BLACK, QUEEN)])
        return false;
    int wn = popc(b.bb[bb_index(WHITE, KNIGHT)]), bn = popc(b.bb[bb_index(BLACK, KNIGHT)]);
    int wb = popc(b.bb[bb_index(WHITE, BISHOP)]), bb_n = popc(b.bb[bb_index(BLACK, BISHOP)]);
    int minors = wn + bn + wb + bb_n;
    return minors <= 1 || (minors == 2 && wn + bn == 2);
}

bool is_draw(const Board& b, const u64* hist, u64 hist_n) {
    if (b.halfmove >= 100) return true;
    if (insufficient_material(b)) return true;
    u64 reps = 0;
    for (u64 i = 0; i < hist_n; i++)
        if (hist[i] == b.hash) {
            reps++;
            if (reps >= 2) return true;
        }
    return false;
}

struct TTEntry {
    u64 key = 0;
    u16 mv = 0;
    int16_t score = 0;
    int8_t depth = 0;
    u8 flag = 0;
};
struct TT {
    std::vector<TTEntry> entries;
    u64 mask;
    explicit TT(u64 mb) {
        u64 bytes = mb == 0 ? 16 * 1024 * 1024 : mb * 1024 * 1024;
        u64 n = bytes / 16, p = 1;
        while (p * 2 <= n) p *= 2;
        entries.assign(p, TTEntry{});
        mask = p - 1;
    }
    void clear() { std::fill(entries.begin(), entries.end(), TTEntry{}); }
    u64 size() const { return mask + 1; }
    TTEntry probe(u64 key) const { return entries[key & mask]; }
    void store(u64 key, u16 mv, i32 score, i32 depth, u8 flag) {
        u64 idx = key & mask;
        TTEntry cur = entries[idx];
        if (cur.flag != 0 && cur.key == key && cur.depth > depth) return;
        i32 s = score > 32000 ? 32000 : score < -32000 ? -32000 : score;
        entries[idx] = TTEntry{key, mv, (int16_t)s, (int8_t)depth, flag};
    }
};

struct SearchLimits {
    u64 depth = 64, nodes = 0, movetime_ms = 0, time_ms = 0, inc_ms = 0;
    bool infinite = false;
    bool trace = false;
};
struct Search {
    u64 nodes = 0, start_ns = 0, limit_ns = 0, node_limit = 0, ply = 0, stack_n = 1;
    bool stop = false;
    bool trace = false;
    u16 killers[128]{};
    i32 history[4096]{};
    u64 stack[512]{};
    u16 best = 0;
};

u64 now_ns() {
    return (u64)std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

Search make_search(SearchLimits limits, const u64* hist, u64 hist_n, u64 hash) {
    u64 now = now_ns();
    u64 budget_ms = 0;
    if (limits.movetime_ms > 0)
        budget_ms = limits.movetime_ms;
    else if (limits.time_ms > 0) {
        u64 share = limits.time_ms / 30 + limits.inc_ms * 3 / 4;
        budget_ms = share + 15 >= limits.time_ms ? limits.time_ms - 10 : share;
        if (budget_ms < 5) budget_ms = 5;
    }
    u64 limit_ns = 0;
    if (!(limits.infinite && limits.movetime_ms == 0 && limits.time_ms == 0) && budget_ms != 0)
        limit_ns = now + budget_ms * 1000000ULL;
    Search s;
    s.start_ns = now;
    s.limit_ns = limit_ns;
    s.node_limit = limits.nodes;
    if (hist && hist_n) {
        u64 keep = 448;
        u64 start = hist_n > keep ? hist_n - keep : 0;
        u64 n = hist_n - start;
        for (u64 i = 0; i < n; i++) s.stack[i] = hist[start + i];
        s.stack_n = n;
    } else {
        s.stack[0] = hash;
        s.stack_n = 1;
    }
    s.trace = limits.trace;
    return s;
}

bool hist_push(Search& s, u64 h) {
    if (s.stack_n < 512) {
        s.stack[s.stack_n++] = h;
        return true;
    }
    return false;
}
void hist_pop(Search& s, bool pushed) {
    if (pushed && s.stack_n > 0) s.stack_n--;
}

bool time_up(Search& s, std::atomic<bool>* flag) {
    if (s.stop) return true;
    if (s.node_limit > 0 && s.nodes >= s.node_limit) {
        s.stop = true;
        return true;
    }
    if ((s.nodes & 2047) != 0) return false;
    if (flag && flag->load(std::memory_order_relaxed)) {
        s.stop = true;
        return true;
    }
    if (s.limit_ns == 0) return false;
    if (now_ns() >= s.limit_ns) {
        s.stop = true;
        return true;
    }
    return false;
}

i32 mvv_lva(const Board& b, u16 mv) {
    u16 k = move_kind(mv);
    if (!kind_is_capture(k) && !kind_is_promo(k)) return 0;
    i32 victim = k == KIND_EP ? PIECE_VAL[0] : (b.mailbox[move_to(mv)] == EMPTY ? 0 : PIECE_VAL[piece_type(b.mailbox[move_to(mv)])]);
    i32 av = PIECE_VAL[piece_type(b.mailbox[move_from(mv)])];
    i32 promo = kind_is_promo(k) ? PIECE_VAL[promo_type(k)] : 0;
    return victim * 10 - av + promo;
}
i32 score_move(const Board& b, u16 mv, u16 tt_mv, const Search& s) {
    if (mv == tt_mv && mv != 0) return 1000000;
    u16 k = move_kind(mv);
    if (kind_is_capture(k) || kind_is_promo(k)) return 100000 + mvv_lva(b, mv);
    if (s.ply < 64) {
        if (s.killers[s.ply * 2] == mv) return 90000;
        if (s.killers[s.ply * 2 + 1] == mv) return 80000;
    }
    return s.history[move_from(mv) * 64 + move_to(mv)];
}
u16 pick_move(const Board& b, MoveList& list, u64 start, u16 tt_mv, const Search& s) {
    u64 best_i = start;
    i32 best_sc = score_move(b, list.m[start], tt_mv, s);
    for (u64 i = start + 1; i < list.n; i++) {
        i32 sc = score_move(b, list.m[i], tt_mv, s);
        if (sc > best_sc) {
            best_sc = sc;
            best_i = i;
        }
    }
    u16 mv = list.m[best_i];
    list.m[best_i] = list.m[start];
    list.m[start] = mv;
    return mv;
}
i32 mate_score(u64 ply, i32 score) {
    if (score > MATE_IN_MAX) return score - (i32)ply;
    if (score < -MATE_IN_MAX) return score + (i32)ply;
    return score;
}
i32 mate_to_tt(u64 ply, i32 score) {
    if (score > MATE_IN_MAX) return score + (i32)ply;
    if (score < -MATE_IN_MAX) return score - (i32)ply;
    return score;
}

i32 qsearch(Board& b, const Tables& t, Search& s, TT& tt, i32 alpha, i32 beta, std::atomic<bool>* flag);
i32 search(Board& b, const Tables& t, Search& s, TT& tt, i32 depth, i32 alpha, i32 beta, bool pv, std::atomic<bool>* flag);

i32 qsearch(Board& b, const Tables& t, Search& s, TT& tt, i32 alpha, i32 beta, std::atomic<bool>* flag) {
    (void)tt;
    s.nodes++;
    if (s.trace)
        fprintf(stderr, "T q %llu %llu %d %d e %d\n", (unsigned long long)s.ply, (unsigned long long)b.hash, alpha, beta, eval_board(b, t));
    if (time_up(s, flag)) return 0;
    if (s.ply >= 64) return eval_board(b, t);
    if (is_draw(b, s.stack, s.stack_n)) return DRAW;
    i32 stand = eval_board(b, t);
    if (stand >= beta) return stand;
    if (stand > alpha) alpha = stand;
    MoveList list;
    gen_captures(b, t, list);
    for (u64 i = 0; i < list.n; i++) {
        u16 mv = pick_move(b, list, i, 0, s);
        if (!is_legal_move(b, t, mv)) continue;
        if (stand + mvv_lva(b, mv) + 200 < alpha) continue;
        Undo u = make_move(b, t, mv);
        bool pushed = hist_push(s, b.hash);
        s.ply++;
        i32 sc = -qsearch(b, t, s, tt, -beta, -alpha, flag);
        s.ply--;
        hist_pop(s, pushed);
        unmake_move(b, t, mv, u);
        if (s.stop) return 0;
        if (sc >= beta) return sc;
        if (sc > alpha) alpha = sc;
    }
    return alpha;
}

i32 search(Board& b, const Tables& t, Search& s, TT& tt, i32 depth, i32 alpha, i32 beta, bool pv, std::atomic<bool>* flag) {
    s.nodes++;
    if (s.trace) fprintf(stderr, "T s %llu %d %llu %d %d %s e %d\n", (unsigned long long)s.ply, depth, (unsigned long long)b.hash, alpha, beta, pv ? "p" : "n", eval_board(b, t));
    if (time_up(s, flag)) return 0;
    if (s.ply >= 120) return eval_board(b, t);
    if (is_draw(b, s.stack, s.stack_n)) return DRAW;
    bool in_ck = in_check(b, t);
    if (in_ck && depth < 12) depth++;
    if (depth <= 0) return qsearch(b, t, s, tt, alpha, beta, flag);
    TTEntry tt_e = tt.probe(b.hash);
    u16 tt_mv = 0;
    if (tt_e.flag != 0 && tt_e.key == b.hash) {
        tt_mv = tt_e.mv;
        if (!pv && tt_e.depth >= depth) {
            i32 sc = mate_score(s.ply, tt_e.score);
            if (tt_e.flag == TT_EXACT) return sc;
            if (tt_e.flag == TT_LOWER && sc >= beta) return sc;
            if (tt_e.flag == TT_UPPER && sc <= alpha) return sc;
        }
    }
    i32 static_eval = eval_board(b, t);
    if (!pv && !in_ck && depth >= 3 && static_eval >= beta && popc(b.occ[b.side]) > 3) {
        u8 old_ep = b.ep;
        b.hash ^= hash_extras(b, t);
        b.ep = EP_NONE;
        b.side = other(b.side);
        b.hash ^= hash_extras(b, t);
        i32 R = 3 + depth / 4;
        bool pushed = hist_push(s, b.hash);
        s.ply++;
        i32 sc = -search(b, t, s, tt, depth - 1 - R, -beta, -beta + 1, false, flag);
        s.ply--;
        hist_pop(s, pushed);
        b.hash ^= hash_extras(b, t);
        b.side = other(b.side);
        b.ep = old_ep;
        b.hash ^= hash_extras(b, t);
        if (s.stop) return 0;
        if (sc >= beta) return sc;
    }
    MoveList list;
    gen_legal(b, t, list);
    if (list.n == 0) return in_ck ? -MATE + (i32)s.ply : DRAW;
    i32 best_sc = -MATE;
    u16 best_mv = list.m[0];
    u8 tt_flag = TT_UPPER;
    i32 orig_alpha = alpha;
    for (u64 i = 0; i < list.n; i++) {
        u16 mv = pick_move(b, list, i, tt_mv, s);
        Undo u = make_move(b, t, mv);
        bool pushed = hist_push(s, b.hash);
        s.ply++;
        bool gives_ck = in_check(b, t);
        bool quiet = !kind_is_capture(move_kind(mv)) && !kind_is_promo(move_kind(mv));
        i32 sc = 0;
        if (i == 0)
            sc = -search(b, t, s, tt, depth - 1, -beta, -alpha, pv, flag);
        else {
            i32 red = 0;
            if (!pv && quiet && !in_ck && !gives_ck && depth >= 3 && i >= 3) {
                red = 1;
                if (i >= 6) red = 2;
            }
            sc = -search(b, t, s, tt, depth - 1 - red, -alpha - 1, -alpha, false, flag);
            if (!s.stop && sc > alpha && (red > 0 || (sc < beta && pv)))
                sc = -search(b, t, s, tt, depth - 1, -beta, -alpha, pv, flag);
        }
        s.ply--;
        hist_pop(s, pushed);
        unmake_move(b, t, mv, u);
        if (s.stop) return 0;
        if (sc > best_sc) {
            best_sc = sc;
            best_mv = mv;
        }
        if (sc > alpha) {
            alpha = sc;
            tt_flag = TT_EXACT;
            if (s.ply == 0) s.best = mv;
            if (quiet && s.ply < 64) {
                s.history[move_from(mv) * 64 + move_to(mv)] += depth * depth;
                if (s.killers[s.ply * 2] != mv) {
                    s.killers[s.ply * 2 + 1] = s.killers[s.ply * 2];
                    s.killers[s.ply * 2] = mv;
                }
            }
        }
        if (alpha >= beta) {
            tt_flag = TT_LOWER;
            break;
        }
    }
    u8 stored = (best_sc > orig_alpha && best_sc < beta) ? TT_EXACT : tt_flag;
    tt.store(b.hash, best_mv, mate_to_tt(s.ply, best_sc), depth, stored);
    return best_sc;
}

struct SearchResult {
    u16 best;
    i32 score;
    u64 nodes, depth;
};

SearchResult search_root(Board& b, const Tables& t, SearchLimits limits, TT& tt, const u64* hist, u64 hist_n,
                         std::atomic<bool>* flag, bool print_info) {
    Search s = make_search(limits, hist, hist_n, b.hash);
    u64 max_d = limits.depth == 0 ? 64 : limits.depth;
    MoveList list;
    gen_legal(b, t, list);
    if (list.n == 0) return SearchResult{0, 0, 0, 0};
    u16 best = list.m[0];
    s.best = best;
    i32 score = 0;
    u64 reached = 0;
    for (u64 d = 1; d <= max_d; d++) {
        if (flag && flag->load(std::memory_order_relaxed)) {
            s.stop = true;
            break;
        }
        i32 sc = search(b, t, s, tt, (i32)d, -MATE, MATE, true, flag);
        if (s.stop && d > 1) break;
        if (!s.stop) {
            score = sc;
            if (s.best != 0) best = s.best;
            reached = d;
            u64 now = now_ns();
            u64 ms = now > s.start_ns ? (now - s.start_ns) / 1000000 : 1;
            u64 nps = ms == 0 ? s.nodes : s.nodes * 1000 / ms;
            if (print_info)
                std::cout << "info depth " << d << " score cp " << score << " nodes " << s.nodes << " nps " << nps
                          << " time " << ms << " pv " << move_uci(best) << std::endl;
        }
    }
    return SearchResult{best, score, s.nodes, reached};
}

void run_perft_go(Board& b, const Tables& t, u64 depth) {
    auto t0 = now_ns();
    MoveList list;
    gen_legal(b, t, list);
    u64 total = 0;
    for (u64 i = 0; i < list.n; i++) {
        Undo u = make_move(b, t, list.m[i]);
        u64 n = depth == 1 ? 1 : perft(b, t, depth - 1);
        unmake_move(b, t, list.m[i], u);
        total += n;
        std::cout << move_uci(list.m[i]) << ": " << n << std::endl;
    }
    auto t1 = now_ns();
    std::cout << "Nodes searched: " << total << std::endl;
    u64 ms = t1 > t0 ? (t1 - t0) / 1000000 : 0;
    std::cout << "info string perft " << depth << " time " << ms << " bulk=true" << std::endl;
}

void hist_record(std::vector<u64>& hist, u64 hash, bool reset) {
    if (reset) hist.clear();
    if (hist.size() >= 512) hist.erase(hist.begin());
    hist.push_back(hash);
}

bool apply_position(const std::string& line, const Tables& t, Board& b, std::vector<u64>& hist) {
    std::istringstream iss(line);
    std::vector<std::string> parts;
    std::string w;
    while (iss >> w) parts.push_back(w);
    if (parts.size() < 2) return false;
    size_t i = 1;
    if (parts[1] == "startpos") {
        b = startpos(t);
        i = 2;
    } else if (parts[1] == "fen") {
        std::string fen;
        i = 2;
        int n = 0;
        while (i < parts.size() && parts[i] != "moves" && n < 6) {
            if (n) fen += ' ';
            fen += parts[i];
            i++;
            n++;
        }
        if (!parse_fen(fen, t, b)) return false;
    } else
        return false;
    hist.clear();
    hist_record(hist, b.hash, false);
    if (i < parts.size() && parts[i] == "moves") {
        i++;
        while (i < parts.size()) {
            u16 mv;
            if (!parse_uci_move(b, t, parts[i], mv)) return false;
            make_move(b, t, mv);
            hist_record(hist, b.hash, b.halfmove == 0);
            i++;
        }
    }
    return true;
}

u64 parse_u64(const std::string& s, u64 fb) {
    char* e = nullptr;
    unsigned long long v = strtoull(s.c_str(), &e, 10);
    if (e == s.c_str()) return fb;
    return (u64)v;
}

std::pair<u64, SearchLimits> parse_go(const std::string& line, u8 side) {
    std::istringstream iss(line);
    std::vector<std::string> parts;
    std::string w;
    while (iss >> w) parts.push_back(w);
    u64 depth = 0, nodes = 0, movetime = 0, wtime = 0, btime = 0, winc = 0, binc = 0, perft_d = 0;
    for (size_t i = 1; i < parts.size();) {
        auto nxt = [&](u64& dst) {
            if (i + 1 < parts.size()) dst = parse_u64(parts[i + 1], 0);
            i += 2;
        };
        if (parts[i] == "depth")
            nxt(depth);
        else if (parts[i] == "nodes")
            nxt(nodes);
        else if (parts[i] == "movetime")
            nxt(movetime);
        else if (parts[i] == "wtime")
            nxt(wtime);
        else if (parts[i] == "btime")
            nxt(btime);
        else if (parts[i] == "winc")
            nxt(winc);
        else if (parts[i] == "binc")
            nxt(binc);
        else if (parts[i] == "perft")
            nxt(perft_d);
        else if (parts[i] == "trace")
            i++;
        else
            i++;
    }
    SearchLimits lim;
    lim.depth = depth == 0 ? 64 : depth;
    lim.nodes = nodes;
    lim.movetime_ms = movetime;
    lim.time_ms = side == WHITE ? wtime : btime;
    lim.inc_ms = side == WHITE ? winc : binc;
    lim.infinite = depth == 0 && nodes == 0 && movetime == 0 && wtime == 0 && btime == 0;
    lim.trace = line.find("trace") != std::string::npos;
    return {perft_d, lim};
}

void run_bench(const Tables& t) {
    std::atomic<bool> flag{false};
    const char* fens[] = {
        START_FEN,
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    };
    u64 total = 0;
    auto t0 = now_ns();
    TT tt(16);
    for (auto fen : fens) {
        Board b;
        parse_fen(fen, t, b);
        SearchLimits lim;
        lim.depth = 6;
        tt.clear();
        u64 h0 = b.hash;
        auto res = search_root(b, t, lim, tt, &h0, 1, &flag, false);
        total += res.nodes;
    }
    auto t1 = now_ns();
    u64 ms = t1 > t0 ? (t1 - t0) / 1000000 : 1;
    u64 nps = ms == 0 ? total : total * 1000 / ms;
    std::cout << total << " nodes " << nps << " nps" << std::endl;
}

void uci_loop(const Tables& t) {
    Board b = startpos(t);
    std::vector<u64> game_hist{b.hash};
    u64 hash_mb = 16;
    TT tt(16);
    std::atomic<bool> stop{false};
    std::thread searcher;
    bool have = false;
    auto join = [&]() {
        if (have) {
            searcher.join();
            have = false;
        }
    };
    std::string line;
    std::cerr << "blood-chess-cpp is a same-algorithm port of blood-chess" << std::endl;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line == "quit") {
            stop.store(true);
            join();
            break;
        }
        if (line == "uci") {
            std::cout << "id name blood-chess-cpp 0.1.0\noption name Hash type spin default 16 min 1 max 1024\nuciok"
                      << std::endl;
            continue;
        }
        if (line == "eval") {
            i32 wmg, weg, bmg, beg;
            eval_side(b, t, WHITE, wmg, weg);
            eval_side(b, t, BLACK, bmg, beg);
            std::cout << "info string eval " << eval_board(b, t) << " hash " << b.hash
                      << " wmg " << wmg << " weg " << weg << " bmg " << bmg << " beg " << beg
                      << " ph " << phase_of(b) << std::endl;
            continue;
        }
        if (line == "isready") {
            std::cout << "info string hash_entries " << tt.size() << "\ninfo string hash " << b.hash << "\nreadyok" << std::endl;
            continue;
        }
        if (line == "ucinewgame") {
            stop.store(true);
            join();
            b = startpos(t);
            game_hist = {b.hash};
            tt.clear();
            continue;
        }
        if (line.rfind("position", 0) == 0) {
            apply_position(line, t, b, game_hist);
            continue;
        }
        if (line.rfind("go", 0) == 0) {
            stop.store(true);
            join();
            stop.store(false);
            auto parsed = parse_go(line, b.side);
            if (parsed.first > 0)
                run_perft_go(b, t, parsed.first);
            else {
                Board bb = b;
                SearchLimits lim = parsed.second;
                std::vector<u64> hist_copy = game_hist;
                searcher = std::thread([&, bb, lim, hist_copy]() mutable {
                    auto res = search_root(bb, t, lim, tt, hist_copy.data(), hist_copy.size(), &stop, true);
                    std::cout << "bestmove " << (res.best ? move_uci(res.best) : std::string("0000")) << std::endl;
                });
                have = true;
            }
            continue;
        }
        if (line == "stop") {
            stop.store(true);
            continue;
        }
        if (line.rfind("setoption", 0) == 0) {
            auto pos = line.find("value");
            if (pos != std::string::npos) {
                u64 v = parse_u64(line.substr(pos + 5), hash_mb);
                if (v < 1) v = 1;
                if (v > 1024) v = 1024;
                if (v != hash_mb) {
                    stop.store(true);
                    join();
                    hash_mb = v;
                    tt = TT(v);
                }
            }
            continue;
        }
        if (line == "bench" || line.rfind("bench ", 0) == 0) {
            run_bench(t);
            continue;
        }
    }
    stop.store(true);
    join();
}

int main(int argc, char** argv) {
    Tables t = make_tables();
    if (argc >= 2 && std::string(argv[1]) == "dump-tables") {
        std::printf("ROOK_MAGIC\n");
        for (int i = 0; i < 64; i++) std::printf("0x%016llxULL,\n", (unsigned long long)t.rook_magic[i]);
        std::printf("BISHOP_MAGIC\n");
        for (int i = 0; i < 64; i++) std::printf("0x%016llxULL,\n", (unsigned long long)t.bishop_magic[i]);
        return 0;
    }
    if (argc >= 2 && std::string(argv[1]) == "perft") {
        u64 depth = argc >= 3 ? parse_u64(argv[2], 1) : 1;
        Board b;
        if (argc >= 4) {
            std::string fen;
            for (int i = 3; i < argc; i++) {
                if (i > 3) fen += ' ';
                fen += argv[i];
            }
            if (!parse_fen(fen, t, b)) {
                std::cerr << "bad fen\n";
                return 1;
            }
        } else
            b = startpos(t);
        auto t0 = now_ns();
        u64 n = perft(b, t, depth);
        auto t1 = now_ns();
        u64 ms = t1 > t0 ? (t1 - t0) / 1000000 : 0;
        std::cout << n << " nodes " << ms << " ms bulk=true" << std::endl;
        return 0;
    }
    if (argc >= 2 && std::string(argv[1]) == "search") {
        u64 depth = argc >= 3 ? parse_u64(argv[2], 6) : 6;
        Board b = startpos(t);
        if (argc >= 4) {
            std::string fen;
            for (int i = 3; i < argc; i++) {
                if (i > 3) fen += ' ';
                fen += argv[i];
            }
            parse_fen(fen, t, b);
        }
        SearchLimits lim;
        lim.depth = depth;
        std::atomic<bool> flag{false};
        TT tt(16);
        u64 h0 = b.hash;
        auto res = search_root(b, t, lim, tt, &h0, 1, &flag, true);
        std::cout << "bestmove " << move_uci(res.best) << " nodes " << res.nodes << std::endl;
        return 0;
    }
    uci_loop(t);
    return 0;
}
