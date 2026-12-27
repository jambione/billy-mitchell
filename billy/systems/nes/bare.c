/* A NES without picture and sound, for trying things out in a hurry. bare.py builds and uses it.

   It runs the game's own code, instruction by instruction, and keeps the same time as the emulator Billy plays on
   (fceumm), so the game does exactly the same on it: whoever moves, the dice, everything. It leaves out drawing and the
   sound chip (all but the pauses that recorded sounds cost the processor), and skips ahead while a game only waits for the next picture. Whatever it can't do right it reports as
   trouble instead of guessing: a game that asks the sound chip or the picture itself how far along they are, interrupts
   from the cartridge or the sound chip, instructions that aren't in the book.

   Cartridges: without a mapper (NROM) and with the MMC1. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { CARRY = 1, ZERO = 2, NO_IRQ = 4, DECIMAL = 8, BREAK = 16, UNUSED = 32, OVERFLOW = 64, NEGATIVE = 128 };
enum { UNKNOWN_OPCODE = 1, ASKED_THE_SOUND = 2, ASKED_NOBODY = 4, WHILE_DRAWING = 8, IRQS_ON = 16 };        /* trouble */
enum { NO_MAPPER = 0, MMC1 = 1 };

#define CYCLE 48                       /* what `left` is counted in: a cycle is three dots of the picture, a dot is 16 */
#define DOT 16
#define LINE 341                       /* dots */
#define JUST_NOW (100 * DOT)           /* so long the drawing of the picture doesn't get in the way of that */

/* Everything that changes. It is saved and loaded as it lies here. */
typedef struct {
    uint8_t ram[0x800], wram[0x2000], names[0x800], tiles[0x2000], sprites[0x100], palette[0x20];
    uint64_t clock, last_reset;        /* cycles since it was switched on, and at the last reset of the MMC1 */
    uint64_t next_byte;                /* the cycle in which the sound chip begins on the next byte of a recording */
    int32_t left;                      /* time until the picture gets to the next point where something happens */
    int32_t to_fetch;                  /* bytes of a recording that are still on the cartridge */
    uint16_t pc, address, next_address;                             /* the last two: where the PPU reads and writes */
    uint8_t a, x, y, s, p, nmi;        /* nmi: 1: now, 2: after one more instruction */
    uint8_t control, mask, status, sprite, sprite_low, latch, fine_x, second, buffer, odd, warming_up;
    uint8_t pad, strobe, bit[2];
    uint8_t mmc[4], collected, bits;
    uint8_t recording, length, fetched;            /* what $4010 and $4013 have been told, and is a byte waiting its turn? */
} State;

typedef struct {
    State s;
    const uint8_t *page[256];          /* where to read each 256 bytes; NULL: from a chip */
    const uint8_t *prg;
    int banks, mapper, upright;        /* of 16 KB; and without a mapper: do the pictures lie on top of each other? */
    int trouble;
    int32_t drawing;                   /* how long the lines of the picture take, while they are being drawn; else 0 */
    int32_t sound;                     /* when so much is `left`, the sound chip wants something */
    int32_t told;                      /* when the game has last said where in the picture it wants to read or write */
    uint16_t corner;                   /* where in the memory of the picture its first line begins */
    int touch;                         /* the first line where the first sprite touches something; -1: none, -2: not known yet */
    uint8_t touching, touch_x;         /* ... with which of its eight dots, and where that is across */
    uint8_t sign[256];                 /* the ZERO and NEGATIVE flags for a byte */
} Nes;

static const uint8_t CYCLES[256] = {
    7,6,2,8,3,3,5,5,3,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7, 6,6,2,8,3,3,5,5,4,2,2,2,4,4,6,6,
    2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7, 6,6,2,8,3,3,5,5,3,2,2,2,3,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    6,6,2,8,3,3,5,5,4,2,2,2,5,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7, 2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4,
    2,6,2,6,4,4,4,4,2,5,2,5,5,5,5,5, 2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4, 2,5,2,5,4,4,4,4,2,4,2,4,4,4,4,4,
    2,6,2,8,3,3,5,5,2,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7, 2,6,3,8,3,3,5,5,2,2,2,2,4,4,6,6,
    2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7 };

