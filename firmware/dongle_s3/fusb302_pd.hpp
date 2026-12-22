// SPDX-License-Identifier: GPL-3.0-or-later
// FUSB302BMPX USB-PD 2.0 Source (5V/3A via PR_SWAP, keeps Data Role = UFP)
// Target: CympleFaceTracking + SmolSlime PD Hub v0.4 (Quest 2 ONLY, max 5V/3A)
#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <stdint.h>
#include "espnow_protocol.hpp"

namespace fusb302 {

constexpr uint8_t I2C_ADDR = 0x22;

// Registers (onsemi FUSB302B datasheet)
constexpr uint8_t REG_DEVICE_ID  = 0x01;
constexpr uint8_t REG_SWITCHES0  = 0x02;
constexpr uint8_t REG_SWITCHES1  = 0x03;
constexpr uint8_t REG_MEASURE    = 0x04;
constexpr uint8_t REG_SLICE      = 0x05;
constexpr uint8_t REG_CONTROL0   = 0x06;
constexpr uint8_t REG_CONTROL1   = 0x07;
constexpr uint8_t REG_CONTROL2   = 0x08;
constexpr uint8_t REG_CONTROL3   = 0x09;
constexpr uint8_t REG_MASK       = 0x0A;
constexpr uint8_t REG_POWER      = 0x0B;
constexpr uint8_t REG_RESET      = 0x0C;
constexpr uint8_t REG_MASKA      = 0x0E;
constexpr uint8_t REG_MASKB      = 0x0F;
constexpr uint8_t REG_INTERRUPTA = 0x3E;
constexpr uint8_t REG_INTERRUPTB = 0x3F;
constexpr uint8_t REG_STATUS0    = 0x40;
constexpr uint8_t REG_STATUS1    = 0x41;
constexpr uint8_t REG_INTERRUPT  = 0x42;
constexpr uint8_t REG_FIFOS      = 0x43;

// SWITCHES0 bits
constexpr uint8_t SW0_PDWN1    = 1U << 0;
constexpr uint8_t SW0_PDWN2    = 1U << 1;
constexpr uint8_t SW0_MEAS_CC1 = 1U << 2;
constexpr uint8_t SW0_MEAS_CC2 = 1U << 3;
constexpr uint8_t SW0_PU_EN1   = 1U << 6;
constexpr uint8_t SW0_PU_EN2   = 1U << 7;

// SWITCHES1 bits
constexpr uint8_t SW1_TXCC1      = 1U << 0;
constexpr uint8_t SW1_TXCC2      = 1U << 1;
constexpr uint8_t SW1_AUTO_CRC   = 1U << 2;
constexpr uint8_t SW1_DATA_ROLE  = 1U << 4; // 0=UFP, 1=DFP
constexpr uint8_t SW1_SPECREV_20 = 1U << 5; // 01 = PD 2.0
constexpr uint8_t SW1_POWER_ROLE = 1U << 7; // 0=Sink, 1=Source

// CONTROL0 bits
constexpr uint8_t CTRL0_TX_START    = 1U << 0;
constexpr uint8_t CTRL0_AUTO_PRE    = 1U << 2;
constexpr uint8_t CTRL0_HOST_CUR_3A = 3U << 3; // 3.0A Rp current advertisement
constexpr uint8_t CTRL0_TX_FLUSH    = 1U << 6;

// CONTROL1 bits
constexpr uint8_t CTRL1_RX_FLUSH = 1U << 2;

// CONTROL3 bits
constexpr uint8_t CTRL3_AUTO_RETRY   = 1U << 0;
constexpr uint8_t CTRL3_N_RETRIES_3  = 3U << 1; // 3 retries

// STATUS0 / STATUS1 bits
constexpr uint8_t ST0_BC_LVL_MASK = 0x03;
constexpr uint8_t ST0_COMP        = 1U << 5;
constexpr uint8_t ST0_VBUSOK      = 1U << 7;
constexpr uint8_t ST1_RX_EMPTY    = 1U << 5;

// MEASURE register MDAC threshold for Source detach detection (~2.1V: Rd@3A ~1.23V, open ~3.0V)
constexpr uint8_t MEAS_SRC_OPEN_THRESH = 0x31;

// INTERRUPTA / INTERRUPTB bits
constexpr uint8_t INTA_HARDRESET  = 1U << 0;
constexpr uint8_t INTA_TXSENT     = 1U << 2;
constexpr uint8_t INTA_RETRYFAIL  = 1U << 4;
constexpr uint8_t INTB_GCRCSENT   = 1U << 0;

// TX FIFO Tokens
constexpr uint8_t TOK_SOP1    = 0x12;
constexpr uint8_t TOK_SOP2    = 0x13;
constexpr uint8_t TOK_EOP     = 0x14;
constexpr uint8_t TOK_PACKSYM = 0x80;
constexpr uint8_t TOK_TXON    = 0xA1;
constexpr uint8_t TOK_TXOFF   = 0xFE;
constexpr uint8_t TOK_JAM_CRC = 0xFF;

// RX FIFO SOP token mask (top 3 bits == 0b111 => SOP)
constexpr uint8_t RX_TOK_SOP_MASK = 0xE0;
constexpr uint8_t RX_TOK_SOP      = 0xE0;

// USB-PD Control Message Types
constexpr uint8_t PD_CTRL_GOODCRC       = 0x01;
constexpr uint8_t PD_CTRL_ACCEPT        = 0x03;
constexpr uint8_t PD_CTRL_REJECT        = 0x04;
constexpr uint8_t PD_CTRL_PS_RDY        = 0x06;
constexpr uint8_t PD_CTRL_GET_SRC_CAP   = 0x07;
constexpr uint8_t PD_CTRL_GET_SINK_CAP  = 0x08;
constexpr uint8_t PD_CTRL_DR_SWAP       = 0x09;
constexpr uint8_t PD_CTRL_PR_SWAP       = 0x0A;
constexpr uint8_t PD_CTRL_WAIT          = 0x0C;
constexpr uint8_t PD_CTRL_SOFT_RESET    = 0x0D;

// USB-PD Data Message Types
constexpr uint8_t PD_DATA_SRC_CAP       = 0x01;
constexpr uint8_t PD_DATA_REQUEST       = 0x02;
constexpr uint8_t PD_DATA_SINK_CAP      = 0x04;

// Fixed 5V / 3.0A Source PDO: DRP=1 (29), Unconstrained=1 (27), USBComm=1 (26), 5000mV=100 (19:10), 3000mA=300 (9:0)
constexpr uint32_t PDO_FIXED_5V_3A   = 0x2C01912CU;
// Fixed 5V / 0.5A Sink PDO (safe minimal sink capability)
constexpr uint32_t PDO_SINK_5V_500MA = 0x24019032U;
// Safe Request for PDO #1 (5V, 500mA operating & max, USBComm=1, NoSuspend=1)
constexpr uint32_t RDO_SAFE_5V_500MA = 0x1300C832U;

enum class State : uint8_t {
 NO_CHIP            = 0,
 DETACHED           = 1,
 ATTACHED_SNK       = 2,
 PR_SWAP_SENT       = 3,
 PR_SWAP_WAIT_PSRDY = 4,
 SRC_WAIT_REQUEST   = 5,
 SRC_5V3A_ACTIVE    = 6,
 DISABLED_SAFE      = 7,
 FAULT              = 8,
};

struct PdTelemetry {
 uint8_t  state = 0;
 uint8_t  ccPin = 0;
 uint8_t  flags = 0;
 uint8_t  chipId = 0;
 uint16_t vbusMv = 0;
 uint16_t contractMv = 0;
 uint16_t contractMa = 0;
 uint8_t  swapCount = 0;
 uint8_t  lastRxMsgType = 0;
 uint16_t rxPktCount = 0;
};

constexpr uint16_t buildPdHeader(uint8_t msgType, uint8_t numObj, uint8_t msgId, bool isSource, bool isDfp) {
 return uint16_t((msgType & 0x1FU) |
                 (isDfp ? (1U << 5) : 0U) |
                 (1U << 6) | // PD Rev 2.0
                 (isSource ? (1U << 8) : 0U) |
                 ((uint16_t(msgId) & 0x07U) << 9) |
                 ((uint16_t(numObj) & 0x07U) << 12));
}

class Fusb302PdController {
public:
 Fusb302PdController(int pinSda, int pinScl, int pinIntN, int pinVbusEn, int pinVbusAdc)
  : sda_(pinSda), scl_(pinScl), intN_(pinIntN), vbusEn_(pinVbusEn), vbusAdc_(pinVbusAdc) {}

