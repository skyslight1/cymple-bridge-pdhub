// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdbool.h>
#include <stdint.h>

// Drop-in Zephyr C sink for upstream SlimeVR-Tracker-nRF-Receiver.
// Outputs the exact same 128-byte CSL1/CSC1 SPI frame expected by dongle_s3.ino.
//
// Call flow:
//   1. pdhub_spi_sink_init() once at boot.
//   2. From ESB RX handler, call pdhub_spi_sink_push(...) for each decoded tracker sample.
//   3. Call pdhub_spi_sink_flush_if_due() from a 1 kHz / 2 ms work item.
//   4. Poll pdhub_spi_sink_pop_cmd() to handle remote pairing commands from Quest/PC via S3.

int  pdhub_spi_sink_init(void);
void pdhub_spi_sink_set_state(bool esb_ready, bool pairing_active, uint8_t paired_count);
void pdhub_spi_sink_push(uint8_t tracker_id,
                         uint8_t sensor_id,
                         uint8_t imu_type,
                         float qx, float qy, float qz, float qw,
                         float ax, float ay, float az,
                         uint16_t batt_mv,
                         uint8_t batt_pct,
                         int8_t rssi,
                         uint8_t pkt_seq,
                         uint8_t accuracy,
                         bool has_accel,
                         bool has_batt,
                         bool charging);
void pdhub_spi_sink_flush_if_due(void);
bool pdhub_spi_sink_pop_cmd(uint8_t *cmd_id, uint8_t *arg);
