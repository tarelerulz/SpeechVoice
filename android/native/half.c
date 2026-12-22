// Android Heart Nano FP16 8-channel by 12-frame projection.
// This translation unit is reached only when ASIMDHP is available.
#include <arm_neon.h>
#include <stddef.h>
void half_pack(const float *x, __fp16 *y, int n){
    for(int i=0;i<n;i+=4)vst1_f16(y+i,vcvt_f16_f32(vld1q_f32(x+i)));
}
void half_project(const __fp16 *x, const __fp16 *w, const float *bias, int k, float *out){
#define BEGIN(j) float16x8_t a##j=vdupq_n_f16(0);float16x4_t b##j=vdup_n_f16(0);
#define EACH(M) M(0) M(1) M(2) M(3) M(4) M(5) M(6) M(7)
    EACH(BEGIN)
    for(int i=0;i<k;i++){
        float16x8_t left=vld1q_f16(x+12*i), v=vld1q_f16(w+8*i);
        float16x4_t right=vld1_f16(x+12*i+8);
#define MAC(j) a##j=vfmaq_laneq_f16(a##j,left,v,j); b##j=vfma_laneq_f16(b##j,right,v,j);
        EACH(MAC)
    }
#define STORE(j) {float32x4_t z=vdupq_n_f32(bias[j]); float *dst=out+j*12; \
    vst1q_f32(dst,vaddq_f32(z,vcvt_f32_f16(vget_low_f16(a##j)))); \
    vst1q_f32(dst+4,vaddq_f32(z,vcvt_f32_f16(vget_high_f16(a##j)))); \
    vst1q_f32(dst+8,vaddq_f32(z,vcvt_f32_f16(b##j))); }
    EACH(STORE)
}