 void begin() {
  // Safety first: guarantee Q1/Q2 back-to-back P-MOS stay OFF before anything else.
  pinMode(vbusEn_, OUTPUT);
  digitalWrite(vbusEn_, LOW);
  vbusOn_ = false;

  if (intN_ >= 0) pinMode(intN_, INPUT_PULLUP);
  analogReadResolution(12);
  analogSetPinAttenuation(vbusAdc_, ADC_11db);

  Wire.begin(sda_, scl_, 400000);
  Wire.setTimeOut(10);

  uint8_t id = 0;
  if (!readReg(REG_DEVICE_ID, id) || id == 0x00 || id == 0xFF) {
   chipOk_ = false;
   state_ = State::NO_CHIP;
   return;
  }
  chipId_ = id;
  chipOk_ = true;
  resetToSinkRd();
  state_ = autoSwapEnabled_ ? State::DETACHED : State::DISABLED_SAFE;
 }

 void setAutoSwapEnabled(bool en) {
  autoSwapEnabled_ = en;
  if (!en) {
   setVbus(false);
   if (chipOk_) resetToSinkRd();
   state_ = State::DISABLED_SAFE;
   contractMv_ = 0;
   contractMa_ = 0;
  } else if (chipOk_ && (state_ == State::DISABLED_SAFE || state_ == State::FAULT)) {
   ovpFault_ = false;
   uvpFault_ = false;
   resetToSinkRd();
   state_ = State::DETACHED;
  }
 }

