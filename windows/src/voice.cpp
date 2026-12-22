// SpeechVoice fast Windows CPU worker. stdin: N or H followed by UTF-8 text.
#define DSP_ONLY
#include "heart-finish.cpp"
#include "audiocpp.h"
#include <iostream>
#include <string>
#include <memory>
static audiocpp_registry *reg;
static audiocpp_model *model[2];
static audiocpp_session *session[2];
static void check(audiocpp_status status){
 if(status){auto e=audiocpp_last_error();throw std::runtime_error(e?e:"audio.cpp error");}
}
static void init(int n){
 if(session[n])return;
 if(!reg)check(audiocpp_registry_create(nullptr,&reg));
 audiocpp_model_config c{};c.family_hint="sanotts";
 if(!model[n])check(audiocpp_model_load(reg,n?"voice":"heart",&c,nullptr,&model[n]));
 std::unique_ptr<audiocpp_options,decltype(&audiocpp_options_free)> opts(audiocpp_options_create(),audiocpp_options_free);
 check(audiocpp_options_set(opts.get(),"sanotts.espeak_library_path","engine/espeakng_loader/espeak-ng.dll"));
 check(audiocpp_options_set(opts.get(),"sanotts.espeak_data_path","engine/espeakng_loader/espeak-ng-data"));
 audiocpp_backend_config b{"cpu",0,3};
 check(audiocpp_session_create(model[n],"tts","offline",&b,opts.get(),&session[n]));
}
int wmain(int argc,wchar_t **argv){
 if(argc!=2)return 2;
 std::string line;
 while(std::getline(std::cin,line)){
  try {
   if(line.size()<2)throw std::runtime_error("Empty request");
   if(line=="WARM"){init(1);std::cout<<"READY"<<std::endl;continue;}
   int n=line[0]=='N';
   init(n);
   std::unique_ptr<audiocpp_request,decltype(&audiocpp_request_free)> req(audiocpp_request_create(),audiocpp_request_free);
   check(audiocpp_request_set_text(req.get(),line.c_str()+1,nullptr));
   audiocpp_result *r=nullptr;check(audiocpp_session_run(session[n],req.get(),&r));
   std::unique_ptr<audiocpp_result,decltype(&audiocpp_result_free)> result(r,audiocpp_result_free);
   const float *x=nullptr;size_t frames=0;int rate=0,ch=0;
   check(audiocpp_result_audio(r,&x,&frames,&rate,&ch));
   if(!x||!frames||rate!=24000||ch!=1)throw std::runtime_error("Unexpected audio");
   std::vector<int16_t> pcm(frames);
   for(size_t i=0;i<frames;i++)pcm[i]=(int16_t)std::lround(std::clamp(x[i]*32767.f,-32768.f,32767.f));
   if(heart_dsp(pcm.data(),frames,3,-40,n?6:4))throw std::runtime_error("DSP error");
   FILE*f=_wfopen(argv[1],L"wb");if(!f)throw std::runtime_error("Cannot write output");
   size_t count=fwrite(pcm.data(),2,frames,f);if(fclose(f)||count!=frames)throw std::runtime_error("Short write");
   std::cout<<"OK "<<frames<<std::endl;
  }catch(const std::exception &e){std::cerr<<e.what()<<std::endl;std::cout<<"ERROR"<<std::endl;}
 }
 for(int i=0;i<2;i++){if(session[i])audiocpp_session_free(session[i]);if(model[i])audiocpp_model_free(model[i]);}
 if(reg)audiocpp_registry_free(reg);
 return 0;
}

