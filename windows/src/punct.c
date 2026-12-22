#include "c-api.h"
#include <stdio.h>
#include <string.h>
int main(int argc,char **argv){
 if(argc!=2)return 1;
 SherpaOnnxOnlinePunctuationConfig cfg={{"engine/model.int8.onnx","engine/bpe.vocab",1,0,"cpu"}};
 const SherpaOnnxOnlinePunctuation *p=SherpaOnnxCreateOnlinePunctuation(&cfg);
 if(!p)return 2;
 char line[65536];int serve=!strcmp(argv[1],"--serve");
 do{
  if(serve&&!fgets(line,sizeof line,stdin))break;
  if(serve)line[strcspn(line,"\r\n")]=0;
  const char *out=SherpaOnnxOnlinePunctuationAddPunct(p,serve?line:argv[1]);
  puts(out?out:"");fflush(stdout);
  if(out)SherpaOnnxOnlinePunctuationFreeText(out);
 }while(serve);
 SherpaOnnxDestroyOnlinePunctuation(p);
 return 0;
}
