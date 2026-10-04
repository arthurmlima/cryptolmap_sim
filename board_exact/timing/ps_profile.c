/*
 * QEMU TCG plugin: dynamic profile of the ARM (Cortex-A53) part of the
 * cryptosystem, for the timing estimate of analysis/throughput.py.
 *
 *   qemu-aarch64 -plugin libps_profile.so,marker=0x<addr>,out=<file> ps_timing.elf
 *
 * Every execution of the function at "marker" (ps_phase_mark() in
 * ps_timing.cpp) starts a new phase. For each phase the plugin counts
 *   - executed instructions and translation blocks (TB),
 *   - conditional branches and their mispredictions by a gshare predictor
 *     (4096 two-bit counters, 12 bits of global history),
 *   - data accesses through a Cortex-A53 cache hierarchy as on the Zynq
 *     UltraScale+ APU: L1D 32 KiB 4-way, L2 1 MiB 16-way, 64-byte lines, LRU,
 *     write-allocate; L2 misses adjacent to a recent miss (+/- 1 line) are
 *     counted separately as "sequential" (candidates for the hardware
 *     prefetcher).
 * and writes, for every TB, its address, size and execution count per phase.
 */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <glib.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

#define MAX_PHASES 16
#define LINE_BITS 6

typedef struct {
    uint64_t pc;
    uint32_t n;
    int cond;              /* last instruction is a conditional branch */
    uint64_t last_pc;      /* address of the last instruction */
    uint64_t exec[MAX_PHASES];
} TB;

typedef struct {
    uint64_t insns, tbs, cond, mispred, loads, stores, l1_miss, l2_miss, l2_miss_seq;
} Phase;

static Phase ph[MAX_PHASES];
static int phase;
static uint64_t marker;
static const char *out_path = "ps_profile.txt";
static GHashTable *tbs;
static GMutex lock;
static TB *prev;
static uint32_t ghist;
static uint8_t pht[4096];

/* ---------------------------------------------------------------- caches */
typedef struct {
    int sets, ways;
    uint64_t *tag;     /* sets * ways, line address + 1 (0 = empty) */
    uint64_t *age;
    uint64_t clock;
} Cache;

static Cache l1, l2;
static uint64_t recent_miss[8];
static int recent_pos;

static void cache_init(Cache *c, int size, int ways)
{
    c->ways = ways;
    c->sets = size / (ways << LINE_BITS);
    c->tag = g_new0(uint64_t, c->sets * ways);
    c->age = g_new0(uint64_t, c->sets * ways);
}

/* returns 1 on hit; on a miss the line is allocated (LRU victim) */
static int cache_access(Cache *c, uint64_t line)
{
    int set = line % c->sets;
    uint64_t *t = &c->tag[set * c->ways], *a = &c->age[set * c->ways];
    int victim = 0;
    c->clock++;
    for (int w = 0; w < c->ways; w++) {
        if (t[w] == line + 1) {
            a[w] = c->clock;
            return 1;
        }
        if (a[w] < a[victim]) {
            victim = w;
        }
    }
    t[victim] = line + 1;
    a[victim] = c->clock;
    return 0;
}

static void mem_cb(unsigned int vcpu, qemu_plugin_meminfo_t info, uint64_t vaddr, void *udata)
{
    uint64_t line = vaddr >> LINE_BITS;
    Phase *p = &ph[phase];
    if (qemu_plugin_mem_is_store(info)) {
        p->stores++;
    } else {
        p->loads++;
    }
    if (cache_access(&l1, line)) {
        return;
    }
    p->l1_miss++;
    if (cache_access(&l2, line)) {
        return;
    }
    p->l2_miss++;
    for (int i = 0; i < 8; i++) {
        if (recent_miss[i] && (recent_miss[i] + 1 == line || recent_miss[i] == line + 1)) {
            p->l2_miss_seq++;
            break;
        }
    }
    recent_miss[recent_pos] = line;
    recent_pos = (recent_pos + 1) & 7;
}

/* ---------------------------------------------------------------- TBs */
static void tb_exec(unsigned int vcpu, void *udata)
{
    TB *t = udata;
    if (prev && prev->cond) {
        int taken = t->pc != prev->last_pc + 4;
        uint32_t idx = ((prev->last_pc >> 2) ^ ghist) & 4095;
        int predict = pht[idx] >= 2;
        ph[phase].cond++;
        if (predict != taken) {
            ph[phase].mispred++;
        }
        if (taken && pht[idx] < 3) {
            pht[idx]++;
        } else if (!taken && pht[idx] > 0) {
            pht[idx]--;
        }
        ghist = ((ghist << 1) | taken) & 4095;
    }
    if (t->pc == marker && phase < MAX_PHASES - 1) {
        phase++;
    }
    t->exec[phase]++;
    ph[phase].insns += t->n;
    ph[phase].tbs++;
    prev = t;
}

