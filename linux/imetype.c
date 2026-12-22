// SPDX-License-Identifier: GPL-3.0-only
// Pipe from the worker, private to this dictation session. No clipboard or FIFO.
#include <stdio.h>
#include <unistd.h>
#include <string.h>
#include <stdlib.h>
#include <poll.h>
#include "ime.h"
typedef struct zwp_input_method_v2 IM;
static struct wl_seat *seat;
static struct zwp_input_method_manager_v2 *manager;
static int pending,active,dead;
static unsigned serial;
static void global(void *p,struct wl_registry *r,uint32_t n,const char *s,uint32_t v){
 if(!seat&&!strcmp(s,"wl_seat"))seat=wl_registry_bind(r,n,&wl_seat_interface,1);
 if(!manager&&!strcmp(s,"zwp_input_method_manager_v2"))manager=wl_registry_bind(r,n,&zwp_input_method_manager_v2_interface,1);
}
static void removed(void*p,struct wl_registry*r,uint32_t n){}
static void on(void*p,IM*i){pending=1;}
static void off(void*p,IM*i){pending=0;}
static void text(void*p,IM*i,const char*t,uint32_t a,uint32_t b){}
static void cause(void*p,IM*i,uint32_t c){}
static void content(void*p,IM*i,uint32_t a,uint32_t b){}
static void done(void*p,IM*i){serial++;active=pending;}
static void unavailable(void*p,IM*i){dead=1;}
int main(void){
 struct wl_display*d=wl_display_connect(NULL);
 if(!d)return 1;
 struct wl_registry*r=wl_display_get_registry(d);
 const struct wl_registry_listener l={global,removed};
 wl_registry_add_listener(r,&l,NULL);
 if(wl_display_roundtrip(d)<0||!manager||!seat)return 1;
 IM*i=zwp_input_method_manager_v2_get_input_method(manager,seat);
 const struct zwp_input_method_v2_listener events={on,off,text,cause,content,done,unavailable};
 zwp_input_method_v2_add_listener(i,&events,NULL);
 if(wl_display_roundtrip(d)<0||dead)return 1;
 struct pollfd f[2]={{wl_display_get_fd(d),POLLIN,0},{0,POLLIN,0}};
 char *line=NULL;size_t capacity=0;
 setvbuf(stdin,NULL,_IONBF,0);
 while(!dead&&poll(f,2,-1)>0){
  if(f[0].revents&&wl_display_dispatch(d)<0)break;
  if(f[1].revents){
   if(getline(&line,&capacity,stdin)<0||wl_display_roundtrip(d)<0||dead)break;
   line[strcspn(line,"\n")]=0;
   if(active&&strlen(line)<3900){
    zwp_input_method_v2_commit_string(i,line);
    zwp_input_method_v2_commit(i,serial);
    if(wl_display_flush(d)<0)break;
    puts("sent");
   }else puts("fallback");
   fflush(stdout);
  }
 }
 free(line);wl_display_disconnect(d);return 0;
}
