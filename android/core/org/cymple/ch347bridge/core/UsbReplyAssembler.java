// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.io.*;
import static org.cymple.ch347bridge.core.Wire.*;
public final class UsbReplyAssembler {
 private final int command;
 public UsbReplyAssembler(){this(0xc3);}
 public UsbReplyAssembler(int command){require(command==0xc2||command==0xc3,"SPI_COMMAND");this.command=command;}
 private final byte[] packet=new byte[510],result=new byte[256];private int used=0,count=0;
 public void feed(byte[] b,int length){for(int i=0;i<length;i++){require(count<256,"C3_EXTRA");packet[used++]=b[i];if(used>=3){int size=(int)get(packet,1,2);require((packet[0]&255)==command,"C3_COMMAND");require(size>=1&&size<=507,"C3_LENGTH");require(count+size<=256,"C3_OVERFLOW");if(used==size+3){System.arraycopy(packet,3,result,count,size);count+=size;used=0;}}}}
 public boolean complete(){return count==256&&used==0;}
 public byte[] finish(){require(complete(),"C3_INCOMPLETE");return result.clone();}
}
