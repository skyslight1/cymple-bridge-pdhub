// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdint.h>
#include <stddef.h>
namespace bridge {
constexpr size_t SLOT=256, HEADER=64, PAYLOAD=192;
constexpr uint32_t crcStep(uint32_t c,uint8_t b) { c^=b; for(int i=0;i<8;++i)c=(c>>1)^((c&1)?0xedb88320U:0); return c; }
constexpr uint32_t crc32(const uint8_t* p,size_t n) { uint32_t c=~0U; for(size_t i=0;i<n;++i)c=crcStep(c,p[i]); return ~c; }
constexpr void put(uint8_t* p,size_t at,uint64_t v,size_t n) { for(size_t i=0;i<n;++i)p[at+i]=uint8_t(v>>(8*i)); }
struct Fields { uint8_t eye=0; uint32_t seq=0; uint64_t boot=1; uint32_t frame=0,total=0,offset=0; uint64_t capture=0; uint32_t jpegCrc=0,drops=0; uint16_t status=0; };
constexpr void encode(uint8_t* out,const Fields& f,const uint8_t* payload,uint16_t len) {
 for(size_t i=0;i<SLOT;++i)out[i]=0;
 out[0]='C';out[1]='S';out[2]='B';out[3]='1';out[4]=1;out[5]=len?2:1;out[6]=f.eye;
 out[7]=len?((f.offset==0?1:0)|(f.offset+len==f.total?2:0)):0;
 put(out,8,64,2);put(out,10,len,2);put(out,12,f.seq,4);put(out,16,f.boot,8);
 if(len) {put(out,24,f.frame,4);put(out,28,f.total,4);put(out,32,f.offset,4);put(out,36,f.offset/192,4);put(out,40,f.capture,8);put(out,48,f.jpegCrc,4);}
 put(out,52,f.drops,4);put(out,56,len?0:f.status,2);
 for(size_t i=0;i<len;++i)out[64+i]=payload[i];
 uint32_t c=~0U;for(size_t i=0;i<60;++i)c=crcStep(c,out[i]);for(size_t i=64;i<256;++i)c=crcStep(c,out[i]);put(out,60,~c,4);
}
// Shared runtime state: queue success reserves; only driver-returned results commit.
struct Progress {
 uint32_t total=0,reserved=0,committed=0; unsigned inflight=0; bool poisoned=false;
 constexpr void begin(uint32_t n) {total=n;reserved=committed=0;inflight=0;poisoned=false;}
 constexpr bool canCopy() const {return !poisoned && reserved<total;}
 constexpr void queued(uint32_t n) {reserved+=n;++inflight;}
 constexpr bool complete(uint32_t offset,uint32_t n,size_t bits) {
  --inflight;
  bool firstError=false;
  if(bits!=2048 || (!poisoned && offset!=committed)) {firstError=!poisoned;poisoned=true;}
  if(!poisoned)committed+=n;
  return firstError;
 }
 constexpr bool releasable() const {return inflight==0 && (poisoned || (reserved==total && committed==total));}
};
}