 void tick() {
  uint32_t now = millis();
  if (uint32_t(now - lastAdcMs_) >= 25U) {
   lastAdcMs_ = now;
   vbusMv_ = uint16_t(analogReadMilliVolts(vbusAdc_) * 2U); // 10k / 10k divider
   if (vbusOn_) {
    if (vbusMv_ > 5800U) {
     ovpFault_ = true;
     enterFault();
     return;
    }
    if (vbusMv_ < 3800U) {
     if (uvpStartMs_ == 0) uvpStartMs_ = now;
     else if (uint32_t(now - uvpStartMs_) >= 300U) {
      uvpFault_ = true;
      enterFault();
      return;
     }
    } else {
     uvpStartMs_ = 0;
    }
   } else {
    uvpStartMs_ = 0;
   }
  }

  if (!chipOk_) return;

  if (state_ == State::DISABLED_SAFE || state_ == State::FAULT) {
   return;
  }

  // Poll interrupt regs on INT_N low or periodic 10 ms safeguard
  bool intLow = (intN_ >= 0) && (digitalRead(intN_) == LOW);
  if (intLow || uint32_t(now - lastPollMs_) >= 10U) {
   lastPollMs_ = now;
   uint8_t irq = 0, irqa = 0, irqb = 0;
   readReg(REG_INTERRUPT, irq);
   readReg(REG_INTERRUPTA, irqa);
   readReg(REG_INTERRUPTB, irqb);

   if (irqa & INTA_HARDRESET) {
    setVbus(false);
    resetToSinkRd();
    state_ = State::DETACHED;
    contractMv_ = 0;
    contractMa_ = 0;
    return;
   }
   drainRxFifo(now);
  }

  switch (state_) {
   case State::DETACHED:
    if (uint32_t(now - lastDetectMs_) >= 100U) {
     lastDetectMs_ = now;
     uint8_t cc = detectAttachedCc();
     if (cc != 0) {
      ccPin_ = cc;
      attachAsSink(cc);
      state_ = State::ATTACHED_SNK;
      stateEnterMs_ = now;
      gotSrcCap_ = false;
      sentSwapRetries_ = 0;
      nextSwapTryMs_ = now + 700U; // Allow Quest 2 initial enumeration & Source_Cap first
     }
    }
    break;

   case State::ATTACHED_SNK: {
    // Check detach (no CC Rp and no VBUS)
    uint8_t st0 = 0;
    if (readReg(REG_STATUS0, st0)) {
     bool vbusPresent = (st0 & ST0_VBUSOK) != 0 || vbusMv_ > 3800U;
     if ((st0 & ST0_BC_LVL_MASK) == 0 && !vbusPresent && uint32_t(now - stateEnterMs_) > 300U) {
      resetToSinkRd();
      state_ = State::DETACHED;
      break;
     }
    }
    if (autoSwapEnabled_ && sentSwapRetries_ < 3 && int32_t(now - nextSwapTryMs_) >= 0) {
     sendCtrlMsg(PD_CTRL_PR_SWAP, false);
     ++sentSwapRetries_;
     state_ = State::PR_SWAP_SENT;
     stateEnterMs_ = now;
    }
    break;
   }

   case State::PR_SWAP_SENT:
    if (uint32_t(now - stateEnterMs_) >= 500U) {
     // No ACCEPT received; stay safely as Sink and retry later
     state_ = State::ATTACHED_SNK;
     nextSwapTryMs_ = now + 3000U;
    }
    break;

   case State::PR_SWAP_WAIT_PSRDY:
    if (uint32_t(now - stateEnterMs_) >= 1000U) {
     // Quest didn't drop VBUS / send PS_RDY in time — abort safely
     setVbus(false);
     resetToSinkRd();
     state_ = State::DETACHED;
    }
    break;

   case State::SRC_WAIT_REQUEST:
    if (uint32_t(now - stateEnterMs_) >= 200U && !sentSrcCap_) {
     sendSourceCap5V3A();
     sentSrcCap_ = true;
     stateEnterMs_ = now;
    } else if (uint32_t(now - stateEnterMs_) >= 1500U && sentSrcCap_) {
     // Keep supplying 5V/3A via Rp=3.0A even if Quest doesn't send Request immediately;
     // re-advertise Source_Cap once more, then check if VBUS is still healthy.
     if (vbusOn_ && vbusMv_ >= 4400U) {
      state_ = State::SRC_5V3A_ACTIVE;
      contractMv_ = 5000;
      contractMa_ = 3000;
     } else {
      enterFault();
     }
    }
    break;

   case State::SRC_5V3A_ACTIVE:
    if (delayedPsRdyAtMs_ != 0 && int32_t(now - delayedPsRdyAtMs_) >= 0) {
     delayedPsRdyAtMs_ = 0;
     sendCtrlMsg(PD_CTRL_PS_RDY, true);
    }
    if (uint32_t(now - lastDetectMs_) >= 50U) {
     lastDetectMs_ = now;
     uint8_t st0 = 0;
     if (readReg(REG_STATUS0, st0)) {
      if (st0 & ST0_COMP) {
       if (detachStartMs_ == 0) detachStartMs_ = now;
       else if (uint32_t(now - detachStartMs_) >= 150U) {
        detachStartMs_ = 0;
        setVbus(false);
        resetToSinkRd();
        state_ = State::DETACHED;
       }
      } else {
       detachStartMs_ = 0;
      }
     }
    }
    break;

   default:
    break;
  }
 }

