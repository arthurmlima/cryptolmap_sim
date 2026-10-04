#include <stdint.h>
#include <stdio.h>
#include <math.h>

#include "image.h"

#ifdef FLOAT_PERM
    typedef float perm_prec;
#endif

#ifdef FLOAT_DIFF
    typedef float diff_prec;
#endif

#ifdef DOUBLE_PERM
    typedef double perm_prec;
#endif

#ifdef DOUBLE_DIFF
    typedef double diff_prec;
#endif

#define _MU_PERM_ MU_PERM
#define _MU_DIFF_ MU_DIFF

#define _DT_  DT

#define HEIGHT _H
#define WIDTH  _W

#define BSIZE HEIGHT*WIDTH

#define _CIPHER_EXPR_  CEXPR

// Perturbation added to the diffusion initial condition x0'' (key-sensitivity
// test, e.g. -DDIFF_IC_DELTA="(-POW(10,-14))"). 0 for normal encryption.
#ifndef DIFF_IC_DELTA
#define DIFF_IC_DELTA 0.0
#endif

// Perturbation added to the permutation initial condition x0' (same use).
#ifndef PERM_IC_DELTA
#define PERM_IC_DELTA 0.0
#endif

#define MOD std::modf
#define NORM 1.0
#define NORM_2 2.0
#define ABS std::fabs
#define POW std::pow

// y^2 of the second natural interval extension (mu*y - mu*y^2): the IEEE-754
// product y*y, as in the FPGA kernel and the ARM code. std::pow(y,2) is not
// correctly rounded (glibc differs from y*y in about 1 of 1200 calls) and
// would make the chaotic orbit depend on the C library.
#define SQR(y) ((y)*(y))

struct str
{
    perm_prec value;
    int index;
};