/* --- the cartridge --------------------------------------------------------------------------------------------- */
static void show_bank(Nes *n, int at, int bank) {
    const uint8_t *from = n->prg + 0x4000 * (bank % n->banks);
    for (int i = 0; i < 64; i++) n->page[at + i] = from + 256 * i;
}

static void show_banks(Nes *n) {
    const uint8_t *r = n->s.mmc;
    int more = r[1] & 16;
    if (n->mapper == NO_MAPPER) { show_bank(n, 0x80, 0); show_bank(n, 0xC0, n->banks - 1); }
    else if ((r[0] & 12) == 12) { show_bank(n, 0x80, r[3] + more); show_bank(n, 0xC0, 15 + more); }
    else if ((r[0] & 12) == 8) { show_bank(n, 0x80, more); show_bank(n, 0xC0, r[3] + more); }
    else { show_bank(n, 0x80, (r[3] & ~1) + more); show_bank(n, 0xC0, (r[3] & ~1) + more + 1); }
}

static void write_mmc1(Nes *n, uint16_t at, uint8_t v) {
    State *m = &n->s;
    if (m->clock < m->last_reset + 2) return;                  /* still busy: an instruction that writes twice */
    if (v & 0x80) {
        m->mmc[0] |= 12; m->bits = m->collected = 0; m->last_reset = m->clock;
        show_banks(n);
        return;
    }
    m->collected |= (v & 1) << m->bits++;
    if (m->bits == 5) {
        m->mmc[(at >> 13) - 4] = m->collected; m->bits = m->collected = 0;
        show_banks(n);
    }
}

/* --- the picture chip: nothing is drawn, but what a game puts there it can read again ---------------------------- */
static uint8_t *name(Nes *n, uint16_t at) {
    int table = at >> 10 & 3, way = n->mapper == MMC1 ? n->s.mmc[0] & 3 : n->upright ? 3 : 2;
    return n->s.names + 0x400 * (way == 0 ? 0 : way == 1 ? 1 : way == 2 ? table & 1 : table >> 1) + (at & 0x3FF);
}

static int is_drawing(const Nes *n) { return n->s.mask & 0x18 && !(n->s.status & 0x80); }

static void next_address(Nes *n) {
    State *m = &n->s;
    if (!is_drawing(n)) m->address += m->control & 4 ? 32 : 1;
    else if ((m->address & 0x7000) != 0x7000) m->address += 0x1000;               /* then it goes a line down instead */
    else {
        m->address ^= 0x7000;
        if ((m->address & 0x3E0) == 0x3A0) m->address ^= 0xBA0;
        else if ((m->address & 0x3E0) == 0x3E0) m->address ^= 0x3E0;
        else m->address += 0x20;
    }
}

static uint8_t read_picture(Nes *n) {
    State *m = &n->s;
    uint16_t at = m->address & 0x3FFF;
    uint8_t v = m->buffer;
    if (is_drawing(n) && !(n->drawing && n->told - m->left < JUST_NOW)) n->trouble |= WHILE_DRAWING;
    if (at >= 0x3F00) { v = m->palette[at & (at & 3 ? 31 : 12)]; m->buffer = *name(n, at); }
    else m->buffer = at < 0x2000 ? m->tiles[at] : *name(n, at);
    next_address(n);
    return v;
}

static void write_picture(Nes *n, uint8_t v) {
    State *m = &n->s;
    uint16_t at = m->address & 0x3FFF;
    if (at >= 0x3F00) m->palette[at & (at & 3 ? 31 : 12)] = v & 63;
    else if (at < 0x2000) m->tiles[at] = v;
    else *name(n, at) = v;
    next_address(n);
}

static void write_sprite(State *m, uint8_t v) {
    if (m->sprite_low < 8) m->sprites[m->sprite_low] = v;
    else if (m->sprite >= 8) m->sprites[m->sprite] = v;
    m->sprite++; m->sprite_low++;
}

