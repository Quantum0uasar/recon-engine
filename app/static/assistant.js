
(function () {
  var built = false, busy = false, ctrl = null, cur = null;
  var KEY = "recon_chat";
  var log, input, panel, fab, mic, hist = [];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function build() {
    if (built) return;
    built = true;
    fab = el("button", "ask-fab", "Ask");
    fab.setAttribute("aria-label", "Ask about this screen");
    panel = el("div", "ask-panel");
    panel.innerHTML =
      '<header class="ask-head"><span>Ask about this screen</span>' +
      '<span class="ask-hact"><button class="ask-new" type="button">New</button>' +
      '<button class="ask-x" type="button" aria-label="Close">&times;</button></span></header>' +
      '<div class="ask-log"></div>' +
      '<form class="ask-form"><button type="button" class="ask-mic" aria-label="Speak">Mic</button>' +
      '<input class="ask-in" placeholder="What does this screen do?" autocomplete="off">' +
      '<button type="submit">Send</button></form>';
    document.body.append(fab, panel);
    log = panel.querySelector(".ask-log");
    input = panel.querySelector(".ask-in");
    mic = panel.querySelector(".ask-mic");
    fab.addEventListener("click", toggle);
    panel.querySelector(".ask-x").addEventListener("click", toggle);
    panel.querySelector(".ask-form").addEventListener("submit", submit);
    mic.addEventListener("click", listen);
    panel.querySelector(".ask-new").addEventListener("click", reset);
    restore();
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && panel.classList.contains("on")) toggle();
    });
  }

  function toggle() {
    build();
    var on = panel.classList.toggle("on");
    fab.classList.toggle("on", on);
    if (on) input.focus();
    else { if (ctrl) ctrl.abort(); if (cur) cur.pause(); }
  }

  function save() {
    try { sessionStorage.setItem(KEY, JSON.stringify(hist.slice(-20))); } catch (e) {}
  }

  function restore() {
    var raw = null;
    try { raw = sessionStorage.getItem(KEY); } catch (e) {}
    if (!raw) return;
    try { hist = JSON.parse(raw) || []; } catch (e) { hist = []; }
    hist.forEach(function (m) {
      bubble(m.role === "user" ? "user" : "bot", m.content);
    });
  }

  function reset() {
    hist = [];
    try { sessionStorage.removeItem(KEY); } catch (e) {}
    log.innerHTML = "";
    if (cur) cur.pause();
    input.focus();
  }

  function bubble(role, text) {
    var b = el("div", "ask-bubble " + role, text);
    log.append(b);
    log.scrollTop = log.scrollHeight;
    return b;
  }

  function speakFallback(text) {
    if (!window.speechSynthesis) return;
    speechSynthesis.cancel();
    var u = new SpeechSynthesisUtterance(text);
    u.rate = 1.02;
    speechSynthesis.speak(u);
  }

  function play(b64, text, btn) {
    try {
      var bin = atob(b64), bytes = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      var url = URL.createObjectURL(new Blob([bytes], { type: "audio/mpeg" }));
      cur = new Audio(url);
      cur.onended = function () { btn.textContent = "Play"; URL.revokeObjectURL(url); };
      cur.play().then(function () { btn.textContent = "Pause"; })
        .catch(function () { btn.textContent = "Play"; speakFallback(text); });
    } catch (e) { speakFallback(text); }
  }

  function submit(e) {
    e.preventDefault();
    var q = input.value.trim();
    if (!q || busy) return;
    input.value = "";
    bubble("user", q);
    hist.push({ role: "user", content: q });
    save();
    busy = true;
    var wait = bubble("bot pending", "Thinking");
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();

    fetch("/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: hist.slice(-6), page: document.title }),
      signal: ctrl.signal
    })
      .then(function (r) { if (!r.ok) throw new Error("unavailable"); return r.json(); })
      .then(function (d) {
        wait.classList.remove("pending");
        wait.textContent = d.text;
        hist.push({ role: "assistant", content: d.text });
        save();
        if (d.audio) {
          var pb = el("button", "ask-play", "Play");
          pb.addEventListener("click", function () {
            if (cur && !cur.paused) { cur.pause(); pb.textContent = "Play"; return; }
            play(d.audio, d.text, pb);
          });
          wait.append(pb);
        }
        log.scrollTop = log.scrollHeight;
      })
      .catch(function (err) {
        if (err.name === "AbortError") return;
        wait.classList.remove("pending");
        wait.textContent = "Assistant unavailable. Check the server keys.";
      })
      .finally(function () { busy = false; });
  }

  function listen() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { input.placeholder = "Voice input needs Chrome"; return; }
    if (!window._rec) {
      window._rec = new SR();
      window._rec.lang = "en-CA";
      window._rec.onresult = function (ev) { input.value = ev.results[0][0].transcript; input.focus(); };
      window._rec.onend = function () { mic.classList.remove("on"); };
    }
    window._rec.start();
    mic.classList.add("on");
  }

  document.addEventListener("DOMContentLoaded", function () { build(); });
})();
