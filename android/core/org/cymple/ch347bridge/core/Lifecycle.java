// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.io.Closeable;
/** Synchronized event gate; platform control executor serializes transitions. Cancellation invalidates before I/O closes. */
public final class Lifecycle {
 public static final class State { private State(){} public static final int STOPPED=0,ENUMERATING=1,WAIT_PERMISSION=2,OPENING=3,CONFIGURING=4,STREAMING=5,DENIED=6,ERROR=7,DETACHED=8; }
 private long generation,token;private String snapshot;private int state=State.STOPPED;private Closeable owned;
 public synchronized long start(String device,boolean permission){invalidate(State.ENUMERATING);snapshot=device;state=permission?State.OPENING:State.WAIT_PERMISSION;token++;return generation;}
 public synchronized long token(){return token;}
 public synchronized long generation(){return generation;}
 public synchronized int state(){return state;}
 public synchronized boolean stateEquals(int expected){return state==expected;}
 public synchronized boolean valid(long g){return g==generation&&state!=State.STOPPED&&state!=State.DETACHED&&state!=State.ERROR&&state!=State.DENIED;}
 public synchronized boolean grant(long g,long t,String device,boolean reported,boolean hasPermission,boolean attached){if(g!=generation||t!=token||state!=State.WAIT_PERMISSION||snapshot==null||!snapshot.equals(device))return false;if(!attached){invalidate(State.DETACHED);return false;}if(!reported||!hasPermission){invalidate(State.DENIED);return false;}state=State.OPENING;return true;}
 public synchronized boolean opened(long g,Closeable c){if(g!=generation||state!=State.OPENING){close(c);return false;}owned=c;state=State.CONFIGURING;return true;}
 public synchronized boolean streaming(long g){if(g!=generation||state!=State.CONFIGURING)return false;state=State.STREAMING;return true;}
 public synchronized boolean runIfCurrent(long g,Runnable action){if(!valid(g))return false;action.run();return true;}
 public synchronized void cancel(int target){invalidate(target);}
 public synchronized void fail(long g){if(g==generation)invalidate(State.ERROR);}
 private void invalidate(int target){generation++;token++;state=target;Closeable old=owned;owned=null;close(old);}
 private static void close(Closeable c){if(c!=null)try{c.close();}catch(Exception ignored){}}
}
