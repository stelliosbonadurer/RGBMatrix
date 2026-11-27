// Pure card formatting rules for the FPS-period telemetry page.
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  historyPresentation,
  periodModel,
} from '../../matrix_controller/static/js/telemetry_model.js';

const period = {
  observed_started_at: '2026-11-27T12:00:00.000Z',
  observed_ended_at: '2026-11-27T12:01:01.000Z',
  observed_duration_seconds: 61,
  short: true,
  configuration: {
    output_backend: 'pillow-bulk',
    audio_source: 'usb-mic',
    visible_layer_count: 1,
    distinct_projection_count: 2,
    matrix_settings: {
      led_rows: 64,
      led_cols: 64,
      led_chain: 1,
      led_parallel: 1,
      led_pwm_bits: 11,
      led_pwm_lsb_nanoseconds: 130,
      led_slowdown_gpio: 2,
      led_brightness: 75,
      led_scan_mode: 1,
    },
    source_commit: '0123456789abcdef0123456789abcdef01234567',
  },
  metrics: {
    measured_seconds: 55.5,
    mean_swap_fps: 92.34,
    mean_unique_content_fps: 43.21,
    mean_published_content_fps: 44,
    rolling_swap_fps_min: 88,
    rolling_swap_fps_max: 95.55,
    slowest_frame_ms: 17.89,
  },
};

test('a card model displays every curated field', () => {
  assert.deepEqual(periodModel(period), {
    startedAt: '2026-11-27T12:00:00.000Z',
    endedAt: '2026-11-27T12:01:01.000Z',
    duration: '61.0 s',
    short: true,
    configuration: 'pillow-bulk · usb-mic · 1 visible layer · 2 projections',
    primaryMetrics: [
      ['Swap FPS', '92.3'],
      ['Fresh FPS', '43.2'],
      ['Analysis FPS', '44.0'],
      ['Slowest frame', '17.9 ms'],
    ],
    measurement: 'Measured 55.5 s · rolling swap 88.0–95.5 fps',
    matrix: '64×64 · chain 1 · parallel 1 · PWM 11-bit · LSB 130 ns · slowdown 2 · brightness 75% · scan 1',
    sourceCommit: '0123456789abcdef0123456789abcdef01234567',
    shortCommit: '01234567',
  });
});

test('missing measurements remain visibly unavailable', () => {
  const view = periodModel({
    observed_started_at: 'start',
    observed_ended_at: 'end',
    observed_duration_seconds: 0,
    short: false,
    configuration: {matrix_settings: {}},
    metrics: {},
  });
  assert.equal(view.duration, '0.0 s');
  assert.equal(view.short, false);
  assert.equal(view.configuration, 'unknown backend · unknown audio · — visible layers · — projections');
  assert.deepEqual(view.primaryMetrics.map(item => item[1]), ['—', '—', '—', '—']);
  assert.match(view.matrix, /^—×—/);
  assert.equal(view.shortCommit, 'unknown');
});

test('a successful empty refresh restores normal empty-state copy', () => {
  assert.deepEqual(historyPresentation(0), {
    empty: 'No completed frame-rate periods yet.',
    status: 'No completed periods to show.',
  });
  assert.equal(historyPresentation(1).status, 'Showing the newest completed period.');
  assert.equal(historyPresentation(50).status, 'Showing 50 newest completed periods.');
});
