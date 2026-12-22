// SPDX-License-Identifier: GPL-3.0-or-later
// Zephyr SPI Master sink for SlimeVR-Tracker-nRF-Receiver -> ESP32-S3 PD Hub v0.4
// Wire format matches firmware/common/slime_spi_protocol.hpp byte-for-byte.
#include "slime_spi_sink.h"

#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/gpio.h>

#define CSL1_MAGIC 0x314C5343U
#define CSC1_MAGIC 0x31435343U
#define FRAME_BYTES 128
#define MAX_SAMPLES 4
#define BATCH_FLUSH_US 3000U

struct __packed tracker_sample_wire {
	uint8_t  tracker_id;
	uint8_t  sensor_id;
	uint8_t  flags;
	uint8_t  imu_type;
	int16_t  qx, qy, qz, qw;
	int16_t  ax, ay, az;
	uint16_t batt_mv;
	uint8_t  batt_pct;
	int8_t   rssi;
	uint8_t  pkt_seq;
	uint8_t  accuracy;
	uint32_t ts_us;
};

struct __packed spi_frame_wire {
	uint32_t magic;
	uint8_t  version;
	uint8_t  count;
	uint8_t  flags;
	uint8_t  paired_count;
	uint32_t seq;
	struct tracker_sample_wire samples[MAX_SAMPLES];
	uint16_t reserved;
	uint16_t fletcher16;
};

BUILD_ASSERT(sizeof(struct tracker_sample_wire) == 28, "sample size mismatch");
BUILD_ASSERT(sizeof(struct spi_frame_wire) == FRAME_BYTES, "frame size mismatch");

static const struct device *spi_dev = DEVICE_DT_GET(DT_ALIAS(pdhub_spi));
static const struct gpio_dt_spec cs_gpio = GPIO_DT_SPEC_GET(DT_ALIAS(pdhub_spi), cs_gpios);
static struct spi_config spi_cfg;

static uint8_t tx_buf[FRAME_BYTES] __aligned(4);
static uint8_t rx_buf[FRAME_BYTES] __aligned(4);
static struct tracker_sample_wire batch[MAX_SAMPLES];
static uint8_t batch_count;
static uint32_t first_sample_us;
static uint32_t frame_seq;
static bool esb_ready_flag;
static bool pairing_flag;
static uint8_t paired_cnt;
static uint8_t last_cmd_seq;
static bool cmd_pending;
static uint8_t cmd_pending_id;
static uint8_t cmd_pending_arg;
static K_MUTEX_DEFINE(sink_lock);

static uint16_t fletcher16_calc(const uint8_t *data, size_t len)
{
	uint32_t s1 = 0x55U, s2 = 0xAAU;
	for (size_t i = 0; i < len; i++) {
		s1 = (s1 + data[i]) % 255U;
		s2 = (s2 + s1) % 255U;
	}
	return (uint16_t)((s2 << 8) | s1);
}

static int16_t clamp_q15(float v)
{
	if (v > 1.0f) v = 1.0f;
	if (v < -1.0f) v = -1.0f;
	return (int16_t)(v * 32767.0f);
}

static int16_t clamp_accel(float v)
{
	float s = v * 100.0f;
	if (s > 32767.0f) s = 32767.0f;
	if (s < -32767.0f) s = -32767.0f;
	return (int16_t)s;
}

static void transfer_locked(uint8_t count)
{
	struct spi_frame_wire *f = (struct spi_frame_wire *)tx_buf;
	memset(f, 0, sizeof(*f));
	f->magic = CSL1_MAGIC;
	f->version = 1;
	f->count = count;
	f->flags = (pairing_flag ? 1U : 0U) | (esb_ready_flag ? 2U : 0U);
	f->paired_count = paired_cnt;
	f->seq = frame_seq++;
	for (uint8_t i = 0; i < count; i++) {
		f->samples[i] = batch[i];
	}
	f->fletcher16 = fletcher16_calc(tx_buf, FRAME_BYTES - 2);

	const struct spi_buf txb = { .buf = tx_buf, .len = FRAME_BYTES };
	const struct spi_buf rxb = { .buf = rx_buf, .len = FRAME_BYTES };
	const struct spi_buf_set txs = { .buffers = &txb, .count = 1 };
	const struct spi_buf_set rxs = { .buffers = &rxb, .count = 1 };

	if (spi_transceive(spi_dev, &spi_cfg, &txs, &rxs) == 0) {
		uint32_t m = (uint32_t)rx_buf[0] | ((uint32_t)rx_buf[1] << 8) |
			     ((uint32_t)rx_buf[2] << 16) | ((uint32_t)rx_buf[3] << 24);
		uint8_t chk = (uint8_t)(rx_buf[4] ^ rx_buf[5] ^ rx_buf[6] ^ 0xA5U);
		if (m == CSC1_MAGIC && chk == rx_buf[7] && rx_buf[4] != last_cmd_seq) {
			last_cmd_seq = rx_buf[4];
			cmd_pending_id = rx_buf[5];
			cmd_pending_arg = rx_buf[6];
			cmd_pending = true;
		}
	}
}

