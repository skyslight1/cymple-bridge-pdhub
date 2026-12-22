// SPDX-License-Identifier: GPL-3.0-or-later
package org.cymple.ch347bridge;
import android.app.*;import android.content.*;import android.content.pm.ServiceInfo;import android.hardware.usb.*;import android.os.*;import android.net.*;import android.net.wifi.WifiManager;import org.cymple.ch347bridge.core.*;import java.io.*;import java.util.*;import java.util.concurrent.*;
public final class BridgeService extends Service {
 static final String STOP="org.cymple.ch347bridge.STOP",PERMISSION="org.cymple.ch347bridge.USB_PERMISSION";static final ArrayDeque<String> LOG=new ArrayDeque<>();public static volatile String status="STOPPED";private static final ConcurrentLinkedQueue<byte[]> CMD_QUEUE=new ConcurrentLinkedQueue<>();private static final Set<String> ALLOWED_CMDS=new HashSet<>(Arrays.asList("CYQ2","CYQ0","CYP0","CYP1"));public static boolean isS3Streaming(){return activeS3Flag;}private static volatile boolean activeS3Flag;public static void enqueueCommand(String cmd){if(cmd==null||!ALLOWED_CMDS.contains(cmd)){log("USB_CMD_REJECTED "+cmd);return;}if(!activeS3Flag){log("USB_CMD_IGNORED_STOPPED "+cmd);return;}CMD_QUEUE.offer(cmd.getBytes(java.nio.charset.StandardCharsets.US_ASCII));log("USB_CMD_QUEUED "+cmd);}static synchronized void log(String s){String line=SystemClock.elapsedRealtime()+" "+s;LOG.add(line);while(LOG.size()>300)LOG.remove();status=s;android.util.Log.i("CympleBridge",s);}static synchronized String diagnostics(){StringBuilder b=new StringBuilder("Cymple CH347 bridge: ARRIVAL_ONLY uncertainty=UNKNOWN\nACK_BOUNDARY_EXPERIMENTAL; PERMISSION_CALLBACK_PROFILE_UNVERIFIED\n");for(String s:LOG)b.append(s).append('\n');return b.toString();}
 private final Lifecycle life=new Lifecycle();private final ExecutorService control=Executors.newSingleThreadExecutor();private UsbManager manager;private PendingIntent permissionIntent;private BroadcastReceiver permissionReceiver;private volatile Ch347 ch;private volatile BridgeSession network;private volatile CympleUdpRelay udpRelay;private volatile SlimeUdpRelay activeSlimeRelay;private volatile BoundedFrameQueue queue;private volatile String currentSnapshot;private PowerManager.WakeLock wake;private ConnectivityManager connectivity;private ConnectivityManager.NetworkCallback activeNetCallback;private final Handler handler=new Handler(Looper.getMainLooper());private final Runnable renewWake=new WakeRenewal();private final BroadcastReceiver systemReceiver=new SystemReceiver();
 private final class WakeRenewal implements Runnable{public void run(){synchronized(life){if(life.state()==Lifecycle.State.STREAMING&&wake!=null){wake.acquire(60000);handler.postDelayed(this,30000);}}}}
 private final class SystemReceiver extends BroadcastReceiver{public void onReceive(Context c,Intent i){if(UsbManager.ACTION_USB_DEVICE_DETACHED.equals(i.getAction())){UsbDevice d=i.getParcelableExtra(UsbManager.EXTRA_DEVICE);if(d!=null&&currentSnapshot!=null&&currentSnapshot.equals(AndroidUsbTransport.snapshot(d)))cancel(Lifecycle.State.DETACHED,"DETACHED; reconnect requires Start");else if(d!=null)log("USB_DETACH_IGNORED snapshot_mismatch");}else log("USB_ATTACH candidate updated; press Start");}}
 private final class NetCallback extends ConnectivityManager.NetworkCallback{final long gen;private android.net.Network current;NetCallback(long g){gen=g;}public void onAvailable(android.net.Network n){if(current!=null&&!current.equals(n))cancelGeneration(gen,Lifecycle.State.ERROR,"NETWORK_CHANGED restart required");current=n;}public void onLost(android.net.Network n){if(n.equals(current))cancelGeneration(gen,Lifecycle.State.ERROR,"NETWORK_LOST restart required");}}
 private void registerNetCallback(long g){try{NetCallback cb=new NetCallback(g);activeNetCallback=cb;connectivity.registerDefaultNetworkCallback(cb);}catch(Exception e){activeNetCallback=null;log("NETWORK_MONITOR_UNAVAILABLE "+e);}}
 public void onCreate(){super.onCreate();manager=(UsbManager)getSystemService(USB_SERVICE);connectivity=(ConnectivityManager)getSystemService(CONNECTIVITY_SERVICE);IntentFilter filter=new IntentFilter(UsbManager.ACTION_USB_DEVICE_ATTACHED);filter.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);if(Build.VERSION.SDK_INT>=33)registerReceiver(systemReceiver,filter,Context.RECEIVER_EXPORTED);else registerReceiver(systemReceiver,filter);}
 public int onStartCommand(Intent intent,int flags,int startId){if(intent==null||STOP.equals(intent.getAction())){cancel(Lifecycle.State.STOPPED,"STOPPED");stopSelf();return START_NOT_STICKY;}try{NotificationManager nm=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);nm.createNotificationChannel(new NotificationChannel("bridge","USB 图像桥接",NotificationManager.IMPORTANCE_LOW));PendingIntent stop=PendingIntent.getService(this,0,new Intent(this,BridgeService.class).setAction(STOP),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);Notification notification=new Notification.Builder(this,"bridge").setSmallIcon(android.R.drawable.stat_sys_upload).setContentTitle("Cymple USB 图像桥接").setContentText("前台运行；到达时间配对，误差未知").addAction(new Notification.Action.Builder(null,"停止",stop).build()).setOngoing(true).build();if(Build.VERSION.SDK_INT>=29)startForeground(1,notification,ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);else startForeground(1,notification);String mode=intent.getStringExtra("mode");if(mode==null||mode.isEmpty())mode="espnow_s3";String host=intent.getStringExtra("host");int port=intent.getIntExtra("port",23310);boolean simulation=intent.getBooleanExtra("simulation",false),strict=intent.getBooleanExtra("strict",true),forceDirect=intent.getBooleanExtra("forceDirect",false);control.execute(new StartTask(mode,host,port,simulation,strict,forceDirect));}catch(Exception e){cancel(Lifecycle.State.ERROR,"FOREGROUND_START_FAILED "+e);stopSelf();}return START_NOT_STICKY;}
 private final class StartTask implements Runnable{final String mode,host;final int port;final boolean simulation,strict,forceDirect;StartTask(String m,String h,int p,boolean s,boolean t,boolean fd){mode=m;host=h;port=p;simulation=s;strict=t;forceDirect=fd;}public void run(){startBridge(mode,host,port,simulation,strict,forceDirect);}}
 private void startBridge(String mode,String host,int port,boolean simulation,boolean strict,boolean forceDirect){synchronized(life){startBridgeLocked(mode,host,port,simulation,strict,forceDirect);}}
 private void startBridgeLocked(String mode,String host,int port,boolean simulation,boolean strict,boolean forceDirect){cancel(Lifecycle.State.STOPPED,"NEW_START");if("ch347_spi".equals(mode)&&simulation){long g=life.start("simulation",true);openSpi(g,null,host,port,true,false);return;}try{boolean useS3=!"ch347_spi".equals(mode);UsbDevice selected=null;String unsupported="";for(UsbDevice d:manager.getDeviceList().values()){if(useS3){if(EspNowUsbTransport.isS3Candidate(d)){selected=d;break;}continue;}if(d.getVendorId()!=0x1a86)continue;try{AndroidUsbTransport.validate(d);selected=d;break;}catch(IOException bad){unsupported=bad.getMessage();log("USB_CANDIDATE_UNSUPPORTED "+AndroidUsbTransport.snapshot(d)+" "+unsupported);}}if(selected==null){if(useS3)throw new IOException("NO_ESP32_S3_OTG_DEVICE (VID 303A)");throw new IOException(unsupported.isEmpty()?"NO_CH347T_MODE1_DEVICE":"NO_SUPPORTED_CH347T_MODE1_DEVICE: "+unsupported);}UsbDevice d=selected;String snap=AndroidUsbTransport.snapshot(d);currentSnapshot=snap;boolean allowed=manager.hasPermission(d);long g=life.start(snap,allowed);if(allowed){if(useS3)openS3(g,d,host,forceDirect);else openSpi(g,d,host,port,false,strict);return;}long token=life.token();permissionReceiver=new PermissionReceiver(g,token,mode,snap,d,host,port,strict,forceDirect);IntentFilter filter=new IntentFilter(PERMISSION);if(Build.VERSION.SDK_INT>=33)registerReceiver(permissionReceiver,filter,Context.RECEIVER_NOT_EXPORTED);else registerReceiver(permissionReceiver,filter);Intent request=new Intent(PERMISSION).setPackage(getPackageName()).putExtra("generation",g).putExtra("token",token);permissionIntent=PendingIntent.getBroadcast(this,(int)token,request,PendingIntent.FLAG_CANCEL_CURRENT|(Build.VERSION.SDK_INT>=31?PendingIntent.FLAG_MUTABLE:0));manager.requestPermission(d,permissionIntent);log("WAIT_PERMISSION generation="+g+" mode="+mode);}catch(Exception e){cancel(Lifecycle.State.ERROR,"USB_ENUM_ERROR "+e);}}
 private final class PermissionReceiver extends BroadcastReceiver{final long generation,token;final String mode,snap,host;final UsbDevice device;final int port;final boolean strict,forceDirect;PermissionReceiver(long g,long t,String m,String s,UsbDevice d,String h,int p,boolean x,boolean fd){generation=g;token=t;mode=m;snap=s;device=d;host=h;port=p;strict=x;forceDirect=fd;}public void onReceive(Context c,Intent i){if(!PERMISSION.equals(i.getAction()))return;control.execute(new PermissionTask(this,i));}}
 private final class PermissionTask implements Runnable{final PermissionReceiver r;final Intent i;PermissionTask(PermissionReceiver x,Intent y){r=x;i=y;}public void run(){synchronized(life){if(!life.valid(r.generation)||permissionReceiver!=r)return;UsbDevice found=i.getParcelableExtra(UsbManager.EXTRA_DEVICE);boolean same=found!=null&&r.snap.equals(AndroidUsbTransport.snapshot(found));boolean attached=false;for(UsbDevice p:manager.getDeviceList().values())if(r.snap.equals(AndroidUsbTransport.snapshot(p)))attached=true;boolean valid=life.grant(r.generation,r.token,same?r.snap:"",i.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED,false),same&&manager.hasPermission(found),attached);clearPermission();if(valid){if(!"ch347_spi".equals(r.mode))openS3(r.generation,r.device,r.host,r.forceDirect);else openSpi(r.generation,r.device,r.host,r.port,false,r.strict);}else log("PERMISSION_RESULT "+life.state());}}}
 private void openS3(long g,UsbDevice d,String host,boolean forceDirect){if(!life.valid(g))return;new Thread(new S3RelayTask(g,d,host,forceDirect),"s3-usb-relay").start();}
 private void openSpi(long g,UsbDevice d,String host,int port,boolean simulation,boolean strict){if(!life.valid(g))return;new Thread(new OpenTask(g,d,host,port,simulation,strict),"usb-owner").start();}
 private final class S3RelayTask implements Runnable{
  final long g;final UsbDevice d;final String host;final boolean forceDirect;
  S3RelayTask(long x,UsbDevice y,String h,boolean fd){g=x;d=y;host=h;forceDirect=fd;}
  public void run(){
   EspNowUsbTransport transport=null;CympleUdpRelay relay=null;SlimeUdpRelay slimeRelay=null;WifiManager.MulticastLock multicastLock=null;
   try{
    try{android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DISPLAY);}catch(SecurityException ignored){}
    if(!EspNowUsbTransport.isS3Candidate(d))throw new IOException("UNSUPPORTED_S3_DEVICE");
    if(!manager.hasPermission(d))throw new SecurityException("PERMISSION_REVOKED");
    transport=new EspNowUsbTransport(manager,d);
    synchronized(life){if(!life.opened(g,transport))return;CMD_QUEUE.clear();activeS3Flag=true;}
    if(!forceDirect){
     try{
      WifiManager wm=(WifiManager)getApplicationContext().getSystemService(WIFI_SERVICE);
      if(wm!=null){multicastLock=wm.createMulticastLock("CympleBridge:hb");multicastLock.setReferenceCounted(false);multicastLock.acquire();}
     }catch(Exception e){log("MULTICAST_LOCK_UNAVAILABLE "+e);}
    }
    relay=new CympleUdpRelay(host,forceDirect,BridgeService::log);
    relay.start();
    slimeRelay=new SlimeUdpRelay(forceDirect?host:"",BridgeService::log);
    synchronized(life){if(!life.streaming(g)){relay.close();slimeRelay.close();return;}udpRelay=relay;activeSlimeRelay=slimeRelay;handler.post(new WakeTask(g));registerNetCallback(g);log("STREAMING ESPNOW_S3_RELAY target="+relay.targetHost());}
    final CympleUdpRelay activeRelay=relay;
    final SlimeUdpRelay activeSlime=slimeRelay;
    final EspNowUsbFramer.DongleStats[] latestStats={null};
    final EspNowUsbFramer.PdStatus[] latestPd={null};
    EspNowUsbFramer framer=new EspNowUsbFramer(new EspNowUsbFramer.Listener(){
     public void onVideoPacket(int eye,byte[] cympleV2,int len){activeRelay.sendPacket(eye,cympleV2,len);}
     public void onStats(EspNowUsbFramer.DongleStats st){latestStats[0]=st;}
     public void onTrackingBatch(int frameFlags,EspNowUsbFramer.TrackerSample[] samples,int count){
      String peer=activeRelay.targetHost();
      if(!"waiting_23302".equals(peer))activeSlime.setServerHost(peer);
      for(int i=0;i<count;i++)activeSlime.sendSample(samples[i]);
     }
     public void onPdStatus(EspNowUsbFramer.PdStatus ps){latestPd[0]=ps;}
    });
    byte[] buf=new byte[2048];
    long lastMetricsAt=SystemClock.elapsedRealtime();
    int pingFailStreak=0;
    if(!transport.sendHostPing())pingFailStreak++;
    long lastPingAt=SystemClock.elapsedRealtime();
    while(life.valid(g)){
     byte[] queued;
     while((queued=CMD_QUEUE.poll())!=null){
      boolean ok=transport.sendCommand(queued);
      log("USB_CMD_SENT "+new String(queued,java.nio.charset.StandardCharsets.US_ASCII)+" ok="+ok);
     }
     long now=SystemClock.elapsedRealtime();
     if(now-lastPingAt>=500){
      if(transport.sendHostPing()){pingFailStreak=0;}
      else if(++pingFailStreak==4){log("S3_PING_FAIL_WARN");}
      lastPingAt=now;
     }
     int n=transport.read(buf,100);
     if(n>0)framer.feed(buf,0,n);
     if(now-lastMetricsAt>=5000){
      EspNowUsbFramer.DongleStats st=latestStats[0];
      EspNowUsbFramer.PdStatus ps=latestPd[0];
      String s3Info=st==null?"stats=none":("s3_drop="+(st.ringDrops+st.usbDrops)+" rssi="+st.lastRssi);
      String pdFlags=ps==null?"":(((ps.flags&0x10)!=0?" OVP":"")+((ps.flags&0x20)!=0?" UVP":"")+((ps.flags&0x08)==0?" DIS":""));
      String pdInfo=ps==null?"pd=none":("pd="+ps.stateName()+" "+ps.vbusMv+"mV cc="+ps.ccPin+" "+ps.contractMa+"mA"+pdFlags);
      log("S3_RELAY L="+activeRelay.sentLeft+" R="+activeRelay.sentRight+" T="+activeSlime.sentSamples+"("+activeSlime.activeTrackerCount()+") err="+activeRelay.sendErrors+" resync="+framer.resyncDrops+" "+s3Info+" "+pdInfo+" peer="+activeRelay.targetHost());
      lastMetricsAt=now;
     }
    }
   }catch(Exception e){
    if(transport!=null)transport.close();
    cancelGeneration(g,Lifecycle.State.ERROR,"S3_RELAY_ERROR "+e);
   }finally{
    activeS3Flag=false;
    CMD_QUEUE.clear();
    if(multicastLock!=null&&multicastLock.isHeld())multicastLock.release();
    if(slimeRelay!=null)slimeRelay.close();
    if(relay!=null)relay.close();
    if(transport!=null){transport.close();transport.releaseReadResources();}
   }
  }
 }
 private final class OpenTask implements Runnable{
  final long g;final UsbDevice d;final String host;final int port;final boolean simulation,strict;
  OpenTask(long x,UsbDevice y,String h,int p,boolean s,boolean t){g=x;d=y;host=h;port=p;simulation=s;strict=t;}
  public void run(){UsbTransport transport=null;try{try{android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DISPLAY);log("USB_THREAD_PRIORITY "+android.os.Process.getThreadPriority(android.os.Process.myTid()));}catch(SecurityException e){log("USB_PRIORITY_UNAVAILABLE "+e);}
   if(simulation){ByteArrayOutputStream bytes=new ByteArrayOutputStream();try(InputStream in=getAssets().open("tiny.jpg")){byte[] b=new byte[1024];int n;while((n=in.read(b))>=0)bytes.write(b,0,n);}transport=new SimUsbTransport(bytes.toByteArray());}
   else{AndroidUsbTransport.validate(d);if(!manager.hasPermission(d))throw new SecurityException("PERMISSION_REVOKED");transport=new AndroidUsbTransport(manager,d);}
   Ch347 local=new Ch347(transport,Ch347.REAL,BridgeService::log);if(!simulation)local.useFullDuplex();
   synchronized(life){if(!life.opened(g,transport))return;ch=local;}
   try{local.configure(strict,100,1000);}catch(IOException e){cancelGeneration(g,Lifecycle.State.ERROR,local.configPollutionFatal()?"CONFIG_POLLUTION_ERROR":"USB_CONFIG_ERROR "+e.getMessage());return;}
   BoundedFrameQueue q=new BoundedFrameQueue();
   synchronized(life){if(!life.streaming(g)){local.close();return;}queue=q;BridgeSession net=new BridgeSession(host,port,q,BridgeService::log);network=net;new Thread(net,"udp-owner").start();handler.post(new WakeTask(g));registerNetCallback(g);log("STREAMING "+(simulation?"SIMULATION":"USB_MODE1")+" ARRIVAL_ONLY uncertainty=UNKNOWN");}
   UsbPump pump=new UsbPump(local,q,()->!life.valid(g),BridgeService::log);if(!simulation){pump.onlyLeft();log("DIAGNOSTIC_LEFT_ONLY C2");}pump.run();if(pump.fatalConfigPollution)cancelGeneration(g,Lifecycle.State.ERROR,"CONFIG_POLLUTION_ERROR");
  }catch(Exception e){if(transport!=null)transport.close();cancelGeneration(g,Lifecycle.State.ERROR,"USB_START_OR_PUMP_ERROR "+e);}finally{if(transport instanceof AndroidUsbTransport){transport.close();((AndroidUsbTransport)transport).releaseReadResources();}}}
 }

 private final class WakeTask implements Runnable{final long g;WakeTask(long x){g=x;}public void run(){synchronized(life){life.runIfCurrent(g,()->{wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"CympleBridge:stream");wake.setReferenceCounted(false);renewWake.run();});}}}
 private void clearPermission(){if(permissionIntent!=null){permissionIntent.cancel();permissionIntent=null;}if(permissionReceiver!=null){try{unregisterReceiver(permissionReceiver);}catch(Exception ignored){}permissionReceiver=null;}}
 private void cancelGeneration(long g,int state,String reason){life.runIfCurrent(g,()->cancel(state,reason));}
 private void cancel(int state,String reason){synchronized(life){cancelLocked(state,reason);}}
 private void cancelLocked(int state,String reason){life.cancel(state);activeS3Flag=false;CMD_QUEUE.clear();currentSnapshot=null;SlimeUdpRelay sr=activeSlimeRelay;activeSlimeRelay=null;if(sr!=null)sr.close();CympleUdpRelay r=udpRelay;udpRelay=null;if(r!=null)r.close();BridgeSession net=network;network=null;if(net!=null)net.close();Ch347 old=ch;ch=null;if(old!=null)old.close();BoundedFrameQueue q=queue;queue=null;if(q!=null)q.clear();clearPermission();handler.removeCallbacks(renewWake);if(wake!=null){if(wake.isHeld())wake.release();wake=null;}ConnectivityManager.NetworkCallback cb=activeNetCallback;activeNetCallback=null;if(cb!=null){try{connectivity.unregisterNetworkCallback(cb);}catch(Exception ignored){}}log(reason);}
 public void onDestroy(){cancel(Lifecycle.State.STOPPED,"SERVICE_DESTROYED");unregisterReceiver(systemReceiver);control.shutdownNow();stopForeground(true);super.onDestroy();}public IBinder onBind(Intent i){return null;}
}
