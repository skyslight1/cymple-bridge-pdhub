// SPDX-License-Identifier: GPL-3.0-or-later
// Cymple UDP V2 layout based on Project_Cymple; credentials never logged.
#pragma once
#include <ArduinoOTA.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <Update.h>
#include <WebServer.h>
#include <WiFi.h>
#include <errno.h>
#include <esp_heap_caps.h>
#include <esp_ota_ops.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <fcntl.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <lwip/sockets.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <functional>
#include "debug_log.hpp"
#include "espnow_protocol.hpp"
#include "frame_sync.hpp"
#include "transport_policy.hpp"

#ifndef BRIDGE_EYE
#define BRIDGE_EYE 0
#endif
// ESP32-CAM RF max TX power in 0.25 dBm units (8=2dBm .. 84=21dBm).
// Default 80 (20 dBm) stays robust with stock S3 ceramic antenna; lower to 44 (11 dBm) after S3 antenna mod.
#ifndef CAM_ESPNOW_TX_POWER_QDBM
#define CAM_ESPNOW_TX_POWER_QDBM 80
#endif
// Wi-Fi UDP may cross a room to the router; 56 (14 dBm) cuts peak TX heating ~4x vs 80 (20 dBm).
#ifndef CAM_WIFI_TX_POWER_QDBM
#define CAM_WIFI_TX_POWER_QDBM 56
#endif