static void write_ppu(Nes *n, int which, uint8_t v) {
    State *m = &n->s;
    m->latch = v;
    switch (which) {
    case 0:
        if (!(m->control & 0x80) && v & 0x80 && m->status & 0x80) m->nmi = 2;
        m->control = v; m->next_address = (m->next_address & 0xF3FF) | (v & 3) << 10; break;
    case 1: m->mask = v; break;
    case 3: m->sprite = v; m->sprite_low = v & 7; break;
    case 4: write_sprite(m, v); break;
    case 5:
        if (!m->second) { m->next_address = (m->next_address & 0xFFE0) | v >> 3; m->fine_x = v & 7; }
        else m->next_address = (m->next_address & 0x8C1F) | (v & 0xF8) << 2 | (v & 7) << 12;
        m->second ^= 1; break;
    case 6:
        if (!m->second) m->next_address = (m->next_address & 0xFF) | (v & 0x3F) << 8;
        else { m->address = m->next_address = (m->next_address & 0xFF00) | v; n->told = m->left; }
        m->second ^= 1; break;
    case 7: write_picture(n, v);
    }
}

/* --- the first sprite: a game can ask whether it has touched anything yet, and so knows how far the picture is -------- */
static int something_at(Nes *n, int line, int x) {
    const State *m = &n->s;
    int v = n->corner, down = (v >> 5 & 31) * 8 + (v >> 12 & 7), table = v >> 10 & 3;
    if (x < 8 && !(m->mask & 2)) return 0;
    while (line-- > 0) { if (++down == 240) { down = 0; table ^= 2; } else if (down == 256) down = 0; }
    x += (v & 31) * 8 + m->fine_x;
    if (x >= 256) { x -= 256; table ^= 1; }
    int tile = *name(n, 0x2000 | table << 10 | (down >> 3) << 5 | x >> 3);
    const uint8_t *row = m->tiles + (m->control & 16 ? 0x1000 : 0) + 16 * tile + (down & 7);
    return (row[0] | row[8]) >> (7 - (x & 7)) & 1;
}

static void find_the_touch(Nes *n) {
    const State *m = &n->s;
    const uint8_t *sprite = m->sprites;
    int high = m->control & 32 ? 16 : 8;
    n->touch = -1;
    if ((m->mask & 0x18) != 0x18) return;
    for (int i = 0; i < high && sprite[0] + 1 + i < 240; i++) {
        int row = sprite[2] & 0x80 ? high - 1 - i : i;
        const uint8_t *from = m->tiles + (high == 8 ? (m->control & 8 ? 0x1000 : 0) + 16 * sprite[1] + row
            : (sprite[1] & 1) * 0x1000 + 16 * (sprite[1] & 0xFE) + row + (row & 8));
        int dots = from[0] | from[8], touching = 0;
        for (int d = 0; d < 8; d++) {
            int x = sprite[3] + d;
            if (dots >> (sprite[2] & 0x40 ? d : 7 - d) & 1 && x < 255 && something_at(n, sprite[0] + 1 + i, x)) touching |= 1 << d;
        }
        if (touching) { n->touch = sprite[0] + 1 + i; n->touching = touching; n->touch_x = sprite[3]; return; }
    }
}

/* Has it by now? The emulator draws eight dots at a time, and that is how it finds out. */
static void look_for_the_touch(Nes *n) {
    State *m = &n->s;
    if (!n->drawing || m->status & 0x40) return;
    if (n->touch == -2) find_the_touch(n);
    if (n->touch < 0) return;
    int begins = n->touch ? n->touch * LINE - m->odd : 0, dot = ((n->drawing - m->left) >> 4) - begins;
    if (dot >= 272) { m->status |= 0x40; return; }
    int drawn = dot - 16, x = n->touch_x;
    for (int d = 0; d < 8 && x + d < drawn; d++)
        if (n->touching >> d & 1 && ((x + d) >> 3 < drawn >> 3 || x >> 3 == drawn >> 3)) { m->status |= 0x40; return; }
}

/* --- recorded sounds: the processor stands still for four cycles whenever the sound chip fetches a byte of one --------- */
static const int RATES[16] = { 428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54 };

/* When does it want something next? */
static void listen(Nes *n) {
    State *m = &n->s;
    int64_t until = (int64_t)(m->next_byte - m->clock);
    n->sound = !m->to_fetch ? INT32_MIN : !m->fetched ? INT32_MAX : until > 1 << 24 ? INT32_MIN : m->left - (int32_t)until * CYCLE;
}

