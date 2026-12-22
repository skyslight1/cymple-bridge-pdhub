// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.util.*;
public final class BoundedFrameQueue {
 private final ArrayDeque<Frame>[] queues;public long dropped;
 @SuppressWarnings("unchecked") public BoundedFrameQueue(){queues=new ArrayDeque[]{new ArrayDeque<Frame>(),new ArrayDeque<Frame>()};}
 public synchronized void offer(Frame f){ArrayDeque<Frame> q=queues[f.eye];if(q.size()==2){q.remove();dropped++;}q.add(f);notifyAll();}
 public synchronized Frame poll(int eye){return queues[eye].poll();}
 public synchronized int size(){return queues[0].size()+queues[1].size();}
 public synchronized void clear(){queues[0].clear();queues[1].clear();}
}