 PdTelemetry telemetry() const {
  PdTelemetry t;
  t.state = static_cast<uint8_t>(state_);
  t.ccPin = ccPin_;
  t.flags = uint8_t((vbusOn_ ? bridge::PD_FLAG_VBUS_EN : 0U) |
                    (state_ == State::SRC_5V3A_ACTIVE ? bridge::PD_FLAG_CONTRACT_OK : 0U) |
                    (chipOk_ ? bridge::PD_FLAG_CHIP_OK : 0U) |
                    (autoSwapEnabled_ ? bridge::PD_FLAG_AUTO_SWAP : 0U) |
                    (ovpFault_ ? bridge::PD_FLAG_OVP_FAULT : 0U) |
                    (uvpFault_ ? bridge::PD_FLAG_UVP_FAULT : 0U));
  t.chipId = chipId_;
  t.vbusMv = vbusMv_;
  t.contractMv = contractMv_;
  t.contractMa = contractMa_;
  t.swapCount = swapCount_;
  t.lastRxMsgType = lastRxMsgType_;
  t.rxPktCount = rxPktCount_;
  return t;
 }

private:
 int sda_, scl_, intN_, vbusEn_, vbusAdc_;
 bool chipOk_ = false;
 uint8_t chipId_ = 0;
 bool vbusOn_ = false;
 bool autoSwapEnabled_ = true;
 bool ovpFault_ = false;
 bool uvpFault_ = false;
 bool gotSrcCap_ = false;
 bool sentSrcCap_ = false;
 bool isSourceRole_ = false;
 uint8_t ccPin_ = 0;
 uint8_t msgId_ = 0;
 uint8_t swapCount_ = 0;
 uint8_t sentSwapRetries_ = 0;
 uint8_t lastRxMsgType_ = 0;
 uint16_t rxPktCount_ = 0;
 uint16_t vbusMv_ = 0;
 uint16_t contractMv_ = 0;
 uint16_t contractMa_ = 0;
 uint32_t lastAdcMs_ = 0;
 uint32_t lastPollMs_ = 0;
 uint32_t lastDetectMs_ = 0;
 uint32_t stateEnterMs_ = 0;
 uint32_t nextSwapTryMs_ = 0;
 uint32_t uvpStartMs_ = 0;
 uint32_t detachStartMs_ = 0;
 uint32_t delayedPsRdyAtMs_ = 0;
 State state_ = State::NO_CHIP;

