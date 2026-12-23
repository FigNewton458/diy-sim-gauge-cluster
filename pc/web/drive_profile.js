/*
 * JS port of pc/drive_profile.py: the deterministic synthetic drive used by
 * --mock, the synthetic recording, and the browser's demo mode (?demo).
 * Idle, 0->200 mph through 6 gears, hold, brake, idle, 1 s "menu" (race_on false), loop.
 * Keep the constants in step with the Python file.
 *
 * Plain <script>; exposes window.DriveProfile = { profileAt(t), LOOP_SECONDS, MAX_RPM }.
 */
(function (root) {
  "use strict";

  var MAX_RPM = 8500.0;
  var IDLE_RPM = 900.0;
  var MPH_PER_1000_RPM = [5.0, 8.0, 11.0, 14.5, 19.0, 24.5];   // gears 1..6

  var IDLE_S = 1.5;
  var UPSHIFT_RPM = 8200.0;
  var SHIFT_S = 0.25;
  var TOP_SPEED_MPH = 200.0;
  var HOLD_S = 1.0;
  var BRAKE_MPH_PER_S = 40.0;
  var DOWNSHIFT_RPM = 3000.0;
  var MENU_S = 1.0;
  var DT = 1.0 / 480.0;
  var GEAR_NEUTRAL = 0;

  function gearRpm(speed, gear) {
    var rpm = speed / MPH_PER_1000_RPM[gear - 1] * 1000.0;
    return Math.min(MAX_RPM, Math.max(IDLE_RPM, rpm));
  }

  function build() {
    var out = [];   // [speed, rpm, gear, race_on]
    function hold(seconds, speed, rpm, gear, raceOn) {
      var n = Math.round(seconds / DT);
      for (var k = 0; k < n; k++) out.push([speed, rpm, gear, raceOn !== false]);
    }
    hold(IDLE_S, 0.0, IDLE_RPM, GEAR_NEUTRAL);

    var v = 0.0, gear = 1, rpm, i, n;
    while (v < TOP_SPEED_MPH) {
      rpm = gearRpm(v, gear);
      if (rpm >= UPSHIFT_RPM && gear < MPH_PER_1000_RPM.length) {
        gear += 1;
        var newRpm = gearRpm(v, gear);
        n = Math.round(SHIFT_S / DT);
        for (i = 0; i < n; i++) out.push([v, rpm + (newRpm - rpm) * (i + 1) / n, gear, true]);
        continue;
      }
      out.push([v, rpm, gear, true]);
      v = Math.min(TOP_SPEED_MPH, v + 18.0 * (1.0 - v / 215.0) * DT);
    }

    hold(HOLD_S, TOP_SPEED_MPH, gearRpm(TOP_SPEED_MPH, gear), gear);

    while (v > 0.0) {
      if (gear > 1 && gearRpm(v, gear) < DOWNSHIFT_RPM) gear -= 1;
      out.push([v, gearRpm(v, gear), gear, true]);
      v = Math.max(0.0, v - BRAKE_MPH_PER_S * DT);
    }

    hold(IDLE_S, 0.0, IDLE_RPM, GEAR_NEUTRAL);
    hold(MENU_S, 0.0, 0.0, GEAR_NEUTRAL, false);
    return out;
  }

  var TIMELINE = build();
  var LOOP_SECONDS = TIMELINE.length * DT;

  /** Telemetry at time t (s) in the looping drive, shaped like the WebSocket messages. */
  function profileAt(t) {
    var i = Math.floor((((t % LOOP_SECONDS) + LOOP_SECONDS) % LOOP_SECONDS) / DT) % TIMELINE.length;
    var s = TIMELINE[i];
    // shift_rpm: the profile's own upshift point (the PC learner finds about the same from mock power).
    return { speed_mph: s[0], rpm: s[1], max_rpm: MAX_RPM, shift_rpm: UPSHIFT_RPM, gear: s[2], race_on: s[3] };
  }

  root.DriveProfile = { profileAt: profileAt, LOOP_SECONDS: LOOP_SECONDS, MAX_RPM: MAX_RPM };
})(typeof window !== "undefined" ? window : this);
