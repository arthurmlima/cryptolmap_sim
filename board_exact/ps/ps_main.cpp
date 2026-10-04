/*
 * Board-exact model of the processing-system (ARM Cortex-A53) part of the
 * cryptosystem.
 *
 * This file is linked with the *unmodified* board source
 * sw/appcpp/src/encrypto.cpp (logmap_perm, permutation, cmp) and compiled with
 * an aarch64-none-elf GCC + newlib toolchain, i.e. the same compiler family,
 * C library (qsort, modf) and floating-point unit as the bare-metal application
 * built by Vitis. It runs under qemu-aarch64; file I/O goes through ARM
 * semihosting (newlib rdimon).
 *
 * It replaces only what happens around encrypto.cpp in
 * sw/appcpp/src/helloworld.cpp: instead of AXI-Lite / AXI DMA, the values the
 * programmable logic would deliver are read from files produced by the HLS
 * C/RTL co-simulation (cryptolmap_hls).
 *
 * Inputs  (current directory):
 *   plain.raw          512*512 plain image, row-major
 *   m_perm.txt         "m_perm_hex 0x................" (x0', IEEE double) as
 *                      written by the HLS test bench
 *   keystream.bin      512*512 keystream bytes from the PL
 * Outputs (current directory):
 *   permuted.raw       permuted image (output of permutation())
 *   cipher.raw         cipher image, computed as in helloworld.cpp
 *   pixel_position.bin int32 little-endian, plain index of each permuted pixel
 *   s1.bin             float64 permutation sequence returned by logmap_perm()
 *
 * Semihosting command lines are unreliable under qemu-user, hence fixed names.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "encrypto.h"

/* Same values as sw/appcpp/src/helloworld.cpp:
 *   double* map_perm = logmap_perm(10, mperm.f, 128);                       */
#define PS_DT      10
#define PS_MU_PERM 128

/* encrypto.cpp reads the plain image from this global (image.h). */
uint8_t imagem[512 * 512];

/* AxiTimer is only used for profiling; timestamps are irrelevant here. */
AxiTimer TimeResults;
AxiTimer::AxiTimer() {}
AxiTimer::~AxiTimer() {}
u32 AxiTimer::Get_end_perm_sort() { return 0; }
u32 AxiTimer::Get_end_perm_scramble() { return 0; }

static void read_exact(const char *name, void *dst, size_t n)
{
    FILE *f = fopen(name, "rb");
    if (f == NULL || fread(dst, 1, n, f) != n) {
        printf("ERROR: cannot read %u bytes from %s\n", (unsigned)n, name);
        exit(2);
    }
    fclose(f);
}

static void write_all(const char *name, const void *src, size_t n)
{
    FILE *f = fopen(name, "wb");
    if (f == NULL || fwrite(src, 1, n, f) != n) {
        printf("ERROR: cannot write %s\n", name);
        exit(3);
    }
    fclose(f);
}

int main(void)
{
    static uint8_t plain[BSIZE];
    static uint8_t keystream[BSIZE];
    read_exact("plain.raw", plain, BSIZE);
    read_exact("keystream.bin", keystream, BSIZE);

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

    /* ---- data path of helloworld.cpp main() ---------------------------- */
    memcpy(imagem, plain, BSIZE);
    double *map_perm = logmap_perm(PS_DT, mperm.f, PS_MU_PERM);
    uint8_t *permuted_image = permutation(map_perm);

    /* The S2MM DMA writes one 32-bit beat per keystream byte into
     * RxBufferPtr; the board XORs the low byte of every beat. */
    static uint32_t rx_buffer[BSIZE];
    for (int i = 0; i < BSIZE; i++)
        rx_buffer[i] = keystream[i];
    uint8_t *RxBufferPtr = (uint8_t *)rx_buffer;
    uint8_t *cipher = (uint8_t *)malloc(BSIZE * sizeof(uint8_t));
    for (int i = 0; i < BSIZE; i++) {
        cipher[i] = *((uint8_t *)RxBufferPtr + i * 4) ^ permuted_image[i];
    }
    /* -------------------------------------------------------------------- */

    /* permutation() keeps the sorted indices private. Recover them exactly by
     * running the same deterministic qsort on the same sequence with an
     * "image" holding each byte of the pixel index. */
    static int32_t position[BSIZE];
    memset(position, 0, sizeof(position));
    for (int b = 0; b < 3; b++) {
        for (int i = 0; i < BSIZE; i++)
            imagem[i] = (uint8_t)(i >> (8 * b));
        uint8_t *byte_b = permutation(map_perm);
        for (int i = 0; i < BSIZE; i++)
            position[i] |= ((int32_t)byte_b[i]) << (8 * b);
        free(byte_b);
    }
    for (int i = 0; i < BSIZE; i++) {
        if (position[i] < 0 || position[i] >= BSIZE || permuted_image[i] != plain[position[i]]) {
            printf("ERROR: recovered permutation inconsistent at %d\n", i);
            return 4;
        }
    }

    write_all("permuted.raw", permuted_image, BSIZE);
    write_all("cipher.raw", cipher, BSIZE);
    write_all("pixel_position.bin", position, sizeof(position));
    write_all("s1.bin", map_perm, BSIZE * sizeof(double));

    printf("PS model: m_perm=%.17g (0x%016llx) dt=%d mu=%d\n",
           mperm.f, (unsigned long long)mperm.i, PS_DT, PS_MU_PERM);
    return 0;
}