/* B.cond, CBZ/CBNZ, TBZ/TBNZ (A64 encodings) */
static int is_cond_branch(uint32_t w)
{
    return (w & 0xFF000010) == 0x54000000 || (w & 0x7E000000) == 0x34000000 ||
           (w & 0x7E000000) == 0x36000000;
}

static void tb_trans(qemu_plugin_id_t id, struct qemu_plugin_tb *tb)
{
    size_t n = qemu_plugin_tb_n_insns(tb);
    uint64_t pc = qemu_plugin_tb_vaddr(tb);
    uint64_t key = (pc << 10) | (n & 1023);
    TB *t;

    g_mutex_lock(&lock);
    t = g_hash_table_lookup(tbs, &key);
    if (!t) {
        struct qemu_plugin_insn *last = qemu_plugin_tb_get_insn(tb, n - 1);
        uint32_t w = 0;
        uint64_t *k = g_new(uint64_t, 1);
        t = g_new0(TB, 1);
        t->pc = pc;
        t->n = n;
        t->last_pc = qemu_plugin_insn_vaddr(last);
        qemu_plugin_insn_data(last, &w, sizeof(w));
        t->cond = is_cond_branch(w);
        *k = key;
        g_hash_table_insert(tbs, k, t);
    }
    g_mutex_unlock(&lock);

    qemu_plugin_register_vcpu_tb_exec_cb(tb, tb_exec, QEMU_PLUGIN_CB_NO_REGS, t);
    for (size_t i = 0; i < n; i++) {
        qemu_plugin_register_vcpu_mem_cb(qemu_plugin_tb_get_insn(tb, i), mem_cb,
                                         QEMU_PLUGIN_CB_NO_REGS, QEMU_PLUGIN_MEM_RW, NULL);
    }
}

static void plugin_exit(qemu_plugin_id_t id, void *p)
{
    FILE *f = fopen(out_path, "w");
    GHashTableIter it;
    gpointer k, v;
    if (!f) {
        return;
    }
    fprintf(f, "# phases %d\n", phase + 1);
    fprintf(f, "# phase insns tbs cond mispred loads stores l1d_miss l2_miss l2_miss_seq\n");
    for (int i = 0; i <= phase; i++) {
        Phase *q = &ph[i];
        fprintf(f, "phase %d %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64
                " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                i, q->insns, q->tbs, q->cond, q->mispred, q->loads, q->stores,
                q->l1_miss, q->l2_miss, q->l2_miss_seq);
    }
    fprintf(f, "# tb pc n exec_phase0 exec_phase1 ...\n");
    g_hash_table_iter_init(&it, tbs);
    while (g_hash_table_iter_next(&it, &k, &v)) {
        TB *t = v;
        fprintf(f, "tb 0x%" PRIx64 " %u", t->pc, t->n);
        for (int i = 0; i <= phase; i++) {
            fprintf(f, " %" PRIu64, t->exec[i]);
        }
        fprintf(f, "\n");
    }
    fclose(f);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info,
                                           int argc, char **argv)
{
    for (int i = 0; i < argc; i++) {
        if (!strncmp(argv[i], "marker=", 7)) {
            marker = strtoull(argv[i] + 7, NULL, 0);
        } else if (!strncmp(argv[i], "out=", 4)) {
            out_path = g_strdup(argv[i] + 4);
        } else {
            fprintf(stderr, "ps_profile: unknown argument %s\n", argv[i]);
            return -1;
        }
    }
    if (!marker) {
        fprintf(stderr, "ps_profile: marker=<address of ps_phase_mark> is required\n");
        return -1;
    }
    tbs = g_hash_table_new(g_int64_hash, g_int64_equal);
    cache_init(&l1, 32 * 1024, 4);
    cache_init(&l2, 1024 * 1024, 16);
    memset(pht, 1, sizeof(pht));
    qemu_plugin_register_vcpu_tb_trans_cb(id, tb_trans);
    qemu_plugin_register_atexit_cb(id, plugin_exit, NULL);
    return 0;
}
