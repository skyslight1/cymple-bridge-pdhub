// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.io.*;import java.util.*;
/** Explicit simulation only. Consumes actual C0/C1/C3 requests; emits fragmented C3 replies. */
public final class SimUsbTransport implements UsbTransport {
 private final byte[] jpeg;private final int[] offset=new int[2];private final long[] frame={1,1},seq={0,0};private final ArrayDeque<Byte> rx=new ArrayDeque<>();private volatile boolean closed;private int eye=-1;public int maxRead=17;public long slots;
 public SimUsbTransport(byte[] j){Wire.jpeg(j);jpeg=j.clone();}
 public synchronized int write(byte[] b,int timeout)throws IOException{if(closed)throw new IOException("DETACHED");Map<String,Object> f=Ch347Packets.decode(b);int cmd=(int)Wire.n(f,"command");if(cmd==0xc0){enqueue(new byte[]{(byte)0xc0,1,0,0});}else if(cmd==0xc1){eye=(b[3]&255)==128?0:(b[8]&255)==128?1:-1;}else{if(eye<0)throw new IOException("CS_NOT_ASSERTED");int e=eye;byte[] slot=SpiSlotCodec.slot(e,0x100L+e,frame[e],seq[e]++,jpeg,offset[e],frame[e]*100000);int split=71;enqueue(new byte[]{(byte)0xc3,(byte)split,0});enqueue(Arrays.copyOfRange(slot,0,split));enqueue(new byte[]{(byte)0xc3,(byte)(256-split),0});enqueue(Arrays.copyOfRange(slot,split,256));offset[e]+=Math.min(192,jpeg.length-offset[e]);if(offset[e]==jpeg.length){offset[e]=0;frame[e]++;}slots++;}return b.length;}
 private void enqueue(byte[] b){for(byte v:b)rx.add(v);}
 public int read(byte[] b,int timeout)throws IOException{if(closed)throw new IOException("DETACHED");synchronized(this){if(!rx.isEmpty()){int n=Math.min(Math.min(b.length,maxRead),rx.size());for(int i=0;i<n;i++)b[i]=rx.remove();return n;}}Ch347.REAL.pause(timeout);if(closed)throw new IOException("DETACHED");return 0;}
 public boolean alive(){return !closed;}public synchronized void close(){closed=true;rx.clear();}
}
