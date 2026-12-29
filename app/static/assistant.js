(function () {
  var KEY = "recon_chat";
  var voice = window.ReconAudio;
  var log, input, panel, fab, mic, micNote, rec = null, ctrl = null, hist = [];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function build() {
    fab = el("button", "ask-fab", "Ask");
    fab.type = "button";
    fab.setAttribute("aria-label", "Open AI Assistant");
    fab.setAttribute("aria-expanded", "false");
    panel = el("section", "ask-panel");
    panel.setAttribute("aria-label", "AI Assistant");
    panel.innerHTML =
      '<header class="ask-head"><span class="ask-title">AI Assistant</span>' +
      '<button class="voice-toggle" type="button"></button>' +
      '<button class="ask-new" type="button">New</button>' +
      '<button class="ask-x" type="button">Close</button></header>' +
      '<div class="ask-log" role="log" aria-live="polite"></div>' +
      '<p class="ask-micnote" role="status"></p>' +
      '<form class="ask-form"><button type="button" class="ask-mic" aria-label="Dictate a question" aria-pressed="false">' +
      voice.icons.mic + '</button>' +
      '<input class="ask-in" aria-label="Your question" placeholder="What does this screen do?" maxlength="600" autocomplete="off">' +
      '<button type="submit" class="primary">Send</button></form>';
    document.body.append(fab, panel);
    log = panel.querySelector(".ask-log");
    input = panel.querySelector(".ask-in");
    mic = panel.querySelector(".ask-mic");
    micNote = panel.querySelector(".ask-micnote");
    fab.addEventListener("click", toggle);
    panel.querySelector(".ask-x").addEventListener("click", toggle);
    panel.querySelector(".ask-new").addEventListener("click", reset);
    panel.querySelector(".ask-form").addEventListener("submit", submit);
    panel.querySelector(".voice-toggle").addEventListener("click", function () {
      voice.setEnabled(!voice.isEnabled());
    });
    log.addEventListener("click", function (e) {
      var btn = e.target.closest(".audio-play");
      if (btn) voice.toggle("reply", btn.dataset.id);
    });
    mic.addEventListener("click", listen);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && panel.classList.contains("on")) toggle();
    });
    voice.subscribe(paint);
    restore();
    paint();
  }

  function paint() {
    voice.paintToggle(panel.querySelector(".voice-toggle"));
    log.querySelectorAll(".audio-play").forEach(function (btn) {
      voice.paintPlay(btn, btn.nextElementSibling, "reply", btn.dataset.id);
    });
  }

  function toggle() {
    var on = panel.classList.toggle("on");
    fab.classList.toggle("on", on);
    fab.setAttribute("aria-expanded", String(on));
    if (on) {
      input.focus();
      log.scrollTop = log.scrollHeight;
    } else {
      voice.stop("reply");
      if (rec) rec.abort();
      fab.focus();
    }
  }

  function save() {
    try { sessionStorage.setItem(KEY, JSON.stringify(hist.slice(-20))); } catch (e) {}
  }

  function restore() {
    try { hist = JSON.parse(sessionStorage.getItem(KEY)) || []; } catch (e) { hist = []; }
    hist.forEach(function (m) {
      if (m.role === "user") bubble("user", m.content);
      else fillAnswer(bubble("bot", ""), m);
    });
  }

  function reset() {
    voice.stop();
    if (ctrl) { ctrl.abort(); ctrl = null; }
    if (rec) rec.abort();
    hist = [];
    try { sessionStorage.removeItem(KEY); } catch (e) {}
    log.textContent = "";
    micNote.textContent = "";
    input.focus();
  }

  function bubble(role, text) {
    var b = el("div", "ask-bubble " + role, text);
    log.append(b);
    log.scrollTop = log.scrollHeight;
    return b;
  }

  function fillAnswer(b, m) {
    b.className = "ask-bubble bot";
    b.textContent = m.content;
    if (!m.id) return;  // saved before answers had ids
    var row = el("div", "audio-row"), btn = el("button", "audio-play"), note = el("span", "audio-note");
    btn.type = "button";
    btn.dataset.id = m.id;
    note.setAttribute("role", "status");
    row.append(btn, note);
    b.append(row);
    voice.paintPlay(btn, note, "reply", m.id);
    log.scrollTop = log.scrollHeight;
  }

  function submit(e) {
    e.preventDefault();
    var q = input.value.trim();
    if (!q || ctrl) return;
    input.value = "";
    bubble("user", q);
    hist.push({ role: "user", content: q });
    save();
    var wait = bubble("bot pending", "Thinking");
    var mine = ctrl = new AbortController();

    fetch("/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: hist.slice(-6).map(function (m) { return { role: m.role, content: m.content }; }),
        page: document.title.slice(0, 120)
      }),
      signal: mine.signal
    }).then(function (r) {
      if (!r.ok) {
        return voice.errorText(r, "The assistant could not answer. Try again.").then(function (m) { throw { shown: m }; });
      }
      return r.json();
    }).then(function (d) {
      if (mine !== ctrl) return;
      var m = { role: "assistant", content: d.text, id: d.id };
      hist.push(m);
      save();
      fillAnswer(wait, m);
    }).catch(function (err) {
      if (mine !== ctrl) return;  // New was pressed
      wait.className = "ask-bubble bot error";
      wait.textContent = err.shown || "Could not reach the server. Check your connection and try again.";
    }).finally(function () {
      if (mine === ctrl) ctrl = null;
    });
  }

  function micState(on) {
    mic.classList.toggle("on", on);
    mic.setAttribute("aria-pressed", String(on));
  }

  /* Dictation only fills the input box. It never touches audio output. */
  function listen() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { micNote.textContent = "Dictation is not supported in this browser."; return; }
    if (mic.classList.contains("on")) { rec.stop(); return; }
    if (!rec) {
      rec = new SR();
      rec.lang = "en-CA";
      rec.onresult = function (ev) { input.value = ev.results[0][0].transcript; input.focus(); };
      rec.onend = function () { micState(false); };
      rec.onerror = function (ev) {
        if (ev.error === "aborted") return;
        micNote.textContent = ev.error === "not-allowed"
          ? "Microphone access is blocked. Allow it in your browser settings."
          : "Dictation did not catch that. Try again.";
      };
    }
    micNote.textContent = "";
    try { rec.start(); micState(true); } catch (e) { micNote.textContent = "Dictation is still stopping. Try again."; }
  }

  build();
})();
