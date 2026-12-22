#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstddef>

// Heart Nano mono PCM at 24 kHz. One instance per continuous reading.
// RBJ high shelf with 3 dB gain at a 3 kHz turnover and Q=0.5.
// Downward RMS compressor with a soft knee in the log-amplitude domain.
class HeartClarity {
    double x1=0,x2=0,y1=0,y2=0,env=0;
    double b0,b1,b2,a1,a2;
    static constexpr double fs=24000., attack=4000./(2.*fs), release=4000./(30.*fs);
    const double threshold=std::pow(10.,-26./20.);
    const double knee=6., low=threshold/std::sqrt(knee), hi=threshold*std::sqrt(knee);
    const double width=std::log(knee), makeup=std::pow(10.,11./20.);
    static constexpr double slope=1./2.5-1.;
public:
    HeartClarity(){
        const double A=std::pow(10.,3./40.), w=2.*std::acos(-1.)*3000./fs;
        const double c=std::cos(w), beta=2.*std::sqrt(A)*std::sin(w);
        const double a0=(A+1)-(A-1)*c+beta;
        a1=2*((A-1)-(A+1)*c)/a0;
        a2=((A+1)-(A-1)*c-beta)/a0;
        b0=A*((A+1)+(A-1)*c+beta)/a0;
        b1=-2*A*((A-1)+(A+1)*c)/a0;
        b2=A*((A+1)+(A-1)*c-beta)/a0;
    }
    void reset(){x1=x2=y1=y2=env=0;}
    void process(int16_t *audio,size_t count){
        for(size_t i=0;i<count;++i){
            const double x=audio[i]/32768.;
            const double y=b0*x+b1*x1+b2*x2-a1*y1-a2*y2;
            x2=x1;x1=x;y2=y1;y1=y;
            const double power=y*y;
            env+=(power-env)*(power>env?attack:release);
            double gain=makeup;
            if(env>low*low){
                double rms=std::sqrt(env);
                if(rms>=hi)gain*=std::exp(slope*std::log(rms/threshold));
                else{
                    double u=std::log(rms/low);
                    gain*=std::exp(slope*u*u/(2*width));
                }
            }
            const double out=y*gain;
            audio[i]=static_cast<int16_t>(std::lrint(std::clamp(out*32768.,-32768.,32767.)));
        }
    }
};