 void setVbus(bool on) {
  digitalWrite(vbusEn_, on ? HIGH : LOW);
  vbusOn_ = on;
  if (!on) {
   contractMv_ = 0;
   contractMa_ = 0;
  }
 }

 void enterFault() {
  setVbus(false);
  if (chipOk_) resetToSinkRd();
  state_ = State::FAULT;
 }

 bool writeReg(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(I2C_ADDR);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
 }

 bool readReg(uint8_t reg, uint8_t& val) {
  Wire.beginTransmission(I2C_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(I2C_ADDR, uint8_t(1)) != 1) return false;
  val = Wire.read();
  return true;
 }

 bool readFifo(uint8_t* dst, size_t n) {
  size_t got = 0;
  while (got < n) {
   size_t chunk = (n - got > 16) ? 16 : (n - got);
   Wire.beginTransmission(I2C_ADDR);
   Wire.write(REG_FIFOS);
   if (Wire.endTransmission(false) != 0) return false;
   if (Wire.requestFrom(I2C_ADDR, uint8_t(chunk)) != chunk) return false;
   for (size_t i = 0; i < chunk; ++i) {
    dst[got++] = Wire.read();
   }
  }
  return true;
 }

 void writeFifoBurst(const uint8_t* buf, size_t n) {
  Wire.beginTransmission(I2C_ADDR);
  Wire.write(REG_FIFOS);
  for (size_t i = 0; i < n; ++i) Wire.write(buf[i]);
  Wire.endTransmission();
 }