namespace bridge {

static const char CONSOLE_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cymple Wireless Debug & OTA</title>
<style>
body{font-family:system-ui,-apple-system,sans-serif;max-width:860px;margin:16px auto;padding:0 12px;background:#0f172a;color:#e2e8f0}
h1{font-size:1.3rem;margin:0 0 12px}
h2{font-size:1rem;margin:0 0 8px;color:#93c5fd}
.card{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:14px;margin-bottom:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px;font-size:.9rem}
.kv{background:#0f172a;padding:8px;border-radius:6px}
.k{color:#94a3b8;font-size:.78rem}
.v{font-weight:600;word-break:break-all}
.warn{background:#451a03;border:1px solid #b45309;color:#fde68a;padding:8px 10px;border-radius:6px;font-size:.86rem;margin-bottom:10px}
button{background:#2563eb;color:#fff;border:0;border-radius:6px;padding:8px 14px;cursor:pointer;font-size:.9rem}
button.danger{background:#dc2626}
button:disabled{opacity:.5;cursor:not-allowed}
input,select{background:#0f172a;color:#e2e8f0;border:1px solid #475569;border-radius:6px;padding:7px 9px;width:100%;box-sizing:border-box;margin:4px 0 10px}
progress{width:100%;height:14px;margin-top:8px}
pre{background:#020617;border:1px solid #334155;border-radius:6px;padding:10px;max-height:260px;overflow:auto;font-size:.8rem;line-height:1.35;white-space:pre-wrap}
img{max-width:100%;border-radius:6px;border:1px solid #334155;display:block;margin-top:8px;background:#020617}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.ctrl{display:grid;grid-template-columns:150px 1fr 78px;gap:8px;align-items:center;margin:6px 0;font-size:.88rem}
.ctrl input[type=range]{margin:0}
.ctrl select{margin:0}
label.chk{display:inline-flex;align-items:center;gap:6px;font-size:.85rem;color:#cbd5e1}
label.chk input{width:auto;margin:0}
</style>
</head>
<body>
<h1>Cymple 无线调试与 OTA 控制台</h1>

<div class="card">
  <div class="row" style="justify-content:space-between;margin-bottom:8px">
    <h2 style="margin:0">实时状态</h2>
    <div class="row">
      <button onclick="loadStatus()">刷新状态</button>
      <label class="chk"><input type="checkbox" id="autoStatus" checked> 自动刷新 (2s)</label>
    </div>
  </div>
  <div class="grid" id="statusGrid">加载中...</div>
</div>

<div class="card">
  <h2>相机画面与推流调优（实时生效）</h2>
  <div class="ctrl">
    <span>JPEG 画质</span>
    <select id="qualSel" onchange="applyCamera(false)">
      <option value="7">7 - 高清默认 (12~18 KB/帧)</option>
      <option value="10">10 - 均衡流畅 (推荐，包数少约30%)</option>
      <option value="12">12 - 低延迟抗卡顿 (2.4GHz拥挤环境)</option>
      <option value="15">15 - 极速低带宽</option>
    </select>
    <span id="qualVal" style="color:#94a3b8;font-size:.82rem"></span>
  </div>
  <div class="ctrl">
    <span>亮度 (-2 ~ +2)</span>
    <input type="range" id="brightRng" min="-2" max="2" step="1" value="2" oninput="brightTouched=true;syncCamLabels()" onchange="brightTouched=true;applyCamera(false)">
    <span id="brightVal">原版默认</span>
  </div>
  <div class="ctrl">
    <span>自动曝光 (AEC)</span>
    <label class="chk"><input type="checkbox" id="aecChk" checked onchange="syncCamLabels();applyCamera(false)"> 启用自动曝光（关闭可手动固定快门）</label>
    <span></span>
  </div>
  <div class="ctrl">
    <span>AE 曝光补偿 (-2~+2)</span>
    <input type="range" id="aeLvlRng" min="-2" max="2" step="1" value="0" oninput="syncCamLabels()" onchange="applyCamera(false)">
    <span id="aeLvlVal">0</span>
  </div>
  <div class="ctrl">
    <span>手动曝光值 (0~1200)</span>
    <input type="range" id="aecValRng" min="0" max="1200" step="10" value="800" oninput="syncCamLabels()" onchange="applyCamera(false)" disabled>
    <span id="aecValTxt">800</span>
  </div>
  <div class="ctrl">
    <span>自动增益上限</span>
    <select id="gcSel" onchange="applyCamera(false)">
      <option value="0">2X (原版默认)</option>
      <option value="1">4X</option>
      <option value="2">8X</option>
      <option value="3">16X</option>
      <option value="4">32X</option>
      <option value="5">64X</option>
      <option value="6">128X</option>
    </select>
    <span id="gcVal" style="color:#94a3b8;font-size:.82rem"></span>
  </div>
  <div class="row" style="margin-top:8px">
    <button onclick="applyCamera(false)">应用并保存</button>
    <button type="button" onclick="resetCamera()">恢复原版默认</button>
    <span id="camMsg" style="font-size:.85rem;color:#94a3b8"></span>
  </div>
</div>

<div class="card">
  <h2>无线 OTA 固件更新</h2>
  <div class="warn">请仅上传应用固件 <b>left.ino.bin</b> 或 <b>right.ino.bin</b>，切勿上传 <b>merged.bin</b>、bootloader 或 partitions！</div>
  <div class="row">
    <input type="file" id="otaFile" accept=".bin" style="flex:1;margin:0">
    <button id="otaBtn" onclick="uploadOta()">上传并更新</button>
  </div>
  <progress id="otaProg" value="0" max="100" hidden></progress>
  <div id="otaMsg" style="margin-top:6px;font-size:.86rem"></div>
</div>

<div class="card">
  <h2>相机单帧预览 (QVGA)</h2>
  <div class="row">
    <button onclick="takeSnap()">抓取一帧</button>
    <span id="snapMsg" style="font-size:.85rem;color:#94a3b8"></span>
  </div>
  <img id="snapImg" alt="点击抓取一帧查看画面" hidden>
</div>

<div class="card">
  <h2>运行日志</h2>
  <div class="row" style="margin-bottom:8px">
    <button onclick="loadLogs()">刷新日志</button>
    <label class="chk"><input type="checkbox" id="autoLog" checked> 自动刷新 (3s)</label>
  </div>
  <pre id="logs">加载中...</pre>
</div>

<div class="card">
  <h2>Wi-Fi 配网与设备控制</h2>
  <form method="post" action="/wifi">
    <label>2.4GHz SSID</label>
    <input name="ssid" maxlength="32" required>
    <label>密码（留空表示开放网络）</label>
    <input name="password" type="password" maxlength="63">
    <div class="row">
      <button type="submit">保存并连接</button>
      <button type="button" onclick="probeEspNow()">探测 S3 ESP-NOW 接收棒</button>
      <button type="button" class="danger" onclick="rebootDev()">重启设备</button>
    </div>
  </form>
</div>

<script>
const el = id => document.getElementById(id);
let camInit = false;
let brightTouched = false;
let brightCustomState = false;
function kv(k, v) {
  return `<div class="kv"><div class="k">${k}</div><div class="v">${v}</div></div>`;
}
function sensorName(pid) {
  if (pid === 0x26) return 'OV2640';
  if (pid === 0x3660) return 'OV3660';
  return pid ? ('0x' + pid.toString(16)) : '未知';
}
function syncCamLabels() {
  const b = Number(el('brightRng').value);
  const aec = el('aecChk').checked;
  const ae = Number(el('aeLvlRng').value);
  el('brightVal').textContent = (!brightTouched && !brightCustomState) ? '原版默认' : (b > 0 ? `+${b}` : String(b));
  el('aeLvlVal').textContent = ae > 0 ? `+${ae}` : String(ae);
  el('aecValTxt').textContent = el('aecValRng').value;
  el('aeLvlRng').disabled = !aec;
  el('aecValRng').disabled = aec;
}
function applyCamToUi(s) {
  if (s.jpeg_quality !== undefined) el('qualSel').value = String(s.jpeg_quality);
  brightCustomState = !!s.brightness_custom;
  if (s.brightness !== undefined) el('brightRng').value = String(s.brightness);
  if (s.auto_exposure !== undefined) el('aecChk').checked = !!s.auto_exposure;
  if (s.ae_level !== undefined) el('aeLvlRng').value = String(s.ae_level);
  if (s.aec_value !== undefined) el('aecValRng').value = String(s.aec_value);
  if (s.gain_ceiling !== undefined) el('gcSel').value = String(s.gain_ceiling);
  syncCamLabels();
}
async function loadStatus() {
  try {
    const r = await fetch('/status.json', {cache:'no-store'});
    const s = await r.json();
    if (!camInit && s.jpeg_quality !== undefined) {
      applyCamToUi(s);
      camInit = true;
    }
    const gcNames = ['2X','4X','8X','16X','32X','64X','128X'];
    const gcLabel = gcNames[s.gain_ceiling] || String(s.gain_ceiling);
    const expLabel = s.auto_exposure ? `自动 (AE=${s.ae_level > 0 ? '+' + s.ae_level : s.ae_level})` : `手动 (${s.aec_value})`;
    const bLabel = s.brightness_custom ? (s.brightness > 0 ? '+' + s.brightness : String(s.brightness)) : '原版默认';
    el('statusGrid').innerHTML =
      kv('眼位 / 主机名', `${s.eye === 0 ? 'Left (0)' : 'Right (1)'} / ${s.hostname}.local`) +
      kv('运行分区', `${s.partition} (空闲OTA: ${Math.round(s.free_sketch/1024)} KB)`) +
      kv('当前模式', s.spi_mode ? 'SPI' : (s.ota_busy ? 'OTA 更新中' : (s.transport_mode === 'ESPNOW_DIRECT' ? `ESP-NOW 直连 (CH${s.espnow_channel})` : 'Wi-Fi UDP V2'))) +
      kv('IP / 信号', `${s.ip} (${s.rssi} dBm)`) +
      kv('Cymple 心跳', s.heartbeat_ready ? `已连接 (${s.peer})` : '等待 23302 心跳') +
      kv('Wi-Fi 发图 / 丢帧', `${s.wifi_frames} / ${s.wifi_errors}`) +
      kv('ESP-NOW 发图 / 丢帧', `${s.espnow_frames} / ${s.espnow_errors}`) +
      kv('发包重试 / 分片间隔', `${s.wifi_retries} 次 / ${s.udp_pacing_us} us`) +
      kv('传感器 / 画质', `${sensorName(s.sensor_pid)} / Quality ${s.jpeg_quality}`) +
      kv('画面参数', `亮度 ${bLabel} / ${expLabel} / 增益上限 ${gcLabel}`) +
      kv('SPI 帧 / 丢帧', `${s.spi_frame} / ${s.drops}`) +
      kv('相机 / DMA 状态', `cam=${s.camera_status}, dma=${s.dma_status}`) +
      kv('双眼同步 (B优先/A回退)', `${s.sync_mode}${s.sync_locked ? ' [已锁相]' : ''} (GPIO${s.sync_gpio})`) +
      kv('相位误差 / VTS', `${s.sync_err_us} us / vts=${s.vts_now} (基准${s.vts_base}), B=${s.sync_wire_cnt} A=${s.sync_espnow_cnt}`) +
      kv('可用堆 / 运行时间', `${Math.round(s.free_heap/1024)} KB / ${s.uptime_s} s`);
  } catch (e) {}
}
async function applyCamera(isReset) {
  el('camMsg').textContent = isReset ? '恢复原版默认中...' : '保存并应用中...';
  const p = new URLSearchParams();
  if (isReset) {
    p.set('reset', '1');
    brightTouched = false;
    brightCustomState = false;
  } else {
    p.set('q', el('qualSel').value);
    if (brightTouched || brightCustomState) {
      p.set('brightness', el('brightRng').value);
      brightCustomState = true;
    }
    p.set('aec', el('aecChk').checked ? '1' : '0');
    p.set('ae_level', el('aeLvlRng').value);
    p.set('aec_value', el('aecValRng').value);
    p.set('gainceiling', el('gcSel').value);
  }
  try {
    const r = await fetch('/camera', {
      method: 'POST',
      headers: {'Content-Type':'application/x-www-form-urlencoded'},
      body: p.toString()
    });
    el('camMsg').textContent = await r.text();
    camInit = false;
    await loadStatus();
    if (!el('snapImg').hidden) setTimeout(takeSnap, 250);
  } catch (e) {
    el('camMsg').textContent = '设置失败';
  }
}
function resetCamera() {
  applyCamera(true);
}
async function loadLogs() {
  try {
    const r = await fetch('/logs', {cache:'no-store'});
    const box = el('logs');
    box.textContent = await r.text();
    box.scrollTop = box.scrollHeight;
  } catch (e) {}
}
function takeSnap() {
  const img = el('snapImg');
  el('snapMsg').textContent = '抓取中...';
  img.onload = () => { img.hidden = false; el('snapMsg').textContent = '已更新 ' + new Date().toLocaleTimeString(); };
  img.onerror = () => { el('snapMsg').textContent = '抓图失败或正在 OTA'; };
  img.src = '/snapshot.jpg?t=' + Date.now();
}
function uploadOta() {
  const f = el('otaFile').files[0];
  if (!f) { el('otaMsg').textContent = '请先选择 .bin 文件'; return; }
  const n = f.name.toLowerCase();
  if (n.includes('merged') || n.includes('bootloader') || n.includes('partitions')) {
    el('otaMsg').textContent = '已拦截：请上传 *.ino.bin，不要上传 merged/bootloader/partitions！';
    return;
  }
  const xhr = new XMLHttpRequest();
  const fd = new FormData();
  fd.append('firmware', f, f.name);
  el('otaBtn').disabled = true;
  el('otaProg').hidden = false;
  el('otaProg').value = 0;
  el('otaMsg').textContent = '上传写入中，请勿断电...';
  xhr.upload.onprogress = e => { if (e.lengthComputable) el('otaProg').value = Math.round(e.loaded * 100 / e.total); };
  xhr.onload = () => {
    el('otaMsg').textContent = xhr.responseText || ('HTTP ' + xhr.status);
    if (xhr.status !== 200) el('otaBtn').disabled = false;
  };
  xhr.onerror = () => { el('otaMsg').textContent = '网络传输失败'; el('otaBtn').disabled = false; };
  xhr.open('POST', '/ota');
  xhr.send(fd);
}
async function rebootDev() {
  if (!confirm('确认重启设备？')) return;
  try {
    await fetch('/reboot', {method:'POST'});
    el('otaMsg').textContent = '设备正在重启，请几秒后刷新页面...';
  } catch (e) {}
}
async function probeEspNow() {
  try {
    const r = await fetch('/espnow', {method:'POST'});
    el('camMsg').textContent = await r.text();
  } catch (e) {
    el('camMsg').textContent = '切换失败';
  }
}
loadStatus();
loadLogs();
setInterval(() => { if (el('autoStatus').checked) loadStatus(); }, 2000);
setInterval(() => { if (el('autoLog').checked) loadLogs(); }, 3000);
</script>
</body>
</html>)HTML";

enum class WirelessMode : uint8_t {
 OFF = 0,
 ESPNOW_PROBE = 1,
 ESPNOW_DIRECT = 2,
 WIFI_UDP = 3,
};

static inline const char* wirelessModeName(WirelessMode m) {
 switch (m) {
  case WirelessMode::ESPNOW_PROBE: return "ESPNOW_PROBE";
  case WirelessMode::ESPNOW_DIRECT: return "ESPNOW_DIRECT";
  case WirelessMode::WIFI_UDP: return "WIFI_UDP";
  default: return "OFF";
 }
}

class WirelessFallback {
 portMUX_TYPE stateMux = portMUX_INITIALIZER_UNLOCKED;

 // Camera-task exclusively owned transport state
 Preferences prefs;
 int udpSock = -1;
 bool portal = false;
 bool attempting = false;
 uint32_t attemptAt = 0;
 uint32_t retryAt = 0;
 uint32_t probeStartedMs = 0;
 uint32_t lastNoStaProbeMs = 0;
 uint32_t lastRssiSampleMs = 0;
 uint8_t index = 0;
 uint8_t packet[ESPNOW_VIDEO_HEADER_BYTES + CYMPLE_UDP_MAX_PAYLOAD + 12] = {};
 char ssidBuf[33] = {};
 char passBuf[64] = {};

 bool espNowDriverReady = false;
 bool donglePeerAdded = false;
 uint8_t donglePeerMac[6] = {};
 uint8_t appliedRateOverride = 0;
 SemaphoreHandle_t espNowTxSem = nullptr;

 // Management-task exclusively owned HTTP/OTA state
 WebServer web{80};
 bool webStarted = false;
 bool otaStarted = false;
 bool otaCallbacksSet = false;
 bool otaUploadOk = false;
 bool otaUploadStartedUpdate = false;
 size_t otaUploadWritten = 0;
 String otaUploadError;

 // Cross-task shared state (guarded by stateMux)
 WirelessMode mode = WirelessMode::OFF;
 bool running = false;
 bool staConnected = false;
 uint32_t cachedStaIpV4 = 0;
 uint32_t cachedApIpV4 = 0;
 int8_t cachedRssi = 0;
 bool otaBusy = false;
 bool cameraIdleForOta = false;
 bool peerKnown = false;
 uint32_t peerAddrV4 = 0; // network byte order
 uint32_t lastHeartbeat = 0;
 uint32_t framesSent = 0;
 uint32_t sendErrors = 0;
 uint32_t espNowFramesSent = 0;
 uint32_t espNowSendErrors = 0;
 uint32_t udpRetries = 0;
 uint16_t pacingUs = UDP_PACING_INIT_US;
 CameraSettings camCfg;
 CameraSettings pendingCamCfg;
 bool camDirty = false;

 bool dongleSeen = false;
 bool dongleHostActive = false;
 bool dongleReleaseReq = false;
 uint8_t dongleRateOverride = 0;
 uint8_t dongleBeaconMac[6] = {};
 uint32_t lastDongleRxMs = 0;
 uint8_t dongleChannel = ESPNOW_DIRECT_CHANNEL;

 uint8_t activePeerMacShared[6] = {};
 bool activePeerValidShared = false;
 int espNowInFlight = 0;
 uint32_t espNowAckOk = 0;
 uint32_t espNowAckFail = 0;
 uint16_t espNowFailStreak = 0;
 uint16_t espNowOkStreak = 0;
 uint8_t espNowRateTier = 0;

 bool pendingProbeRequest = false;
 bool pendingWifiUpdate = false;
 char pendingSsid[33] = {};
 char pendingPass[64] = {};

 // Snapshot handoff between mgmtTask and cameraTask
 SemaphoreHandle_t snapLock = nullptr;
 SemaphoreHandle_t snapDoneSem = nullptr;
 bool snapRequested = false;
 uint8_t* snapBuf = nullptr;
 size_t snapLen = 0;
 bool snapOk = false;

 static WirelessFallback*& instanceSlot() {
  static WirelessFallback* ptr = nullptr;
  return ptr;
 }

 static void onGlobalEspNowRecv(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
  if (!data || len < 4) return;
  uint32_t magic = readLe32(data);
  if (len == 16 && magic == 0x4353594EU) {
   frameSync().handleEspNowPacket(data, len);
   return;
  }
  if (len == int(sizeof(DongleBeacon)) && magic == DONGLE_BEACON_MAGIC) {
   WirelessFallback* inst = instanceSlot();
   if (inst) inst->handleDongleBeacon(info ? info->src_addr : nullptr, data, len);
  }
 }

 static void onGlobalEspNowSend(const esp_now_send_info_t* txInfo, esp_now_send_status_t status) {
  WirelessFallback* inst = instanceSlot();
  if (!inst || !txInfo || !txInfo->des_addr) return;
  bool matched = false;
  portENTER_CRITICAL(&inst->stateMux);
  if (inst->activePeerValidShared && memcmp(txInfo->des_addr, inst->activePeerMacShared, 6) == 0) {
   matched = true;
   if (inst->espNowInFlight > 0) --inst->espNowInFlight;
   if (status == ESP_NOW_SEND_SUCCESS) {
    ++inst->espNowAckOk;
    inst->espNowFailStreak = 0;
    if (inst->espNowOkStreak < 65535) ++inst->espNowOkStreak;
   } else {
    ++inst->espNowAckFail;
    inst->espNowOkStreak = 0;
    if (inst->espNowFailStreak < 65535) ++inst->espNowFailStreak;
   }
  }
  portEXIT_CRITICAL(&inst->stateMux);
  if (matched && inst->espNowTxSem) {
   xSemaphoreGive(inst->espNowTxSem);
  }
 }

 void handleDongleBeacon(const uint8_t* srcMac, const uint8_t* data, int len) {
  if (!srcMac || !data || len != int(sizeof(DongleBeacon))) return;
  DongleBeacon b;
  memcpy(&b, data, sizeof(b));
  if (b.magic != DONGLE_BEACON_MAGIC || b.version != 2) return;
  uint32_t now = millis();
  bool releaseReq = (b.flags & DONGLE_FLAG_RELEASE_WIFI) != 0;
  portENTER_CRITICAL(&stateMux);
  memcpy(dongleBeaconMac, srcMac, 6);
  dongleChannel = b.channel;
  dongleHostActive = (b.flags & DONGLE_FLAG_HOST_ACTIVE) != 0;
  dongleReleaseReq = releaseReq;
  dongleRateOverride = dongleFlagsRateOverride(b.flags);
  if (!releaseReq) {
   lastDongleRxMs = now;
   dongleSeen = true;
  }
  portEXIT_CRITICAL(&stateMux);
 }

 void initEspNowDriver() {
  if (espNowDriverReady) {
   frameSync().setEspNowEnabled(true);
   return;
  }
  esp_err_t err = esp_now_init();
  if (err != ESP_OK && err != ESP_ERR_ESPNOW_EXIST) {
   debugLog().printf("ESPNOW_INIT_ERR 0x%x", unsigned(err));
   return;
  }
  esp_now_register_recv_cb(onGlobalEspNowRecv);
  esp_now_register_send_cb(onGlobalEspNowSend);
  static constexpr uint8_t BCAST_MAC[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
  if (!esp_now_is_peer_exist(BCAST_MAC)) {
   esp_now_peer_info_t peer = {};
   memcpy(peer.peer_addr, BCAST_MAC, 6);
   peer.channel = 0;
   peer.ifidx = WIFI_IF_STA;
   peer.encrypt = false;
   err = esp_now_add_peer(&peer);
   if (err != ESP_OK && err != ESP_ERR_ESPNOW_EXIST) {
    debugLog().printf("ESPNOW_BCAST_PEER_ERR 0x%x", unsigned(err));
    esp_now_unregister_send_cb();
    esp_now_unregister_recv_cb();
    esp_now_deinit();
    return;
   }
  }
  espNowDriverReady = true;
  donglePeerAdded = false;
  esp_wifi_set_max_tx_power(CAM_ESPNOW_TX_POWER_QDBM);
  frameSync().setEspNowEnabled(true);
 }

 void deinitEspNowDriver() {
  frameSync().setEspNowEnabled(false);
  if (!espNowDriverReady) return;
  for (int i = 0; i < 5; ++i) {
   portENTER_CRITICAL(&stateMux);
   int inFlight = espNowInFlight;
   portEXIT_CRITICAL(&stateMux);
   if (inFlight <= 0) break;
   vTaskDelay(pdMS_TO_TICKS(1));
  }
  portENTER_CRITICAL(&stateMux);
  activePeerValidShared = false;
  espNowInFlight = 0;
  portEXIT_CRITICAL(&stateMux);
  esp_now_unregister_send_cb();
  esp_now_unregister_recv_cb();
  esp_now_deinit();
  espNowDriverReady = false;
  donglePeerAdded = false;
  appliedRateOverride = 0;
  memset(donglePeerMac, 0, sizeof(donglePeerMac));
 }

 esp_err_t applyDongleRateTier(const uint8_t mac[6], uint8_t tier) {
  esp_now_rate_config_t rc = {};
  rc.phymode = WIFI_PHY_MODE_11G;
  if (tier == 0) {
   rc.rate = WIFI_PHY_RATE_12M;
  } else {
   rc.rate = WIFI_PHY_RATE_6M;
  }
  rc.ersu = false;
  rc.dcm = false;
  esp_err_t rerr = esp_now_set_peer_rate_config(mac, &rc);
  debugLog().printf("ESPNOW_RATE tier=%u rate=0x%x err=0x%x",
                    unsigned(tier), unsigned(rc.rate), unsigned(rerr));
  return rerr;
 }

 esp_err_t applyExplicitRateOverride(const uint8_t mac[6], uint8_t idx) {
  esp_now_rate_config_t rc = {};
  switch (idx) {
   case 1: rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_6M; break;
   case 2: rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_12M; break;
   case 3: rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_18M; break;
   case 4: rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_24M; break;
   case 5: rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_36M; break;
   case 6: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS0_LGI; break;
   case 7: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS1_LGI; break;
   case 8: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS2_LGI; break;
   case 9: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS3_LGI; break;
   case 10: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS4_LGI; break;
   case 11:
   default: rc.phymode = WIFI_PHY_MODE_HT20; rc.rate = WIFI_PHY_RATE_MCS4_SGI; break;
  }
  rc.ersu = false;
  rc.dcm = false;
  esp_err_t rerr = esp_now_set_peer_rate_config(mac, &rc);
  debugLog().printf("ESPNOW_RATE_OVR idx=%u mode=%u rate=0x%x err=0x%x",
                    unsigned(idx), unsigned(rc.phymode), unsigned(rc.rate), unsigned(rerr));
  return rerr;
 }

 bool ensureDonglePeer(const uint8_t mac[6]) {
  if (!espNowDriverReady) return false;
  portENTER_CRITICAL(&stateMux);
  uint8_t reqOvr = dongleRateOverride;
  portEXIT_CRITICAL(&stateMux);
  if (donglePeerAdded && memcmp(donglePeerMac, mac, 6) == 0) {
   if (reqOvr >= 1 && reqOvr <= ESPNOW_RATE_OVERRIDE_MAX) {
    if (appliedRateOverride != reqOvr) {
     applyExplicitRateOverride(mac, reqOvr);
     appliedRateOverride = reqOvr;
    }
    return true;
   }
   if (appliedRateOverride != 0) {
    portENTER_CRITICAL(&stateMux);
    espNowRateTier = 0;
    espNowFailStreak = 0;
    espNowOkStreak = 0;
    portEXIT_CRITICAL(&stateMux);
    applyDongleRateTier(mac, 0);
    appliedRateOverride = 0;
    return true;
   }
   uint8_t nextTier = 0;
   bool changeTier = false;
   portENTER_CRITICAL(&stateMux);
   if (espNowFailStreak >= 10 && espNowRateTier < 1) {
    ++espNowRateTier;
    espNowFailStreak = 0;
    espNowOkStreak = 0;
    nextTier = espNowRateTier;
    changeTier = true;
   } else if (espNowRateTier > 0 && espNowOkStreak >= 600) {
    --espNowRateTier;
    espNowOkStreak = 0;
    nextTier = espNowRateTier;
    changeTier = true;
   }
   portEXIT_CRITICAL(&stateMux);
   if (changeTier) {
    applyDongleRateTier(mac, nextTier);
   }
   return true;
  }
  if (donglePeerAdded) {
   esp_now_del_peer(donglePeerMac);
   donglePeerAdded = false;
   appliedRateOverride = 0;
  }
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, mac, 6);
  peer.channel = 0;
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  esp_err_t err = esp_now_add_peer(&peer);
  if (err != ESP_OK && err != ESP_ERR_ESPNOW_EXIST) {
   debugLog().printf("ESPNOW_DONGLE_PEER_ERR 0x%x", unsigned(err));
   return false;
  }
  portENTER_CRITICAL(&stateMux);
  espNowRateTier = 0;
  memcpy(activePeerMacShared, mac, 6);
  activePeerValidShared = true;
  espNowInFlight = 0;
  espNowFailStreak = 0;
  espNowOkStreak = 0;
  portEXIT_CRITICAL(&stateMux);
  esp_err_t rerr = ESP_OK;
  if (reqOvr >= 1 && reqOvr <= ESPNOW_RATE_OVERRIDE_MAX) {
   rerr = applyExplicitRateOverride(mac, reqOvr);
   appliedRateOverride = reqOvr;
  } else {
   rerr = applyDongleRateTier(mac, 0);
   appliedRateOverride = 0;
  }
  memcpy(donglePeerMac, mac, 6);
  donglePeerAdded = true;
  debugLog().printf("ESPNOW_PEER mac=%02x:%02x:%02x:%02x:%02x:%02x rate_err=0x%x",
                    mac[0], mac[1], mac[2], mac[3], mac[4], mac[5], unsigned(rerr));
  return true;
 }

 void enterEspNowProbe() {
  closeUdpSocket();
  deinitEspNowDriver();
  portal = false;
  attempting = false;
  lastRssiSampleMs = 0;
  portENTER_CRITICAL(&stateMux);
  mode = WirelessMode::ESPNOW_PROBE;
  staConnected = false;
  cachedStaIpV4 = 0;
  cachedApIpV4 = 0;
  cachedRssi = 0;
  peerKnown = false;
  peerAddrV4 = 0;
  dongleSeen = false;
  dongleHostActive = false;
  dongleReleaseReq = false;
  dongleRateOverride = 0;
  portEXIT_CRITICAL(&stateMux);
  WiFi.persistent(false);
  WiFi.setAutoReconnect(false);
  WiFi.disconnect(false, false);
  WiFi.mode(WIFI_STA);
  esp_wifi_scan_stop();
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_max_tx_power(CAM_ESPNOW_TX_POWER_QDBM);
  esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N);
  esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);
  esp_err_t chErr = esp_wifi_set_channel(ESPNOW_DIRECT_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (chErr != ESP_OK) {
   vTaskDelay(pdMS_TO_TICKS(20));
   esp_wifi_scan_stop();
   chErr = esp_wifi_set_channel(ESPNOW_DIRECT_CHANNEL, WIFI_SECOND_CHAN_NONE);
   if (chErr != ESP_OK) {
    debugLog().printf("ESPNOW_SET_CH_ERR 0x%x", unsigned(chErr));
   }
  }
  initEspNowDriver();
  probeStartedMs = millis();
  debugLog().printf("TRANSPORT ESPNOW_PROBE ch=%u", unsigned(ESPNOW_DIRECT_CHANNEL));
 }

 void enterWifiUdp() {
  deinitEspNowDriver();
  closeUdpSocket();
  lastRssiSampleMs = 0;
  portENTER_CRITICAL(&stateMux);
  mode = WirelessMode::WIFI_UDP;
  staConnected = false;
  cachedStaIpV4 = 0;
  cachedApIpV4 = 0;
  cachedRssi = 0;
  peerKnown = false;
  peerAddrV4 = 0;
  portEXIT_CRITICAL(&stateMux);
  WiFi.persistent(false);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_max_tx_power(CAM_WIFI_TX_POWER_QDBM);
  connect();
  lastNoStaProbeMs = millis();
  debugLog().println("TRANSPORT WIFI_UDP; waiting for Cymple heartbeat");
 }

 static const char* hostName() {
  return BRIDGE_EYE == 0 ? "cymple-left" : "cymple-right";
 }

 static void onWiFiEvent(WiFiEvent_t event) {
  switch (event) {
   case ARDUINO_EVENT_WIFI_STA_CONNECTED:
   case ARDUINO_EVENT_WIFI_STA_GOT_IP:
    WiFi.setSleep(false);
    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_wifi_set_max_tx_power(CAM_WIFI_TX_POWER_QDBM);
    break;
   default:
    break;
  }
 }

 static void escapeJsonStr(const char* src, char* dst, size_t dstCap) {
  if (!dst || dstCap == 0) return;
  size_t out = 0;
  if (src) {
   for (size_t i = 0; src[i] != '\0' && out + 1 < dstCap; ++i) {
    uint8_t c = uint8_t(src[i]);
    if (c == '"' || c == '\\') {
     if (out + 2 >= dstCap) break;
     dst[out++] = '\\';
     dst[out++] = char(c);
    } else if (c >= 0x20) {
     dst[out++] = char(c);
    }
   }
  }
  dst[out] = '\0';
 }

 static void formatIpv4(uint32_t addrNetOrder, char* dst, size_t dstCap) {
  const uint8_t* b = reinterpret_cast<const uint8_t*>(&addrNetOrder);
  snprintf(dst, dstCap, "%u.%u.%u.%u", b[0], b[1], b[2], b[3]);
 }

 void setOtaBusyState(bool active) {
  portENTER_CRITICAL(&stateMux);
  otaBusy = active;
  if (!active) cameraIdleForOta = false;
  portEXIT_CRITICAL(&stateMux);
  if (onOtaState) onOtaState(active);
  if (active) {
   for (int i = 0; i < 20; ++i) {
    portENTER_CRITICAL(&stateMux);
    bool idle = cameraIdleForOta;
    portEXIT_CRITICAL(&stateMux);
    if (idle) break;
    vTaskDelay(pdMS_TO_TICKS(5));
   }
  }
 }

 void openUdpSocket() {
  if (udpSock >= 0) return;
  int fd = ::lwip_socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
  if (fd < 0) return;
  int yes = 1;
  ::lwip_setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(23302);
  addr.sin_addr.s_addr = htonl(INADDR_ANY);
  if (::lwip_bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0) {
   ::lwip_close(fd);
   return;
  }
  int flags = ::lwip_fcntl(fd, F_GETFL, 0);
  if (flags >= 0) {
   ::lwip_fcntl(fd, F_SETFL, flags | O_NONBLOCK);
  }
  udpSock = fd;
 }

 void closeUdpSocket() {
  if (udpSock >= 0) {
   int fd = udpSock;
   udpSock = -1;
   ::lwip_close(fd);
  }
 }

 void openPortal() {
  if (portal) return;
  WiFi.mode(WIFI_AP_STA);
  char name[40];
  snprintf(name, sizeof(name), "Cymple-Setup-%d-%04x", BRIDGE_EYE, unsigned(ESP.getEfuseMac() & 0xffff));
  if (!WiFi.softAP(name)) {
   debugLog().println("WIFI_SETUP_AP_FAILED");
   return;
  }
  uint32_t apIp = uint32_t(WiFi.softAPIP());
  portENTER_CRITICAL(&stateMux);
  cachedApIpV4 = apIp;
  portEXIT_CRITICAL(&stateMux);
  portal = true;
  lastNoStaProbeMs = millis();
  debugLog().printf("WIFI_SETUP_AP_READY http://192.168.4.1 ssid=%s", name);
 }

 void connect() {
  if (ssidBuf[0] == '\0') {
   openPortal();
   return;
  }
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssidBuf, passBuf);
  attemptAt = millis();
  attempting = true;
 }

 void startArduinoOtaAndMdns() {
  if (otaStarted) return;
  const char* host = hostName();
  if (!otaCallbacksSet) {
   ArduinoOTA.setHostname(host);
   ArduinoOTA.onStart([this]() {
    if (ArduinoOTA.getCommand() != U_FLASH) {
     debugLog().println("ARDUINO_OTA_REJECT non-flash");
     Update.abort();
     return;
    }
    setOtaBusyState(true);
    debugLog().println("ARDUINO_OTA_START");
   });
   ArduinoOTA.onEnd([this]() {
    debugLog().println("ARDUINO_OTA_END; rebooting");
   });
   ArduinoOTA.onError([this](ota_error_t err) {
    debugLog().printf("ARDUINO_OTA_ERROR code=%u", unsigned(err));
    setOtaBusyState(false);
   });
   otaCallbacksSet = true;
  }
  ArduinoOTA.begin();
  MDNS.addService("http", "tcp", 80);
  otaStarted = true;
  const esp_partition_t* part = esp_ota_get_running_partition();
  uint32_t staIpV4 = 0;
  portENTER_CRITICAL(&stateMux);
  staIpV4 = cachedStaIpV4;
  portEXIT_CRITICAL(&stateMux);
  char ipStr[20] = "0.0.0.0";
  if (staIpV4 != 0) formatIpv4(staIpV4, ipStr, sizeof(ipStr));
  debugLog().printf("WIFI_CONNECTED ip=%s host=%s.local part=%s",
                    ipStr,
                    host,
                    part ? part->label : "unknown");
 }

 void handleStatusJson() {
  TelemetrySnapshot snap = getTelemetry ? getTelemetry() : TelemetrySnapshot{};
  SyncTelemetry st = frameSync().telemetry();
  const esp_partition_t* part = esp_ota_get_running_partition();

  bool r, conn, ota, pk;
  WirelessMode curMode;
  uint32_t staIpV4, apIpV4, peerV4, fSent, sErr, eSent, eErr, retries, eAckOk, eAckFail;
  int8_t rssiVal;
  uint16_t pac;
  uint8_t eCh, eTier;
  CameraSettings cam;
  char ssidCopy[33];
  portENTER_CRITICAL(&stateMux);
  r = running;
  curMode = mode;
  conn = staConnected;
  staIpV4 = cachedStaIpV4;
  apIpV4 = cachedApIpV4;
  rssiVal = cachedRssi;
  ota = otaBusy;
  pk = peerKnown;
  peerV4 = peerAddrV4;
  fSent = framesSent;
  sErr = sendErrors;
  eSent = espNowFramesSent;
  eErr = espNowSendErrors;
  eAckOk = espNowAckOk;
  eAckFail = espNowAckFail;
  eTier = espNowRateTier;
  retries = udpRetries;
  pac = pacingUs;
  eCh = dongleChannel;
  cam = camCfg;
  memcpy(ssidCopy, ssidBuf, sizeof(ssidCopy));
  portEXIT_CRITICAL(&stateMux);
  ssidCopy[sizeof(ssidCopy) - 1] = '\0';

  bool hbReady = r && !ota && pk && conn;
  char ipStr[20] = "0.0.0.0";
  formatIpv4(conn ? staIpV4 : apIpV4, ipStr, sizeof(ipStr));
  char peerStr[20] = "none";
  if (pk && peerV4 != 0) {
   formatIpv4(peerV4, peerStr, sizeof(peerStr));
  }
  char ssidEsc[80];
  escapeJsonStr(ssidCopy, ssidEsc, sizeof(ssidEsc));

  int8_t actualTxQdbm = 0;
  esp_wifi_get_max_tx_power(&actualTxQdbm);
  char json[1536];
  int len = snprintf(
   json, sizeof(json),
   "{\"eye\":%d,\"hostname\":\"%s\",\"partition\":\"%s\",\"free_sketch\":%u,"
   "\"spi_mode\":%s,\"transport_mode\":\"%s\",\"ota_busy\":%s,\"wifi_connected\":%s,\"ip\":\"%s\",\"rssi\":%d,"
   "\"ssid\":\"%s\",\"heartbeat_ready\":%s,\"peer\":\"%s\","
   "\"wifi_frames\":%lu,\"wifi_errors\":%lu,\"espnow_frames\":%lu,\"espnow_errors\":%lu,\"espnow_ack_ok\":%lu,\"espnow_ack_fail\":%lu,\"espnow_rate_tier\":%u,\"espnow_channel\":%u,\"wifi_retries\":%lu,"
   "\"tx_power_qdbm\":%d,\"tx_power_dbm\":%.2f,\"cpu_mhz\":%u,"
   "\"udp_pacing_us\":%u,\"jpeg_quality\":%u,\"brightness\":%d,\"brightness_custom\":%s,"
   "\"auto_exposure\":%s,\"ae_level\":%d,\"aec_value\":%u,\"gain_ceiling\":%u,"
   "\"spi_frame\":%lu,\"drops\":%lu,\"camera_status\":%u,\"dma_status\":%u,"
   "\"sensor_pid\":%u,\"sync_mode\":\"%s\",\"sync_gpio\":%d,\"sync_locked\":%s,"
   "\"sync_err_us\":%ld,\"frame_period_us\":%lu,\"vts_base\":%u,\"vts_now\":%u,"
   "\"sync_wire_cnt\":%lu,\"sync_espnow_cnt\":%lu,\"free_heap\":%u,\"uptime_s\":%lu}",
   BRIDGE_EYE, hostName(), part ? part->label : "unknown", unsigned(ESP.getFreeSketchSpace()),
   snap.spiMode ? "true" : "false", wirelessModeName(curMode), ota ? "true" : "false", conn ? "true" : "false",
   ipStr, conn ? int(rssiVal) : 0, ssidEsc, hbReady ? "true" : "false", peerStr,
   (unsigned long)fSent, (unsigned long)sErr, (unsigned long)eSent, (unsigned long)eErr,
   (unsigned long)eAckOk, (unsigned long)eAckFail, unsigned(eTier), unsigned(eCh), (unsigned long)retries,
   int(actualTxQdbm), double(actualTxQdbm) * 0.25, unsigned(getCpuFrequencyMhz()),
   unsigned(pac), unsigned(cam.quality), int(cam.brightness), cam.brightnessCustom ? "true" : "false",
   cam.autoExposure ? "true" : "false", int(cam.aeLevel), unsigned(cam.aecValue), unsigned(cam.gainCeiling),
   (unsigned long)snap.spiFrame, (unsigned long)snap.drops, unsigned(snap.cameraStatus), unsigned(snap.dmaStatus),
   unsigned(st.sensorPid), syncModeName(st.mode), SYNC_GPIO, st.locked ? "true" : "false",
   long(st.errUs), (unsigned long)st.framePeriodUs, unsigned(st.vtsBase), unsigned(st.vtsNow),
   (unsigned long)st.wireCount, (unsigned long)st.espNowCount,
   unsigned(ESP.getFreeHeap()), (unsigned long)(millis() / 1000UL));
  if (len < 0) len = 0;
  if (size_t(len) >= sizeof(json)) len = int(sizeof(json) - 1);

  web.sendHeader("Cache-Control", "no-store");
  web.setContentLength(size_t(len));
  web.send(200, "application/json; charset=utf-8", "");
  if (len > 0) web.sendContent(json, size_t(len));
 }

 void handleLogs() {
  static char logBuf[DebugLog::capacity() + 1];
  size_t n = debugLog().copyOut(logBuf, DebugLog::capacity());
  logBuf[n] = '\0';
  web.sendHeader("Cache-Control", "no-store");
  web.setContentLength(n);
  web.send(200, "text/plain; charset=utf-8", "");
  if (n > 0) {
   web.sendContent(logBuf, n);
  }
 }

 void handleSnapshot() {
  bool ota = false;
  portENTER_CRITICAL(&stateMux);
  ota = otaBusy;
  portEXIT_CRITICAL(&stateMux);
  if (ota || !snapLock || !snapDoneSem) {
   web.send(503, "text/plain; charset=utf-8", "OTA in progress");
   return;
  }
  if (xSemaphoreTake(snapLock, pdMS_TO_TICKS(50)) != pdTRUE) {
   web.send(503, "text/plain; charset=utf-8", "Snapshot busy");
   return;
  }
  while (xSemaphoreTake(snapDoneSem, 0) == pdTRUE) {}
  uint8_t* staleSnap = nullptr;
  portENTER_CRITICAL(&stateMux);
  staleSnap = snapBuf;
  snapBuf = nullptr;
  snapLen = 0;
  snapOk = false;
  snapRequested = true;
  portEXIT_CRITICAL(&stateMux);
  if (staleSnap) heap_caps_free(staleSnap);

  bool got = (xSemaphoreTake(snapDoneSem, pdMS_TO_TICKS(600)) == pdTRUE);
  uint8_t* localBuf = nullptr;
  size_t localLen = 0;
  bool ok = false;
  portENTER_CRITICAL(&stateMux);
  snapRequested = false;
  ok = got && snapOk && snapBuf && snapLen > 0;
  localBuf = snapBuf;
  localLen = snapLen;
  snapBuf = nullptr;
  snapLen = 0;
  snapOk = false;
  portEXIT_CRITICAL(&stateMux);

  if (ok && localBuf) {
   web.sendHeader("Cache-Control", "no-store");
   web.setContentLength(localLen);
   web.send(200, "image/jpeg", "");
   web.sendContent(reinterpret_cast<const char*>(localBuf), localLen);
  } else {
   web.send(503, "text/plain; charset=utf-8", "Snapshot unavailable");
  }
  if (localBuf) heap_caps_free(localBuf);
  xSemaphoreGive(snapLock);
 }

 void handleOtaUploadChunk() {
  HTTPUpload& upload = web.upload();
  if (upload.status == UPLOAD_FILE_START) {
   otaUploadOk = false;
   otaUploadStartedUpdate = false;
   otaUploadWritten = 0;
   otaUploadError = "";
   portENTER_CRITICAL(&stateMux);
   bool alreadyBusy = otaBusy;
   portEXIT_CRITICAL(&stateMux);
   if (alreadyBusy) {
    otaUploadError = "OTA already in progress";
    return;
   }
   String fn = upload.filename;
   fn.toLowerCase();
   if (fn.indexOf("merged") >= 0 || fn.indexOf("bootloader") >= 0 || fn.indexOf("partitions") >= 0) {
    otaUploadError = "Rejected merged/bootloader/partitions binary. Upload left.ino.bin or right.ino.bin.";
    return;
   }
   setOtaBusyState(true);
   debugLog().printf("WEB_OTA_START file=%s", upload.filename.c_str());
  } else if (upload.status == UPLOAD_FILE_WRITE) {
   if (!otaUploadError.isEmpty() || upload.currentSize == 0) return;
   if (!otaUploadStartedUpdate) {
    if (upload.buf[0] != 0xE9) {
     otaUploadError = "Invalid ESP32 application image (missing 0xE9 header)";
     setOtaBusyState(false);
     return;
    }
    if (!Update.begin(UPDATE_SIZE_UNKNOWN, U_FLASH)) {
     otaUploadError = Update.errorString();
     setOtaBusyState(false);
     return;
    }
    otaUploadStartedUpdate = true;
   }
   if (otaUploadWritten + upload.currentSize > ESP.getFreeSketchSpace()) {
    Update.abort();
    otaUploadStartedUpdate = false;
    otaUploadError = "Image exceeds OTA partition space";
    setOtaBusyState(false);
    return;
   }
   size_t written = Update.write(upload.buf, upload.currentSize);
   if (written != upload.currentSize) {
    Update.abort();
    otaUploadStartedUpdate = false;
    otaUploadError = Update.errorString();
    setOtaBusyState(false);
    return;
   }
   otaUploadWritten += written;
  } else if (upload.status == UPLOAD_FILE_END) {
   if (otaUploadError.isEmpty()) {
    if (!otaUploadStartedUpdate) {
     otaUploadError = "Empty firmware file";
    } else if (Update.end(true)) {
     otaUploadOk = true;
     debugLog().printf("WEB_OTA_DONE bytes=%u; rebooting", unsigned(otaUploadWritten));
    } else {
     otaUploadError = Update.errorString();
     Update.abort();
    }
   }
   if (!otaUploadOk) {
    setOtaBusyState(false);
   }
  } else if (upload.status == UPLOAD_FILE_ABORTED) {
   if (otaUploadStartedUpdate) {
    Update.abort();
    otaUploadStartedUpdate = false;
   }
   otaUploadOk = false;
   if (otaUploadError.isEmpty()) otaUploadError = "Upload aborted";
   setOtaBusyState(false);
   debugLog().println("WEB_OTA_ABORTED");
  }
 }

 void handleOtaComplete() {
  web.sendHeader("Connection", "close");
  if (otaUploadOk) {
   web.send(200, "text/plain; charset=utf-8",
            "OTA success (" + String(unsigned(otaUploadWritten)) + " bytes). Rebooting...");
   delay(300);
   ESP.restart();
  } else {
   setOtaBusyState(false);
   String err = otaUploadError.isEmpty() ? String("OTA update failed") : otaUploadError;
   debugLog().printf("WEB_OTA_ERROR %s", err.c_str());
   web.send(400, "text/plain; charset=utf-8", err);
  }
 }

public:
 std::function<void(bool)> onOtaState;
 std::function<TelemetrySnapshot()> getTelemetry;

 void begin() {
  instanceSlot() = this;
  static bool wifiEventRegistered = false;
  if (!wifiEventRegistered) {
   WiFi.onEvent(onWiFiEvent);
   wifiEventRegistered = true;
  }
  if (!snapLock) snapLock = xSemaphoreCreateMutex();
  if (!snapDoneSem) snapDoneSem = xSemaphoreCreateBinary();
  if (!espNowTxSem) espNowTxSem = xSemaphoreCreateBinary();

  prefs.begin("cymplebridge", false);
  String s = prefs.getString("ssid", "");
  String p = prefs.getString("pass", "");
  CameraSettings cfg;
  cfg.quality = clampJpegQuality(prefs.getUChar("qual", JPEG_QUALITY_DEFAULT));
  cfg.brightness = clampBrightness(prefs.getChar("bright", CAM_BRIGHTNESS_DEFAULT));
  cfg.brightnessCustom = prefs.getUChar("bcust", 0) != 0;
  cfg.autoExposure = prefs.getUChar("aexp", CAM_AUTO_EXPOSURE_DEFAULT ? 1 : 0) != 0;
  cfg.aeLevel = clampAeLevel(prefs.getChar("aelvl", CAM_AE_LEVEL_DEFAULT));
  cfg.aecValue = clampAecValue(prefs.getUShort("aecv", CAM_AEC_VALUE_DEFAULT));
  cfg.gainCeiling = clampGainCeiling(prefs.getUChar("gceil", CAM_GAIN_CEILING_DEFAULT));
  portENTER_CRITICAL(&stateMux);
  strncpy(ssidBuf, s.c_str(), sizeof(ssidBuf) - 1);
  ssidBuf[sizeof(ssidBuf) - 1] = '\0';
  strncpy(passBuf, p.c_str(), sizeof(passBuf) - 1);
  passBuf[sizeof(passBuf) - 1] = '\0';
  camCfg = cfg;
  pendingCamCfg = cfg;
  portEXIT_CRITICAL(&stateMux);

  web.on("/", HTTP_GET, [this]() {
   web.sendHeader("Cache-Control", "no-store");
   web.send_P(200, "text/html; charset=utf-8", CONSOLE_HTML);
  });
  web.on("/status.json", HTTP_GET, [this]() { handleStatusJson(); });
  web.on("/logs", HTTP_GET, [this]() { handleLogs(); });
  web.on("/snapshot.jpg", HTTP_GET, [this]() { handleSnapshot(); });
  web.on("/quality", HTTP_POST, [this]() {
   if (!web.hasArg("q")) {
    web.send(400, "text/plain; charset=utf-8", "Missing q");
    return;
   }
   uint8_t nq = clampJpegQuality(web.arg("q").toInt());
   portENTER_CRITICAL(&stateMux);
   camCfg.quality = nq;
   pendingCamCfg = camCfg;
   camDirty = true;
   portEXIT_CRITICAL(&stateMux);
   web.send(200, "text/plain; charset=utf-8", "已设置 quality=" + String(unsigned(nq)));
  });
  web.on("/camera", HTTP_POST, [this]() {
   portENTER_CRITICAL(&stateMux);
   CameraSettings next = camCfg;
   portEXIT_CRITICAL(&stateMux);

   if (web.hasArg("reset") && web.arg("reset") == "1") {
    next = CameraSettings{};
   } else {
    if (web.hasArg("q")) next.quality = clampJpegQuality(web.arg("q").toInt());
    if (web.hasArg("brightness")) {
     next.brightness = clampBrightness(web.arg("brightness").toInt());
     next.brightnessCustom = true;
    }
    if (web.hasArg("bcust")) next.brightnessCustom = (web.arg("bcust").toInt() != 0);
    if (web.hasArg("aec")) next.autoExposure = (web.arg("aec").toInt() != 0);
    if (web.hasArg("ae_level")) next.aeLevel = clampAeLevel(web.arg("ae_level").toInt());
    if (web.hasArg("aec_value")) next.aecValue = clampAecValue(web.arg("aec_value").toInt());
    if (web.hasArg("gainceiling")) next.gainCeiling = clampGainCeiling(web.arg("gainceiling").toInt());
   }

   portENTER_CRITICAL(&stateMux);
   camCfg = next;
   pendingCamCfg = next;
   camDirty = true;
   portEXIT_CRITICAL(&stateMux);
   web.send(200, "text/plain; charset=utf-8",
            "已保存并生效 (Q=" + String(unsigned(next.quality)) +
            ", B=" + (next.brightnessCustom ? String(int(next.brightness)) : String("原版")) +
            ", GC=" + String(unsigned(next.gainCeiling)) + ")");
  });
  web.on("/wifi", HTTP_POST, [this]() {
   String ns = web.arg("ssid");
   String np = web.arg("password");
   if (ns.isEmpty() || ns.length() > 32 || np.length() > 63) {
    web.send(400, "text/plain; charset=utf-8", "Invalid Wi-Fi settings");
    return;
   }
   portENTER_CRITICAL(&stateMux);
   strncpy(pendingSsid, ns.c_str(), sizeof(pendingSsid) - 1);
   pendingSsid[sizeof(pendingSsid) - 1] = '\0';
   strncpy(pendingPass, np.c_str(), sizeof(pendingPass) - 1);
   pendingPass[sizeof(pendingPass) - 1] = '\0';
   pendingWifiUpdate = true;
   peerKnown = false;
   peerAddrV4 = 0;
   portEXIT_CRITICAL(&stateMux);
   web.send(200, "text/html; charset=utf-8",
            "<meta charset='utf-8'><p>已保存到本地 NVS，正在连接 Wi-Fi（密码不回显）。</p><p><a href='/'>返回控制台</a></p>");
  });
  web.on("/ota", HTTP_POST, [this]() { handleOtaComplete(); }, [this]() { handleOtaUploadChunk(); });
  web.on("/espnow", HTTP_POST, [this]() {
   web.send(200, "text/plain; charset=utf-8", "已发起 S3 ESP-NOW 信道探测（如未检测到 S3 将在 2.5 秒后自动恢复 Wi-Fi）");
   delay(50);
   portENTER_CRITICAL(&stateMux);
   pendingProbeRequest = true;
   portEXIT_CRITICAL(&stateMux);
  });
  web.on("/reboot", HTTP_POST, [this]() {
   web.sendHeader("Connection", "close");
   web.send(200, "text/plain; charset=utf-8", "Rebooting...");
   debugLog().println("WEB_REBOOT");
   delay(200);
   ESP.restart();
  });
 }

 // Called exclusively by cameraTask
 void setEnabled(bool enabled) {
  portENTER_CRITICAL(&stateMux);
  bool curRun = running;
  bool curOta = otaBusy;
  portEXIT_CRITICAL(&stateMux);
  if (enabled == curRun) return;
  if (!enabled && curOta) return;

  if (!enabled) {
   lastRssiSampleMs = 0;
   portENTER_CRITICAL(&stateMux);
   running = false;
   mode = WirelessMode::OFF;
   staConnected = false;
   cachedStaIpV4 = 0;
   cachedApIpV4 = 0;
   cachedRssi = 0;
   peerKnown = false;
   peerAddrV4 = 0;
   dongleSeen = false;
   dongleHostActive = false;
   dongleReleaseReq = false;
   dongleRateOverride = 0;
   portEXIT_CRITICAL(&stateMux);
   deinitEspNowDriver();
   closeUdpSocket();
   portal = false;
   WiFi.setAutoReconnect(false);
   WiFi.disconnect(false, false);
   WiFi.mode(WIFI_OFF);
   attempting = false;
   debugLog().println("TRANSPORT SPI; Wi-Fi & ESP-NOW off");
   return;
  }

  portENTER_CRITICAL(&stateMux);
  running = true;
  portEXIT_CRITICAL(&stateMux);
  enterEspNowProbe();
 }

 // Called exclusively by cameraTask
 void pollTransport() {
  portENTER_CRITICAL(&stateMux);
  bool r = running;
  bool ota = otaBusy;
  bool wasStaConnected = staConnected;
  uint32_t curCachedStaIp = cachedStaIpV4;
  WirelessMode curMode = mode;
  bool probeReq = pendingProbeRequest;
  pendingProbeRequest = false;
  bool hasWifiUpd = pendingWifiUpdate;
  char newSsid[33] = {};
  char newPass[64] = {};
  if (hasWifiUpd) {
   memcpy(newSsid, pendingSsid, sizeof(newSsid));
   memcpy(newPass, pendingPass, sizeof(newPass));
   pendingWifiUpdate = false;
  }
  bool dSeen = dongleSeen;
  bool dRelease = dongleReleaseReq;
  uint32_t dLastRx = lastDongleRxMs;
  uint8_t dMac[6] = {};
  memcpy(dMac, dongleBeaconMac, 6);
  portEXIT_CRITICAL(&stateMux);

  if (!r) return;

  if (hasWifiUpd) {
   portENTER_CRITICAL(&stateMux);
   strncpy(ssidBuf, newSsid, sizeof(ssidBuf) - 1);
   ssidBuf[sizeof(ssidBuf) - 1] = '\0';
   strncpy(passBuf, newPass, sizeof(passBuf) - 1);
   passBuf[sizeof(passBuf) - 1] = '\0';
   portEXIT_CRITICAL(&stateMux);
   prefs.putString("ssid", ssidBuf);
   prefs.putString("pass", passBuf);
   if (curMode != WirelessMode::WIFI_UDP) {
    enterWifiUdp();
   } else {
    connect();
   }
   return;
  }

  if (ota) return;

  if (probeReq && curMode == WirelessMode::WIFI_UDP) {
   enterEspNowProbe();
   return;
  }

  uint32_t now = millis();

  if (curMode == WirelessMode::ESPNOW_PROBE) {
   bool fresh = dSeen && (uint32_t(now - dLastRx) < ESPNOW_DONGLE_TIMEOUT_MS);
   if (fresh && ensureDonglePeer(dMac)) {
    portENTER_CRITICAL(&stateMux);
    mode = WirelessMode::ESPNOW_DIRECT;
    portEXIT_CRITICAL(&stateMux);
    debugLog().printf("TRANSPORT ESPNOW_DIRECT mac=%02x:%02x:%02x:%02x:%02x:%02x ch=%u",
                      dMac[0], dMac[1], dMac[2], dMac[3], dMac[4], dMac[5],
                      unsigned(ESPNOW_DIRECT_CHANNEL));
    return;
   }
   if (uint32_t(now - probeStartedMs) >= ESPNOW_PROBE_MS) {
    debugLog().println("ESPNOW_PROBE timeout -> fallback WIFI_UDP");
    enterWifiUdp();
   }
   return;
  }

  if (curMode == WirelessMode::ESPNOW_DIRECT) {
   if (dRelease) {
    debugLog().println("ESPNOW_RELEASE_TO_WIFI -> fallback WIFI_UDP");
    enterWifiUdp();
    return;
   }
   if (!dSeen || uint32_t(now - dLastRx) >= ESPNOW_DONGLE_TIMEOUT_MS) {
    debugLog().println("ESPNOW_DONGLE_LOST -> fallback WIFI_UDP");
    enterWifiUdp();
    return;
   }
   ensureDonglePeer(dMac);
   return;
  }

  // WirelessMode::WIFI_UDP
  if (WiFi.status() != WL_CONNECTED) {
   lastRssiSampleMs = 0;
   portENTER_CRITICAL(&stateMux);
   staConnected = false;
   cachedStaIpV4 = 0;
   cachedRssi = 0;
   if (!portal) cachedApIpV4 = 0;
   peerKnown = false;
   peerAddrV4 = 0;
   portEXIT_CRITICAL(&stateMux);
   deinitEspNowDriver();
   closeUdpSocket();
   if (attempting && uint32_t(now - attemptAt) >= 15000) {
    attempting = false;
    retryAt = now;
    if (!portal) openPortal();
   }
   uint32_t probeInterval = portal ? 40000U : 12000U;
   if (!attempting && (!portal || WiFi.softAPgetStationNum() == 0) &&
       uint32_t(now - lastNoStaProbeMs) >= probeInterval) {
    lastNoStaProbeMs = now;
    enterEspNowProbe();
    return;
   }
   if (!attempting && ssidBuf[0] != '\0' && uint32_t(now - retryAt) >= 30000) {
    retryAt = now;
    if (!portal || WiFi.softAPgetStationNum() == 0) {
     connect();
    }
   }
   return;
  }

  attempting = false;
  lastNoStaProbeMs = now;
  if (portal) {
   WiFi.softAPdisconnect(true);
   WiFi.mode(WIFI_STA);
   WiFi.setSleep(false);
   esp_wifi_set_ps(WIFI_PS_NONE);
   portal = false;
   debugLog().println("WIFI_CONNECTED; setup AP closed");
  }

  bool sampleNet = !wasStaConnected || curCachedStaIp == 0 || uint32_t(now - lastRssiSampleMs) >= 1000U;
  uint32_t staIp = 0;
  int8_t rssi = 0;
  if (sampleNet) {
   staIp = uint32_t(WiFi.localIP());
   rssi = int8_t(WiFi.RSSI());
   lastRssiSampleMs = now;
  }

  portENTER_CRITICAL(&stateMux);
  staConnected = true;
  if (!portal) cachedApIpV4 = 0;
  if (sampleNet) {
   cachedStaIpV4 = staIp;
   cachedRssi = rssi;
  }
  portEXIT_CRITICAL(&stateMux);

  openUdpSocket();
  initEspNowDriver();

  if (udpSock >= 0) {
   for (unsigned i = 0; i < 4; ++i) {
    uint8_t b[64];
    sockaddr_in src = {};
    socklen_t srclen = sizeof(src);
    int n = ::lwip_recvfrom(udpSock, b, sizeof(b), MSG_DONTWAIT,
                            reinterpret_cast<sockaddr*>(&src), &srclen);
    if (n <= 0) break;
    if (n == 4 && (b[0] == 0 || b[0] == 4) && b[1] == 0 && (b[2] == 0 || b[2] == 4) && b[3] == 0) {
     uint32_t srcV4 = src.sin_addr.s_addr;
     if (srcV4 != 0) {
      portENTER_CRITICAL(&stateMux);
      peerAddrV4 = srcV4;
      lastHeartbeat = now;
      peerKnown = true;
      portEXIT_CRITICAL(&stateMux);
     }
    }
   }
  }

  portENTER_CRITICAL(&stateMux);
  if (peerKnown && uint32_t(now - lastHeartbeat) >= 5000) {
   peerKnown = false;
  }
  portEXIT_CRITICAL(&stateMux);
 }

 // Called exclusively by mgmtTask
 void pollManagement() {
  portENTER_CRITICAL(&stateMux);
  bool r = running;
  WirelessMode curMode = mode;
  bool conn = staConnected;
  bool ota = otaBusy;
  portEXIT_CRITICAL(&stateMux);

  if ((!r || curMode != WirelessMode::WIFI_UDP) && !ota) {
   if (otaStarted) {
    ArduinoOTA.end();
    otaStarted = false;
   }
   if (webStarted) {
    web.stop();
    webStarted = false;
   }
   return;
  }

  if (!webStarted) {
   web.begin();
   webStarted = true;
  }
  if (conn && !otaStarted) {
   startArduinoOtaAndMdns();
  }
  if (webStarted) web.handleClient();
  if (otaStarted) ArduinoOTA.handle();
 }

 bool consumePendingCameraSettings(CameraSettings& outCfg) {
  bool dirty = false;
  CameraSettings cfg;
  portENTER_CRITICAL(&stateMux);
  if (camDirty) {
   dirty = true;
   cfg = pendingCamCfg;
   camDirty = false;
  }
  portEXIT_CRITICAL(&stateMux);
  if (dirty) {
   prefs.putUChar("qual", cfg.quality);
   prefs.putChar("bright", cfg.brightness);
   prefs.putUChar("bcust", cfg.brightnessCustom ? 1 : 0);
   prefs.putUChar("aexp", cfg.autoExposure ? 1 : 0);
   prefs.putChar("aelvl", cfg.aeLevel);
   prefs.putUShort("aecv", cfg.aecValue);
   prefs.putUChar("gceil", cfg.gainCeiling);
   outCfg = cfg;
   debugLog().printf("CAM_CFG q=%u bright=%d(%u) aec=%u ae=%d val=%u gc=%u",
                     unsigned(cfg.quality), int(cfg.brightness), unsigned(cfg.brightnessCustom),
                     unsigned(cfg.autoExposure), int(cfg.aeLevel), unsigned(cfg.aecValue),
                     unsigned(cfg.gainCeiling));
  }
  return dirty;
 }

 CameraSettings currentCameraSettings() {
  portENTER_CRITICAL(&stateMux);
  CameraSettings cfg = camCfg;
  portEXIT_CRITICAL(&stateMux);
  return cfg;
 }

 void setCameraIdleForOta(bool idle) {
  portENTER_CRITICAL(&stateMux);
  cameraIdleForOta = idle;
  portEXIT_CRITICAL(&stateMux);
 }

 bool isSnapshotRequested() {
  portENTER_CRITICAL(&stateMux);
  bool req = snapRequested;
  portEXIT_CRITICAL(&stateMux);
  return req;
 }

 void fulfillSnapshot(const uint8_t* buf, size_t len) {
  if (!buf || len == 0 || !snapDoneSem) return;
  uint8_t* copy = static_cast<uint8_t*>(heap_caps_malloc(len, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  if (!copy) copy = static_cast<uint8_t*>(heap_caps_malloc(len, MALLOC_CAP_8BIT));
  if (copy) memcpy(copy, buf, len);
  uint8_t* oldSnap = nullptr;
  portENTER_CRITICAL(&stateMux);
  if (snapRequested && copy) {
   oldSnap = snapBuf;
   snapBuf = copy;
   snapLen = len;
   snapOk = true;
   snapRequested = false;
   copy = nullptr;
  }
  portEXIT_CRITICAL(&stateMux);
  if (oldSnap) heap_caps_free(oldSnap);
  if (copy) heap_caps_free(copy);
  xSemaphoreGive(snapDoneSem);
 }

 bool ready() {
  portENTER_CRITICAL(&stateMux);
  bool ok = running && !otaBusy &&
            ((mode == WirelessMode::ESPNOW_DIRECT && dongleHostActive) ||
             (mode == WirelessMode::WIFI_UDP && peerKnown && staConnected));
  portEXIT_CRITICAL(&stateMux);
  return ok;
 }

 bool otaActive() {
  portENTER_CRITICAL(&stateMux);
  bool ok = otaBusy;
  portEXIT_CRITICAL(&stateMux);
  return ok;
 }

 uint32_t frameCount() {
  portENTER_CRITICAL(&stateMux);
  uint32_t v = (mode == WirelessMode::ESPNOW_DIRECT) ? espNowFramesSent : framesSent;
  portEXIT_CRITICAL(&stateMux);
  return v;
 }

 uint32_t errorCount() {
  portENTER_CRITICAL(&stateMux);
  uint32_t v = (mode == WirelessMode::ESPNOW_DIRECT) ? espNowSendErrors : sendErrors;
  portEXIT_CRITICAL(&stateMux);
  return v;
 }

 template<class StillWireless>
 void send(const uint8_t* jpeg, size_t size, StillWireless stillWireless) {
  if (size < 4 || size > 65535) return;
  portENTER_CRITICAL(&stateMux);
  WirelessMode curMode = mode;
  bool ok = running && !otaBusy &&
            ((curMode == WirelessMode::ESPNOW_DIRECT && dongleHostActive) ||
             (curMode == WirelessMode::WIFI_UDP && peerKnown && staConnected));
  uint32_t peerV4 = peerAddrV4;
  uint16_t curPacing = pacingUs;
  portEXIT_CRITICAL(&stateMux);
  if (!ok) return;

  if (curMode == WirelessMode::ESPNOW_DIRECT) {
   if (!espNowDriverReady || !donglePeerAdded) return;

#ifndef ESPNOW_MAX_FPS_VAL
#define ESPNOW_MAX_FPS_VAL 0
#endif
#if ESPNOW_MAX_FPS_VAL > 0
   // Cap ESP-NOW frame rate per eye (keeps Q=7 quality + leaves headroom for USB FS & CYT2).
   // Excess frames are skipped before send so every transmitted frame is the newest capture.
   static int64_t s_lastEspNowFrameUs = 0;
   constexpr int64_t ESPNOW_MIN_FRAME_INTERVAL_US = 1000000LL / ESPNOW_MAX_FPS_VAL;
   int64_t nowFrameUs = esp_timer_get_time();
   if (s_lastEspNowFrameUs != 0 && (nowFrameUs - s_lastEspNowFrameUs) < ESPNOW_MIN_FRAME_INTERVAL_US) {
    return;
   }
   s_lastEspNowFrameUs = nowFrameUs;
#endif

   if (BRIDGE_EYE == 1 && frameSync().isSynced()) {
    delayMicroseconds(600);
    if (!stillWireless() || !ready()) return;
   }

   constexpr uint32_t ESPNOW_FRAME_DEADLINE_US = 30000;
   constexpr int MAX_IN_FLIGHT = 2;
   int64_t frameStartUs = esp_timer_get_time();
   uint8_t frameIndex = index++;
   uint32_t retryCount = 0;

   for (size_t off = 0; off < size; off += CYMPLE_UDP_MAX_PAYLOAD) {
    if (!stillWireless() || !ready() ||
        uint32_t(esp_timer_get_time() - frameStartUs) > ESPNOW_FRAME_DEADLINE_US) {
     portENTER_CRITICAL(&stateMux);
     ++espNowSendErrors;
     udpRetries += retryCount;
     portEXIT_CRITICAL(&stateMux);
     return;
    }

    size_t n = (size - off) > CYMPLE_UDP_MAX_PAYLOAD ? CYMPLE_UDP_MAX_PAYLOAD : size - off;
    writeLe32(packet, ESPNOW_VIDEO_MAGIC);
    cympleHeader(packet + ESPNOW_VIDEO_HEADER_BYTES, uint16_t(off), uint16_t(size), uint16_t(n), BRIDGE_EYE, frameIndex);
    memcpy(packet + ESPNOW_VIDEO_HEADER_BYTES + 12, jpeg + off, n);

    for (;;) {
     portENTER_CRITICAL(&stateMux);
     int inFlight = espNowInFlight;
     portEXIT_CRITICAL(&stateMux);
     if (inFlight < MAX_IN_FLIGHT) break;
     if (!stillWireless() || !ready() ||
         uint32_t(esp_timer_get_time() - frameStartUs) > ESPNOW_FRAME_DEADLINE_US) {
      portENTER_CRITICAL(&stateMux);
      ++espNowSendErrors;
      udpRetries += retryCount;
      portEXIT_CRITICAL(&stateMux);
      return;
     }
     if (espNowTxSem) {
      if (xSemaphoreTake(espNowTxSem, pdMS_TO_TICKS(8)) != pdTRUE) {
       portENTER_CRITICAL(&stateMux);
       bool stillFull = (espNowInFlight >= MAX_IN_FLIGHT);
       if (stillFull) {
        espNowInFlight = 0;
        ++espNowSendErrors;
        udpRetries += retryCount;
       }
       portEXIT_CRITICAL(&stateMux);
       if (stillFull) return;
      }
     } else {
      vTaskDelay(1);
     }
    }

    bool sentOk = false;
    const size_t pktLen = ESPNOW_VIDEO_HEADER_BYTES + 12 + n;
    for (uint8_t attempt = 0; attempt < 4; ++attempt) {
     portENTER_CRITICAL(&stateMux);
     ++espNowInFlight;
     portEXIT_CRITICAL(&stateMux);
     esp_err_t er = esp_now_send(donglePeerMac, packet, pktLen);
     if (er == ESP_OK) {
      sentOk = true;
      break;
     }
     portENTER_CRITICAL(&stateMux);
     if (espNowInFlight > 0) --espNowInFlight;
     portEXIT_CRITICAL(&stateMux);
     if (er == ESP_ERR_ESPNOW_NO_MEM || er == ESP_ERR_NO_MEM) {
      ++retryCount;
      if (!stillWireless() || !ready() ||
          uint32_t(esp_timer_get_time() - frameStartUs) > ESPNOW_FRAME_DEADLINE_US) {
       break;
      }
      if (espNowTxSem) xSemaphoreTake(espNowTxSem, pdMS_TO_TICKS(2));
      else vTaskDelay(1);
     } else {
      break;
     }
    }

    if (!sentOk) {
     portENTER_CRITICAL(&stateMux);
     ++espNowSendErrors;
     udpRetries += retryCount;
     portEXIT_CRITICAL(&stateMux);
     return;
    }
   }

   portENTER_CRITICAL(&stateMux);
   ++espNowFramesSent;
   udpRetries += retryCount;
   portEXIT_CRITICAL(&stateMux);
   return;
  }

  int fd = udpSock;
  if (peerV4 == 0 || fd < 0) return;

  sockaddr_in dst = {};
  dst.sin_family = AF_INET;
  dst.sin_port = htons(23303);
  dst.sin_addr.s_addr = peerV4;

  // Dual-eye RF micro-stagger: exposure stays locked via GPIO2/ESP-NOW,
  // while right eye shifts its UDP burst by 2ms to avoid 2.4GHz collision.
  if (BRIDGE_EYE == 1 && frameSync().isSynced()) {
   vTaskDelay(pdMS_TO_TICKS(2));
   if (!stillWireless() || !ready()) return;
  }

  constexpr uint32_t FRAME_DEADLINE_US = 24000;
  int64_t frameStartUs = esp_timer_get_time();
  uint8_t frameIndex = index++;
  bool hadRetry = false;
  uint32_t retryCount = 0;

  for (size_t off = 0; off < size; off += CYMPLE_UDP_MAX_PAYLOAD) {
   if (!stillWireless() || !ready() ||
       uint32_t(esp_timer_get_time() - frameStartUs) > FRAME_DEADLINE_US) {
    uint16_t nextPacing = adjustUdpPacingUs(curPacing, false, hadRetry);
    portENTER_CRITICAL(&stateMux);
    ++sendErrors;
    udpRetries += retryCount;
    pacingUs = nextPacing;
    portEXIT_CRITICAL(&stateMux);
    return;
   }

   size_t n = (size - off) > CYMPLE_UDP_MAX_PAYLOAD ? CYMPLE_UDP_MAX_PAYLOAD : size - off;
   cympleHeader(packet, uint16_t(off), uint16_t(size), uint16_t(n), BRIDGE_EYE, frameIndex);
   memcpy(packet + 12, jpeg + off, n);

   bool sentOk = false;
   const size_t pktLen = n + 12;
   for (uint8_t attempt = 0; attempt < 4; ++attempt) {
    int wr = ::lwip_sendto(fd, packet, pktLen, MSG_DONTWAIT,
                           reinterpret_cast<const sockaddr*>(&dst), sizeof(dst));
    if (wr == int(pktLen)) {
     sentOk = true;
     break;
    }
    int err = errno;
    if (err == ENOMEM || err == EAGAIN || err == EWOULDBLOCK || err == ENOBUFS) {
     hadRetry = true;
     ++retryCount;
     if (!stillWireless() || !ready() ||
         uint32_t(esp_timer_get_time() - frameStartUs) > FRAME_DEADLINE_US) {
      break;
     }
     vTaskDelay(1);
    } else {
     break;
    }
   }

   if (!sentOk) {
    uint16_t nextPacing = adjustUdpPacingUs(curPacing, false, hadRetry);
    portENTER_CRITICAL(&stateMux);
    ++sendErrors;
    udpRetries += retryCount;
    pacingUs = nextPacing;
    portEXIT_CRITICAL(&stateMux);
    return;
   }

   if (off + n < size && curPacing > 0) {
    delayMicroseconds(curPacing);
   }
  }

  uint16_t nextPacing = adjustUdpPacingUs(curPacing, true, hadRetry);
  portENTER_CRITICAL(&stateMux);
  ++framesSent;
  udpRetries += retryCount;
  pacingUs = nextPacing;
  portEXIT_CRITICAL(&stateMux);
 }
};

} // namespace bridge