int pdhub_spi_sink_init(void)
{
	if (!device_is_ready(spi_dev)) {
		return -ENODEV;
	}
	spi_cfg.frequency = 4000000U;
	spi_cfg.operation = SPI_WORD_SET(8) | SPI_OP_MODE_MASTER | SPI_TRANSFER_MSB;
	spi_cfg.slave = 0;
	spi_cfg.cs.gpio = cs_gpio;
	spi_cfg.cs.delay = 2;
	return 0;
}

void pdhub_spi_sink_set_state(bool esb_ready, bool pairing_active, uint8_t paired_count)
{
	k_mutex_lock(&sink_lock, K_FOREVER);
	esb_ready_flag = esb_ready;
	pairing_flag = pairing_active;
	paired_cnt = paired_count;
	k_mutex_unlock(&sink_lock);
}

void pdhub_spi_sink_push(uint8_t tracker_id, uint8_t sensor_id, uint8_t imu_type,
			 float qx, float qy, float qz, float qw,
			 float ax, float ay, float az,
			 uint16_t batt_mv, uint8_t batt_pct, int8_t rssi,
			 uint8_t pkt_seq, uint8_t accuracy,
			 bool has_accel, bool has_batt, bool charging)
{
	k_mutex_lock(&sink_lock, K_FOREVER);
	uint32_t now_us = k_cyc_to_us_floor32(k_cycle_get_32());
	if (batch_count == 0) {
		first_sample_us = now_us;
	}
	struct tracker_sample_wire *s = &batch[batch_count++];
	s->tracker_id = tracker_id;
	s->sensor_id = sensor_id;
	s->flags = (1U << 0) | /* HAS_ROT */
		   (has_accel ? (1U << 1) : 0U) |
		   (has_batt ? (1U << 2) : 0U) |
		   (1U << 3) | /* HAS_RSSI */
		   (charging ? (1U << 4) : 0U) |
		   (1U << 5);  /* ONLINE */
	s->imu_type = imu_type;
	s->qx = clamp_q15(qx);
	s->qy = clamp_q15(qy);
	s->qz = clamp_q15(qz);
	s->qw = clamp_q15(qw);
	s->ax = clamp_accel(ax);
	s->ay = clamp_accel(ay);
	s->az = clamp_accel(az);
	s->batt_mv = batt_mv;
	s->batt_pct = batt_pct;
	s->rssi = rssi;
	s->pkt_seq = pkt_seq;
	s->accuracy = accuracy;
	s->ts_us = now_us;

	if (batch_count >= MAX_SAMPLES) {
		uint8_t n = batch_count;
		batch_count = 0;
		transfer_locked(n);
	}
	k_mutex_unlock(&sink_lock);
}

void pdhub_spi_sink_flush_if_due(void)
{
	k_mutex_lock(&sink_lock, K_FOREVER);
	if (batch_count > 0) {
		uint32_t now_us = k_cyc_to_us_floor32(k_cycle_get_32());
		if ((now_us - first_sample_us) >= BATCH_FLUSH_US) {
			uint8_t n = batch_count;
			batch_count = 0;
			transfer_locked(n);
		}
	}
	k_mutex_unlock(&sink_lock);
}

bool pdhub_spi_sink_pop_cmd(uint8_t *cmd_id, uint8_t *arg)
{
	bool ok = false;
	k_mutex_lock(&sink_lock, K_FOREVER);
	if (cmd_pending) {
		*cmd_id = cmd_pending_id;
		*arg = cmd_pending_arg;
		cmd_pending = false;
		ok = true;
	}
	k_mutex_unlock(&sink_lock);
	return ok;
}
