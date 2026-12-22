#include <stdlib.h>
#define posix_memalign(p,a,n) ((*(void**)(p)=malloc(n))==NULL)
#define sysconf(x) 4
