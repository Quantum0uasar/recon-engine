"""Plain-English assistant. OpenAI writes the text; ElevenLabs is the only voice."""
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from collections import OrderedDict, deque

import httpx
import openai
from openai import OpenAI

log = logging.getLogger("recon.assistant")

SYSTEM = """You are the guide inside recon-engine, a batch reconciliation tool for payments operations.
Explain in plain English, second person, two or three sentences maximum. No jargon without a gloss.
Be concrete about the screen the user is on. Never invent features that do not exist.
If asked what a break type means, define it in one sentence and say what the operator does next.
Do not use exclamation marks or bullet points."""

# Single source for the tour: rendered into the page and the only tour text that can be spoken.
TOUR_STEPS = [
    {"url": "/batches", "sel": "h1", "title": "Start here",
     "body": "Every batch that arrives lands on this list. Each one carries an expected count and total from the source system."},
    {"url": "/batches", "sel": "table", "title": "Read the status",
     "body": "Grey means it has not been checked yet. Green means the control check passed. Purple means the numbers did not match and the batch is stopped."},
    {"url": "/batches/1", "sel": ".panel", "title": "The control check",
     "body": "This compares what actually arrived against what was expected. Any difference stops the batch before matching runs, so bad data never reaches the queue."},
    {"url": "/queue", "sel": "table", "title": "The exception queue",
     "body": "Anything that would not pair lands here, oldest service level first. High severity sits at the top."},
    {"url": "/breaks/1", "sel": ".stack", "title": "Work the break",
     "body": "Move it forward one step at a time. Escalating above the threshold needs a supervisor. Leave a note saying what you checked and what you changed."},
    {"url": "/dashboard", "sel": ".stats", "title": "Watch the trend",
     "body": "Match rate, open exposure, and aging. If the aging buckets grow, the queue is falling behind."},
    {"url": "/guide", "sel": "h1", "title": "That is the loop",
     "body": "The guide repeats all of this in plain English, with a glossary of every break type. Press Done to finish."},
]

TEXT_MODEL = "gpt-4o-mini"
VOICE_MODEL = "eleven_flash_v2_5"
VOICE_SETTINGS = {"stability": 0.45, "similarity_boost": 0.75, "speed": 1.0}
VOICE_TIMEOUT = httpx.Timeout(20.0, connect=5.0)

MAX_SPEECH_CHARS = 1500
MAX_REPLIES = 500
MAX_CACHED_CLIPS = 64
CHAT_PER_MINUTE = 15
SPEECH_PER_MINUTE = 30
DAILY_CHAT_REQUESTS = 500
DAILY_SPEECH_CHARS = 20_000

# code -> (HTTP status, message that is safe to show a user)
ERRORS = {
    "text_config": (503, "The assistant is not configured correctly on this server. Ask an administrator to check its settings."),
    "text_credentials": (503, "The assistant could not sign in to its text provider. Ask an administrator to check its settings."),
    "text_quota": (503, "The assistant has used up its provider quota. Ask an administrator to review the account."),
    "text_model": (503, "The assistant's text model is not available to this server. Ask an administrator to check its settings."),
    "text_rate_limited": (503, "The assistant is busy. Wait a moment and try again."),
    "text_bad_request": (502, "The assistant could not process that question. Try rewording it."),
    "text_down": (503, "The assistant's text provider is not responding. Try again shortly."),
    "voice_config": (503, "Voice is not configured correctly on this server. Text answers still work."),
    "voice_credentials": (503, "Voice could not sign in to its provider. Text answers still work."),
    "voice_quota": (503, "Voice has used up its provider quota. Text answers still work."),
    "voice_inaccessible": (503, "The configured voice is not available to this server. Text answers still work."),
    "voice_rate_limited": (503, "Voice is busy. Wait a moment and try again."),
    "voice_bad_request": (502, "Voice could not read this text aloud."),
    "voice_down": (503, "The voice provider is not responding. Try again shortly."),
    "speech_not_found": (404, "This answer is no longer available to read aloud. Ask the question again to hear it."),
    "too_many_requests": (429, "Too many requests. Wait a minute and try again."),
    "daily_cap": (429, "The daily usage limit for this feature has been reached. Try again tomorrow."),
}


class AssistantError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code
        self.status, self.message = ERRORS[code]


# ---------- configuration ----------

def config_problem(name):
    """Describe what is wrong with a variable, never including its value."""
    raw = os.environ.get(name, "")
    if not raw.strip():
        return "is missing or empty"
    if raw.lstrip().startswith("="):
        return "starts with an extra '='"
    if any(c.isspace() for c in raw):
        return "contains whitespace"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", raw):
        return "contains unexpected characters, such as quotes"
    return None


def _setting(name, code):
    problem = config_problem(name)
    if problem:
        log.error("%s: %s %s", code, name, problem)
        raise AssistantError(code)
    return os.environ[name]


def log_config_problems():
    for name in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"):
        problem = config_problem(name)
        if problem:
            log.error("configuration: %s %s", name, problem)


# ---------- limits and stores ----------
# ponytail: in-process state, reset on restart and not shared between workers.
# Move to the database or Redis if this runs with more than one worker.

_lock = threading.Lock()
_hits = {}
_usage = {}
_replies = OrderedDict()
_clips = OrderedDict()


def reset_state():
    with _lock:
        for store in (_hits, _usage, _replies, _clips):
            store.clear()