 void resetToSinkRd() {
  writeReg(REG_RESET, 0x01); // SW_RES
  delay(2);
  writeReg(REG_POWER, 0x0F); // Power up bandgap, receiver, measure, internal osc
  writeReg(REG_CONTROL2, 0x00); // Disable DRP toggle; pure Sink Rd
  writeReg(REG_CONTROL3, CTRL3_AUTO_RETRY | CTRL3_N_RETRIES_3);
  writeReg(REG_MASK, 0x00);
  writeReg(REG_MASKA, 0x00);
  writeReg(REG_MASKB, 0x00);
  writeReg(REG_CONTROL0, CTRL0_AUTO_PRE); // INT_MASK=0
  writeReg(REG_CONTROL1, CTRL1_RX_FLUSH);
  writeReg(REG_SWITCHES0, SW0_PDWN1 | SW0_PDWN2); // Rd on both CC lines
  writeReg(REG_SWITCHES1, SW1_SPECREV_20); // PD 2.0, Sink, UFP
  ccPin_ = 0;
  isSourceRole_ = false;
  msgId_ = 0;
  delayedPsRdyAtMs_ = 0;
 }

 uint8_t detectAttachedCc() {
  uint8_t st1 = 0, st2 = 0;
  writeReg(REG_SWITCHES0, SW0_PDWN1 | SW0_PDWN2 | SW0_MEAS_CC1);
  delayMicroseconds(500);
  readReg(REG_STATUS0, st1);
  uint8_t cc1 = st1 & ST0_BC_LVL_MASK;

  writeReg(REG_SWITCHES0, SW0_PDWN1 | SW0_PDWN2 | SW0_MEAS_CC2);
  delayMicroseconds(500);
  readReg(REG_STATUS0, st2);
  uint8_t cc2 = st2 & ST0_BC_LVL_MASK;

  if (cc1 > 0 && cc1 >= cc2) return 1;
  if (cc2 > 0) return 2;
  return 0;
 }

 void attachAsSink(uint8_t cc) {
  uint8_t meas = (cc == 1) ? SW0_MEAS_CC1 : SW0_MEAS_CC2;
  uint8_t txcc = (cc == 1) ? SW1_TXCC1 : SW1_TXCC2;
  writeReg(REG_SWITCHES0, SW0_PDWN1 | SW0_PDWN2 | meas);
  writeReg(REG_SWITCHES1, SW1_AUTO_CRC | SW1_SPECREV_20 | txcc); // POWER_ROLE=0 (Sink), DATA_ROLE=0 (UFP)
  writeReg(REG_CONTROL0, CTRL0_TX_FLUSH | CTRL0_AUTO_PRE);
  writeReg(REG_CONTROL1, CTRL1_RX_FLUSH);
  isSourceRole_ = false;
  msgId_ = 0;
 }

 void switchToSourceRp3A() {
  uint8_t pu   = (ccPin_ == 1) ? SW0_PU_EN1 : SW0_PU_EN2;
  uint8_t meas = (ccPin_ == 1) ? SW0_MEAS_CC1 : SW0_MEAS_CC2;
  uint8_t txcc = (ccPin_ == 1) ? SW1_TXCC1 : SW1_TXCC2;
  writeReg(REG_CONTROL0, CTRL0_HOST_CUR_3A | CTRL0_AUTO_PRE);
  writeReg(REG_MEASURE, MEAS_SRC_OPEN_THRESH); // ~2.1V detach threshold for Rp=3.0A
  writeReg(REG_SWITCHES0, pu | meas); // Rp 3.0A, Rd OFF
  writeReg(REG_SWITCHES1, SW1_POWER_ROLE | SW1_SPECREV_20 | SW1_AUTO_CRC | txcc); // Source + UFP!
  isSourceRole_ = true;
  detachStartMs_ = 0;
  msgId_ = 0;
 }

