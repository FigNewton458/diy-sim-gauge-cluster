/*
 * Live gauge view (Classic OEM style, chosen by owner 2026-10-31).
 *
 * Data:   ws://<host>/ws pushes {"speed_mph","rpm","max_rpm","shift_rpm","shift_hint","shift_gear","steady_hint","steady_gear","up_rpm","down_rpm","gear","race_on"} at ~60 Hz.
 * Config: /config.json (config/gauge.json, re-read by the server on every request,
 *         so edit it and reload the page to tune).
 * Model:  gauge_model.js (docs/gauge_model.md), stepped once per animation frame
 *         with the real frame dt.
 * Demo:   ?demo, or opened from file://, plays drive_profile.js instead of the WebSocket.
 * Embed:  ?embed hides the status line and fullscreen button (pc/web/demo.html).
 * Screen: the 128x64 box mocks the OLED. Its gear box inverts briefly on gear changes,
 *         and for the length of a mid-shift N while moving (capped)
 *         (GearFlash, docs/gauge_model.md section 5), like the firmware. The rpm
 *         shift-range warning is the LED ring's job only.
 *
 * Needs (plain <script>s, in order): gauge_model.js, drive_profile.js, this file.
 * Optional: window.GAUGE_CONFIG (inlined by tools/build_demo.py) skips the fetch;
 *           window.GAUGE_DEMO = true forces demo mode.
 */
