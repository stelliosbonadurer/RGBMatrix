// Pure display rules for the telemetry history cards (fft-live-fps M5 D-028).

const finite = value => typeof value === 'number' && Number.isFinite(value);
const shown = (value, suffix = '') => finite(value) ? `${value.toFixed(1)}${suffix}` : '—';
const setting = value => value === null || value === undefined ? '—' : String(value);

export function periodModel(period) {
  const configuration = period?.configuration || {};
  const metrics = period?.metrics || {};
  const matrix = configuration.matrix_settings || {};
  const layers = configuration.visible_layer_count;
  const projections = configuration.distinct_projection_count;
  const sourceCommit = configuration.source_commit || null;
  return {
    startedAt: period?.observed_started_at || '',
    endedAt: period?.observed_ended_at || '',
    duration: shown(period?.observed_duration_seconds, ' s'),
    short: period?.short === true,
    configuration: [
      configuration.output_backend || 'unknown backend',
      configuration.audio_source || 'unknown audio',
      `${setting(layers)} visible ${layers === 1 ? 'layer' : 'layers'}`,
      `${setting(projections)} ${projections === 1 ? 'projection' : 'projections'}`,
    ].join(' · '),
    primaryMetrics: [
      ['Swap FPS', shown(metrics.mean_swap_fps)],
      ['Fresh FPS', shown(metrics.mean_unique_content_fps)],
      ['Analysis FPS', shown(metrics.mean_published_content_fps)],
      ['Slowest frame', shown(metrics.slowest_frame_ms, ' ms')],
    ],
    measurement: `Measured ${shown(metrics.measured_seconds, ' s')} · rolling swap ${shown(metrics.rolling_swap_fps_min)}–${shown(metrics.rolling_swap_fps_max)} fps`,
    matrix: [
      `${setting(matrix.led_rows)}×${setting(matrix.led_cols)}`,
      `chain ${setting(matrix.led_chain)}`,
      `parallel ${setting(matrix.led_parallel)}`,
      `PWM ${setting(matrix.led_pwm_bits)}-bit`,
      `LSB ${setting(matrix.led_pwm_lsb_nanoseconds)} ns`,
      `slowdown ${setting(matrix.led_slowdown_gpio)}`,
      `brightness ${setting(matrix.led_brightness)}%`,
      `scan ${setting(matrix.led_scan_mode)}`,
    ].join(' · '),
    sourceCommit,
    shortCommit: sourceCommit ? sourceCommit.slice(0, 8) : 'unknown',
  };
}

export function historyPresentation(periodCount) {
  if (periodCount === 0) {
    return {
      empty: 'No completed frame-rate periods yet.',
      status: 'No completed periods to show.',
    };
  }
  return {
    empty: 'No completed frame-rate periods yet.',
    status: periodCount === 1
      ? 'Showing the newest completed period.'
      : `Showing ${periodCount} newest completed periods.`,
  };
}