 void sendRawPdMsg(uint16_t hdr, const uint32_t* objs, uint8_t numObj) {
  uint8_t payloadLen = uint8_t(2 + numObj * 4);
  if (payloadLen > 30) return;
  uint8_t buf[40];
  size_t k = 0;
  buf[k++] = TOK_SOP1;
  buf[k++] = TOK_SOP1;
  buf[k++] = TOK_SOP1;
  buf[k++] = TOK_SOP2;
  buf[k++] = uint8_t(TOK_PACKSYM | payloadLen);
  buf[k++] = uint8_t(hdr & 0xFFU);
  buf[k++] = uint8_t((hdr >> 8) & 0xFFU);
  for (uint8_t i = 0; i < numObj; ++i) {
   uint32_t d = objs[i];
   buf[k++] = uint8_t(d & 0xFFU);
   buf[k++] = uint8_t((d >> 8) & 0xFFU);
   buf[k++] = uint8_t((d >> 16) & 0xFFU);
   buf[k++] = uint8_t((d >> 24) & 0xFFU);
  }
  buf[k++] = TOK_JAM_CRC;
  buf[k++] = TOK_EOP;
  buf[k++] = TOK_TXOFF;
  buf[k++] = TOK_TXON;
  writeFifoBurst(buf, k);
 }

 void sendCtrlMsg(uint8_t msgType, bool asSource) {
  uint16_t hdr = buildPdHeader(msgType, 0, msgId_, asSource, false); // Always UFP (isDfp=false)
  msgId_ = uint8_t((msgId_ + 1U) & 0x07U);
  sendRawPdMsg(hdr, nullptr, 0);
 }

 void sendDataMsg(uint8_t msgType, const uint32_t* objs, uint8_t numObj, bool asSource) {
  uint16_t hdr = buildPdHeader(msgType, numObj, msgId_, asSource, false); // Always UFP
  msgId_ = uint8_t((msgId_ + 1U) & 0x07U);
  sendRawPdMsg(hdr, objs, numObj);
 }

 void sendSourceCap5V3A() {
  uint32_t pdo = PDO_FIXED_5V_3A;
  sendDataMsg(PD_DATA_SRC_CAP, &pdo, 1, true);
 }

 void drainRxFifo(uint32_t now) {
  for (int iter = 0; iter < 8; ++iter) {
   uint8_t st1 = 0;
   if (!readReg(REG_STATUS1, st1) || (st1 & ST1_RX_EMPTY)) break;

   uint8_t tok = 0;
   if (!readFifo(&tok, 1)) break;
   if ((tok & RX_TOK_SOP_MASK) != RX_TOK_SOP) {
    // Non-SOP noise — flush to resync
    writeReg(REG_CONTROL1, CTRL1_RX_FLUSH);
    break;
   }

   uint8_t hdrBytes[2] = {};
   if (!readFifo(hdrBytes, 2)) break;
   uint16_t hdr = uint16_t(hdrBytes[0]) | (uint16_t(hdrBytes[1]) << 8);
   uint8_t msgType = uint8_t(hdr & 0x1FU);
   uint8_t numObj = uint8_t((hdr >> 12) & 0x07U);

   uint32_t objs[7] = {};
   size_t dataBytes = size_t(numObj) * 4U;
   uint8_t raw[32] = {};
   if (!readFifo(raw, dataBytes + 4U)) break; // +4 bytes hardware CRC32
   for (uint8_t i = 0; i < numObj; ++i) {
    objs[i] = uint32_t(raw[i * 4]) |
              (uint32_t(raw[i * 4 + 1]) << 8) |
              (uint32_t(raw[i * 4 + 2]) << 16) |
              (uint32_t(raw[i * 4 + 3]) << 24);
   }

   lastRxMsgType_ = msgType;
   ++rxPktCount_;
   if (numObj == 0 && msgType == PD_CTRL_GOODCRC) continue;
   handlePdMessage(msgType, numObj, objs, now);
  }
 }