(function () {
  "use strict";

  var GM = window.GaugeModel, DP = window.DriveProfile;


  var query = new URLSearchParams(location.search);
  var DEMO = !!window.GAUGE_DEMO || query.has("demo") || location.protocol === "file:";
  // ?embed: inside the demo player (demo.html), which has its own controls and status.
  if (query.has("embed")) document.documentElement.classList.add("embed");

  /* ------------------------------------------------------------------ geometry helpers */
  // Dial geometry is a 200x200 viewBox centred on (0,0). Drawing angles: 0 = straight up,
  // clockwise positive. The model's angles run 0..sweep from the zero stop, so the
  // drawing angle is model_angle - sweep/2 (the dial is symmetric about straight up).
  function rad(d) { return d * Math.PI / 180; }
  function pt(a, r) { return [r * Math.sin(rad(a)), -r * Math.cos(rad(a))]; }
  function f2(n) { return n.toFixed(2); }

  /* ------------------------------------------------------------------ LED display mapping */
  // The model outputs the real WS2812 values (e.g. base_brightness 8 -> green (0, 8, 0)).
  // Drawn as-is on a screen, those would be invisible, while a real LED at that level
  // glows clearly in a dark room. For DISPLAY ONLY: take the brightest channel m,
  // map m/255 through a gamma-2.2 decode (roughly perceived lightness) with a 1.8x gain,
  // clipped to 1, and scale all three channels by the same factor so the hue is kept.
  //   m = 8 (base) -> 37 % brightness, m = 48 (lit) -> 84 %, m >= ~70 -> 100 %.
  // The model's numbers are untouched; this only decides what colour the dot is painted.
  var LED_GAIN = 1.8;
  function ledDisplay(rgb) {
    var m = Math.max(rgb[0], rgb[1], rgb[2]);
    if (m <= 0) return null;
    var level = Math.min(1, LED_GAIN * Math.pow(m / 255, 1 / 2.2));
    var k = level * 255 / m;
    return { fill: "rgb(" + Math.round(rgb[0] * k) + "," + Math.round(rgb[1] * k) + "," + Math.round(rgb[2] * k) + ")",
             halo: (0.5 * level * level).toFixed(3) };
  }
  var LED_OFF_FILL = "#232527";

  /* ------------------------------------------------------------------ SVG builders (style A) */
  var DEFS =
    '<radialGradient id="ID-f" cx="50%" cy="42%" r="60%"><stop offset="0" stop-color="#1f2226"/><stop offset="1" stop-color="#060607"/></radialGradient>' +
    '<linearGradient id="ID-b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a6e74"/><stop offset=".5" stop-color="#1c1d20"/><stop offset="1" stop-color="#45484d"/></linearGradient>' +
    '<radialGradient id="ID-c" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="#4a4d52"/><stop offset="1" stop-color="#0b0b0c"/></radialGradient>';
  var NEEDLE =
    '<polygon points="-2.4,14 -1.1,-70 0,-76 1.1,-70 2.4,14" fill="#ff5a14"/>' +
    '<polygon points="-0.5,10 -0.3,-70 0,-74 0.3,-70 0.5,10" fill="#ffb27a" opacity=".6"/>';
  var LABEL_FONT = "'Helvetica Neue', Arial, sans-serif";

  /** Dial for cfg[kind]. The tach also gets the LED ring. No printed red zone (2026-10-31). */
  function gaugeSVG(cfg, kind) {
    var g = cfg[kind], u = "g-" + kind;
    var min = Number(g.min_value), max = Number(g.max_value), sweep = Number(g.sweep_deg);
    var major = Number(g.major_tick_every), nMinor = Number(g.minor_ticks_per_major || 0);
    var labelEvery = Number(g.label_every || major), div = Number(g.label_divisor || 1);
    var A = function (v) { return GM.valueToAngle(v, g) - sweep / 2; };
    var s = '<svg viewBox="-100 -100 200 200" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="' +
            (kind === "tach" ? "tachometer" : "speedometer") + '">';
    s += "<defs>" + DEFS.replace(/ID/g, u) + "</defs>";
    s += '<circle r="88" fill="url(#' + u + '-b)"/><circle r="82" fill="url(#' + u + '-f)"/>' +
         '<circle r="81" fill="none" stroke="#000" stroke-opacity=".7" stroke-width="2"/>';

    if (kind === "tach") {
      var L = cfg.led_ring, count = Number(L.count), arc = Number(L.arc_led_count);
      var pitch = 360 / count, first = Number(L.first_led_index);
      for (var p = 0; p < count; p++) {
        var k = ((p - first) % count + count) % count;              // position along the ring from arc LED 0
        var xy = pt(-(arc - 1) * pitch / 2 + k * pitch, 93.5);
        s += '<circle data-halo="' + p + '" cx="' + f2(xy[0]) + '" cy="' + f2(xy[1]) + '" r="6" opacity="0"/>' +
             '<circle data-led="' + p + '" cx="' + f2(xy[0]) + '" cy="' + f2(xy[1]) + '" r="2.8" fill="' + LED_OFF_FILL + '" stroke="#000" stroke-width=".6"/>';
      }
    }

    var step = major / (nMinor + 1), nSteps = Math.round((max - min) / step);
    for (var i = 0; i <= nSteps; i++) {
      var v = min + i * step, isMajor = i % (nMinor + 1) === 0, a = A(v);
      var len = isMajor ? 10 : 5, w = isMajor ? 2.2 : 1, c = isMajor ? "#f4f4f4" : "#cfcfcf";
      var p0 = pt(a, 78), p1 = pt(a, 78 - len);
      s += '<line x1="' + f2(p0[0]) + '" y1="' + f2(p0[1]) + '" x2="' + f2(p1[0]) + '" y2="' + f2(p1[1]) +
           '" stroke="' + c + '" stroke-width="' + w + '"/>';
    }
    var lr = kind === "tach" ? 58 : 57, ls = kind === "tach" ? 12 : 9.5;
    for (var lv = min; lv <= max + 1e-9; lv += labelEvery) {
      var q = pt(A(lv), lr);
      s += '<text x="' + f2(q[0]) + '" y="' + f2(q[1]) + '" text-anchor="middle" dominant-baseline="central" font-family="' +
           LABEL_FONT + '" font-size="' + ls + '" font-weight="500" fill="#f0f0f0">' + Math.round(lv / div) + "</text>";
    }
    s += '<text y="30" text-anchor="middle" font-family="Arial, sans-serif" font-size="6.5" fill="#9aa0a6" letter-spacing=".8">' +
         (kind === "tach" ? "×1000 r/min" : String(g.units || "mph").toUpperCase()) + "</text>";
    s += '<g data-needle transform="rotate(' + f2(-sweep / 2) + ')">' + NEEDLE + "</g>";
    s += '<circle r="8.5" fill="url(#' + u + '-c)" stroke="#6b6f75" stroke-width="1"/>';
    return s + "</svg>";
  }

  /** Gear + mph box, 128x64 like the real OLED. The gear box (top 46 rows, radius 6) matches gauge_ui.cpp. */
  function screenSVG() {
    var mono = "Consolas, 'Cascadia Mono', 'Roboto Mono', ui-monospace, monospace";
    return '<svg viewBox="0 0 128 64" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="gear and speed">' +
      '<rect width="128" height="64" fill="#000"/>' +
      '<rect data-gearbox class="gearbox" width="128" height="46" rx="6" visibility="hidden"/>' +
      '<text data-gear class="gear" x="64" y="40" text-anchor="middle" font-family="' + mono + '" font-weight="700" font-size="44" visibility="hidden">N</text>' +
      // Shift arrow beside the gear and the downshift target gear at the right edge (gauge_ui.cpp).
      '<path data-arrow class="gear" d="" visibility="hidden"/>' +
      '<text data-target class="gear" x="126" y="33" text-anchor="end" font-family="' + mono + '" font-weight="700" font-size="22" visibility="hidden"></text>' +
      // Shift numbers above and below the arrow (spec 5e).
      '<text data-up class="gear" x="96" y="11" text-anchor="middle" font-family="' + mono + '" font-weight="700" font-size="10"></text>' +
      '<text data-down class="gear" x="96" y="44" text-anchor="middle" font-family="' + mono + '" font-weight="700" font-size="10"></text>' +
      '<text data-mph x="64" y="59" text-anchor="middle" font-family="' + mono + '" font-size="12" fill="#e8f4ff" visibility="hidden">0 mph</text>' +
      '<text data-nosig x="64" y="37" text-anchor="middle" font-family="' + mono + '" font-weight="700" font-size="14" fill="#e8f4ff">NO SIGNAL</text>' +
      // Boot (spec 5d): the diagonal bar, then the game name on one or two lines.
      '<path data-bar d="" fill="#e8f4ff" visibility="hidden"/>' +
      '<text data-game1 x="64" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" fill="#e8f4ff" visibility="hidden"></text>' +
      '<text data-game2 x="64" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" fill="#e8f4ff" visibility="hidden"></text>' +
      "</svg>";
  }

  /* ------------------------------------------------------------------ state */
  var cfg = null, spd = null, tach = null, view = null, gearFlash = null;
  // Boot (spec 3i / 5d): needles home and sweep like the firmware while the ring and OLED
  // play the boot animation; it ends when both are done. Runs once, when the page opens.
  var boot = { ms: 0, phase: "home", phaseMs: 0, done: false }, gameName = window.GAUGE_GAME || "";
  var clock = 0, demoT = 0, lastTs = null;
  var latest = null, lastMsgAt = -Infinity;       // live telemetry
  var ws = null, wsState = "idle", backoffMs = 500, retryTimer = null, retryAt = 0;
  var msgTimes = [];                              // receipt times in the last second
  var statusEl = document.getElementById("status");
  var statusNote = "";

  function gearLabel(g) { return g < 0 ? "R" : g === 0 ? "N" : String(g); }

  function buildView() {
    document.getElementById("speedo").innerHTML = gaugeSVG(cfg, "speedo");
    document.getElementById("tach").innerHTML = gaugeSVG(cfg, "tach");
    document.getElementById("screen").innerHTML = screenSVG();
    var t = document.getElementById("tach"), leds = [], halos = [];
    t.querySelectorAll("[data-led]").forEach(function (e) { leds[+e.dataset.led] = e; });
    t.querySelectorAll("[data-halo]").forEach(function (e) { halos[+e.dataset.halo] = e; });
    var scr = document.getElementById("screen");
    view = {
      spdNeedle: document.querySelector("#speedo [data-needle]"),
      tachNeedle: t.querySelector("[data-needle]"),
      leds: leds, halos: halos,
      screen: scr, gearBox: scr.querySelector("[data-gearbox]"),
      gear: scr.querySelector("[data-gear]"), mph: scr.querySelector("[data-mph]"), nosig: scr.querySelector("[data-nosig]"),
      arrow: scr.querySelector("[data-arrow]"), target: scr.querySelector("[data-target]"),
      up: scr.querySelector("[data-up]"), down: scr.querySelector("[data-down]"),
      bar: scr.querySelector("[data-bar]"), game1: scr.querySelector("[data-game1]"), game2: scr.querySelector("[data-game2]"),
      cache: {},
    };
  }

  /* ------------------------------------------------------------------ frame loop */
  function frame(ts) {
    requestAnimationFrame(frame);
    var dt = lastTs === null ? 0 : (ts - lastTs) / 1000;
    lastTs = ts;
    dt = Math.min(0.1, Math.max(0, dt));          // clamp after tab sleep
    clock += dt;

    if (!boot.done) { bootFrame(dt); return; }

    var tel, signal;
    if (DEMO) {
      demoT += dt;
      tel = DP.profileAt(demoT);
      signal = tel.race_on;                       // the profile's 1 s "menu" (race_on false) shows NO SIGNAL
    } else {
      tel = latest;
      var timeoutMs = 1000 * Number((cfg.serial && cfg.serial.no_signal_timeout_s) || 1.0);
      // race_on false covers the bridge's IDLE frame (race_on false, max_rpm 0, sent once data is
      // stale) and FH6 menus/pauses; protocol.md has the Pico go idle in both cases too.
      signal = wsState === "open" && tel !== null && performance.now() - lastMsgAt <= timeoutMs && tel.race_on;
    }

    var tachValues = signal ? GM.displayTachValues(tel.rpm, tel.max_rpm, cfg) : [0, 0];
    var tS = signal ? GM.needleTarget(tel.speed_mph, cfg.speedo, clock, cfg) : 0;
    var tR = signal ? GM.needleTarget(tachValues[0], cfg.tach, clock, cfg) : 0;
    spd.step(tS, dt);
    tach.step(tR, dt);
    // The arc's zones follow the car's shift rpm (spec 3g), half-scaled like the needle; max_rpm
    // still gates "no car" (ledFrame is off when its rpm arg is <= 0). The shift LEDs follow the
    // PC's hint, or the up-only fallback when there's none (?demo).
    var shiftDisplay = signal && tel.max_rpm > 0
      ? GM.displayTachValues(GM.shiftRpmOrFallback(tel.shift_rpm, tel.max_rpm, cfg), tel.max_rpm, cfg)[0] : 0;
    var hint = !signal ? 0 : tel.shift_hint !== undefined ? tel.shift_hint
      : GM.fallbackHint(tachValues[0], shiftDisplay, cfg);
    var leds = signal ? GM.ledFrame(tachValues[0], shiftDisplay, true, clock, cfg, hint)
      : GM.ledFrame(0, 0, false, clock, cfg);
    // OLED gear-box invert (timed flash + shift-N): fed every frame with gear and speed,
    // reset on no signal.
    var nowMs = clock * 1000;
    if (signal) gearFlash.update(Math.round(tel.gear), tel.speed_mph, nowMs);
    else gearFlash.reset();
    // OLED shift arrow: the steady hint, which outlasts the LEDs' timeout (spec 5c), or the LEDs'
    // hint when there's none (?demo); target gear only with a downshift hint.
    var steady = signal && tel.steady_hint !== undefined;
    var oledHint = steady ? tel.steady_hint : signal ? hint : 0;
    var oledGear = steady ? tel.steady_gear : signal ? tel.shift_gear : 0;  // tel is null before the first packet
    var target = oledHint === -1 && oledGear >= 1 ? oledGear : 0;
    render(signal, tel, leds, signal && gearFlash.active(nowMs), oledHint, target,
           signal ? krpmText(tel.up_rpm, tel.max_rpm) : "", signal ? krpmText(tel.down_rpm, tel.max_rpm) : "");
  }

  // "9.5k" at the tach needle's scale (spec 5e); "" for none, like gauge_ui's krpm_tenths.
  function krpmText(rpm, maxRpm) {
    var tenths = Math.min(999, Math.round(GM.displayTachValues(rpm || 0, maxRpm, cfg)[0] / 100));
    return tenths > 0 ? (tenths / 10).toFixed(1) + "k" : "";
  }

  /* ------------------------------------------------------------------ boot animation */
  // Firmware timing (main.cpp, x27_stepper): homing is total + overshoot steps at 1 ms a step,
  // then up to full scale, a 200 ms hold, and back down.
  function bootFrame(dt) {
    var D = Number((cfg.boot && cfg.boot.anim_ms) || 2400), b = boot;
    b.ms += dt * 1000;
    b.phaseMs += dt * 1000;
    var homeMs = Number(cfg.motor.total_steps) + Number(cfg.motor.home_overshoot_steps);
    var full = cfg.speedo.sweep_deg, fullT = cfg.tach.sweep_deg, target = 0;
    if (b.phase === "home" && b.phaseMs >= homeMs) { b.phase = "up"; b.phaseMs = 0; }
    if (b.phase === "up") {
      target = 1;
      if ((spd.angle >= full - 0.5 && tach.angle >= fullT - 0.5) || b.phaseMs > 3000) { b.phase = "hold"; b.phaseMs = 0; }
    }
    if (b.phase === "hold") { target = 1; if (b.phaseMs >= 200) { b.phase = "down"; b.phaseMs = 0; } }
    if (b.phase === "down" && ((spd.angle <= 0.5 && tach.angle <= 0.5) || b.phaseMs > 3000)) b.phase = "idle";
    spd.step(target ? full : 0, dt);
    tach.step(target ? fullT : 0, dt);
    if (b.phase === "idle" && b.ms >= D) { b.done = true; spd.reset(); tach.reset(); }
    var barMs = Math.floor(D * 3 / 8);
    renderBoot(GM.bootLedFrame(Math.floor(b.ms), D, cfg), b.ms < barMs ? b.ms / barMs : null);
  }

  // OLED boot screen: bar at fraction f of its sweep (spec 5d), or the game name (f null).
  function renderBoot(leds, f) {
    var c = view.cache;
    paintLeds(leds);
    view.spdNeedle.setAttribute("transform", "rotate(" + f2(spd.angle - cfg.speedo.sweep_deg / 2) + ")");
    view.tachNeedle.setAttribute("transform", "rotate(" + f2(tach.angle - cfg.tach.sweep_deg / 2) + ")");
    if (c.sig !== "boot") {
      c.sig = "boot";
      [view.gear, view.mph, view.nosig, view.arrow, view.target, view.up, view.down, view.gearBox].forEach(function (e) {
        e.setAttribute("visibility", "hidden");
      });
    }
    var L = Math.sqrt(127 * 127 + 63 * 63);
    if (f !== null) {
      var p = -2.5 + (L + 5) * f, x = function (s, y) { return ((s * L - 63 * (63 - y)) / 127).toFixed(2); };
      view.bar.setAttribute("d", "M" + x(p - 2.5, -8) + ",-8L" + x(p + 2.5, -8) + ",-8L" + x(p + 2.5, 72) + ",72L" +
                                 x(p - 2.5, 72) + ",72Z");
      view.bar.setAttribute("visibility", "visible");
      return;
    }
    view.bar.setAttribute("visibility", "hidden");
    if (c.game === gameName) return;
    c.game = gameName;
    var name = gameName || "SIM GAUGE";
    fitGame(name);
  }

  // Largest size that fits on one line, or two lines split at a space (like gauge_ui draw_game).
  function fitGame(name) {
    var g1 = view.game1, g2 = view.game2, sizes = [22, 18, 15, 12, 10];
    g1.setAttribute("visibility", "visible");
    for (var i = 0; i < sizes.length; i++) {
      var fs = sizes[i];
      g1.setAttribute("font-size", fs); g2.setAttribute("font-size", fs);
      g1.textContent = name;
      if (g1.getComputedTextLength() <= 124) {
        g1.setAttribute("y", 32 + fs * 0.36); g2.setAttribute("visibility", "hidden");
        return;
      }
      for (var k = name.lastIndexOf(" "); k > 0; k = name.lastIndexOf(" ", k - 1)) {
        g1.textContent = name.slice(0, k); g2.textContent = name.slice(k + 1);
        if (g1.getComputedTextLength() <= 124 && g2.getComputedTextLength() <= 124) {
          g1.setAttribute("y", 32 - fs * 0.15); g2.setAttribute("y", 32 + fs * 0.95);
          g2.setAttribute("visibility", "visible");
          return;
        }
      }
    }
  }

  function paintLeds(leds) {
    var c = view.cache;
    for (var i = 0; i < leds.length; i++) {
      var key = leds[i].join(",");
      if (c["l" + i] === key) continue;
      c["l" + i] = key;
      var d = ledDisplay(leds[i]), core = view.leds[i], halo = view.halos[i];
      if (!core) continue;
      if (!d) { core.setAttribute("fill", LED_OFF_FILL); halo.setAttribute("opacity", "0"); }
      else { core.setAttribute("fill", d.fill); halo.setAttribute("fill", d.fill); halo.setAttribute("opacity", d.halo); }
    }
  }

  function render(signal, tel, leds, flash, hint, target, upText, downText) {
    var c = view.cache;
    if (c.sig === "boot") {  // first live frame after the boot: clear the boot screen
      view.bar.setAttribute("visibility", "hidden");
      view.game1.setAttribute("visibility", "hidden");
      view.game2.setAttribute("visibility", "hidden");
      c.sig = c.gear = c.mph = c.arrow = c.target = c.flash = undefined;
      view.up.setAttribute("visibility", "visible");
      view.down.setAttribute("visibility", "visible");
    }
    view.spdNeedle.setAttribute("transform", "rotate(" + f2(spd.angle - cfg.speedo.sweep_deg / 2) + ")");
    view.tachNeedle.setAttribute("transform", "rotate(" + f2(tach.angle - cfg.tach.sweep_deg / 2) + ")");
    paintLeds(leds);
    if (c.sig !== signal) {
      c.sig = signal;
      view.gear.setAttribute("visibility", signal ? "visible" : "hidden");
      view.mph.setAttribute("visibility", signal ? "visible" : "hidden");
      view.nosig.setAttribute("visibility", signal ? "hidden" : "visible");
    }
    if (signal) {
      var g = gearLabel(Math.round(tel.gear)), m = Math.round(Math.max(0, tel.speed_mph)) + " mph";
      if (c.gear !== g) {
        c.gear = g;
        view.gear.textContent = g;
        view.gear.setAttribute("x", Math.min(64, 80 - view.gear.getComputedTextLength() / 2));  // "10" clears the column
      }
      if (c.mph !== m) { c.mph = m; view.mph.textContent = m; }
    }
    if (c.up !== upText) { c.up = upText; view.up.textContent = upText; }
    if (c.down !== downText) { c.down = downText; view.down.textContent = downText; }
    // Arrow: 12 wide, 16 tall (8 px head over a 4 px stem), centred in the column between the
    // shift numbers and on the digit height, like gauge_ui.cpp.
    var ak = hint + "|" + (signal ? c.gear : "");
    if (c.arrow !== ak) {
      c.arrow = ak;
      if (!hint) view.arrow.setAttribute("visibility", "hidden");
      else {
        var x = 90, cy = 24;
        var d = hint > 0
          ? "M" + x + "," + (cy - 2) + "l6,-6l6,6h-4v8h-4v-8z"
          : "M" + x + "," + (cy + 2) + "l6,6l6,-6h-4v-8h-4v8z";
        view.arrow.setAttribute("d", d);
        view.arrow.setAttribute("visibility", "visible");
      }
    }
    if (c.target !== target) {
      c.target = target;
      view.target.textContent = target ? String(target) : "";
      view.target.setAttribute("visibility", target ? "visible" : "hidden");
    }
    if (c.flash !== flash) {
      c.flash = flash;
      view.gearBox.setAttribute("visibility", flash ? "visible" : "hidden");
      view.screen.classList.toggle("flash", flash);
    }
  }

  /* ------------------------------------------------------------------ WebSocket */
  function connect() {
    clearTimeout(retryTimer);
    retryTimer = null;
    if (ws) { ws.onclose = ws.onmessage = ws.onopen = null; try { ws.close(); } catch (e) { /* already gone */ } }
    wsState = "connecting";
    var sock;
    try {
      sock = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    } catch (e) { ws = null; scheduleReconnect(); return; }
    ws = sock;
    sock.onopen = function () { wsState = "open"; backoffMs = 500; };
    sock.onmessage = function (ev) {
      var m;
      try { m = JSON.parse(ev.data); } catch (e) { return; }
      // Every field the frame loop reads must be copied here (2026-11-01: shift_rpm and
      // shift_hint were missing, so the phone silently used the up-only fallback).
      latest = {
        speed_mph: Number(m.speed_mph) || 0, rpm: Number(m.rpm) || 0, max_rpm: Number(m.max_rpm) || 0,
        shift_rpm: Number(m.shift_rpm) || 0,
        shift_hint: m.shift_hint === undefined ? undefined : Math.max(-1, Math.min(1, Math.trunc(Number(m.shift_hint)) || 0)),
        shift_gear: Math.max(0, Math.min(10, Math.trunc(Number(m.shift_gear)) || 0)),
        steady_hint: m.steady_hint === undefined ? undefined : Math.max(-1, Math.min(1, Math.trunc(Number(m.steady_hint)) || 0)),
        steady_gear: Math.max(0, Math.min(10, Math.trunc(Number(m.steady_gear)) || 0)),
        up_rpm: Number(m.up_rpm) || 0, down_rpm: Number(m.down_rpm) || 0,
        gear: Number(m.gear) || 0, race_on: !!m.race_on,
      };
      lastMsgAt = performance.now();
      msgTimes.push(lastMsgAt);
    };
    sock.onclose = function () { if (ws === sock) { ws = null; scheduleReconnect(); } };
  }

  function scheduleReconnect() {
    wsState = "reconnecting";
    if (retryTimer) return;
    retryAt = performance.now() + backoffMs;
    retryTimer = setTimeout(connect, backoffMs);
    backoffMs = Math.min(backoffMs * 2, 5000);
  }

  document.addEventListener("visibilitychange", function () {
    if (DEMO || document.visibilityState !== "visible") return;
    lastTs = null;                                // don't fold the sleep into one frame
    // A phone that slept can come back with a half-dead socket: reconnect unless data is flowing.
    if (!ws || ws.readyState !== WebSocket.OPEN || performance.now() - lastMsgAt > 2000) {
      backoffMs = 500;
      connect();
    }
  });

  /* ------------------------------------------------------------------ status line */
  function updateStatus() {
    var now = performance.now();
    while (msgTimes.length && msgTimes[0] < now - 1000) msgTimes.shift();
    var s;
    if (DEMO) s = "demo (simulated drive)";
    else if (wsState === "open") s = msgTimes.length ? "connected · " + msgTimes.length + " msg/s" : "connected · waiting for telemetry";
    else if (wsState === "connecting") s = "connecting…";
    else s = "reconnecting in " + Math.max(0, Math.ceil((retryAt - now) / 1000)) + " s…";
    statusEl.textContent = s + (statusNote ? " · " + statusNote : "");
  }

  /* ------------------------------------------------------------------ fullscreen */
  function setupFullscreen() {
    var btn = document.getElementById("fullscreen"), el = document.documentElement;
    var req = el.requestFullscreen || el.webkitRequestFullscreen;
    if (!req) { btn.hidden = true; return; }
    btn.addEventListener("click", function () {
      if (document.fullscreenElement || document.webkitFullscreenElement) {
        (document.exitFullscreen || document.webkitExitFullscreen).call(document);
      } else {
        var r = req.call(el);
        if (r && r.catch) r.catch(function () { /* user gesture/permission refused */ });
      }
    });
  }

  /* ------------------------------------------------------------------ boot */
  function loadConfig() {
    if (window.GAUGE_CONFIG) return Promise.resolve(window.GAUGE_CONFIG);
    return fetch("config.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .catch(function (e) {
        // No hand-copied fallback: a stale copy would silently mislead tuning. Use
        // samples/gauge_demo.html (config inlined at build time) to run from disk.
        document.body.innerHTML = '<p style="color:#ddd;font:16px sans-serif;padding:2em">' +
          "Couldn't load config.json (" + e.message + "). Start the app with <code>run.bat --mock --web</code> " +
          "and open the URL it prints, or open <code>samples/gauge_demo.html</code> to run from disk.</p>";
        throw e;
      });
  }

  loadConfig().then(function (c) {
    cfg = c;
    spd = new GM.Needle(cfg);
    tach = new GM.Needle(cfg);
    gearFlash = new GM.GearFlash(cfg);
    buildView();
    if (!gameName && !DEMO) {
      fetch("game.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (g) { if (g && g.name) gameName = g.name; }).catch(function () { /* splash text instead */ });
    }
    setupFullscreen();
    if (!DEMO) connect();
    updateStatus();
    setInterval(updateStatus, 250);
    requestAnimationFrame(frame);
  });
})();
