// Frame-local symmetric int8 quantization; DOTPROD16 adds a low-order residual plane.
#include <arm_neon.h>
#include <stdint.h>
#include <math.h>
typedef struct {int8_t q[64*12], residual[64*12];float scale[12];} Tile;
static int8_t hi[128][64*8],lo[128][64*8];
static float scale[128][8];
void dot_weights(const float *wf) {
    for(int g=0;g<128;g++)for(int o=0;o<8;o++){
        const float *w=wf+g*62*8+o;
        float peak=1e-12f;
        for(int k=0;k<62;k++)peak=fmaxf(peak,fabsf(w[8*k]));
        scale[g][o]=peak/127.0f;
        for(int k=0;k<62;k++){
            int j=(k/4)*32+o*4+k%4;
            float a=w[8*k]*(127.0f/peak);
            int v=lrintf(a);
            hi[g][j]=(int8_t)v;lo[g][j]=(int8_t)lrintf((a-v)*128.f);
        }
    }
}
void dot_input(const float *x,Tile *t,int extra){
    for(int j=0;j<12;j+=4){
        float32x4_t peak=vdupq_n_f32(1e-12f);
        for(int k=0;k<62;k++)peak=vmaxq_f32(peak,vabsq_f32(vld1q_f32(x+12*k+j)));
        float32x4_t inv=vdivq_f32(vdupq_n_f32(127.f),peak);
        vst1q_f32(t->scale+j,vmulq_n_f32(peak,1.f/127.f));
        for(int k=0;k<64;k+=4){
            int8x8x4_t pack;
            for(int i=0;i<4;i++){
                float32x4_t a=k+i<62?vmulq_f32(vld1q_f32(x+(k+i)*12+j),inv):vdupq_n_f32(0);
                int32x4_t high=vcvtnq_s32_f32(a),low=vdupq_n_s32(0);
                if(extra)low=vcvtnq_s32_f32(vmulq_n_f32(vsubq_f32(a,vcvtq_f32_s32(high)),128.f));
                pack.val[i]=vmovn_s16(vcombine_s16(vmovn_s32(high),vmovn_s32(low)));
            }
            int8_t tmp[32];vst4_s8(tmp,pack);
            int off=(k/4)*48+j*4;
            vst1q_s8(t->q+off,vld1q_s8(tmp));
            if(extra)vst1q_s8(t->residual+off,vld1q_s8(tmp+16));
        }
    }
}
static inline __attribute__((always_inline)) void dot8(const int8_t*x,const int8_t*w,int32_t*out){
#define EACH(M) M(0,u,0) M(1,u,1) M(2,u,2) M(3,u,3) M(4,v,0) M(5,v,1) M(6,v,2) M(7,v,3)
#define BEGIN(j,r,l) int32x4_t a##j=vdupq_n_s32(0),b##j=vdupq_n_s32(0),c##j=vdupq_n_s32(0);
    EACH(BEGIN)
    for(int k=0;k<16;k++){
        int8x16_t u=vld1q_s8(w+32*k),v=vld1q_s8(w+32*k+16);
        int8x16_t p=vld1q_s8(x+48*k),q=vld1q_s8(x+48*k+16),s=vld1q_s8(x+48*k+32);
#define MAC(j,r,l) a##j=vdotq_laneq_s32(a##j,p,r,l);b##j=vdotq_laneq_s32(b##j,q,r,l);c##j=vdotq_laneq_s32(c##j,s,r,l);
        EACH(MAC)
    }
#define STORE(j,r,l) vst1q_s32(out+12*j,a##j);vst1q_s32(out+12*j+4,b##j);vst1q_s32(out+12*j+8,c##j);
    EACH(STORE)
}
void dot_project(const Tile*t,int g,const float *bias,int extra,float*out){
    int32_t a[96],b[96],c[96];
    dot8(t->q,hi[g],a);
    if(extra){dot8(t->residual,hi[g],b);dot8(t->q,lo[g],c);}
    for(int o=0;o<8;o++)for(int j=0;j<12;j+=4){
        int i=o*12+j;
        float32x4_t r=vcvtq_f32_s32(vld1q_s32(a+i));
        if(extra)r=vfmaq_n_f32(r,vcvtq_f32_s32(vaddq_s32(vld1q_s32(b+i),vld1q_s32(c+i))),1.f/128);
        vst1q_f32(out+i,vfmaq_f32(vdupq_n_f32(bias[o]),r,vmulq_n_f32(vld1q_f32(t->scale+j),scale[g][o])));
    }
}
