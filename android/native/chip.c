#include <jni.h>
#include <sys/auxv.h>
#include <asm/hwcap.h>
JNIEXPORT jint JNICALL Java_net_tarelerulz_speechvoice_Main_features(JNIEnv*env,jclass cls){
 unsigned long c=getauxval(AT_HWCAP);
 return ((c&HWCAP_ASIMDDP)?1:0)|((c&HWCAP_ASIMDHP)?2:0);
}
