// SPDX-License-Identifier: GPL-3.0-or-later
// Zephyr SPI Master sink for SlimeVR-Tracker-nRF-Receiver -> ESP32-S3 PD Hub v0.4
// Wire format matches firmware/common/slime_spi_protocol.hpp byte-for-byte.
// Audit fixes (B4, B5, W6, W12):
//   - pdhub_spi_sink_push() is ISR-safe (K_MSGQ + K_NO_WAIT -> system workqueue)
//   - Idle 250 ms heartbeat (count=0) ensures CYQ2 pairing cmd always arrives
//   - Echoes last_cmd_seq in ack_cmd_seq to prevent stale command replay
//   - Validates gpio_is_ready_dt(&cs_gpio) before enabling SPI
#include "slime_spi_sink.h"

#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/sys/atomic.h>

#define CSL1_MAGIC     0x314C5343U
#define CSC1_MAGIC     0x31435343U
#define FRAME_BYTES    128
#define MAX_SAMPLES    4
#define BATCH_FLUSH_MS 3
#define HEARTBEAT_MS   250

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
	uint8_t  ack_cmd_seq;
	uint8_t  reserved;
	uint16_t fletcher16;
};

BUILD_ASSERT(sizeof(struct tracker_sample_wire) == 28, "sample size mismatch");
BUILD_ASSERT(sizeof(struct spi_frame_wire) == FRAME_BYTES, "frame size mismatch");

static const struct device *spi_dev = DEVICE_DT_GET(DT_ALIAS(pdhub_spi));
static const struct gpio_dt_spec cs_gpio = GPIO_DT_SPEC_GET(DT_ALIAS(pdhub_spi), cs_gpios);
static struct spi_config spi_cfg;

/* ISR-safe lock-free sample queue (holds up to 32 samples before dropping oldest-new) */
K_MSGQ_DEFINE(sample_q, sizeof(struct tracker_sample_wire), 32, 4);

static uint8_t tx_buf[FRAME_BYTES] __aligned(4);
static uint8_t rx_buf[FRAME_BYTES] __aligned(4);
static struct tracker_sample_wire batch[MAX_SAMPLES];
static uint32_t frame_seq;
static atomic_t state_bits; /* bit0=pairing, bit1=esb_ready, bits[15:8]=paired_count */
static uint8_t last_cmd_seq;
static atomic_t pending_cmd; /* bit31=valid, bits[15:8]=arg, bits[7:0]=cmd_id */
static struct k_work_delayable flush_work;
static struct k_work_delayable hb_work;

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

/* Thread context only (called exclusively from system workqueue) */
static void transfer_thread(uint8_t count)
{
	atomic_val_t st = atomic_get(&state_bits);
	struct spi_frame_wire *f = (struct spi_frame_wire *)tx_buf;
	memset(f, 0, sizeof(*f));
	f->magic = CSL1_MAGIC;
	f->version = 1;
	f->count = count;
	f->flags = (uint8_t)(st & 0x03U);
	f->paired_count = (uint8_t)((st >> 8) & 0xFFU);
	f->seq = frame_seq++;
	for (uint8_t i = 0; i < count; i++) {
		f->samples[i] = batch[i];
	}
	f->ack_cmd_seq = last_cmd_seq;
	f->reserved = 0;
	f->fletcher16 = fletcher16_calc(tx_buf, FRAME_BYTES - 2);

	const struct spi_buf txb = { .buf = tx_buf, .len = FRAME_BYTES };
	const struct spi_buf rxb = { .buf = rx_buf, .len = FRAME_BYTES };
	const struct spi_buf_set txs = { .buffers = &txb, .count = 1 };
	const struct spi_buf_set rxs = { .buffers = &rxb, .count = 1 };

	if (spi_transceive(spi_dev, &spi_cfg, &txs, &rxs) == 0) {
		uint32_t m = (uint32_t)rx_buf[0] | ((uint32_t)rx_buf[1] << 8) |
			     ((uint32_t)rx_buf[2] << 16) | ((uint32_t)rx_buf[3] << 24);
		uint8_t seq = rx_buf[4];
		uint8_t chk = (uint8_t)(seq ^ rx_buf[5] ^ rx_buf[6] ^ 0xA5U);
		if (m == CSC1_MAGIC && seq != 0 && chk == rx_buf[7] && seq != last_cmd_seq) {
			last_cmd_seq = seq;
			atomic_set(&pending_cmd,
				   (atomic_val_t)(0x80000000U | ((uint32_t)rx_buf[6] << 8) | rx_buf[5]));
		}
	}
}

