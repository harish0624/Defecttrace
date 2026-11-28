import time
from dotenv import dotenv_values
from google import genai
from google.genai import errors

vals = dotenv_values(".env", encoding="utf-8-sig")
key = vals["GEMINI_API_KEY"].strip().strip('"').strip("'")
client = genai.Client(api_key=key)

# 1. list models your key can use for text generation
flash = []
for m in client.models.list():
    if "generateContent" in (m.supported_actions or []):
        name = m.name.replace("models/", "")
        if "flash" in name:
            flash.append(name)
print("Flash models for your key:", flash)

# 2. try the preferred model first, then others, with retries
candidates = ["gemini-3.8-flash"] + [n for n in flash if n != "gemini-3.8-flash"][:4]
for name in candidates:
    for attempt in range(3):
        try:
            r = client.models.generate_content(model=name, contents="Say hello in 5 words")
            print("WORKS:", name, "->", r.text)
            raise SystemExit
        except errors.APIError as e:
            print(f"{name}, attempt {attempt + 1}: error {e.code}")
            time.sleep(3 * (attempt + 1))
print("No model answered. Try again in a few minutes.")