/* What has happened by now. The emulator looks at it once for every instruction, and fetches first. */
static void play_on(Nes *n) {
    State *m = &n->s;
    uint64_t now = m->clock;
    if (m->to_fetch && !m->fetched) {
        m->left -= 4 * CYCLE; m->clock += 4;
        m->fetched = 1;
        if (!--m->to_fetch && m->recording & 0x40) m->to_fetch = 16 * m->length + 1;
    }
    if (now >= m->next_byte) {
        int whole = 8 * RATES[m->recording & 15];
        m->next_byte += ((now - m->next_byte) / whole + 1) * whole;
        m->fetched = 0;
    }
    listen(n);
}

static void write_sound(Nes *n, uint16_t at, uint8_t v) {
    State *m = &n->s;
    play_on(n);
    if (at == 0x4010) {
        int before = RATES[m->recording & 15], dots = (int)(m->next_byte - m->clock) - 1;
        m->recording = v;
        m->next_byte = m->clock + dots % before + 1 + dots / before * RATES[v & 15];
    }
    else if (at == 0x4013) m->length = v;
    else if (!(v & 0x10)) m->to_fetch = 0;
    else if (!m->to_fetch) m->to_fetch = 16 * m->length + 1;
    listen(n);
}

/* --- reading and writing what isn't memory ----------------------------------------------------------------------- */
static uint8_t read_chip(Nes *n, uint16_t at) {
    State *m = &n->s;
    if (at >= 0x2000 && at < 0x4000) {
        if ((at & 7) == 2) {
            look_for_the_touch(n);
            uint8_t v = m->status | (m->latch & 0x1F);
            m->second = 0; m->status &= 0x7F;
            return m->latch = v;
        }
        return (at & 7) == 7 ? read_picture(n) : m->latch;
    }
    if (at == 0x4016 || at == 0x4017) {
        int who = at & 1, bit = m->bit[who];
        m->bit[who] = bit < 255 ? bit + 1 : 255;
        return 0x40 | (bit >= 8 ? 1 : who ? 0 : m->pad >> bit & 1);
    }
    n->trouble |= at == 0x4015 ? ASKED_THE_SOUND : ASKED_NOBODY;
    return at >> 8;
}

static void write_chip(Nes *n, uint16_t at, uint8_t v) {
    State *m = &n->s;
    if (at >= 0x8000) { if (n->mapper == MMC1) write_mmc1(n, at, v); }
    else if (at < 0x4000) write_ppu(n, at & 7, v);
    else if (at == 0x4014) {
        const uint8_t *from = n->page[v];
        for (int i = 0; i < 256; i++) { m->latch = from ? from[i] : 0; write_sprite(m, m->latch); }
        m->left -= 513 * CYCLE;                                /* the processor stands still for that long */
    }
    else if (at == 0x4016) {
        if (m->strobe && !(v & 1)) m->bit[0] = m->bit[1] = 0;
        m->strobe = v & 1;
    }
    else if (at == 0x4017 && !(v & 0xC0)) n->trouble |= IRQS_ON;
    else if (at == 0x4010 || at == 0x4013 || at == 0x4015) {
        if (at == 0x4010 && v & 0x80) n->trouble |= IRQS_ON;
        write_sound(n, at, v);
    }
}

/* --- the processor ------------------------------------------------------------------------------------------------ */
#define RD(at) (page[(uint16_t)(at) >> 8] ? page[(uint16_t)(at) >> 8][(at) & 0xFF] : (quiet = 0, SYNC, chip = read_chip(n, at), left = m->left, chip))
#define SYNC (m->left = left, m->clock = clock + (began - left) / CYCLE)
#define WR(at, v) do { uint16_t to = (at); uint8_t w = (v); quiet = 0; \
    if (to < 0x2000) ram[to & 0x7FF] = w; \
    else if (to >= 0x6000 && to < 0x8000) m->wram[to - 0x6000] = w; \
    else { SYNC; write_chip(n, to, w); left = m->left; } } while (0)
