// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.util.*;
public final class Json {
 public static String text(Object o){if(o==null)return "null";if(o instanceof String){String s=(String)o;return "\""+s.replace("\\","\\\\").replace("\"","\\\"").replace("\n","\\n").replace("\r","\\r").replace("\t","\\t")+"\"";}if(o instanceof Map){StringBuilder b=new StringBuilder("{");boolean first=true;for(Object item:((Map<?,?>)o).entrySet()){Map.Entry<?,?> e=(Map.Entry<?,?>)item;if(!first)b.append(',');first=false;b.append(text(e.getKey().toString())).append(':').append(text(e.getValue()));}return b.append('}').toString();}if(o instanceof Long)return Long.toUnsignedString((Long)o);return o.toString();}
}
