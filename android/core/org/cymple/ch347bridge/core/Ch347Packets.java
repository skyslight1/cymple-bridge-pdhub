// SPDX-License-Identifier: GPL-3.0-or-later
// CH347 wire layout adapted from flashrom programmers/ch347_spi.c
// SPDX-FileCopyrightText: 2022 Nicholas Chin <nic.c3.14@gmail.com>
// Upstream SPDX-License-Identifier: GPL-2.0-or-later
// Revision 35c679c7ecd1db67649b950ee0b0b4f74a540ef1. See NOTICE.md.
package org.cymple.ch347bridge.core;
import java.util.*;
import static org.cymple.ch347bridge.core.Wire.*;
public final class Ch347Packets {
 public static byte[] config(){return unhex("c01a000000040100000000010000022000000007000000000000000000");}
 public static byte[] cs(int eye){byte[] b=unhex("c10a00c000000000c000000000");if(eye==0)b[3]=(byte)0x80;else if(eye==1)b[8]=(byte)0x80;return b;}
 public static byte[] read(){return unhex("c3040000010000");}
 public static Map<String,Object> decode(byte[] b){require(b.length>=3,"COMMAND_LENGTH");require(b.length==get(b,1,2)+3,"COMMAND_LENGTH");boolean ok=Arrays.equals(b,config())||Arrays.equals(b,read());for(int eye=-1;eye<2;eye++)ok|=Arrays.equals(b,cs(eye));require(ok,"COMMAND_PROFILE");Map<String,Object> f=new LinkedHashMap<>();f.put("command",get(b,0,1));f.put("payload_hex",hex(Arrays.copyOfRange(b,3,b.length)));return f;}
 public static byte[] encode(Map<String,Object> f){int cmd=(int)n(f,"command");if(cmd==0xc0)return config();if(cmd==0xc3)return read();byte[] p=unhex((String)f.get("payload_hex"));return cs((p.length>5&&(p[5]&255)==0x80)?1:((p.length>0&&(p[0]&255)==0x80)?0:-1));}
}