#define OP() (page[pc >> 8][pc & 0xFF])
#define NEXT (v = OP(), pc++, v)
#define PUSH(v) do { uint8_t w = (v), *to = ram + (0x100 | s--); if (*to != w) quiet = 0; *to = w; } while (0)
#define PULL (ram[0x100 | ++s])
#define SIGN(v) (p = (p & ~(ZERO | NEGATIVE)) | sign[(uint8_t)(v)])

#define ZP e = NEXT
#define ZPX e = (uint8_t)(NEXT + x)
#define ZPY e = (uint8_t)(NEXT + y)
#define AB e = NEXT; e |= NEXT << 8
#define ABX AB; e += x
#define ABY AB; e += y
#define ABX_ AB; if ((e & 0xFF) + x > 0xFF) left -= CYCLE; e += x           /* ..._: it takes longer into the next page */
#define ABY_ AB; if ((e & 0xFF) + y > 0xFF) left -= CYCLE; e += y
#define AT(z) (ram[(uint8_t)(z)] | ram[(uint8_t)((z) + 1)] << 8)
#define INX t = NEXT + x; e = AT(t)
#define INY t = NEXT; e = AT(t) + y
#define INY_ t = NEXT; e = AT(t); if ((e & 0xFF) + y > 0xFF) left -= CYCLE; e += y

#define ORA a |= v; SIGN(a)
#define AND a &= v; SIGN(a)
#define EOR a ^= v; SIGN(a)
#define LDA a = v; SIGN(a)
#define LDX x = v; SIGN(x)
#define LDY y = v; SIGN(y)
#define ADC t = a + v + (p & CARRY); p = (p & ~(CARRY | OVERFLOW)) | t >> 8 | ((a ^ t) & (v ^ t) & 0x80) >> 1; a = t; SIGN(a)
#define SBC v ^= 0xFF; ADC
#define COMPARE(r) t = (r) - v; p = (p & ~CARRY) | ((r) >= v); SIGN(t)
#define CMP COMPARE(a)
#define CPX COMPARE(x)
#define CPY COMPARE(y)
#define BIT p = (p & ~(ZERO | OVERFLOW | NEGATIVE)) | (v & 0xC0) | (a & v ? 0 : ZERO)
#define ASL p = (p & ~CARRY) | v >> 7; v <<= 1; SIGN(v)
#define LSR p = (p & ~CARRY) | (v & 1); v >>= 1; SIGN(v)
#define ROL t = p & CARRY; p = (p & ~CARRY) | v >> 7; v = v << 1 | t; SIGN(v)
#define ROR t = p & CARRY; p = (p & ~CARRY) | (v & 1); v = v >> 1 | t << 7; SIGN(v)
#define INC v++; SIGN(v)
#define DEC v--; SIGN(v)

#define LOAD(code, WHERE, WHAT) case code: WHERE; v = RD(e); WHAT; break;
#define EIGHT(from, WHAT) case from + 8: v = OP(); pc++; WHAT; break; \
    LOAD(from, INX, WHAT) LOAD(from + 4, ZP, WHAT) LOAD(from + 12, AB, WHAT) LOAD(from + 16, INY_, WHAT) \
    LOAD(from + 20, ZPX, WHAT) LOAD(from + 24, ABY_, WHAT) LOAD(from + 28, ABX_, WHAT)
#define CHANGE_AT(code, WHERE, WHAT) case code: WHERE; v = RD(e); if (e >= 0x8000) WR(e, v); { WHAT; } WR(e, v); break;
#define CHANGE(from, WHAT) CHANGE_AT(from, ZP, WHAT) CHANGE_AT(from + 8, AB, WHAT) CHANGE_AT(from + 16, ZPX, WHAT) CHANGE_AT(from + 24, ABX, WHAT)
#define STORE(code, WHERE, r) case code: WHERE; WR(e, r); break;

/* Back to where it has been before, with nothing changed: the game is waiting. It does so until something happens. */
#define JUMP(to) do { uint16_t there = (to); if (there <= pc) { \
        uint64_t all = (uint64_t)there << 40 | (uint64_t)a << 32 | (uint32_t)(x << 24 | y << 16 | s << 8 | p); \
        if (quiet && all == before && left > 0) { int32_t round = left_before - left, until = left - (n->sound > 0 ? n->sound : 0) - 1; \
            if (round > 0 && until > 0) left -= until / round * round; } \
        before = all; left_before = left; quiet = 1; } pc = there; } while (0)
