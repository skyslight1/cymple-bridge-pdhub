// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge.core;
import java.io.*;
public interface UsbTransport extends Closeable {
 int write(byte[] data,int timeoutMs)throws IOException;
 /** Return 0 only for a positively identified ordinary no-data timeout; negative/ambiguous I/O must throw. */
 int read(byte[] data,int timeoutMs)throws IOException;
 boolean alive();
 void close();
}
