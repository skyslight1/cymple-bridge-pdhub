// SPDX-License-Identifier: GPL-3.0-or-later
// Camera pin/quality configuration adapted from Project_Cymple (GPLv3),
// commit 41362729fb5cc488c4fc0f41b6fd09057045203a, src/camCfg.h and esp32cam.cpp.
#pragma once
#include <Arduino.h>
#include <esp_camera.h>
#include <esp_system.h>
#include <esp_heap_caps.h>
#include <esp_timer.h>
#include <esp_idf_version.h>
#include <driver/spi_slave.h>
#include <assert.h>
#include "spi_slots.hpp"
#include "startup_cleanup.hpp"
#include "debug_log.hpp"
#include "frame_sync.hpp"
#ifdef BRIDGE_CODEC_SELFTEST
#include "golden_selftest.hpp"
#endif
#ifndef BRIDGE_EYE
#error BRIDGE_EYE must be 0 or 1
#endif
static_assert(BRIDGE_EYE==0 || BRIDGE_EYE==1,"eye");
#include "wireless_fallback.hpp"
namespace bridge {
static bool spiPreferred=true;
static bool otaLocked=false;
static portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
static bool prefersSpi(){bool value;portENTER_CRITICAL(&mux);value=spiPreferred;portEXIT_CRITICAL(&mux);return value;}
static bool isOtaLocked(){bool value;portENTER_CRITICAL(&mux);value=otaLocked;portEXIT_CRITICAL(&mux);return value;}
static void setOtaLocked(bool value){portENTER_CRITICAL(&mux);otaLocked=value;portEXIT_CRITICAL(&mux);}
static camera_fb_t* latest=nullptr;
static uint32_t latestCrc=0;
static uint32_t drops=0;
static uint32_t sharedSpiFrame=0;
static uint16_t cameraStatus=1;
static uint16_t sharedDmaStatus=0;
static bool capturePaused=false;
static TaskHandle_t spiTaskHandle=nullptr;
static void addDrop() {portENTER_CRITICAL(&mux);++drops;portEXIT_CRITICAL(&mux);}
static void setCameraStatus(uint16_t s) {portENTER_CRITICAL(&mux);cameraStatus=s;portEXIT_CRITICAL(&mux);}
static uint64_t newBoot() {uint64_t b=0;while(!b)esp_fill_random(&b,sizeof(b));return b;}
static camera_config_t cameraConfig() {
 camera_config_t c={};c.pin_pwdn=32;c.pin_reset=-1;c.pin_xclk=0;c.pin_sccb_sda=26;c.pin_sccb_scl=27;
 c.pin_d7=35;c.pin_d6=34;c.pin_d5=39;c.pin_d4=36;c.pin_d3=21;c.pin_d2=19;c.pin_d1=18;c.pin_d0=5;
 c.pin_vsync=25;c.pin_href=23;c.pin_pclk=22;c.xclk_freq_hz=20000000;
 c.ledc_timer=LEDC_TIMER_0;c.ledc_channel=LEDC_CHANNEL_0;c.pixel_format=PIXFORMAT_JPEG;
 c.frame_size=FRAMESIZE_QVGA;c.jpeg_quality=7;c.fb_count=3;c.grab_mode=CAMERA_GRAB_LATEST;c.fb_location=CAMERA_FB_IN_PSRAM;return c;
}
static void mgmtTask(void* arg) {
 auto* w=static_cast<WirelessFallback*>(arg);
 for(;;) {
  w->pollManagement();
  vTaskDelay(pdMS_TO_TICKS(w->otaActive()?1:10));
 }
}
static bool initCameraSensorStock(sensor_t* s) {
 if(!s) return false;
 bool ok=true;
 if(!s->set_brightness || s->set_brightness(s,CAM_BRIGHTNESS_DEFAULT)!=0) ok=false;
 if(s->set_contrast) s->set_contrast(s,0);
 if(s->set_saturation) s->set_saturation(s,0);
 // Keep set_special_effect(2) AFTER set_brightness(2) to match stock Cymple on OV2640
 if(!s->set_special_effect || s->set_special_effect(s,2)!=0) ok=false;
 if(s->set_whitebal) s->set_whitebal(s,1);
 if(s->set_awb_gain) s->set_awb_gain(s,1);
 if(s->set_wb_mode) s->set_wb_mode(s,1);
 if(!s->set_exposure_ctrl || s->set_exposure_ctrl(s,1)!=0) ok=false;
 if(s->set_aec2) s->set_aec2(s,1);
 if(s->set_ae_level) s->set_ae_level(s,CAM_AE_LEVEL_DEFAULT);
 if(s->set_aec_value) s->set_aec_value(s,CAM_AEC_VALUE_DEFAULT);
 if(!s->set_gain_ctrl || s->set_gain_ctrl(s,1)!=0) ok=false;
 if(s->set_agc_gain) s->set_agc_gain(s,10);
 if(!s->set_gainceiling || s->set_gainceiling(s,(gainceiling_t)CAM_GAIN_CEILING_DEFAULT)!=0) ok=false;
 if(s->set_bpc) s->set_bpc(s,1);
 if(s->set_wpc) s->set_wpc(s,1);
 if(s->set_raw_gma) s->set_raw_gma(s,1);
 if(s->set_lenc) s->set_lenc(s,0);
 if(s->set_hmirror) s->set_hmirror(s,0);
 if(s->set_vflip) s->set_vflip(s,0);
 if(s->set_dcw) s->set_dcw(s,1);
 if(s->set_colorbar) s->set_colorbar(s,0);
 if(!s->set_framesize || s->set_framesize(s,FRAMESIZE_QVGA)!=0) ok=false;
 if(!s->set_quality || s->set_quality(s,JPEG_QUALITY_DEFAULT)!=0) ok=false;
 return ok;
}
static void applyCameraTuning(sensor_t* s, const CameraSettings& cfg) {
 if(!s) return;
 // Never call set_framesize here: it would reset sensor PLL/VTS and break frameSync.
 if(cfg.brightnessCustom) {
  if(s->id.PID==OV2640_PID) {
   if(s->set_special_effect) s->set_special_effect(s,2);
   if(s->set_brightness) s->set_brightness(s,cfg.brightness);
   if(s->set_reg) {
    // OV2640 Bank 0 SDE_CTRL (0x7c=0x00, 0x7d=0x1c) keeps Grayscale + Brightness both active
    s->set_reg(s,0x7c,0xff,0x00);
    s->set_reg(s,0x7d,0xff,0x1c);
   }
  } else {
   if(s->set_brightness) s->set_brightness(s,cfg.brightness);
  }
 } else {
  if(s->set_brightness) s->set_brightness(s,CAM_BRIGHTNESS_DEFAULT);
  if(s->set_special_effect) s->set_special_effect(s,2);
 }
 if(s->set_exposure_ctrl) s->set_exposure_ctrl(s,cfg.autoExposure?1:0);
 if(s->set_ae_level) s->set_ae_level(s,cfg.aeLevel);
 if(!cfg.autoExposure && s->set_aec_value) s->set_aec_value(s,cfg.aecValue);
 if(s->set_gainceiling) {
  uint16_t gcVal=(s->id.PID==OV3660_PID)?ov3660GainCeilingReg(cfg.gainCeiling):uint16_t(cfg.gainCeiling);
  s->set_gainceiling(s,static_cast<gainceiling_t>(gcVal));
 }
 if(s->set_quality) s->set_quality(s,cfg.quality);
}
static void cameraTask(void*) {
 if(!psramFound()) {debugLog().println("CAMERA_INIT_ERROR PSRAM missing");setCameraStatus(1);vTaskDelete(nullptr);return;}
 camera_config_t c=cameraConfig();esp_err_t e=esp_camera_init(&c);
 if(e!=ESP_OK) {debugLog().printf("CAMERA_INIT_ERROR 0x%x",e);setCameraStatus(1);vTaskDelete(nullptr);return;}
 sensor_t* s=esp_camera_sensor_get();
 if(!initCameraSensorStock(s)) {
  debugLog().println("CAMERA_INIT_ERROR sensor init");setCameraStatus(1);esp_camera_deinit();vTaskDelete(nullptr);return;
 }
 setCameraStatus(0);
 frameSync().begin(s);
 static WirelessFallback wireless;
 wireless.onOtaState=[](bool active){setOtaLocked(active);};
 wireless.getTelemetry=[](){
  TelemetrySnapshot t;
  t.eye=BRIDGE_EYE;
  portENTER_CRITICAL(&mux);
  t.spiMode=spiPreferred;
  t.cameraStatus=cameraStatus;
  t.dmaStatus=sharedDmaStatus;
  t.drops=drops;
  t.spiFrame=sharedSpiFrame;
  portEXIT_CRITICAL(&mux);
  t.wifiFrames=wireless.frameCount();
  t.wifiSendErrors=wireless.errorCount();
  return t;
 };
 wireless.begin();
 CameraSettings storedCam=wireless.currentCameraSettings();
 if(storedCam!=CameraSettings{}){applyCameraTuning(s,storedCam);}
 if(xTaskCreatePinnedToCore(mgmtTask,"wireless-mgmt",7168,&wireless,1,nullptr,1)!=pdPASS) {
  debugLog().println("MGMT_TASK_ERROR task create");
 }
 for(;;) {
  bool useSpi=prefersSpi();wireless.setEnabled(!useSpi);wireless.pollTransport();
  CameraSettings nextCam;
  if(wireless.consumePendingCameraSettings(nextCam)){applyCameraTuning(s,nextCam);}
  if(!useSpi&&wireless.otaActive()){frameSync().setEspNowEnabled(false);wireless.setCameraIdleForOta(true);vTaskDelay(pdMS_TO_TICKS(5));continue;}
  wireless.setCameraIdleForOta(false);
  if(!useSpi&&!wireless.ready()&&!wireless.isSnapshotRequested()){vTaskDelay(pdMS_TO_TICKS(5));continue;}
  bool paused;portENTER_CRITICAL(&mux);paused=capturePaused;portEXIT_CRITICAL(&mux);
  if(paused) {vTaskDelay(pdMS_TO_TICKS(25));continue;}
  // If both driver buffers are held, recycle only the unclaimed mailbox.
  // current remains SPI-owned until its descriptors have drained.
  if(!esp_camera_available_frames()) {
   camera_fb_t* stale;portENTER_CRITICAL(&mux);stale=latest;latest=nullptr;portEXIT_CRITICAL(&mux);
   if(stale){addDrop();esp_camera_fb_return(stale);}
  }
  camera_fb_t* fb=esp_camera_fb_get();
  if(!fb) {setCameraStatus(2);addDrop();vTaskDelay(pdMS_TO_TICKS(20));continue;}
  if(fb->len>65535) {setCameraStatus(3);addDrop();esp_camera_fb_return(fb);continue;}
  if(fb->format!=PIXFORMAT_JPEG || fb->len<4 || fb->buf[0]!=255 || fb->buf[1]!=216 || fb->buf[fb->len-2]!=255 || fb->buf[fb->len-1]!=217) {
   setCameraStatus(2);addDrop();esp_camera_fb_return(fb);continue;
  }
  int64_t fbMonoUs=FrameSync::fbToMonoUs(fb);
  if(wireless.isSnapshotRequested()){wireless.fulfillSnapshot(fb->buf,fb->len);}
  // Two driver buffers bound current+latest. Remove stale mailbox before next get
  // so fb_get never waits forever holding both application-owned buffers.
  if(!prefersSpi()) {
   if(wireless.ready()){wireless.send(fb->buf,fb->len,[](){return !prefersSpi();});}
   esp_camera_fb_return(fb);
   frameSync().onFrame(s,fbMonoUs);
   taskYIELD();continue;
  }
  frameSync().onFrame(s,fbMonoUs);
  camera_fb_t* old;
  uint32_t sum=crc32(fb->buf,fb->len);
  portENTER_CRITICAL(&mux);old=latest;latest=fb;latestCrc=sum;cameraStatus=0;portEXIT_CRITICAL(&mux);
  if(old){addDrop();esp_camera_fb_return(old);}
  vTaskDelay(pdMS_TO_TICKS(1));
 }
}
struct Descriptor {
 spi_slave_transaction_t trans={};uint8_t* tx=nullptr;uint8_t* rx=nullptr;
 bool owned=false,data=false;uint64_t boot=0;uint32_t frame=0,offset=0;uint16_t len=0;bool last=false;
};
static Descriptor ds[2];
static void cleanupFailedSpiStartup() {
 // This helper is never used after initialize succeeds or a descriptor queues.
 bool released=releaseStartupStaging(ds,[](uint8_t* p){heap_caps_free(p);});
 if(!released){debugLog().println("DMA_ERROR refusing cleanup: descriptor driver-owned");abort();}
 spiTaskHandle=nullptr;
}
static void IRAM_ATTR completedISR(spi_slave_transaction_t*) {
 BaseType_t wake=pdFALSE;if(spiTaskHandle)vTaskNotifyGiveFromISR(spiTaskHandle,&wake);if(wake)portYIELD_FROM_ISR();
}
static void spiTask(void*) {
 spiTaskHandle=xTaskGetCurrentTaskHandle();
 for(auto& d:ds) {
  d.tx=(uint8_t*)heap_caps_calloc(1,SLOT,MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA);
  d.rx=(uint8_t*)heap_caps_calloc(1,SLOT,MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA);
  if(!d.tx || !d.rx || (uintptr_t(d.tx)&3) || (uintptr_t(d.rx)&3)) {
   debugLog().println("DMA_ERROR staging allocation; no driver started");cleanupFailedSpiStartup();vTaskDelete(nullptr);return;
  }
 }
 spi_bus_config_t bus={};bus.mosi_io_num=13;bus.miso_io_num=12;bus.sclk_io_num=14;
 bus.quadwp_io_num=-1;bus.quadhd_io_num=-1;bus.data4_io_num=-1;bus.data5_io_num=-1;bus.data6_io_num=-1;bus.data7_io_num=-1;bus.max_transfer_sz=SLOT;
 spi_slave_interface_config_t cfg={};cfg.spics_io_num=15;cfg.queue_size=2;cfg.mode=1;cfg.post_trans_cb=completedISR;
 esp_err_t e=spi_slave_initialize(SPI2_HOST,&bus,&cfg,SPI_DMA_CH_AUTO);
 if(e!=ESP_OK) {debugLog().printf("DMA_ERROR spi init 0x%x",e);cleanupFailedSpiStartup();vTaskDelete(nullptr);return;}
 uint64_t boot=newBoot();uint32_t nextFrame=1,frame=0,seq=0,jpegCrc=0;uint64_t capture=0;
 camera_fb_t* current=nullptr;Progress p;uint16_t dmaStatus=0;uint64_t lastProgress=esp_timer_get_time(),lastLog=0;TransportActivity activity(esp_timer_get_time());bool rotate=false;
 for(;;) {
  // Drain every already-returned transaction before reusing any free descriptor.
  spi_slave_transaction_t* result=nullptr;
  while(spi_slave_get_trans_result(SPI2_HOST,&result,0)==ESP_OK) {
   auto* d=static_cast<Descriptor*>(result->user);assert(d && d->owned && &d->trans==result);
   d->owned=false;lastProgress=esp_timer_get_time();activity.observe(lastProgress,result->trans_len);
   if(result->trans_len!=2048)dmaStatus=4;
   if(d->data) {
    assert(current && d->boot==boot && d->frame==frame);
    if(p.complete(d->offset,d->len,result->trans_len)){addDrop();dmaStatus=4;debugLog().printf("POISONED frame=%lu offset=%lu bits=%u reserved=%lu committed=%lu",(unsigned long)frame,(unsigned long)d->offset,(unsigned)result->trans_len,(unsigned long)p.reserved,(unsigned long)p.committed);}
   }
  }
  if(current && p.releasable()) {esp_camera_fb_return(current);current=nullptr;}
  bool anyOwned=ds[0].owned||ds[1].owned;
  // Rotation: stop filling even STATUS until all old-boot descriptors return.
  if(!current && nextFrame==0)rotate=true;
  if(rotate && !anyOwned) {boot=newBoot();nextFrame=1;rotate=false;debugLog().println("BOOT_ROTATED frame counter exhausted");}
  uint64_t now=esp_timer_get_time();
  bool activeSpi=!isOtaLocked() && activity.spi(now);
  camera_fb_t* abandoned=nullptr;
  portENTER_CRITICAL(&mux);spiPreferred=activeSpi;sharedSpiFrame=frame;sharedDmaStatus=dmaStatus;capturePaused=false;if(!activeSpi){abandoned=latest;latest=nullptr;}portEXIT_CRITICAL(&mux);
  bool pause=!activeSpi;
  if(abandoned){addDrop();esp_camera_fb_return(abandoned);}
  if(pause && current && p.inflight==0 && p.reserved==0){esp_camera_fb_return(current);current=nullptr;}
  if(!current && !rotate && !pause) {
   portENTER_CRITICAL(&mux);current=latest;latest=nullptr;if(current)jpegCrc=latestCrc;portEXIT_CRITICAL(&mux);
   if(current) {frame=nextFrame++;p.begin(current->len);capture=uint64_t(current->timestamp.tv_sec)*1000000ULL+current->timestamp.tv_usec;dmaStatus=0;}
  }
  for(auto& d:ds) {
   if(d.owned || rotate)continue; // Ownership check precedes every buffer/descriptor write.
   Fields f;f.eye=BRIDGE_EYE;f.seq=seq++;f.boot=boot;
   portENTER_CRITICAL(&mux);f.drops=drops;f.status=dmaStatus?dmaStatus:cameraStatus;portEXIT_CRITICAL(&mux);
   d.data=current && p.canCopy();d.len=0;d.offset=0;d.boot=boot;d.frame=frame;d.last=false;
   if(d.data) {
    f.frame=frame;f.total=p.total;f.offset=p.reserved;f.capture=capture;f.jpegCrc=jpegCrc;
    d.offset=p.reserved;d.len=uint16_t((p.total-p.reserved)>192?192:p.total-p.reserved);d.last=d.offset+d.len==p.total;
   }
   encode(d.tx,f,d.data?current->buf+d.offset:nullptr,d.len);memset(d.rx,0,SLOT);
   d.trans={};d.trans.length=2048;d.trans.tx_buffer=d.tx;d.trans.rx_buffer=d.rx;d.trans.user=&d;
   e=spi_slave_queue_trans(SPI2_HOST,&d.trans,0);
   if(e==ESP_OK) {d.owned=true;if(d.data)p.queued(d.len);}
   else {dmaStatus=4;debugLog().printf("DMA_ERROR queue 0x%x (not reserved)",e);}
  }
  if(now-lastLog>=5000000) {
   uint32_t dc;portENTER_CRITICAL(&mux);dc=drops;portEXIT_CRITICAL(&mux);
   debugLog().printf("eye=%d boot=%016llx frame=%lu reserved=%lu committed=%lu in_flight=%u state=%s drops=%lu paused=%d free_heap=%u",BRIDGE_EYE,(unsigned long long)boot,(unsigned long)frame,(unsigned long)p.reserved,(unsigned long)p.committed,p.inflight,p.poisoned&&current?"DRAINING":current?"ACTIVE":"IDLE",(unsigned long)dc,pause,ESP.getFreeHeap());lastLog=now;
  }
  // Timeout only waits. Never free/reinitialize owned buffers or framebuffer.
  ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(pause?25:2));
 }
}
static void start() {
 Serial.setTxBufferSize(512);
 Serial.begin(115200);delay(150);debugLog().printf("CSB1 eye=%d rst=%d IDF=%s mode1 SLOT=256 GPIO14/13/12/15 ARRIVAL_ONLY UNKNOWN",BRIDGE_EYE,int(esp_reset_reason()),esp_get_idf_version());
#ifdef BRIDGE_CODEC_SELFTEST
 bool ok=goldenSelftest();debugLog().printf("CODEC_SELFTEST %s (on-device run only)",ok?"PASS":"FAIL");if(!ok)abort();
#endif
 if(xTaskCreatePinnedToCore(spiTask,"spi-slave",6144,nullptr,3,nullptr,1)!=pdPASS) {debugLog().println("DMA_ERROR task create");return;}
 if(xTaskCreatePinnedToCore(cameraTask,"camera",12288,nullptr,2,nullptr,1)!=pdPASS) {debugLog().println("CAMERA_INIT_ERROR task create");}
}
}
