/* The only audio output in the app. Chat and tour both play through this, so clips never overlap. */
(function () {
  "use strict";
  var PREF = "recon_voice";
  var SVG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"' +
    ' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">';
  var SPEAKER = '<path d="M11 5 6 9H3v6h3l5 4z"/>';
  var icons = {
    on: SVG + SPEAKER + '<path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>',
    off: SVG + SPEAKER + '<path d="m16 9 6 6M22 9l-6 6"/></svg>',
    mic: SVG + '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    play: SVG + '<path d="M7 5v14l11-7z" fill="currentColor"/></svg>',
    pause: SVG + '<path d="M8 5v14M16 5v14"/></svg>',
    loading: '<span class="audio-spin" aria-hidden="true"></span>'
  };

  var listeners = [];
  var generation = 0;      // bumped by every play and stop; older async work checks it and gives up
  var request = null, audio = null, url = null;
  var state = { key: null, status: "idle", message: "" };
  var enabled = false;
  try { enabled = localStorage.getItem(PREF) === "on"; } catch (e) {}

  function set(key, status, message) {
    state = { key: key, status: status, message: message || "" };
    listeners.forEach(function (fn) { fn(state); });
  }

  function release() {
    generation += 1;
    if (request) { request.abort(); request = null; }
    if (audio) {
      audio.onended = audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio = null;
    }
    if (url) { URL.revokeObjectURL(url); url = null; }
  }

  /* stop() stops everything; stop("reply") only stops audio that came from the chat. */
  function stop(source) {
    if (source && (!state.key || state.key.indexOf(source + ":") !== 0)) return;
    release();
    set(null, "idle");
  }

  function fail(key, message) {
    release();
    set(key, "error", message);
  }

  function start() {
    var mine = generation, key = state.key;
    set(key, "playing");
    audio.play().catch(function (err) {
      if (mine !== generation || err.name === "AbortError") return;
      if (err.name === "NotAllowedError") {
        set(key, "blocked", "Your browser blocked automatic playback. Select Play to listen.");
      } else {
        fail(key, "This audio could not be played.");
      }
    });
  }

  function play(source, id) {
    if (!enabled) return;
    release();
    var mine = generation, key = source + ":" + id;
    request = new AbortController();
    set(key, "loading");
    fetch("/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: source, id: String(id) }),
      signal: request.signal
    }).then(function (r) {
      if (!r.ok) return errorText(r, "Voice is unavailable right now.").then(function (m) { throw { shown: m }; });
      return r.blob();
    }).then(function (blob) {
      if (mine !== generation) return;
      request = null;
      url = URL.createObjectURL(blob);
      audio = new Audio(url);
      audio.onended = function () { set(key, "ended"); };
      audio.onerror = function () { fail(key, "This audio could not be played."); };
      start();
    }).catch(function (err) {
      if (mine !== generation) return;
      fail(key, err.shown || "Could not reach the server. Check your connection and try again.");
    });
  }

  function pause() {
    if (state.status !== "playing") return;
    audio.pause();
    set(state.key, "paused");
  }

  function resume() {
    if (enabled && (state.status === "paused" || state.status === "blocked")) start();
  }

  function replay() {
    if (!enabled || !audio) return;
    audio.currentTime = 0;
    start();
  }

  function toggle(source, id) {
    var status = statusOf(source, id);
    if (status === "loading") stop();
    else if (status === "playing") pause();
    else if (status === "paused" || status === "blocked") resume();
    else if (status === "ended") replay();
    else play(source, id);
  }

  function statusOf(source, id) {
    return state.key === source + ":" + id ? state.status : "idle";
  }

  function setEnabled(on) {
    enabled = on;
    try { localStorage.setItem(PREF, on ? "on" : "off"); } catch (e) {}
    if (on) set(state.key, state.status, state.message);
    else stop();
  }

  /* Resolve to a message that is safe and useful to show for a failed response. */
  function errorText(r, fallback) {
    return r.json().then(function (d) {
      return (d.error && d.error.message) || fallback;
    }, function () { return fallback; });
  }

  function paintToggle(btn) {
    btn.innerHTML = icons[enabled ? "on" : "off"] + "<span>Voice: " + (enabled ? "On" : "Off") + "</span>";
    btn.classList.toggle("on", enabled);
  }

  var LABELS = { loading: "Loading", playing: "Pause", paused: "Resume", ended: "Replay", error: "Try again" };

  function paintPlay(btn, note, source, id) {
    var status = statusOf(source, id);
    var icon = status === "loading" ? "loading" : status === "playing" ? "pause" : "play";
    btn.innerHTML = icons[icon] + "<span>" + (LABELS[status] || "Play") + "</span>";
    btn.disabled = !enabled;
    btn.title = !enabled ? "Turn Voice on to listen" : status === "loading" ? "Cancel loading" : "";
    btn.classList.toggle("on", status === "playing");
    var message = status === "idle" ? "" : state.message;
    if (note.textContent !== message) note.textContent = message;
  }

  window.addEventListener("pagehide", function () { stop(); });

  window.ReconAudio = {
    icons: icons, play: play, pause: pause, resume: resume, stop: stop, replay: replay, toggle: toggle,
    isEnabled: function () { return enabled; }, setEnabled: setEnabled,
    getState: function () { return state; },
    subscribe: function (fn) { listeners.push(fn); },
    errorText: errorText, paintToggle: paintToggle, paintPlay: paintPlay
  };
})();
