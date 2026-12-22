// SpeechVoice Android test build. All calls serialized on a single Java executor.
#include "nano.inc"
#include "clarity.h"
extern "C" {
#include "tinyasr.h"
#include "tasr_nemo.h"
#include "tinyasr_lm.h"
}
#ifndef TEST
#include <jni.h>
#include "c-api.h"
#endif
using namespace std;
extern "C" int current_heart_mode(void);
static string home;
static fast_fe::FastFrontend fe;
static tasr_nemo_t *asr;
static tasr_decoder_t *decoder;
static vector<uint8_t> model,lm;
static vector<uint8_t> file(const string &n){
 ifstream f(home+"/"+n,ios::binary|ios::ate);
 if(!f||f.tellg()<=0)throw runtime_error("Missing "+n);
 vector<uint8_t> b((size_t)f.tellg());f.seekg(0);f.read((char*)b.data(),b.size());if(!f)throw runtime_error("Incomplete file");return b;
}
static void initVoice(string lib){
 if(fe.ok)return;
 ifstream f(home+"/nano.bin",ios::binary);
 auto num=[&](){uint32_t n;f.read((char*)&n,4);if(!f)throw runtime_error("Incomplete Heart Nano model");return n;};
 if(num()!=103)throw runtime_error("Invalid Heart Nano model");
 for(int i=0;i<103;++i){
  unsigned n=num(),m=num();if(n>256||m>300000)throw runtime_error("Invalid weight dimensions");
  string key(n,' ');f.read(key.data(),n);
  auto &v=W[key].v;v.resize(m);f.read((char*)v.data(),4*m);
  if(!f)throw runtime_error("Incomplete weights");
 }
 merged_embed();init_neon_front();
 if(!fe.init(lib,home+"/espeak-ng-data"))throw runtime_error("Could not initialize English pronunciation");
}
// Match the Pi reader: prevent the punctuation splitter from splitting contractions.
// Keep literal single quotes outside words unchanged.
static string forVoice(const string &text){
 string out;out.reserve(text.size());
 auto letter=[](unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z');};
 for(size_t i=0;i<text.size();++i){
  if(text[i]==39 && i && i+1<text.size() && letter(text[i-1]) && letter(text[i+1]))
   out+="’";
  else out+=text[i];
 }
 return out;
}
// The Java single-thread executor owns the signal history between chunks.
static HeartClarity clarityFilter;
static vector<int16_t> speak(const string &original,bool clarity=true,bool first=true){
 const string s=forVoice(original);
 auto t=fe.encode(s);uint64_t seed=17;for(unsigned char c:s)seed=seed*131+c;
 vector<int64_t> dur;auto pcm=synth(t.token_ids,seed,3,dur);
 vector<int16_t> out(pcm.size());hn_finish_audio(pcm.data(),pcm.size(),out.data(),3,1,-40,1,6,3500,.30,3);
 if(first)clarityFilter.reset();
 if(clarity)clarityFilter.process(out.data(),out.size());
 return out;
}
static void initAsr(){
 if(!asr){
  tasr_set_threads(3);model=file("nemo8.tnm");lm=file("nemo_lm.tlm");
  auto l=tasr_lm_load(lm.data(),lm.size());if(!l)throw runtime_error("Invalid language model");
  decoder=tasr_decoder_create(l,1025,4,6,tasr_lm_weight(l,.3f),tasr_lm_bonus(l,.5f));
  asr=tasr_nemo_load(model.data(),model.size());if(!asr)throw runtime_error("Invalid speech model");
 }
}
static string recognize(const int16_t *pcm,int n){
 initAsr();
 char words[16384]={};tasr_nemo_transcribe(asr,pcm,n,decoder,words,sizeof words,nullptr,0,nullptr);
 return words;
}
#ifdef TEST
int main(){
 home="assets";initVoice("./es-arm/src/libespeak-ng/libespeak-ng.so");
 initAsr();
 if(forVoice("'hello'")!="'hello'")return 2;
 for(auto word:{"don't","Don't","DON'T","can't","won't","I'm","we're","they've","isn't","you'll","I'd","it's"}){
  string n=forVoice(word);
  if(n==word||forVoice(n)!=n||fe.encode(n).token_ids.size()<3)return 3;
  cerr<<word<<" => "<<fe.phonemize_raw(n)<<endl;
 }
 if(fe.encode("don't").token_ids==fe.encode(forVoice("don't")).token_ids)return 4;
 auto p=speak("I don't know if you can hear me, but this is a test of the voice on my phone.");
 if(p!=speak("I don’t know if you can hear me, but this is a test of the voice on my phone."))return 5;
 cerr<<"Both spellings produced identical PCM."<<endl;
 ofstream("test.pcm",ios::binary).write((char*)p.data(),p.size()*2);
 for(int mode:{0,1,2,3,4,5,0}){
  hn_cpu2_set_engine(mode,-1);
  const char *phrase="I don't know if you can hear me, but this is a test of the voice on my phone.";
  auto before=speak(phrase,false,true);
  auto audio=speak(phrase,true,true);
  if(before==audio||before.size()!=audio.size())return 40+mode;
  ofstream("before"+to_string(mode)+".pcm",ios::binary).write((char*)before.data(),before.size()*2);
  if(current_heart_mode()!=mode || p.size()!=audio.size() || ((p==audio)!=(mode==0)))return 10+mode;
  double signal=0,error=0;
  for(size_t i=0;i<audio.size();i++){
   double diff=(double)p[i]-audio[i];signal+=double(p[i])*p[i];error+=diff*diff;
  }
  cerr<<"Engine "<<mode<<" length "<<audio.size()<<" SNR "<<10*log10(signal/(error+1e-20))<<" dB"<<endl;
  ofstream("mode"+to_string(mode)+".pcm",ios::binary).write((char*)audio.data(),audio.size()*2);
 }
 auto b=file("sample.raw");cerr<<"samples: "<<p.size()<<" text: "<<recognize((int16_t*)b.data(),b.size()/2)<<endl;
 _Exit(0);
}
#else
static string str(JNIEnv *e,jstring s){const char *p=e->GetStringUTFChars(s,0);string v(p);e->ReleaseStringUTFChars(s,p);return v;}
static void err(JNIEnv *e,const exception &x){e->ThrowNew(e->FindClass("java/lang/IllegalStateException"),x.what());}
extern "C" JNIEXPORT void JNICALL Java_net_tarelerulz_speechvoice_Main_warm(JNIEnv*e,jclass,jstring dir,jstring lib){
 try{home=str(e,dir);initAsr();initVoice(str(e,lib));}catch(const exception&x){err(e,x);}
}
extern "C" JNIEXPORT jshortArray JNICALL Java_net_tarelerulz_speechvoice_Main_synthesize(JNIEnv*e,jclass,jstring dir,jstring lib,jstring s,jint mode,jboolean clarity,jboolean first){
 try{home=str(e,dir);initVoice(str(e,lib));hn_cpu2_set_engine(mode,-1);if(current_heart_mode()!=mode)throw runtime_error("Engine unsupported by this CPU");auto p=speak(str(e,s),clarity,first);auto a=e->NewShortArray(p.size());if(a)e->SetShortArrayRegion(a,0,p.size(),p.data());return a;}catch(const exception&x){err(e,x);return nullptr;}
}
extern "C" JNIEXPORT jstring JNICALL Java_net_tarelerulz_speechvoice_Main_transcribe(JNIEnv*e,jclass,jstring dir,jshortArray a){
 try{home=str(e,dir);vector<int16_t> in(e->GetArrayLength(a));e->GetShortArrayRegion(a,0,in.size(),in.data());
 auto t=recognize(in.data(),in.size());if(!t.empty()){
 static const SherpaOnnxOnlinePunctuation *punct=nullptr;
 if(!punct){auto m=home+"/model.int8.onnx",v=home+"/bpe.vocab";SherpaOnnxOnlinePunctuationConfig c={{m.c_str(),v.c_str(),1,0,"cpu"}};punct=SherpaOnnxCreateOnlinePunctuation(&c);}
 if(punct){auto p=SherpaOnnxOnlinePunctuationAddPunct(punct,t.c_str());if(p){t=p;SherpaOnnxOnlinePunctuationFreeText(p);}}
 if(!t.empty()){t[0]=toupper((unsigned char)t[0]);if(t.back()==',')t.pop_back();if(!t.empty()&&string(".?!").find(t.back())==string::npos)t+=".";}
 }return e->NewStringUTF(t.c_str());}catch(const exception&x){err(e,x);return nullptr;}
}
#endif
