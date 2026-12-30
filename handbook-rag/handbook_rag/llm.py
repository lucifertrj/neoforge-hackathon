"""Calls a free local model through Ollama."""
import json
import sys
import urllib.error
import urllib.request

from . import config

URL = "http://localhost:11434/api/chat"


def complete(system, user, max_tokens=1024):
    body = {
        "model": config.LLM_MODEL,
        "stream": False,
        "options": {"num_predict": max_tokens, "num_ctx": 8192, "temperature": 0},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    request = urllib.request.Request(
        URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return json.load(response)["message"]["content"].strip()
    except urllib.error.URLError as error:
        sys.exit(f"Ollama error: {error}. Is Ollama running, and did you run: ollama pull {config.LLM_MODEL}")
