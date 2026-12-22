// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
public final class Frame {
 public final int eye;public final long boot,id,captureUs,firstUs,completeUs;public final byte[] jpeg;
 public Frame(int e,long b,long i,long c,long first,long complete,byte[] j){eye=e;boot=b;id=i;captureUs=c;firstUs=first;completeUs=complete;jpeg=j;}
}
