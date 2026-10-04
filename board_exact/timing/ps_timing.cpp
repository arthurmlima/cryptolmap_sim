/*
 * Timing harness of the ARM (Cortex-A53) part of the cryptosystem.
 *
 * Runs, with the unmodified board source sw/appcpp/src/encrypto.cpp and the
 * compiler, flags (-O0) and C library of the application, exactly the work that
 * sw/appcpp/src/helloworld.cpp main() does between TimeResults.startTimer()
 * and TimeResults.Get_end_bitxor(). Every timer mark of helloworld.cpp calls
 * ps_phase_mark(), which the QEMU plugin ps_profile.c uses to split the
 * profile into phases:
 *
 *   0  set-up (file input)                         not part of the measurement
 *   1  printf of x0' + logmap_perm()               Get_end_hash .. Get_end_perm_seq
 *   2  sort keys + qsort                           .. Get_end_perm_sort
 *   3  permutation of the image                    .. Get_end_perm_scramble
 *   4  free of the sort buffers                    .. Get_init_bitxor              (RxDone wait excluded)
 *   5  malloc + bit-XOR with the DMA buffer        .. Get_end_bitxor
 *   6  output (file)                               not part of the measurement
 *
 * Inputs (current directory): plain.raw, m_perm.txt, keystream.bin, as for
 * ps_main.cpp. Output: cipher.raw (to check that the run is the real one).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "encrypto.h"

uint8_t imagem[512 * 512];

extern "C" void __attribute__((noinline)) ps_phase_mark(void)
{
    __asm__ volatile("" ::: "memory");
}

AxiTimer TimeResults;
AxiTimer::AxiTimer() {}
AxiTimer::~AxiTimer() {}
u32 AxiTimer::Get_end_perm_sort() { ps_phase_mark(); return 0; }
u32 AxiTimer::Get_end_perm_scramble() { ps_phase_mark(); return 0; }

static void read_exact(const char *name, void *dst, size_t n)
{
    FILE *f = fopen(name, "rb");
    if (f == NULL || fread(dst, 1, n, f) != n) {
        printf("ERROR: cannot read %u bytes from %s\n", (unsigned)n, name);
        exit(2);
    }
    fclose(f);
}

/* DMA destination: one 32-bit beat per keystream byte (RxBufferPtr) */
static uint32_t sequence_fpga[BSIZE];

int main(void)
{
    static uint8_t keystream[BSIZE];
    read_exact("plain.raw", imagem, BSIZE);
    read_exact("keystream.bin", keystream, BSIZE);
    for (int i = 0; i < BSIZE; i++)
        sequence_fpga[i] = keystream[i];
    condIn mperm;
    {
        FILE *f = fopen("m_perm.txt", "r");
        unsigned long long bits = 0;
        if (f == NULL || fscanf(f, "m_perm_hex %llx", &bits) != 1) {
            printf("ERROR: cannot parse m_perm.txt\n");
            return 2;
        }
        fclose(f);
        mperm.i = bits;
    }
    u32 *RxBufferPtr = (u32 *)sequence_fpga;

    /* ---- helloworld.cpp main(), from Get_end_hash() on ---------------- */
    ps_phase_mark();                                    /* Get_end_hash */
    printf("%f\n", mperm.f);
    double* map_perm = logmap_perm(10, mperm.f, 128);
    ps_phase_mark();                                    /* Get_end_perm_seq */
    uint8_t* permuted_image = permutation(map_perm);    /* Get_end_perm_sort, Get_end_perm_scramble */
    ps_phase_mark();                                    /* Get_init_bitxor */
    uint8_t* cipher = (uint8_t *)malloc(BSIZE * sizeof(uint8_t));
    for (int i = 0; i < BSIZE; i++) {
        cipher[i] = *((uint8_t* )RxBufferPtr + i*4) ^ permuted_image[i];
    }
    ps_phase_mark();                                    /* Get_end_bitxor */
    /* -------------------------------------------------------------------- */

    FILE *f = fopen("cipher.raw", "wb");
    if (f == NULL || fwrite(cipher, 1, BSIZE, f) != BSIZE) {
        printf("ERROR: cannot write cipher.raw\n");
        return 3;
    }
    fclose(f);
    return 0;
}
