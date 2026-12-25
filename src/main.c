typedef unsigned short W;
typedef unsigned int D;
typedef void *H;
extern D GetModuleFileNameW(H,W*,D);
extern D GetSystemDirectoryW(W*,D);
extern int SetEnvironmentVariableW(const W*,const W*);
extern int CreateProcessW(W*,W*,H,H,int,D,H,W*,void*,void*);
extern D WaitForSingleObject(H,D);
extern int GetExitCodeProcess(H,D*);
extern void ExitProcess(D);
static W path[32768],app[32768];
static W command[]=
#include "command.h"
;
static struct {D size;unsigned char rest[100];} si={104};
static struct {H proc,thread;D pid,tid;} pi;
void entry(void){
 D n=GetModuleFileNameW(0,path,32768),status=1;
 if(!n||n>=32768||!SetEnvironmentVariableW(L"SNAP_CLEANER_EXE",path))ExitProcess(2);
 n=GetSystemDirectoryW(app,32768);
 if(!n||n>32600)ExitProcess(3);
 const W *suffix=L"\\WindowsPowerShell\\v1.0\\powershell.exe";
 while(*suffix) app[n++]=*suffix++;
 if(!CreateProcessW(app,command,0,0,0,0x08000000,0,0,&si,&pi))ExitProcess(4);
 WaitForSingleObject(pi.proc,0xffffffff);
 GetExitCodeProcess(pi.proc,&status);ExitProcess(status);
}