#define BRANCH(code, when) case code: t = (int8_t)NEXT; if (when) { left -= CYCLE; e = pc + t; if ((e ^ pc) & 0xFF00) left -= CYCLE; JUMP(e); } break;

static void run(Nes *n, int dots) {
    State *m = &n->s;
    const uint8_t **page = n->page, *sign = n->sign;
    uint8_t *ram = m->ram, a = m->a, x = m->x, y = m->y, s = m->s, p = m->p, v, chip;
    uint16_t pc = m->pc, e;
    int t, quiet = 0;
    int32_t left = m->left + dots * DOT, began = left, left_before = 0;
    uint64_t clock = m->clock, before = 0;
    m->left = left; listen(n);
    while (left > 0) {
        if (m->nmi == 1) {
            m->nmi = 0; quiet = 0; left -= 7 * CYCLE;
            PUSH(pc >> 8); PUSH(pc); PUSH((p & ~BREAK) | UNUSED); p |= NO_IRQ;
            pc = page[0xFF][0xFA] | page[0xFF][0xFB] << 8;
            continue;
        }
        if (m->nmi) m->nmi = 1;
        uint8_t code = OP();
        left -= CYCLES[code] * CYCLE; pc++;
        if (left <= n->sound) { SYNC; play_on(n); clock = m->clock; began = left = m->left; quiet = 0; }
        switch (code) {
        EIGHT(0x01, ORA) EIGHT(0x21, AND) EIGHT(0x41, EOR) EIGHT(0x61, ADC) EIGHT(0xA1, LDA) EIGHT(0xC1, CMP) EIGHT(0xE1, SBC)
        CHANGE(0x06, ASL) CHANGE(0x26, ROL) CHANGE(0x46, LSR) CHANGE(0x66, ROR) CHANGE(0xC6, DEC) CHANGE(0xE6, INC)
        case 0x0A: v = a; ASL; a = v; break;
        case 0x2A: v = a; ROL; a = v; break;
        case 0x4A: v = a; LSR; a = v; break;
        case 0x6A: v = a; ROR; a = v; break;
        STORE(0x81, INX, a) STORE(0x85, ZP, a) STORE(0x8D, AB, a) STORE(0x91, INY, a) STORE(0x95, ZPX, a) STORE(0x99, ABY, a) STORE(0x9D, ABX, a)
        STORE(0x86, ZP, x) STORE(0x8E, AB, x) STORE(0x96, ZPY, x) STORE(0x84, ZP, y) STORE(0x8C, AB, y) STORE(0x94, ZPX, y)
        case 0xA2: v = OP(); pc++; LDX; break;
        LOAD(0xA6, ZP, LDX) LOAD(0xAE, AB, LDX) LOAD(0xB6, ZPY, LDX) LOAD(0xBE, ABY_, LDX)
        case 0xA0: v = OP(); pc++; LDY; break;
        LOAD(0xA4, ZP, LDY) LOAD(0xAC, AB, LDY) LOAD(0xB4, ZPX, LDY) LOAD(0xBC, ABX_, LDY)
        case 0xE0: v = OP(); pc++; CPX; break;
        LOAD(0xE4, ZP, CPX) LOAD(0xEC, AB, CPX)
        case 0xC0: v = OP(); pc++; CPY; break;
        LOAD(0xC4, ZP, CPY) LOAD(0xCC, AB, CPY)
        LOAD(0x24, ZP, BIT) LOAD(0x2C, AB, BIT)
        BRANCH(0x10, !(p & NEGATIVE)) BRANCH(0x30, p & NEGATIVE) BRANCH(0x50, !(p & OVERFLOW)) BRANCH(0x70, p & OVERFLOW)
        BRANCH(0x90, !(p & CARRY)) BRANCH(0xB0, p & CARRY) BRANCH(0xD0, !(p & ZERO)) BRANCH(0xF0, p & ZERO)
        case 0x4C: AB; JUMP(e); break;
        case 0x6C: AB; pc = RD(e); e = (e & 0xFF00) | (uint8_t)(e + 1); v = RD(e); pc |= v << 8; quiet = 0; break;
        case 0x20: AB; pc--; PUSH(pc >> 8); PUSH(pc); pc = e; break;
        case 0x60: pc = PULL; pc |= PULL << 8; pc++; break;
        case 0x40: p = PULL; pc = PULL; pc |= PULL << 8; quiet = 0; break;
        case 0x00: pc++; PUSH(pc >> 8); PUSH(pc); PUSH(p | UNUSED | BREAK); p |= NO_IRQ; pc = page[0xFF][0xFE] | page[0xFF][0xFF] << 8; quiet = 0; break;
        case 0x48: PUSH(a); break;
        case 0x68: a = PULL; SIGN(a); break;
        case 0x08: PUSH(p | UNUSED | BREAK); break;
        case 0x28: p = PULL; break;
        case 0xAA: x = a; SIGN(x); break;
        case 0xA8: y = a; SIGN(y); break;
        case 0x8A: a = x; SIGN(a); break;
        case 0x98: a = y; SIGN(a); break;
        case 0xBA: x = s; SIGN(x); break;
        case 0x9A: s = x; break;
        case 0xE8: x++; SIGN(x); break;
        case 0xC8: y++; SIGN(y); break;
        case 0xCA: x--; SIGN(x); break;
        case 0x88: y--; SIGN(y); break;
        case 0x18: p &= ~CARRY; break;
        case 0x38: p |= CARRY; break;
        case 0x58: p &= ~NO_IRQ; break;
        case 0x78: p |= NO_IRQ; break;
        case 0xB8: p &= ~OVERFLOW; break;
        case 0xD8: p &= ~DECIMAL; break;
        case 0xF8: p |= DECIMAL; break;
        case 0xEA: break;
        default: n->trouble |= UNKNOWN_OPCODE;
        }
    }
    SYNC;
    m->a = a; m->x = x; m->y = y; m->s = s; m->p = p; m->pc = pc;
}

