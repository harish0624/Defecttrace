"""Step 3a: one place that talks to the LLM.

Features
- Reads keys from .env FIRST, then environment variables, then Streamlit secrets; (so an old Windows system variable can't override it)
- Retries on 429/500/503/504 with backoff, then falls back to the next model
- Optional Groq backup (set GROQ_API_KEY) if every Gemini model is busy
- Disk cache (cache/ folder): same prompt -> same answer, instantly and for free.
  This is what makes the demo bullet-proof if the free quota runs out.

Usage:
    from src.llm import ask, ask_json
    text = ask("Say hello in 5 words")
    data = ask_json("Return {\"ok\": true} as JSON")

Test your setup:  python -m src.llm
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "cache"

# Put the model that worked for you first. Override with GEMINI_MODELS in .env (comma separated).
GEMINI_MODELS = [
    m.strip()
    for m in (os.getenv("GEMINI_MODELS") or "gemini-flash-lite-latest,gemini-flash-latest,gemini-3.8-flash").split(",")
    if m.strip()
]
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
RETRYABLE = {429, 500, 502, 503, 504}
RETRIES_PER_MODEL = 3

last_model_used = None  # handy for the UI footer: "answered by ..."


def _get_key(name: str) -> str:
    vals = dotenv_values(ROOT / ".env", encoding="utf-8-sig")
    value = vals.get(name) or os.environ.get(name) or ""
    if not value:                       # Streamlit Community Cloud: App settings -> Secrets
        try:
            import streamlit as st
            value = str(st.secrets.get(name, "")) if hasattr(st, "secrets") else ""
        except Exception:               # no secrets file configured
            value = ""
    return value.strip().strip('"').strip("'")


# ---------------------------------------------------------------- providers
def _call_gemini(model, system, prompt, json_mode, temperature):
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=_get_key("GEMINI_API_KEY"))
    config = types.GenerateContentConfig(
        system_instruction=system or None,
        temperature=temperature,
        response_mime_type="application/json" if json_mode else None,
    )
    resp = client.models.generate_content(model=model, contents=prompt, config=config)
    return resp.text or ""


def _call_groq(system, prompt, json_mode, temperature):
    import requests

    body = {
        "model": GROQ_MODEL,
        "temperature": temperature,
        "messages": ([{"role": "system", "content": system}] if system else [])
        + [{"role": "user", "content": prompt}],
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {_get_key('GROQ_API_KEY')}"},
        json=body,
        timeout=60,
    )
    if r.status_code != 200:
        err = RuntimeError(f"Groq {r.status_code}: {r.text[:200]}")
        err.code = r.status_code
        raise err
    return r.json()["choices"][0]["message"]["content"]


# ---------------------------------------------------------------- public API
def ask(prompt, system="", json_mode=False, temperature=0.2, use_cache=True):
    """Return the model's text answer. Raises RuntimeError only if every option failed."""
    global last_model_used
    cache_file = None
    if use_cache:
        digest = hashlib.sha256(json.dumps([system, prompt, json_mode]).encode()).hexdigest()[:24]
        CACHE_DIR.mkdir(exist_ok=True)
        cache_file = CACHE_DIR / f"{digest}.json"
        if cache_file.exists():
            hit = json.loads(cache_file.read_text(encoding="utf-8"))
            last_model_used = hit["model"] + " (cached)"
            return hit["text"]

    failures = []

    def _finish(text, model):
        global last_model_used
        last_model_used = model
        if cache_file is not None and text.strip():
            cache_file.write_text(json.dumps({"model": model, "text": text}), encoding="utf-8")
        return text

    if _get_key("GEMINI_API_KEY"):
        for model in GEMINI_MODELS:
            for attempt in range(RETRIES_PER_MODEL):
                try:
                    text = _call_gemini(model, system, prompt, json_mode, temperature)
                    if text.strip():
                        return _finish(text, model)
                    failures.append(f"{model}: empty answer")
                    break
                except Exception as e:  # noqa: BLE001 - we inspect the status code ourselves
                    code = getattr(e, "code", None)
                    failures.append(f"{model}: {code or type(e).__name__}")
                    if code in RETRYABLE:
                        time.sleep(2 * (attempt + 1))
                        continue
                    break  # 400/403/404 etc. -> this model won't work, try the next one

    if _get_key("GROQ_API_KEY"):
        for attempt in range(RETRIES_PER_MODEL):
            try:
                return _finish(_call_groq(system, prompt, json_mode, temperature), f"groq/{GROQ_MODEL}")
            except Exception as e:  # noqa: BLE001
                code = getattr(e, "code", None)
                failures.append(f"groq: {code or type(e).__name__}")
                if code in RETRYABLE:
                    time.sleep(2 * (attempt + 1))
                    continue
                break

    raise RuntimeError("All LLM options failed: " + "; ".join(failures))


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    return json.loads(text)


def ask_json(prompt, system="", temperature=0.2):
    """Like ask(), but returns parsed JSON. Retries once (uncached) if the model returns bad JSON."""
    text = ask(prompt, system=system, json_mode=True, temperature=temperature)
    try:
        return _parse_json(text)
    except json.JSONDecodeError:
        text = ask(
            prompt + "\n\nReturn ONLY valid JSON, no commentary, no markdown fences.",
            system=system, json_mode=True, temperature=0.0, use_cache=False,
        )
        return _parse_json(text)


if __name__ == "__main__":
    print("Gemini key found:", bool(_get_key("GEMINI_API_KEY")), "| Groq key found:", bool(_get_key("GROQ_API_KEY")))
    print("Models to try:", GEMINI_MODELS)
    print("Answer:", ask("Say hello in 5 words", use_cache=False))
    print("Answered by:", last_model_used)
    print("JSON test:", ask_json('Return a JSON object with one key "ok" set to true.'))