 void handlePdMessage(uint8_t msgType, uint8_t numObj, const uint32_t* objs, uint32_t now) {
  if (numObj > 0) {
   if (msgType == PD_DATA_SRC_CAP && !isSourceRole_) {
    gotSrcCap_ = true;
    uint32_t rdo = RDO_SAFE_5V_500MA;
    sendDataMsg(PD_DATA_REQUEST, &rdo, 1, false);
    nextSwapTryMs_ = now + 350U;
   } else if (msgType == PD_DATA_REQUEST && isSourceRole_) {
    uint8_t objPos = uint8_t((objs[0] >> 28) & 0x07U);
    uint16_t reqMa = uint16_t((objs[0] & 0x3FFU) * 10U);
    if (objPos == 1 && reqMa <= 3000U) {
     sendCtrlMsg(PD_CTRL_ACCEPT, true);
     contractMv_ = 5000;
     contractMa_ = 3000;
     state_ = State::SRC_5V3A_ACTIVE;
     delayedPsRdyAtMs_ = now + 20U;
    } else {
     sendCtrlMsg(PD_CTRL_REJECT, true);
    }
   }
   return;
  }

  // Control messages
  switch (msgType) {
   case PD_CTRL_DR_SWAP:
    // MUST stay UFP (USB Device) so Quest 2 remains USB Host for CDC data!
    sendCtrlMsg(PD_CTRL_REJECT, isSourceRole_);
    break;

   case PD_CTRL_GET_SRC_CAP:
    if (isSourceRole_) sendSourceCap5V3A();
    break;

   case PD_CTRL_GET_SINK_CAP: {
    uint32_t sinkPdo = PDO_SINK_5V_500MA;
    sendDataMsg(PD_DATA_SINK_CAP, &sinkPdo, 1, isSourceRole_);
    break;
   }

   case PD_CTRL_ACCEPT:
    if (state_ == State::PR_SWAP_SENT) {
     state_ = State::PR_SWAP_WAIT_PSRDY;
     stateEnterMs_ = now;
    }
    break;

   case PD_CTRL_REJECT:
    if (state_ == State::PR_SWAP_SENT) {
     state_ = State::ATTACHED_SNK;
     nextSwapTryMs_ = now + 5000U;
    }
    break;

   case PD_CTRL_WAIT:
    if (state_ == State::PR_SWAP_SENT) {
     state_ = State::ATTACHED_SNK;
     nextSwapTryMs_ = now + 500U;
    }
    break;

   case PD_CTRL_PS_RDY:
    if (state_ == State::PR_SWAP_WAIT_PSRDY) {
     // Quest 2 has turned off its VBUS source -> safe to swap Rp=3A and enable Q1/Q2!
     switchToSourceRp3A();
     setVbus(true);
     delay(25);
     vbusMv_ = uint16_t(analogReadMilliVolts(vbusAdc_) * 2U);
     if (vbusMv_ < 4200U || vbusMv_ > 5700U) {
      uvpFault_ = (vbusMv_ < 4200U);
      ovpFault_ = (vbusMv_ > 5700U);
      enterFault();
      return;
     }
     sendCtrlMsg(PD_CTRL_PS_RDY, true);
     ++swapCount_;
     sentSrcCap_ = false;
     state_ = State::SRC_WAIT_REQUEST;
     stateEnterMs_ = now;
    }
    break;

   case PD_CTRL_SOFT_RESET:
    msgId_ = 0;
    sendCtrlMsg(PD_CTRL_ACCEPT, isSourceRole_);
    break;

   default:
    break;
  }
 }
};

} // namespace fusb302
