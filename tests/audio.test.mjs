// Runs the real audio-controller.js against fake browser APIs. No network, no audio device.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(`../app/static/${name}`, import.meta.url), "utf8");
const source = read("audio-controller.js");
const settle = () => new Promise((resolve) => setImmediate(resolve));

function load(stored = {}) {
  const env = { requests: [], clips: [], live: new Set(), playError: null, stored, events: {} };
  class Audio {
    constructor(url) { this.url = url; this.playing = false; this.currentTime = 0; env.clips.push(this); }
    play() {
      if (env.playError) return Promise.reject(Object.assign(new Error("x"), { name: env.playError }));
      this.playing = true;
      return Promise.resolve();
    }
    pause() { this.playing = false; }
    removeAttribute() {}
  }
  const window = { addEventListener: (name, fn) => { env.events[name] = fn; } };
  let n = 0;
  vm.runInNewContext(source, {
    window, Audio, AbortController,
    localStorage: { getItem: (k) => stored[k] ?? null, setItem: (k, v) => { stored[k] = v; } },
    URL: {
      createObjectURL: () => { const u = `blob:${n++}`; env.live.add(u); return u; },
      revokeObjectURL: (u) => env.live.delete(u),
    },
    // Deliberately ignores abort, so tests prove stale responses are dropped even if they arrive.
    fetch: (url, opts) => new Promise((resolve, reject) => {
      env.requests.push({
        body: JSON.parse(opts.body), signal: opts.signal, reject,
        ok: () => resolve({ ok: true, blob: async () => ({}) }),
        fail: (body) => resolve({ ok: false, json: async () => { if (!body) throw new Error(); return body; } }),
      });
    }),
  });
  env.audio = window.ReconAudio;
  env.playing = () => env.clips.filter((c) => c.playing).length;
  env.status = () => env.audio.getState().status;
  env.begin = async (src, id) => { env.audio.toggle(src, id); env.requests.at(-1).ok(); await settle(); };
  return env;
}

test("voice defaults off and nothing is requested", () => {
  const env = load();
  assert.equal(env.audio.isEnabled(), false);
  env.audio.play("tour", 0);
  env.audio.toggle("reply", "a");
  assert.equal(env.requests.length, 0);
});

test("preference persists across page loads", () => {
  const stored = {};
  load(stored).audio.setEnabled(true);
  assert.equal(load(stored).audio.isEnabled(), true);
  load(stored).audio.setEnabled(false);
  assert.equal(load(stored).audio.isEnabled(), false);
});

test("play, pause, resume, end and replay use one request", async () => {
  const env = load({ recon_voice: "on" });
  env.audio.toggle("reply", "a");
  assert.equal(env.status(), "loading");
  assert.deepEqual(env.requests[0].body, { source: "reply", id: "a" });
  env.requests[0].ok();
  await settle();
  assert.equal(env.status(), "playing");
  env.audio.toggle("reply", "a");
  assert.equal(env.status(), "paused");
  assert.equal(env.playing(), 0);
  env.audio.toggle("reply", "a");
  assert.equal(env.status(), "playing");
  env.clips[0].onended();
  assert.equal(env.status(), "ended");
  env.audio.toggle("reply", "a");
  assert.equal(env.status(), "playing");
  assert.equal(env.requests.length, 1);
});

test("a second clip stops the first and frees its URL", async () => {
  const env = load({ recon_voice: "on" });
  await env.begin("reply", "a");
  await env.begin("tour", 1);
  assert.equal(env.playing(), 1);
  assert.equal(env.clips[0].playing, false);
  assert.equal(env.live.size, 1);
});

test("Voice Off stops audio at once", async () => {
  const env = load({ recon_voice: "on" });
  await env.begin("tour", 0);
  env.audio.setEnabled(false);
  assert.equal(env.playing(), 0);
  assert.equal(env.status(), "idle");
  assert.equal(env.live.size, 0);
});

test("a response that arrives after Voice Off never plays", async () => {
  const env = load({ recon_voice: "on" });
  env.audio.play("tour", 0);
  env.audio.setEnabled(false);
  assert.equal(env.requests[0].signal.aborted, true);
  env.requests[0].ok();
  await settle();
  assert.equal(env.clips.length, 0);
  env.audio.setEnabled(true);
  await settle();
  assert.equal(env.clips.length, 0);
});

test("a stale response cannot replace a newer clip", async () => {
  const env = load({ recon_voice: "on" });
  env.audio.play("tour", 0);
  env.audio.play("tour", 1);
  env.requests[1].ok();
  await settle();
  env.requests[0].ok();
  await settle();
  assert.equal(env.clips.length, 1);
  assert.equal(env.audio.getState().key, "tour:1");
});

test("closing chat leaves tour audio alone; page exit stops everything", async () => {
  const env = load({ recon_voice: "on" });
  await env.begin("tour", 0);
  env.audio.stop("reply");
  assert.equal(env.playing(), 1);
  env.events.pagehide();
  assert.equal(env.playing(), 0);
});

test("blocked autoplay waits for a click and does not buy audio again", async () => {
  const env = load({ recon_voice: "on" });
  env.playError = "NotAllowedError";
  await env.begin("tour", 0);
  assert.equal(env.status(), "blocked");
  env.playError = null;
  env.audio.toggle("tour", 0);
  await settle();
  assert.equal(env.status(), "playing");
  assert.equal(env.requests.length, 1);
});

test("errors show the server message, and can be retried", async () => {
  const env = load({ recon_voice: "on" });
  env.audio.play("reply", "a");
  env.requests[0].fail({ error: { code: "voice_quota", message: "Quota used up." } });
  await settle();
  assert.equal(env.status(), "error");
  assert.equal(env.audio.getState().message, "Quota used up.");
  env.audio.toggle("reply", "a");
  env.requests[1].fail(null);
  await settle();
  assert.match(env.audio.getState().message, /unavailable/);
  env.audio.toggle("reply", "a");
  env.requests[2].reject(new TypeError("network"));
  await settle();
  assert.match(env.audio.getState().message, /Could not reach/);
});

test("no script uses a browser voice or its own player", () => {
  for (const name of ["audio-controller.js", "assistant.js", "tour.js", "onboarding.js"]) {
    assert.doesNotMatch(read(name), /speechSynthesis|SpeechSynthesisUtterance/);
    if (name !== "audio-controller.js") assert.doesNotMatch(read(name), /new Audio\(/);
  }
});
