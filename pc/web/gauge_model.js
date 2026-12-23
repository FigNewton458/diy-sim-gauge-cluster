/*
 * Browser port of docs/gauge_model.md (needles, LED ring, OLED gear flash).
 *
 * Reference: pc/gauge_model.py. pc/web/selftest.html replays tests/vectors/*.json
 * against this file. If the behavior changes, change the spec, the Python
 * reference, and the vectors first, then this file and the firmware.
 *
 * No build step and no modules: load it with a plain <script> and use
 * window.GaugeModel. Every function takes the full config object (the shape of
 * config/gauge.json, or a vector file's "config" snapshot).
 */
(function (root) {
  "use strict";

  var GREEN = [0, 255, 0];
  var YELLOW = [255, 160, 0];
  var RED = [255, 0, 0];
  var BLUE = [0, 0, 255];
  var ZONE_COLORS = { green: GREEN, yellow: YELLOW, red: RED };

  function num(x) { return Number(x); }
  function int(x) { return Math.trunc(Number(x)); }

  /** Half-scale RPM and redline only when raw max_rpm exceeds tach_scaling.threshold_rpm. */
  function displayTachValues(rpm, maxRpm, cfg) {
    var scaling = cfg.tach_scaling;
    var factor = num(maxRpm) > num(scaling.threshold_rpm) ? num(scaling.high_rpm_factor) : 1;
    return [num(rpm) * factor, num(maxRpm) * factor];
  }

  /** Spec 3g: the LED ring's reference rpm. 0 or missing means "not sent": fallback_frac * max_rpm. */
  function shiftRpmOrFallback(shiftRpm, maxRpm, cfg) {
    return num(shiftRpm) > 0 ? num(shiftRpm) : num(cfg.shift_light.fallback_frac) * num(maxRpm);
  }

  /* ---------------------------------------------------------------- 1. value -> angle */

  /** Degrees from the zero stop, clockwise. `gauge` = cfg.speedo or cfg.tach. */
  function valueToAngle(value, gauge) {
    var min = num(gauge.min_value), max = num(gauge.max_value);
    var frac = (value - min) / (max - min);
    frac = Math.min(1, Math.max(0, frac));
    return frac * num(gauge.sweep_deg);
  }

  /** Spec 1b: degrees to subtract when value > max_value; 0 without a cfg.peg_wiggle block. */
  function pegWiggleDeg(value, gauge, t, cfg) {
    var w = cfg.peg_wiggle;
    if (!w || !(value > num(gauge.max_value))) return 0;
    return num(w.amplitude_deg) * 0.5 * (1 - Math.cos(2 * Math.PI * num(w.hz) * t));
  }

  /** valueToAngle plus the peg wiggle: what the needle filter is fed. t in seconds. */
  function needleTarget(value, gauge, t, cfg) {
    return valueToAngle(value, gauge) - pegWiggleDeg(value, gauge, t, cfg);
  }

  /* ---------------------------------------------------------------- 2. needle motion */

  /** min(max_slew_deg_per_s, max_step_rate_hz * total_travel_deg / total_steps), deg/s. */
  function maxRateDegPerS(cfg) {
    var n = cfg.needle, m = cfg.motor;
    return Math.min(num(n.max_slew_deg_per_s),
                    num(n.max_step_rate_hz) * num(m.total_travel_deg) / num(m.total_steps));
  }

  /** One needle. `angle` starts at 0 (the zero stop). */
  function Needle(cfg, angle) {
    this.tau = num(cfg.needle.lag_tau_s);
    this.maxRate = maxRateDegPerS(cfg);
    this.angle = angle === undefined ? 0 : num(angle);
  }
  Needle.prototype.step = function (target, dt) {
    var alpha = this.tau <= 0 ? 1 : 1 - Math.exp(-dt / this.tau);
    var desired = this.angle + (target - this.angle) * alpha;
    var maxMove = this.maxRate * dt;
    var delta = Math.min(maxMove, Math.max(-maxMove, desired - this.angle));
    this.angle = this.angle + delta;
    return this.angle;
  };
  Needle.prototype.reset = function () { this.angle = 0; };

  /* ---------------------------------------------------------------- 3. LED ring */

  /** RPM at the centre of arc LED i's slice (same evaluation order as the spec). */
  function ledCenterRpm(i, cfg) {
    var tmin = num(cfg.tach.min_value), tmax = num(cfg.tach.max_value);
    return tmin + (i + 0.5) / int(cfg.led_ring.arc_led_count) * (tmax - tmin);
  }

  /** Spec 3a: first red arc LED (first center >= red_start), never past the last LED. */
  function redFirstLed(maxRpm, cfg) {
    var red = maxRpm + num(cfg.redline.zone_start_offset_rpm), n = int(cfg.led_ring.arc_led_count);
    for (var i = 0; i < n; i++) if (ledCenterRpm(i, cfg) >= red) return i;
    return n - 1;
  }

  /** "green" | "yellow" | "red" for each arc LED i = 0 .. arc_led_count-1. */
  function zones(maxRpm, cfg) {
    var rf = redFirstLed(maxRpm, cfg), yellows = int(cfg.led_ring.yellow_led_count), out = [];
    for (var i = 0; i < int(cfg.led_ring.arc_led_count); i++) {
      out.push(i >= rf ? "red" : i >= rf - yellows ? "yellow" : "green");
    }
    return out;
  }

  /** Spec 3b integer scaling: (channel * b + 127) // 255. All operands are non-negative ints. */
  function scale(color, b) {
    return color.map(function (c) { return Math.floor((c * b + 127) / 255); });
  }

  /** Spec 3c: on during the first half of each flash period. */
  function flashOn(t, cfg) {
    var n = Math.floor(t * num(cfg.redline.shift_flash_hz) * 2);
    return ((n % 2) + 2) % 2 === 0;
  }

  /** Physical LED index for ring position i from arc LED 0. 0..arc-1 = tach arc; the rest = shift LEDs. */
  function physicalIndex(i, cfg) {
    var count = int(cfg.led_ring.count);
    return (((int(cfg.led_ring.first_led_index) + i) % count) + count) % count;
  }

  /** Spec 3c: shift hint when the PC didn't send one: up from shift_flash_pct * maxRpm, never down. */
  function fallbackHint(rpm, maxRpm, cfg) {
    return maxRpm > 0 && rpm >= num(cfg.redline.shift_flash_pct) * maxRpm ? 1 : 0;
  }

  /** Full ring: `count` [r, g, b] arrays (0-255 ints), indexed by physical LED position.
   *  hint: 1 = upshift (shift LEDs flash red), -1 = downshift (blue), 0/undefined = off. */
  function ledFrame(rpm, maxRpm, signal, t, cfg, hint) {
    var L = cfg.led_ring, count = int(L.count), arc = int(L.arc_led_count);
    var lit = int(L.lit_brightness), base = int(L.base_brightness);
    var frame = [], i;
    for (i = 0; i < count; i++) frame.push([0, 0, 0]);
    if (!signal || maxRpm <= 0) return frame;                         // 3d

    var z = zones(maxRpm, cfg);                                       // 3a / 3b
    for (i = 0; i < arc; i++) {
      var b = rpm >= ledCenterRpm(i, cfg) ? lit : base;
      frame[physicalIndex(i, cfg)] = scale(ZONE_COLORS[z[i]], b);
    }
    if (hint && flashOn(t, cfg)) {                                    // 3c: shift LEDs only
      var color = scale(hint > 0 ? RED : BLUE, lit);
      for (i = arc; i < count; i++) frame[physicalIndex(i, cfg)] = color;
    }
    return frame;
  }

  /** Spec 3i: the boot self-test at tMs into a boot of durationMs. Integer math (values stay far
   *  below 2^53). Arc: green, yellow, red fills, clockwise. Shift LEDs: blue fill counterclockwise,
   *  one flash, red fill clockwise, one flash. Holds the last frame from durationMs on. */
  function bootLedFrame(tMs, durationMs, cfg) {
    var L = cfg.led_ring, count = int(L.count), a = int(L.arc_led_count), s = count - a;
    var lit = int(L.lit_brightness), d = int(durationMs), frame = [], i, m, n;
    for (i = 0; i < count; i++) frame.push([0, 0, 0]);
    if (d <= 0) return frame;
    var t = Math.min(Math.max(int(tMs), 0), d - 1);

    var colors = [GREEN, YELLOW, RED];
    var pass = Math.floor(t * 3 / d);
    n = Math.min(a, Math.floor((t * 3 - pass * d) * a / d) + 1);
    for (i = 0; i < a; i++) {
      var c = i < n ? colors[pass] : pass > 0 ? colors[pass - 1] : null;
      if (c) frame[physicalIndex(i, cfg)] = scale(c, lit);
    }
    if (s <= 0) return frame;
    var seg = Math.floor(t * 16 / d);
    if (seg < 6) {                                                    // blue fill, counterclockwise
      n = Math.min(s, Math.floor(t * 16 * s / (6 * d)) + 1);
      for (m = 0; m < n; m++) frame[physicalIndex(a + s - 1 - m, cfg)] = scale(BLUE, lit);
    } else if (seg === 7 || seg === 15) {                             // the one flash (6, 14 = off half)
      var fc = scale(seg === 7 ? BLUE : RED, lit);
      for (i = a; i < a + s; i++) frame[physicalIndex(i, cfg)] = fc;
    } else if (seg >= 8 && seg < 14) {                                // red fill, clockwise
      n = Math.min(s, Math.floor((t * 16 - 8 * d) * s / (6 * d)) + 1);
      for (m = 0; m < n; m++) frame[physicalIndex(a + m, cfg)] = scale(RED, lit);
    }
    return frame;
  }

  /* ---------------------------------------------------------------- 5. OLED gear flash */

  /**
   * OLED gear-box invert (spec section 5). `cfg.oled` holds upshift_flash_ms,
   * downshift_flash_ms, shift_neutral_min_mph, shift_neutral_max_ms.
   * active() is the OR of the timed flash (forward -> different forward change) and the
   * shift-N invert (an N run that began from a forward gear, while speed >= min mph,
   * latched off once below, capped at max ms). update(gear, speedMph, tMs) on each
   * frame, active(tMs) when drawing, reset() on no signal. Ends exclusive.
   */
  function GearFlash(cfg) {
    this.upMs = num(cfg.oled.upshift_flash_ms);
    this.downMs = num(cfg.oled.downshift_flash_ms);
    this.nMinMph = num(cfg.oled.shift_neutral_min_mph);
    this.nMaxMs = num(cfg.oled.shift_neutral_max_ms);
    this.reset();
  }
  GearFlash.prototype.reset = function () {
    this.lastGear = null;
    this.flashing = false;
    this.startMs = 0;
    this.durMs = 0;
    this.nInverting = false;
    this.nStartMs = 0;
  };
  GearFlash.prototype.update = function (gear, speedMph, tMs) {
    // Timed flash (5a).
    if (this.flashing && tMs - this.startMs >= this.durMs) this.flashing = false;
    var last = this.lastGear;
    if (last !== null && gear !== last && last >= 1 && gear >= 1) {
      this.flashing = true;
      this.startMs = tMs;
      this.durMs = gear > last ? this.upMs : this.downMs;
    }
    // Shift-N invert (5b).
    if (gear === 0) {
      if (last !== null && last !== 0) {         // an N run begins
        this.nInverting = last >= 1;
        this.nStartMs = tMs;
      }
      if (this.nInverting && (tMs - this.nStartMs >= this.nMaxMs || speedMph < this.nMinMph)) {
        this.nInverting = false;                 // latched off for the rest of this N run
      }
    } else {
      this.nInverting = false;
    }
    this.lastGear = gear;
  };
  GearFlash.prototype.active = function (tMs) {
    var timed = this.flashing && tMs - this.startMs < this.durMs;
    var shiftN = this.nInverting && tMs - this.nStartMs < this.nMaxMs;
    return timed || shiftN;
  };

  root.GaugeModel = {
    GREEN: GREEN, YELLOW: YELLOW, RED: RED, BLUE: BLUE, ZONE_COLORS: ZONE_COLORS,
    fallbackHint: fallbackHint,
    displayTachValues: displayTachValues,
    shiftRpmOrFallback: shiftRpmOrFallback,
    valueToAngle: valueToAngle,
    pegWiggleDeg: pegWiggleDeg,
    needleTarget: needleTarget,
    maxRateDegPerS: maxRateDegPerS,
    Needle: Needle,
    ledCenterRpm: ledCenterRpm,
    redFirstLed: redFirstLed,
    zones: zones,
    scale: scale,
    flashOn: flashOn,
    physicalIndex: physicalIndex,
    ledFrame: ledFrame,
    bootLedFrame: bootLedFrame,
    GearFlash: GearFlash,
  };
})(typeof window !== "undefined" ? window : this);
