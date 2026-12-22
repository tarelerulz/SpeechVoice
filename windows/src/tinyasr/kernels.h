#pragma once
#include <stdint.h>

typedef struct {
    int n, k, kp, bits, blocked;
    const int8_t *w;  // int8: [n][kp]; int4: packed [n][kp/2] (per 32-block: byte j = w[j] | w[j+16] << 4, offset +8)
    const float *s;   // [n] per-row weight scale
    const float *b;   // [n] bias
} tasr_qlin_t;

// out[t] = dot(x + t*ldq, w) for t < T (kp multiple of 16, 16-byte aligned rows)
void tasr_dot_rows_s8(const int8_t *w, const int8_t *x, int ldq, int T, int kp, int32_t *out);
// int8 dot product; kp multiple of 16, both pointers 16-byte aligned.
int32_t tasr_dot_s8(const int8_t *a, const int8_t *b, int kp);
// unpack one int4 row (kp multiple of 32) to int8
void tasr_unpack_s4(const uint8_t *src, int8_t *dst, int kp);
// dynamic symmetric per-row int8 quantization: xq rows are ldq bytes (>= kp, zero padded to kp), xs = row scale
void tasr_quant_rows(const float *x, int T, int K, int ldx, int8_t *xq, int ldq, int kp, float *xs);
// y[t][n] = sum_k xq[t][k] * w[n][k] * xs[t] * s[n] + b[n]
void tasr_qlin(const tasr_qlin_t *L, const int8_t *xq, const float *xs, int T, int ldq, float *y, int ldy, int8_t *wtmp);
// outputs [n0, n1) (multiples of 16 for blocked layers). wtmp >= 16*kp+16 bytes (blocked) or kp bytes; acc >= 64*16
void tasr_qlin_range(const tasr_qlin_t *L, const int8_t *xq, const float *xs, int T, int ldq, float *y, int ldy,
                     int8_t *wtmp, int32_t *acc, int n0, int n1);
// int4-blocked GEMM on an unpacked [kp][16] tile (kp multiple of 16, <= 512): out[t][j] for 16 outputs
void tasr_gemm_blk16(const int8_t *tile, int kp, const int8_t *x, int ldq, int T, int32_t *out);
// Two-block (32-output) GEMM: loads each activation chunk once for both blocks A and B.
// tileA and tileB are adjacent unpacked [kp][16] tiles (kp <= 512). DOTPROD path only; other builds call blk16 twice.
void tasr_gemm_blk32(const int8_t *tileA, const int8_t *tileB, int kp,
                     const int8_t *x, int ldq, int T, int32_t *outA, int32_t *outB);
// out[t] = dot48(q, x + t*ldx) (both 16-byte aligned)
void tasr_gemm_s8_xr(const int8_t *W, int kp, int nb, const int8_t *x, int ldq, int T, int32_t *acc);
void tasr_dot48_rows(const int8_t *q, const int8_t *x, int ldx, int T, int32_t *out);
// 4 consecutive 48-byte queries (stride ldq) against T rows of x (stride ldx): o_r[t] = dot48(q4 + r*ldq, x + t*ldx)
void tasr_dot48_4q(const int8_t *q4, int ldq, const int8_t *x, int ldx, int T,
                   int32_t *o0, int32_t *o1, int32_t *o2, int32_t *o3);

#if defined(__AVX__) && !defined(TASR_NO_SIMD)
#include <immintrin.h>
// Reducing maxima in parallel leaves the result unchanged for finite inputs.
static inline float x86_max8(__m256 x)
{
    __m128 a = _mm_max_ps(_mm256_castps256_ps128(x), _mm256_extractf128_ps(x, 1));
    a = _mm_max_ps(a, _mm_movehl_ps(a, a));
    return _mm_cvtss_f32(_mm_max_ss(a, _mm_shuffle_ps(a, a, 1)));
}

static inline float x86_absmax(const float *x, int n)
{
    __m256 a = _mm256_setzero_ps(), b = a, sign = _mm256_set1_ps(-0.f);
    int i = 0;
    for (; i + 16 <= n; i += 16) {
        a = _mm256_max_ps(a, _mm256_andnot_ps(sign, _mm256_loadu_ps(x + i)));
        b = _mm256_max_ps(b, _mm256_andnot_ps(sign, _mm256_loadu_ps(x + i + 8)));
    }
    float m = x86_max8(_mm256_max_ps(a, b));
    for (; i < n; i++) {
        float v = __builtin_fabsf(x[i]);
        if (v > m) m = v;
    }
    return m;
}

// Values are scaled to [-127,127]. Convert under the default nearest-even mode.
static inline void x86_quant(const float *x, int n, float inv, int8_t *q)
{
    __m128 scale = _mm_set1_ps(inv);
    int i = 0;
    for (; i + 16 <= n; i += 16) {
        __m128i a = _mm_cvtps_epi32(_mm_mul_ps(scale, _mm_loadu_ps(x + i)));
        __m128i b = _mm_cvtps_epi32(_mm_mul_ps(scale, _mm_loadu_ps(x + i + 4)));
        __m128i c = _mm_cvtps_epi32(_mm_mul_ps(scale, _mm_loadu_ps(x + i + 8)));
        __m128i d = _mm_cvtps_epi32(_mm_mul_ps(scale, _mm_loadu_ps(x + i + 12)));
        _mm_storeu_si128((__m128i *)(q+i), _mm_packs_epi16(_mm_packs_epi32(a,b), _mm_packs_epi32(c,d)));
    }
    for (; i < n; i++) q[i] = (int8_t)_mm_cvtss_si32(_mm_set_ss(x[i] * inv));
}
#endif
