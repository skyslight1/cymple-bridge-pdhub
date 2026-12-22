// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.tests;
import org.cymple.ch347bridge.core.*;import java.io.*;import java.util.*;
public final class CoreTests {
 static int count;static void ok(boolean v,String m){if(!v)throw new AssertionError(m);count++;}static void bad(Runnable r,String e){try{r.run();throw new AssertionError("accepted "+e);}catch(IllegalArgumentException x){ok(e.equals(x.getMessage()),"expected "+e+" got "+x.getMessage());}}
 static byte[] jpeg(){byte[] b=new byte[635];b[0]=(byte)255;b[1]=(byte)216;b[633]=(byte)255;b[634]=(byte)217;for(int i=2;i<633;i++)b[i]=(byte)(i*31);return b;}
 static void codec(){byte[] j=jpeg(),s=SpiSlotCodec.slot(0,7,1,1,j,0,100);Map<String,Object> f=SpiSlotCodec.decode(s,0);ok(Wire.n(f,"payload_len")==192,"spi payload");ok(Arrays.equals(s,SpiSlotCodec.encode(f)),"spi reencode");byte[] net=NetworkCodec.data(new Frame(0,7,1,100,10,20,j),0,9,1);ok(Arrays.equals(net,NetworkCodec.encode(NetworkCodec.decode(net))),"net reencode");bad(()->SpiSlotCodec.decode(s,1),"PHYSICAL_EYE");byte[] c=s.clone();c[60]^=1;bad(()->SpiSlotCodec.decode(c,0),"CRC");}
 static void reply(){UsbReplyAssembler p=new UsbReplyAssembler();byte[] slot=new byte[256];for(int i=0;i<256;i++)slot[i]=(byte)i;byte[] a=new byte[103];a[0]=(byte)0xc3;a[1]=100;System.arraycopy(slot,0,a,3,100);p.feed(a,a.length);byte[] b=new byte[159];b[0]=(byte)0xc3;b[1]=(byte)156;System.arraycopy(slot,100,b,3,156);p.feed(b,b.length);ok(p.complete(),"reply complete");ok(Arrays.equals(slot,p.finish()),"reply bytes");UsbReplyAssembler wrong=new UsbReplyAssembler();bad(()->wrong.feed(new byte[]{1,1,0,0},4),"C3_COMMAND");}
 static void lifecycle(){Lifecycle l=new Lifecycle();long g=l.start("d",false),t=l.token();ok(l.state()==Lifecycle.State.WAIT_PERMISSION,"wait");ok(!l.grant(g,t,"d",false,false,true),"deny");ok(l.state()==Lifecycle.State.DENIED,"denied");long g2=l.start("d",false),t2=l.token();ok(!l.grant(g,t2,"d",true,true,true),"old generation");ok(l.grant(g2,t2,"d",true,true,true),"grant");}
 static void schedule(){EyeScheduler s=new EyeScheduler(0);ok(s.select(0)<0,"initial guard");ok(s.select(50000)==0,"left first");s.completed(0,50000,true);ok(s.select(52000)==1,"fair right");}
 static class FailingTransport implements UsbTransport{boolean closed;int calls;public int write(byte[] b,int t)throws IOException{if(closed)throw new IOException("DETACHED");return b.length;}public int read(byte[] b,int t)throws IOException{calls++;throw new IOException("EYE_FAIL");}public boolean alive(){return !closed;}public void close(){closed=true;}}
 static void pumpFailure(){FailingTransport ft=new FailingTransport();Ch347 c=new Ch347(ft,Ch347.REAL,m->{});final int[] loops={0};UsbPump pump=new UsbPump(c,new BoundedFrameQueue(),()->loops[0]>=2,m->{loops[0]++;});pump.run();ok(pump.errors==2,"per-eye slot failures isolated");ok(loops[0]>=2,"pump continued after eye errors");}
 static void simulation(){try{SimUsbTransport u=new SimUsbTransport(jpeg());Ch347 c=new Ch347(u,Ch347.REAL,m->{});c.configure(false,100,1000);ok(c.slot(0).length==256,"sim slot");c.close();}catch(Exception e){throw new AssertionError(e);}}
 static void generationRace(){
  Lifecycle l=new Lifecycle();long old=l.start("old",true);FailingTransport first=new FailingTransport();ok(l.opened(old,first),"old configure entered");
  java.util.concurrent.CountDownLatch configuring=new java.util.concurrent.CountDownLatch(1),resume=new java.util.concurrent.CountDownLatch(1);
  final int[] published={1},permission={1};final Throwable[] failure={null};
  Thread stale=new Thread(()->{try{configuring.countDown();if(!resume.await(3,java.util.concurrent.TimeUnit.SECONDS))throw new AssertionError("resume timeout");l.runIfCurrent(old,()->{l.cancel(Lifecycle.State.ERROR);published[0]=0;});l.runIfCurrent(old,()->permission[0]=0);l.runIfCurrent(old,()->published[0]=3);}catch(Throwable e){failure[0]=e;}},"stale-configure");
  stale.start();try{ok(configuring.await(3,java.util.concurrent.TimeUnit.SECONDS),"configure blocked");long fresh=l.start("new",true);FailingTransport second=new FailingTransport();ok(l.opened(fresh,second),"new configure");ok(l.streaming(fresh),"new streaming");published[0]=2;permission[0]=2;resume.countDown();stale.join(3000);ok(!stale.isAlive()&&failure[0]==null,"old worker finished");ok(l.valid(fresh)&&!second.closed,"stale configure failure cannot cancel new transport");ok(first.closed,"old transport closed");ok(published[0]==2,"stale publication rejected");ok(permission[0]==2,"stale permission cleanup rejected");ok(l.runIfCurrent(fresh,()->{published[0]=0;l.cancel(Lifecycle.State.ERROR);}),"current cleanup executes");ok(second.closed&&published[0]==0,"current resources closed");}catch(InterruptedException e){throw new AssertionError(e);}finally{resume.countDown();}
 }
 static void fullDuplex(){try{Ch347 c=new Ch347(new FailingTransport(),Ch347.REAL,m->{}).useFullDuplex();java.lang.reflect.Method select=Ch347.class.getDeclaredMethod("select",int.class,boolean.class);select.setAccessible(true);byte[] low=(byte[])select.invoke(c,0,true),high=(byte[])select.invoke(c,0,false),right=(byte[])select.invoke(c,1,true);ok((low[3]&255)==0xa0&&low[8]==0,"C2 left auto-deassert only");ok((high[3]&255)==0xe0,"C2 release auto-deassert");ok((right[8]&255)==0xa0&&right[3]==0,"C2 right isolated");byte[] reply=new byte[259];reply[0]=(byte)0xc2;reply[2]=1;for(int i=0;i<256;i++)reply[i+3]=(byte)i;UsbReplyAssembler parser=new UsbReplyAssembler(0xc2);for(byte value:reply)parser.feed(new byte[]{value},1);ok(parser.complete()&&parser.finish()[255]==(byte)255,"C2 fragmented reply");bad(()->new UsbReplyAssembler(0xc2).feed(new byte[]{(byte)0xc3,1,0,0},4),"C3_COMMAND");}catch(Exception e){throw new AssertionError(e);}}
 static void hexConversion(){byte[] all=new byte[256];for(int i=0;i<256;i++)all[i]=(byte)i;String encoded=Wire.hex(all);ok(encoded.length()==512&&encoded.startsWith("000102")&&encoded.endsWith("fdfeff"),"hex all unsigned bytes");ok(Arrays.equals(all,Wire.unhex(encoded)),"hex roundtrip all bytes");ok(Arrays.equals(new byte[]{(byte)0xab,(byte)0xcd},Wire.unhex("ABcd")),"hex mixed case");bad(()->Wire.unhex("0"),"HEX");bad(()->Wire.unhex("xz"),"HEX");}
 static void binaryPayload(){byte[] j=jpeg();SpiFrameAssembler assembler=new SpiFrameAssembler(0,m->{});Frame frame=null;for(int off=0;off<j.length;off+=192){byte[] b=SpiSlotCodec.slot(0,7,1,off/192+1,j,off,100);Map<String,Object> text=SpiSlotCodec.decode(b,0),binary=SpiSlotCodec.decodeBinary(b,0);long[] fields=new long[19];SpiSlotCodec.decodeFields(b,0,fields);String[] keys=("magic version kind eye flags header_len payload_len slot_seq boot_id frame_id jpeg_total offset fragment_index capture_us jpeg_crc32 dropped_frames status reserved slot_crc32").split(" ");for(int k=1;k<keys.length;k++)ok(fields[k]==Wire.n(text,keys[k]),"numeric field parity "+keys[k]);ok(!binary.containsKey("payload_hex"),"binary avoids hex allocation");for(String k:text.keySet())if(!k.equals("payload_hex"))ok(text.get(k).equals(binary.get(k)),"binary field parity "+k);frame=assembler.accept(b,off*10L);}ok(frame!=null&&Arrays.equals(frame.jpeg,j),"binary assembly bytes unchanged");byte[] corrupt=SpiSlotCodec.slot(0,7,2,9,j,0,200);corrupt[65]^=1;bad(()->SpiSlotCodec.decodeBinary(corrupt,0),"CRC");}
 static void binaryNetwork(){for(int size:new int[]{4,1104,1105,6784,65535}){byte[] j=new byte[size];for(int i=0;i<size;i++)j[i]=(byte)(i*31);Frame f=new Frame(0,7,9,100,200,300,j);long crc=Wire.crc(j);for(int off=0;off<size;off+=1104)ok(Arrays.equals(NetworkCodec.data(f,off,11,13),NetworkCodec.dataBinary(f,off,11,13,crc)),"binary network exact parity");}}
 static void espNowFramer(){
  byte[] leftPkt=new byte[12+100];leftPkt[0]=5;leftPkt[2]=(byte)(8+100);leftPkt[6]=0x64;leftPkt[8]=100;leftPkt[10]=0;leftPkt[11]=7;for(int i=0;i<100;i++)leftPkt[12+i]=(byte)(i^0x5a);
  byte[] rightPkt=new byte[12+64];rightPkt[0]=5;rightPkt[2]=(byte)(8+64);rightPkt[6]=0x40;rightPkt[8]=64;rightPkt[10]=1;rightPkt[11]=9;for(int i=0;i<64;i++)rightPkt[12+i]=(byte)(i*3);
  byte[] f1=EspNowUsbFramer.encodeVideoFrame(leftPkt),f2=EspNowUsbFramer.encodeVideoFrame(rightPkt),st=EspNowUsbFramer.encodeStatsFrame(10,20,1,2,1,-35,1);
  byte[] bad=f1.clone();bad[7]^=1;
  byte[] truncatedSpliced=Arrays.copyOf(f1,60);
  byte[] stream=new byte[5+bad.length+truncatedSpliced.length+f2.length+f1.length+st.length+f2.length];
  int p=0;stream[p++]=0x11;stream[p++]=0x22;stream[p++]='C';stream[p++]='Y';stream[p++]=0x00;
  System.arraycopy(bad,0,stream,p,bad.length);p+=bad.length;
  System.arraycopy(truncatedSpliced,0,stream,p,truncatedSpliced.length);p+=truncatedSpliced.length;
  System.arraycopy(f2,0,stream,p,f2.length);p+=f2.length;
  System.arraycopy(f1,0,stream,p,f1.length);p+=f1.length;
  System.arraycopy(st,0,stream,p,st.length);p+=st.length;
  System.arraycopy(f2,0,stream,p,f2.length);
  List<byte[]> gotVideo=new ArrayList<>();List<Integer> gotEyes=new ArrayList<>();List<EspNowUsbFramer.DongleStats> gotStats=new ArrayList<>();
  EspNowUsbFramer framer=new EspNowUsbFramer(new EspNowUsbFramer.Listener(){
   public void onVideoPacket(int eye,byte[] c,int len){gotEyes.add(eye);gotVideo.add(Arrays.copyOf(c,len));}
   public void onStats(EspNowUsbFramer.DongleStats s){gotStats.add(s);}
  });
  for(int i=0;i<stream.length;i+=7)framer.feed(stream,i,Math.min(7,stream.length-i));
  ok(gotVideo.size()==3&&gotEyes.get(0)==1&&gotEyes.get(1)==0&&gotEyes.get(2)==1,"espnow video count/eyes");
  ok(Arrays.equals(gotVideo.get(0),rightPkt)&&Arrays.equals(gotVideo.get(1),leftPkt)&&Arrays.equals(gotVideo.get(2),rightPkt),"espnow spliced reject and recover");
  ok(gotStats.size()==1&&gotStats.get(0).leftPkts==10&&gotStats.get(0).rightPkts==20&&gotStats.get(0).ringDrops==1&&gotStats.get(0).usbDrops==2&&gotStats.get(0).lastRssi==-35,"espnow stats decode");
 }
 static void cympleHeartbeat(){
  ok(CympleUdpRelay.isCympleHeartbeat(new byte[]{0,0,0,0},4),"hb zero");
  ok(CympleUdpRelay.isCympleHeartbeat(new byte[]{4,0,4,0},4),"hb four");
  ok(!CympleUdpRelay.isCympleHeartbeat(new byte[]{1,0,0,0},4),"hb bad type");
  ok(!CympleUdpRelay.isCympleHeartbeat(new byte[]{0,0,0},3),"hb short");
 }
 public static void main(String[] args){espNowFramer();cympleHeartbeat();binaryNetwork();binaryPayload();hexConversion();fullDuplex();codec();reply();lifecycle();generationRace();schedule();pumpFailure();simulation();System.out.println("CoreTests PASS assertions="+count);}
}
