// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.util.*;
import java.util.function.Consumer;
import static org.cymple.ch347bridge.core.Wire.*;
public final class SpiFrameAssembler {
 private final int eye;private final Consumer<String> log;private long boot;private final ArrayDeque<Long> retired=new ArrayDeque<>(),done=new ArrayDeque<>();private long seq=-1;private Partial current;public long idleUs=500000,lifetimeUs=5000000,budgetUs=10000;
 private final long[] fields=new long[19];
 private static class Partial {long id,capture,crc,first,last;byte[] bytes;BitSet covered=new BitSet();int count;}
 public SpiFrameAssembler(int e,Consumer<String> l){eye=e;log=l;}
 public void clear(){current=null;boot=0;seq=-1;retired.clear();done.clear();}
 private void drop(String why){if(current!=null){remember(current.id);current=null;log.accept(why);}}
 private void remember(long id){done.add(id);while(done.size()>64)done.remove();}
 public void expire(long now){if(current!=null){if(now-current.first>=lifetimeUs)drop("SPI_LIFETIME_TIMEOUT");else if(now-current.last>=idleUs)drop("SPI_IDLE_TIMEOUT");}}
 public Frame accept(byte[] wire,long now){expire(now);long[] f=fields;SpiSlotCodec.decodeFields(wire,eye,f);long incoming=f[8],id=f[9],off=f[11],s=f[7];int kind=(int)f[2];
 if(incoming!=boot){if(retired.contains(incoming)||(kind!=1&&off!=0))return null;if(boot!=0){retired.add(boot);while(retired.size()>8)retired.remove();}boot=incoming;current=null;done.clear();seq=-1;log.accept("BOOT_CHANGE eye="+eye);}
 if(seq>=0){long delta=(s-seq)&0xffffffffL;if(delta==0||delta>=0x80000000L)return null;}seq=s;
 if(kind==1){if(f[16]!=0)log.accept("CAMERA_STATUS eye="+eye+" status="+f[16]);return null;}
 if(done.contains(id))return null;
 if(current==null||current.id!=id){if(off!=0)return null;drop("NEW_FIRST");current=new Partial();current.id=id;current.capture=f[13];current.crc=f[14];current.bytes=new byte[(int)f[10]];current.first=current.last=now;}
 Partial p=current;if(p.bytes.length!=f[10]||p.capture!=f[13]||p.crc!=f[14]){drop("SPI_METADATA_CONFLICT");return null;}
 int length=(int)f[6];int index=(int)off/192;if(p.covered.get(index)){for(int i=0;i<length;i++)if(p.bytes[(int)off+i]!=wire[64+i]){drop("SPI_DUPLICATE_CONFLICT");break;}return null;}
 if(now-p.last>budgetUs)log.accept("SERVICE_BUDGET_EXCEEDED eye="+eye);System.arraycopy(wire,64,p.bytes,(int)off,length);p.covered.set(index);p.count+=length;p.last=now;
 if(p.count!=p.bytes.length)return null;current=null;remember(id);require(crc(p.bytes)==p.crc,"JPEG_CRC");jpeg(p.bytes);return new Frame(eye,boot,id,p.capture,p.first,now,p.bytes);
 }
 public int allocated(){return current==null?0:current.bytes.length;}
}
