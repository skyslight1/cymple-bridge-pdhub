// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
public final class EyeScheduler {
 private final long[] ready=new long[2],deassert=new long[]{Long.MIN_VALUE/2,Long.MIN_VALUE/2};private final int[] failures=new int[2];private int next;public long gapUs=2000;
 public EyeScheduler(long now){ready[0]=ready[1]=now+50000;}
 public int select(long now){for(int i=0;i<2;i++){int e=(next+i)%2;if(now>=ready[e]&&now-deassert[e]>=gapUs){next=1-e;return e;}}return -1;}
 public void completed(int eye,long now,boolean good){deassert[eye]=now;if(good){failures[eye]=0;ready[eye]=now+gapUs;}else{int n=Math.min(failures[eye]++,5);ready[eye]=now+Math.min(250000,10000L<<n);}}
}
