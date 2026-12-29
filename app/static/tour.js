(function () {
  const KEY = "recon_tour";
  const steps = JSON.parse(document.getElementById("tour-steps").textContent);
  const voice = window.ReconAudio;

  let idx = -1, ring = null, box = null, target = null;

  function make() {
    ring = document.createElement("div");
    ring.className = "tour-ring";
    box = document.createElement("div");
    box.className = "tour-box";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-labelledby", "tour-title");
    box.innerHTML =
      '<div class="tour-top"><p class="tour-count"></p>' +
      '<button type="button" class="voice-toggle" data-a="voice"></button></div>' +
      '<h3 id="tour-title"></h3><p class="tour-body" aria-live="polite"></p>' +
      '<div class="audio-row"><button type="button" class="audio-play" data-a="play"></button>' +
      '<span class="audio-note" role="status"></span></div>' +
      '<div class="tour-foot"><button type="button" class="ghost" data-a="skip">Skip</button>' +
      '<span class="tour-spacer"></span><button type="button" class="ghost" data-a="prev">Back</button>' +
      '<button type="button" class="primary" data-a="next">Next</button></div>';
    document.body.append(ring, box);
    box.addEventListener("click", onClick);
  }

  function onClick(e) {
    const btn = e.target.closest("button");
    if (!btn) return;
    const a = btn.dataset.a;
    if (a === "next") next();
    else if (a === "prev") go(idx - 1);
    else if (a === "skip") end();
    else if (a === "play") voice.toggle("tour", idx);
    else if (a === "voice") {
      voice.setEnabled(!voice.isEnabled());
      voice.play("tour", idx);  // does nothing when voice is off
    }
  }

  function onKey(e) {
    if (!box) return;
    if (e.key === "Escape") return end();
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === "ArrowRight") next();
    if (e.key === "ArrowLeft") go(idx - 1);
  }

  function paint() {
    if (!box) return;
    voice.paintToggle(box.querySelector(".voice-toggle"));
    voice.paintPlay(box.querySelector(".audio-play"), box.querySelector(".audio-note"), "tour", idx);
    box.querySelector(".audio-row").hidden = !voice.isEnabled();
    place();
  }

  function place() {
    if (!box || !target) return;
    const r = target.getBoundingClientRect();
    ring.style.cssText = "left:" + (r.left - 4) + "px;top:" + (r.top + scrollY - 4) +
      "px;width:" + (r.width + 8) + "px;height:" + (r.height + 8) + "px;";
    const h = box.offsetHeight;
    const below = r.bottom + 12;
    const top = below + h < innerHeight - 12 ? below : Math.max(12, r.top - h - 12);
    const left = Math.max(12, Math.min(r.left, innerWidth - box.offsetWidth - 12));
    box.style.cssText = "left:" + left + "px;top:" + (top + scrollY) + "px;";
  }

  function show() {
    const s = steps[idx];
    target = document.querySelector(s.sel) || document.querySelector("main");
    box.querySelector(".tour-count").textContent = (idx + 1) + " / " + steps.length;
    box.querySelector("h3").textContent = s.title;
    box.querySelector(".tour-body").textContent = s.body;
    box.querySelector('[data-a="prev"]').disabled = idx === 0;
    const nextBtn = box.querySelector('[data-a="next"]');
    nextBtn.textContent = idx === steps.length - 1 ? "Done" : "Next";
    target.scrollIntoView({ block: "center", behavior: "smooth" });
    paint();
    nextBtn.focus({ preventScroll: true });
    voice.play("tour", idx);  // does nothing when voice is off
  }

  function next() {
    if (idx === steps.length - 1) end();
    else go(idx + 1);
  }

  function go(i) {
    if (!steps[i]) return;
    voice.stop();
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
    voice.stop();
    if (!box) return;
    ring.remove();
    box.remove();
    ring = box = target = null;
  }

  function start() {
    document.dispatchEvent(new Event("recon:tour-start"));
    end();
    make();
    go(0);
  }

  // Registered once per page. make() runs on every start, so it must not add global listeners.
  voice.subscribe(paint);
  window.addEventListener("scroll", place, true);
  window.addEventListener("resize", place);
  document.addEventListener("keydown", onKey);
  document.getElementById("tour-start").addEventListener("click", function (e) {
    e.preventDefault();
    start();
  });

  const saved = sessionStorage.getItem(KEY);
  if (saved !== null && steps[saved] && location.pathname === steps[saved].url) {
    make();
    idx = Number(saved);
    show();
  }
})();