def check_rate(bucket, client, per_minute):
    now = time.monotonic()
    with _lock:
        if len(_hits) > 1000:
            for key in [k for k, q in _hits.items() if now - q[-1] > 60]:
                del _hits[key]
        q = _hits.setdefault((bucket, client), deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_minute:
            raise AssistantError("too_many_requests")
        q.append(now)


def _spend(bucket, amount, cap):
    """Reserve usage before the paid call so parallel requests cannot pass the cap."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with _lock:
        used = _usage.get(bucket, (day, 0))
        total = (used[1] if used[0] == day else 0) + amount
        if total > cap:
            log.warning("daily_cap: %s", bucket)
            raise AssistantError("daily_cap")
        _usage[bucket] = (day, total)


def _put(store, key, value, limit):
    with _lock:
        store[key] = value
        store.move_to_end(key)
        while len(store) > limit:
            store.popitem(last=False)


# ---------- text ----------

def _openai_code(exc):
    if isinstance(exc, openai.APIConnectionError):  # includes timeouts
        return "text_down"
    if isinstance(exc, openai.APIStatusError):
        if exc.code == "insufficient_quota":
            return "text_quota"
        if exc.status_code in (401, 403):
            return "text_credentials"
        if exc.status_code == 404:
            return "text_model"
        if exc.status_code == 429:
            return "text_rate_limited"
        if exc.status_code < 500:
            return "text_bad_request"
    return "text_down"


def answer(messages, page):
    """Return (reply_id, text). Never touches the voice provider."""
    key = _setting("OPENAI_API_KEY", "text_config")
    _spend("chat", 1, DAILY_CHAT_REQUESTS)
    convo = [{"role": "system", "content": f"{SYSTEM}\n\nCurrent screen: {page or 'unknown'}"}]
    convo += [{"role": m["role"], "content": m["content"][:600]} for m in messages[-6:]]
    try:
        with OpenAI(api_key=key, timeout=20.0, max_retries=1) as client:
            r = client.chat.completions.create(
                model=TEXT_MODEL, messages=convo, max_tokens=180, temperature=0.4)
        text = (r.choices[0].message.content or "").strip() if r.choices else ""
    except openai.OpenAIError as exc:
        code = _openai_code(exc)
        # Class and status only: provider messages can echo part of the key.
        log.error("%s: %s status=%s", code, type(exc).__name__, getattr(exc, "status_code", None))
        raise AssistantError(code) from None
    if not text:
        log.error("text_down: empty completion")
        raise AssistantError("text_down")
    reply_id = secrets.token_urlsafe(12)
    _put(_replies, reply_id, text, MAX_REPLIES)
    return reply_id, text


# ---------- speech ----------

def speech_text(source, item_id):
    """Resolve a reference to text this server wrote. Clients never submit text to be spoken."""
    if source == "tour":
        if item_id.isascii() and item_id.isdigit() and int(item_id) < len(TOUR_STEPS):
            return TOUR_STEPS[int(item_id)]["body"]
    elif source == "reply":
        with _lock:
            text = _replies.get(item_id)
        if text:
            return text
    raise AssistantError("speech_not_found")


def _voice_failure(r):
    """Return (code, provider slug) for a failed ElevenLabs response."""
    try:
        detail = r.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    detail = detail if isinstance(detail, dict) else {}
    slugs = [s for s in (detail.get("code"), detail.get("status"))
             if isinstance(s, str) and re.fullmatch(r"[a-z0-9_]{1,64}", s)]
    seen = " ".join(slugs)
    status = r.status_code
    if "quota" in seen or "insufficient_credits" in seen:
        code = "voice_quota"
    elif "voice" in seen or "paid_plan_required" in seen:
        code = "voice_inaccessible"
    elif status == 401:
        code = "voice_credentials"
    elif status == 402:
        code = "voice_quota"
    elif status == 403:
        code = "voice_credentials"
    elif status == 404:
        code = "voice_inaccessible"
    elif status == 429:
        code = "voice_rate_limited"
    elif 400 <= status < 500:
        code = "voice_bad_request"
    else:
        code = "voice_down"
    return code, seen or "none"


def speak(text):
    """Return MP3 bytes in the configured ElevenLabs voice, or raise. There is no fallback voice."""
    key = _setting("ELEVENLABS_API_KEY", "voice_config")
    voice = _setting("ELEVENLABS_VOICE_ID", "voice_config")
    if len(text) > MAX_SPEECH_CHARS:
        log.error("voice_bad_request: text length %d over limit", len(text))
        raise AssistantError("voice_bad_request")
    digest = hashlib.sha256(
        json.dumps([voice, VOICE_MODEL, VOICE_SETTINGS, text], sort_keys=True).encode()).hexdigest()
    with _lock:
        if digest in _clips:
            _clips.move_to_end(digest)
            return _clips[digest]
    _spend("speech", len(text), DAILY_SPEECH_CHARS)
    try:
        r = httpx.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
            json={"text": text, "model_id": VOICE_MODEL, "voice_settings": VOICE_SETTINGS},
            headers={"xi-api-key": key, "accept": "audio/mpeg"}, timeout=VOICE_TIMEOUT)
    except httpx.HTTPError as exc:
        log.error("voice_down: %s", type(exc).__name__)
        raise AssistantError("voice_down") from None
    if r.status_code != 200:
        code, slug = _voice_failure(r)
        log.error("%s: status=%s provider_code=%s", code, r.status_code, slug)
        raise AssistantError(code)
    if not r.content or not r.headers.get("content-type", "").startswith("audio/"):
        log.error("voice_down: response was not audio")
        raise AssistantError("voice_down")
    _put(_clips, digest, r.content, MAX_CACHED_CLIPS)
    return r.content