static void flush_work_handler(struct k_work *work)
{
	ARG_UNUSED(work);
	uint8_t count = 0;
	while (count < MAX_SAMPLES && k_msgq_get(&sample_q, &batch[count], K_NO_WAIT) == 0) {
		count++;
	}
	if (count > 0) {
		transfer_thread(count);
	}
	if (k_msgq_num_used_get(&sample_q) > 0) {
		k_work_reschedule(&flush_work, K_NO_WAIT);
	}
}

static void hb_work_handler(struct k_work *work)
{
	ARG_UNUSED(work);
	if (k_msgq_num_used_get(&sample_q) == 0) {
		transfer_thread(0); /* Idle heartbeat polls CSC1 pairing commands from S3 */
	}
	k_work_reschedule(&hb_work, K_MSEC(HEARTBEAT_MS));
}

int pdhub_spi_sink_init(void)
{
	if (!device_is_ready(spi_dev) || !gpio_is_ready_dt(&cs_gpio)) {
		return -ENODEV;
	}
	spi_cfg.frequency = 4000000U;
	spi_cfg.operation = SPI_WORD_SET(8) | SPI_OP_MODE_MASTER | SPI_TRANSFER_MSB;
	spi_cfg.slave = 0;
	spi_cfg.cs.gpio = cs_gpio;
	spi_cfg.cs.delay = 12;

	k_work_init_delayable(&flush_work, flush_work_handler);
	k_work_init_delayable(&hb_work, hb_work_handler);
	k_work_reschedule(&hb_work, K_MSEC(HEARTBEAT_MS));
	return 0;
}

void pdhub_spi_sink_set_state(bool esb_ready, bool pairing_active, uint8_t paired_count)
{
	atomic_val_t v = (pairing_active ? 1U : 0U) |
			 (esb_ready ? 2U : 0U) |
			 ((uint32_t)paired_count << 8);
	atomic_set(&state_bits, v);
}

/* ISR-safe: safe to call directly from ESB RX callback (RADIO_IRQn) */
void pdhub_spi_sink_push(uint8_t tracker_id, uint8_t sensor_id, uint8_t imu_type,
			 float qx, float qy, float qz, float qw,
			 float ax, float ay, float az,
			 uint16_t batt_mv, uint8_t batt_pct, int8_t rssi,
			 uint8_t pkt_seq, uint8_t accuracy,
			 bool has_accel, bool has_batt, bool charging)
{
	struct tracker_sample_wire s;
	s.tracker_id = tracker_id;
	s.sensor_id = sensor_id;
	s.flags = (1U << 0) | /* HAS_ROT */
		  (has_accel ? (1U << 1) : 0U) |
		  (has_batt ? (1U << 2) : 0U) |
		  (1U << 3) | /* HAS_RSSI */
		  (charging ? (1U << 4) : 0U) |
		  (1U << 5);  /* ONLINE */
	s.imu_type = imu_type;
	s.qx = clamp_q15(qx);
	s.qy = clamp_q15(qy);
	s.qz = clamp_q15(qz);
	s.qw = clamp_q15(qw);
	s.ax = clamp_accel(ax);
	s.ay = clamp_accel(ay);
	s.az = clamp_accel(az);
	s.batt_mv = batt_mv;
	s.batt_pct = batt_pct;
	s.rssi = rssi;
	s.pkt_seq = pkt_seq;
	s.accuracy = accuracy;
	s.ts_us = k_cyc_to_us_floor32(k_cycle_get_32());

	(void)k_msgq_put(&sample_q, &s, K_NO_WAIT);
	if (k_msgq_num_used_get(&sample_q) >= MAX_SAMPLES) {
		k_work_reschedule(&flush_work, K_NO_WAIT);
	} else {
		k_work_schedule(&flush_work, K_MSEC(BATCH_FLUSH_MS));
	}
}

void pdhub_spi_sink_flush_if_due(void)
{
	if (k_msgq_num_used_get(&sample_q) > 0) {
		k_work_reschedule(&flush_work, K_NO_WAIT);
	}
}

bool pdhub_spi_sink_pop_cmd(uint8_t *cmd_id, uint8_t *arg)
{
	atomic_val_t v = atomic_set(&pending_cmd, 0);
	if ((v & 0x80000000U) == 0) {
		return false;
	}
	if (cmd_id) *cmd_id = (uint8_t)(v & 0xFFU);
	if (arg) *arg = (uint8_t)((v >> 8) & 0xFFU);
	return true;
}
