// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.util.*;
import java.util.zip.CRC32;
import java.nio.charset.StandardCharsets;

/** Explicit little endian wire primitives. No platform struct serialization. */
public final class Wire {
 public static void require(boolean ok,String reason){if(!ok)throw new IllegalArgumentException(reason);}
 public static long get(byte[] b,int p,int n){long v=0;for(int i=0;i<n;i++)v|=(b[p+i]&255L)<<(8*i);return v;}
 public static void put(byte[] b,int p,int n,long v){for(int i=0;i<n;i++)b[p+i]=(byte)(v>>>(8*i));}
 public static long crc(byte[] b){CRC32 c=new CRC32();c.update(b);return c.getValue();}
 public static long crcSkip(byte[] b,int p){CRC32 c=new CRC32();c.update(b,0,p);c.update(b,p+4,b.length-p-4);return c.getValue();}
 public static byte[] unhex(String s){require(s.length()%2==0,"HEX");byte[] b=new byte[s.length()/2];for(int i=0;i<b.length;i++){int hi=Character.digit(s.charAt(i*2),16),lo=Character.digit(s.charAt(i*2+1),16);require(hi>=0&&lo>=0,"HEX");b[i]=(byte)((hi<<4)|lo);}return b;}
 private static final char[] HEX="0123456789abcdef".toCharArray();
 public static String hex(byte[] b){char[] out=new char[b.length*2];for(int i=0;i<b.length;i++){int v=b[i]&255;out[i*2]=HEX[v>>>4];out[i*2+1]=HEX[v&15];}return new String(out);}
 public static long n(Map<String,Object> f,String k){Object v=f.get(k);return v==null?0:((Number)v).longValue();}
 public static void jpeg(byte[] b){require(b.length>=1&&b.length<=65535,"JPEG_LENGTH");require(b.length>=4&&(b[0]&255)==255&&(b[1]&255)==216&&(b[b.length-2]&255)==255&&(b[b.length-1]&255)==217,"JPEG_BOUNDARY");}
 static Map<String,Object> unpack(byte[] b,String[] names,int[] sizes){Map<String,Object> f=new LinkedHashMap<>();int p=0;for(int i=0;i<names.length;i++){f.put(names[i],i==0?new String(b,p,4,StandardCharsets.US_ASCII):get(b,p,sizes[i]));p+=sizes[i];}return f;}
 static byte[] pack(Map<String,Object> f,String[] names,int[] sizes,int length){byte[] b=new byte[length];int p=0;for(int i=0;i<names.length;i++){if(i==0)System.arraycopy(((String)f.get(names[i])).getBytes(StandardCharsets.US_ASCII),0,b,0,4);else put(b,p,sizes[i],n(f,names[i]));p+=sizes[i];}return b;}
 static void zero(Map<String,Object> f,String reason,String... keys){for(String k:keys)require(n(f,k)==0,reason);}
}
