/*
 * Gear map page: what the learner holds in memory for the current car (docs/gauge_model.md 3h).
 *
 * Map:  /map.json, polled twice a second. One straight line per learned gear, rpm against
 *       speed, from idle up to the limiter (or max_rpm before one is found).
 * Live: /ws, the same frames the gauge view gets. The dot is the actual speed and rpm, not
 *       snapped to a line, so a wrong ratio shows as a dot off its line. Wheelspin and shifts
 *       also lift it off for a moment; that's normal.
 * Hint: the hollow point sits at the current speed on the gear the learner wants, exactly
 *       while the shift LEDs are on: gear + 1 for red, shift_gear for blue.
 */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var MARGIN = { left: 34, right: 12, top: 20, bottom: 22 };
  var MAP_POLL_MS = 500;
  var STALE_MS = 2000;
  var MIN_X_MPH = 60;
  var RPM_STEPS = [500, 1000, 2000, 2500, 5000];
  var MPH_STEPS = [10, 20, 25, 50, 100];

  var chart = document.getElementById("chart");
  var liveEl = document.getElementById("live");
  var wantsEl = document.getElementById("wants");
  var statusEl = document.getElementById("status");
  var nameEl = document.getElementById("car-name");
  var classEl = document.getElementById("car-class");
  var banner = document.getElementById("banner");

  var map = null, mapText = "";
  var tel = null, lastMsgAt = 0, lastForwardGear = 0;
  var xMax = MIN_X_MPH, yMax = 8000, plotW = 0, plotH = 0;
  var view = null;  // the SVG elements that move

  /* ------------------------------------------------------------------ helpers */
  function el(tag, attrs, parent) {
    var e = document.createElementNS(SVG_NS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function text(parent, x, y, str, cls, anchor) {
    var t = el("text", { x: x, y: y }, parent);
    if (cls) t.setAttribute("class", cls);
    if (anchor) t.setAttribute("text-anchor", anchor);
    t.textContent = str;
    return t;
  }
  function px(mph) { return MARGIN.left + mph / xMax * plotW; }
  function py(rpm) { return MARGIN.top + (1 - rpm / yMax) * plotH; }
  function niceStep(span, steps, maxTicks) {
    for (var i = 0; i < steps.length; i++) if (span / steps[i] <= maxTicks) return steps[i];
    return steps[steps.length - 1];
  }
  function gearSlope(gear) {
    if (!map) return null;
    for (var i = 0; i < map.gears.length; i++) if (map.gears[i].gear === gear) return map.gears[i].rpm_per_mph;
    return null;
  }
  function topRpm() { return map.limiter_rpm || map.max_rpm; }

  /* ------------------------------------------------------------------ the map (redrawn only when it changes) */
  function mapXMax() {
    var x = MIN_X_MPH;
    if (map) map.gears.forEach(function (g) { x = Math.max(x, topRpm() / g.rpm_per_mph * 1.04); });
    return Math.ceil(x / 10) * 10;
  }

  function drawMap() {
    chart.textContent = "";
    var w = chart.clientWidth, h = chart.clientHeight;
    if (w <= 0 || h <= 0) return;
    var svg = el("svg", { viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": "Learned gear map: rpm against speed" }, chart);
    plotW = Math.max(1, w - MARGIN.left - MARGIN.right);
    plotH = Math.max(1, h - MARGIN.top - MARGIN.bottom);

    var rpmStep = niceStep(map ? map.max_rpm : yMax, RPM_STEPS, Math.min(8, Math.max(2, Math.floor(plotH / 34))));
    yMax = Math.ceil((map ? map.max_rpm : yMax) / rpmStep) * rpmStep;
    var mphStep = niceStep(xMax, MPH_STEPS, Math.max(2, Math.floor(plotW / 54)));

    var gridG = el("g", {}, svg);
    for (var r = rpmStep; r <= yMax; r += rpmStep) {
      el("line", { x1: MARGIN.left, x2: MARGIN.left + plotW, y1: py(r), y2: py(r), "class": "grid" }, gridG);
      text(gridG, MARGIN.left - 6, py(r) + 4, (r / 1000) + "k", null, "end");
    }
    for (var v = mphStep; v <= xMax; v += mphStep) {
      el("line", { x1: px(v), x2: px(v), y1: MARGIN.top, y2: MARGIN.top + plotH, "class": "grid" }, gridG);
      text(gridG, px(v), h - 6, String(v), null, "middle");
    }
    el("line", { x1: MARGIN.left, x2: MARGIN.left, y1: MARGIN.top, y2: MARGIN.top + plotH, "class": "axis" }, gridG);
    el("line", { x1: MARGIN.left, x2: MARGIN.left + plotW, y1: MARGIN.top + plotH, y2: MARGIN.top + plotH, "class": "axis" }, gridG);
    text(gridG, 2, h - 6, "mph");
    text(gridG, 2, 12, "rpm");

    view = { gears: {}, svg: svg };
    if (!map) {
      text(svg, w / 2, h / 2, "Waiting for a car…", "message");
    } else if (!map.gears.length) {
      text(svg, w / 2, h / 2, "No gears learned yet. Keep driving.", "message");
    } else {
      var top = topRpm(), idle = Math.min(map.idle_rpm, top);
      map.gears.forEach(function (g) {
        var line = el("line", {
          x1: px(idle / g.rpm_per_mph), y1: py(idle),
          x2: px(top / g.rpm_per_mph), y2: py(top), "class": "gear-line"
        }, svg);
        var label = text(svg, px(top / g.rpm_per_mph), py(top) - 6, String(g.gear), "gear-label");
        view.gears[g.gear] = { line: line, label: label };
      });
    }
    view.hintLink = el("line", { "class": "hint-link", visibility: "hidden" }, svg);
    view.dot = el("circle", { r: 7, "class": "dot", visibility: "hidden" }, svg);
    view.hint = el("circle", { r: 8, "class": "hint", visibility: "hidden" }, svg);
    drawLive();
  }

  /* ------------------------------------------------------------------ the live layer (every frame) */
  function isLive() {
    return tel && tel.race_on && tel.max_rpm > 0 && performance.now() - lastMsgAt < STALE_MS;
  }

  // The gear the learner wants right now, or 0: follows the same hint as the shift LEDs.
  function wantedGear() {
    if (!tel || tel.gear < 1) return 0;
    if (tel.shift_hint === 1) return tel.gear + 1;
    if (tel.shift_hint === -1) return tel.shift_gear || tel.gear - 1;
    return 0;
  }

  function setVisible(e, on) { e.setAttribute("visibility", on ? "visible" : "hidden"); }

  function drawLive() {
    if (!view || !view.dot) return;
    var live = isLive();
    if (live && tel.speed_mph > xMax) {  // past the map's end (top gear not learned): widen, never crop the dot
      xMax = Math.ceil(tel.speed_mph * 1.1 / 10) * 10;
      drawMap();
      return;
    }
    // FH6 reports N for a moment mid-shift: keep the last forward gear lit through it.
    if (live && tel.gear >= 1) lastForwardGear = tel.gear;
    else if (live && tel.gear < 0) lastForwardGear = 0;
    var active = live ? lastForwardGear : 0;
    for (var g in view.gears) {
      var on = Number(g) === active, parts = view.gears[g];
      if (parts.on !== on) {
        parts.on = on;
        parts.line.setAttribute("class", on ? "gear-line active" : "gear-line");
        parts.label.setAttribute("class", on ? "gear-label active" : "gear-label");
        if (on) parts.line.parentNode.insertBefore(parts.line, view.hintLink);  // on top of the other lines
      }
    }

    var showDot = live && tel.gear >= 0;
    setVisible(view.dot, showDot);
    if (showDot) {
      view.dot.setAttribute("cx", px(tel.speed_mph));
      view.dot.setAttribute("cy", py(Math.min(tel.rpm, yMax)));
    }

    var want = live ? wantedGear() : 0, slope = want ? gearSlope(want) : null;
    var showHint = showDot && slope !== null;
    setVisible(view.hint, showHint);
    setVisible(view.hintLink, showHint);
    if (showHint) {
      var dirClass = tel.shift_hint === 1 ? "up" : "down";
      var hx = px(tel.speed_mph), hy = py(Math.min(slope * tel.speed_mph, yMax));
      view.hint.setAttribute("cx", hx);
      view.hint.setAttribute("cy", hy);
      view.hint.setAttribute("class", "hint " + dirClass);
      view.hintLink.setAttribute("x1", hx);
      view.hintLink.setAttribute("x2", hx);
      view.hintLink.setAttribute("y1", py(Math.min(tel.rpm, yMax)));
      view.hintLink.setAttribute("y2", hy);
      view.hintLink.setAttribute("class", "hint-link " + dirClass);
    }
    drawReadout(live, want, slope);
  }

  function drawReadout(live, want, slope) {
    if (!live) {
      liveEl.textContent = "No signal";
      wantsEl.textContent = "";
      wantsEl.className = "";
      return;
    }
    var gear = tel.gear < 0 ? "R" : tel.gear === 0 ? "N" : String(tel.gear);
    liveEl.textContent = "Gear " + gear + " · " + Math.round(tel.speed_mph) + " mph · " +
      Math.round(tel.rpm).toLocaleString("en-US") + " rpm";
    wantsEl.textContent = "";
    wantsEl.className = "";
    if (want) {
      var up = tel.shift_hint === 1;
      wantsEl.className = up ? "up" : "down";
      var mark = document.createElement("span");
      mark.className = "mark";
      mark.textContent = up ? "▲" : "▼";
      wantsEl.appendChild(mark);
      wantsEl.appendChild(document.createTextNode(
        slope !== null ? "Wants gear " + want : "Wants gear " + want + " (not learned)"));
    }
  }

  /* ------------------------------------------------------------------ status line + banner */
  function drawStatus() {
    statusEl.textContent = "";
    if (!map) return;
    var state = document.createElement("b");
    state.textContent = map.status.toUpperCase();
    statusEl.appendChild(state);
    var n = map.gears.length;
    var rest = " · limiter " + (map.limiter_rpm ? map.limiter_rpm.toLocaleString("en-US") + " rpm" : "not found") +
      " · " + n + (n === 1 ? " gear" : " gears");
    statusEl.appendChild(document.createTextNode(rest));
    if (map.map_losses) {
      var lost = document.createElement("span");
      lost.className = "lost";
      lost.textContent = " · map lost ×" + map.map_losses;
      statusEl.appendChild(lost);
    }
  }

  function fitName() {
    var size = 18;
    nameEl.style.fontSize = size + "px";
    while (size > 9 && banner.scrollWidth > banner.clientWidth) {
      size -= 1;
      nameEl.style.fontSize = size + "px";
    }
  }

  function drawBanner() {
    if (!map) {
      nameEl.textContent = "";
      classEl.textContent = "";
      return;
    }
    nameEl.textContent = map.name || "Car " + map.car_id + " · tap to name";
    nameEl.className = map.name ? "" : "unnamed";
    classEl.textContent = map.car_pi ? (map.car_class + " " + map.car_pi).trim() : "";
    fitName();
  }

  /* ------------------------------------------------------------------ data */
  function pollMap() {
    if (document.visibilityState !== "visible") return;
    fetch("map.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
      .then(function (body) {
        if (body === mapText) return;
        var prev = map;
        mapText = body;
        map = JSON.parse(body);
        if (!prev || !map || prev.car_id !== map.car_id || prev.max_rpm !== map.max_rpm) lastForwardGear = 0;
        xMax = mapXMax();
        drawMap();
        drawStatus();
        drawBanner();
      })
      .catch(function () { /* the PC app is restarting; the WebSocket side reports no signal */ });
  }

  var ws = null, backoffMs = 500, retryTimer = null;
  function connect() {
    clearTimeout(retryTimer);
    retryTimer = null;
    if (ws) { ws.onclose = ws.onmessage = ws.onopen = null; try { ws.close(); } catch (e) { /* already gone */ } }
    var sock;
    try {
      sock = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    } catch (e) { ws = null; scheduleReconnect(); return; }
    ws = sock;
    sock.onopen = function () { backoffMs = 500; };
    sock.onmessage = function (ev) {
      try { tel = JSON.parse(ev.data); } catch (e) { return; }
      lastMsgAt = performance.now();
      drawLive();
    };
    sock.onclose = function () { if (ws === sock) { ws = null; scheduleReconnect(); } };
  }
  function scheduleReconnect() {
    if (retryTimer) return;
    retryTimer = setTimeout(connect, backoffMs);
    backoffMs = Math.min(backoffMs * 2, 5000);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "visible") return;
    pollMap();
    // A phone that slept can come back with a half-dead socket: reconnect unless data is flowing.
    if (!ws || ws.readyState !== WebSocket.OPEN || performance.now() - lastMsgAt > STALE_MS) {
      backoffMs = 500;
      connect();
    }
  });

  /* ------------------------------------------------------------------ naming a car */
  function setupEditor() {
    var dialog = document.getElementById("editor"), input = document.getElementById("name-input");
    var label = document.getElementById("name-label"), error = document.getElementById("name-error");
    var editingId = null;
    banner.addEventListener("click", function () {
      if (!map) return;
      editingId = map.car_id;
      label.textContent = "Name for car " + editingId + " (blank restores the list's name)";
      input.value = map.name || "";
      error.textContent = "";
      dialog.showModal();
      input.focus();
    });
    document.getElementById("name-cancel").addEventListener("click", function () { dialog.close(); });
    dialog.querySelector("form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      fetch("car_name", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ car_id: editingId, name: input.value })
      }).then(function (r) {
        return r.ok ? r.json() : r.text().then(function (t) { throw new Error(t); });
      }).then(function () {
        dialog.close();
        pollMap();
      }).catch(function (e) { error.textContent = "Not saved: " + e.message; });
    });
  }

  function setupFullscreen() {
    var btn = document.getElementById("fullscreen"), root = document.documentElement;
    var req = root.requestFullscreen || root.webkitRequestFullscreen;
    if (!req) { btn.hidden = true; return; }
    btn.addEventListener("click", function () {
      if (document.fullscreenElement || document.webkitFullscreenElement) {
        (document.exitFullscreen || document.webkitExitFullscreen).call(document);
      } else {
        var r = req.call(root);
        if (r && r.catch) r.catch(function () { /* user gesture/permission refused */ });
      }
    });
  }

  /* ------------------------------------------------------------------ boot */
  window.addEventListener("resize", function () { drawMap(); fitName(); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitName);
  setupEditor();
  setupFullscreen();
  drawMap();
  drawReadout(false);
  connect();
  pollMap();
  setInterval(pollMap, MAP_POLL_MS);
  setInterval(drawLive, 500);  // so a dead link still turns into "No signal"
})();
