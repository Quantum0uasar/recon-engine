(function () {
  const KEY = "recon_tour";
  const steps = [
    { url: "/batches", sel: "h1", title: "Start here",
      body: "Every batch that arrives lands on this list. Each one carries an expected count and total from the source system." },
    { url: "/batches", sel: "table", title: "Read the status",
      body: "Grey means it has not been checked yet. Green means the control check passed. Purple means the numbers did not match and the batch is stopped." },
    { url: "/batches/1", sel: ".panel", title: "The control check",
      body: "This compares what actually arrived against what was expected. Any difference stops the batch before matching runs, so bad data never reaches the queue." },
    { url: "/queue", sel: "table", title: "The exception queue",
      body: "Anything that would not pair lands here, oldest service level first. High severity sits at the top." },
    { url: "/breaks/1", sel: ".stack", title: "Work the break",
      body: "Move it forward one step at a time. Escalating above the threshold needs a supervisor. Leave a note saying what you checked and what you changed." },
    { url: "/dashboard", sel: ".stats", title: "Watch the trend",
      body: "Match rate, open exposure, and aging. If the aging buckets grow, the queue is falling behind." },
    { url: "/guide", sel: "h1", title: "That is the loop",
      body: "The guide repeats all of this in plain English, with a glossary of every break type. Press Done to finish." }
  ];

  let idx = -1, ring, box, voice = false, target = null, cur = null;

  function make() {
    ring = document.createElement("div");
    ring.className = "tour-ring";
    box = document.createElement("div");
    box.className = "tour-box";
    box.innerHTML =
      '<p class="tour-count"></p><h3></h3><p class="tour-body"></p>' +
      '<div class="tour-foot"><button class="ghost" data-a="voice">Voice off</button>' +
      '<span class="tour-spacer"></span><button class="ghost" data-a="skip">Skip</button>' +
      '<button data-a="prev">Back</button><button data-a="next">Next</button></div>';
    document.body.append(ring, box);
    box.addEventListener("click", function (e) {
      var a = e.target.dataset.a;
      if (a === "next") return idx === steps.length - 1 ? end() : go(idx + 1);
      if (a === "prev") return go(idx - 1);
      if (a === "skip") return end();
      if (a === "voice") {
        voice = !voice;
        e.target.textContent = voice ? "Voice: on" : "Voice: off";
        if (voice) speak(steps[idx].body); else stopVoice();
      }
    });
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") end();
      if (e.key === "ArrowRight") idx < steps.length - 1 ? go(idx + 1) : end();
      if (e.key === "ArrowLeft" && idx > 0) go(idx - 1);
    });
  }

  function stopVoice() {
    if (cur) { cur.pause(); cur = null; }
    if (window.speechSynthesis) speechSynthesis.cancel();
  }

  function speak(text) {
    if (!voice) return;
    stopVoice();
    fetch("/speak", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text })
    })
      .then(function (r) { if (!r.ok) throw 0; return r.json(); })
      .then(function (d) {
        var bin = atob(d.audio), bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        cur = new Audio(URL.createObjectURL(new Blob([bytes], { type: "audio/mpeg" })));
        cur.play().catch(function () {});
      })
      .catch(function () {});
  }

  function place() {
    if (!target) return;
    var r = target.getBoundingClientRect();
    ring.style.cssText = "position:absolute;left:" + (r.left - 4) + "px;top:" + (r.top + scrollY - 4) +
      "px;width:" + (r.width + 8) + "px;height:" + (r.height + 8) + "px;";
    var h = box.offsetHeight || 170;
    var below = r.bottom + 12;
    var top = below + h < innerHeight - 12 ? below : Math.max(12, r.top - h - 12);
    var left = Math.min(Math.max(12, r.left), innerWidth - (box.offsetWidth || 320) - 12);
    box.style.cssText = "position:absolute;left:" + left + "px;top:" + (top + scrollY) + "px;";
  }

  function show() {
    var s = steps[idx];
    target = document.querySelector(s.sel) || document.querySelector("main");
    box.querySelector(".tour-count").textContent = (idx + 1) + " / " + steps.length;
    box.querySelector("h3").textContent = s.title;
    box.querySelector(".tour-body").textContent = s.body;
    box.querySelector('[data-a="prev"]').disabled = idx === 0;
    box.querySelector('[data-a="next"]').textContent = idx === steps.length - 1 ? "Done" : "Next";
    target.scrollIntoView({ block: "center", behavior: "smooth" });
    place();
    speak(s.body);
  }

  function go(i) {
    stopVoice();
    if (i < 0 || i >= steps.length) return;
    idx = i;
    sessionStorage.setItem(KEY, String(idx));
    if (location.pathname !== steps[i].url) {
      location.href = steps[i].url;
      return;
    }
    show();
  }

  function end() {
    sessionStorage.removeItem(KEY);
    stopVoice();
    if (window.speechSynthesis) speechSynthesis.cancel();
    if (ring) ring.remove();
    if (box) box.remove();
  }

  function start() {
    if (box) end();
    make();
    go(0);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = document.getElementById("tour-start");
    if (btn) btn.addEventListener("click", function (e) { e.preventDefault(); start(); });
    var saved = sessionStorage.getItem(KEY);
    if (saved === null) return;
    var i = Number(saved);
    if (steps[i] && location.pathname === steps[i].url) { make(); idx = i; show(); }
  });
})();