/* One picture: first the time in which nothing is drawn (the game is told by an NMI), then the lines. */
static void frame(Nes *n) {
    State *m = &n->s;
    if (m->warming_up) { run(n, 262 * LINE); m->warming_up--; return; }
    run(n, LINE);
    m->status |= 0x80; m->sprite = m->sprite_low = 0;
    run(n, 12);
    if (m->control & 0x80 && !m->nmi) m->nmi = 1;          /* switched on this very moment: one more instruction first */
    run(n, 20 * LINE - 12);
    m->status &= 0x1F;
    run(n, LINE - 16);
    if (m->mask & 0x18) m->address = m->next_address;
    n->corner = m->address; n->touch = -2; n->told = 1 << 30;
    n->drawing = (16 - m->odd + 240 * LINE) * DOT;
    run(n, 16 - m->odd + 240 * LINE);
    look_for_the_touch(n);
    n->drawing = 0;
    m->odd ^= 1;
}

/* --- for whoever uses it -------------------------------------------------------------------------------------------- */
Nes *bare_new(const uint8_t *prg, int banks, int mapper, int upright) {
    Nes *n = calloc(1, sizeof(Nes));
    n->prg = prg; n->banks = banks; n->mapper = mapper; n->upright = upright;
    for (int i = 0; i < 256; i++) n->sign[i] = (i ? 0 : ZERO) | (i & NEGATIVE);
    for (int i = 0; i < 0x20; i++) { n->page[i] = n->s.ram + 256 * (i & 7); n->page[0x60 + i] = n->s.wram + 256 * i; }
    return n;
}
void bare_free(Nes *n) { free(n); }
int bare_size(void) { return sizeof(State); }
void bare_save(const Nes *n, void *to) { memcpy(to, &n->s, sizeof(State)); }
void bare_load(Nes *n, const void *from) { memcpy(&n->s, from, sizeof(State)); show_banks(n); }
int bare_run(Nes *n, int frames, uint8_t buttons) {
    n->trouble = 0; n->s.pad = buttons;
    while (frames-- > 0) frame(n);
    return n->trouble;
}
