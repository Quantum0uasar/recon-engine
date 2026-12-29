
"""Plain-English assistant with neural voice."""
import base64
import hashlib
import os
import threading

import httpx
from openai import OpenAI

SYSTEM = """You are the guide inside recon-engine, a batch reconciliation tool for payments operations.
Explain in plain English, second person, two or three sentences maximum. No jargon without a gloss.
Be concrete about the screen the user is on. Never invent features that do not exist.
If asked what a break type means, define it in one sentence and say what the operator does next.
Do not use exclamation marks or bullet points."""

VOICE_FALLBACK = "21m00Tcm4TlvDq8ikWAM"
_cache = {}
_lock = threading.Lock()


def _remember(key, value):
    with _lock:
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = value
    return value


def speak(text):
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        return None
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest in _cache:
        return _cache[digest]
    voice = os.environ.get("ELEVENLABS_VOICE_ID") or VOICE_FALLBACK
    payload = {
        "text": text[:800],
        "model_id": "eleven_flash_v2_5",
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.75, "speed": 1.0},
    }
    with httpx.Client(timeout=25) as client:
        r = client.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
            json=payload, headers={"xi-api-key": key, "accept": "audio/mpeg"})
        r.raise_for_status()
        return _remember(digest, base64.b64encode(r.content).decode())


def answer(messages, page):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY not set")
    client = OpenAI(api_key=key, timeout=20.0, max_retries=1)
    convo = [{"role": "system", "content": f"{SYSTEM}\n\nCurrent screen: {page or 'unknown'}"}]
    convo += [{"role": m["role"], "content": str(m["content"])[:600]} for m in messages[-6:]]
    r = client.chat.completions.create(
        model="gpt-4o-mini", messages=convo, max_tokens=180, temperature=0.4)
    text = (r.choices[0].message.content or "").strip()

    audio = None
    try:
        audio = speak(text)
    except Exception:
        try:
            a = client.audio.speech.create(
                model="gpt-4o-mini-tts", voice="alloy", input=text[:900],
                response_format="mp3")
            audio = base64.b64encode(getattr(a, "content", None) or a.read()).decode()
        except Exception:
            audio = None
    return text, audio
