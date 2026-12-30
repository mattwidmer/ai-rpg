"""llm.py — the one shared LLM client for V5.

Every module that needs a model call imports this file (no per-system copies).
Config lives at the top: the llama.cpp server, the default model, and the
shared call log. generate() takes an optional `model` override so the
pregeneration harness can point at a stronger model without touching the
game's default.

Invariants:
- Stateless: every call reassembles prompt + system from scratch (the server
  caps prompts at 51200 tokens).
- Every call is appended to LOG_PATH (full input and output).
- Returns {"thinking": str | None, "text": str}.
"""

import datetime
import json
import os
import requests
from pathlib import Path

HERE = Path(__file__).parent


def _load_dotenv():
    """Read KEY=VALUE lines from .env next to this file (if present) into
    os.environ, without overriding variables already set. The .env file is
    chmod-600 and gitignored; the game never writes it."""
    env_path = HERE / ".env"
    if not env_path.exists():
        return
    try:
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except OSError:
        pass


_load_dotenv()

SERVER_URL = "http://127.0.0.1:8000"
# API key comes from the environment (AI_RPG_API_KEY), never from source.
# Set it in the shell, or in a .env file next to llm.py (chmod 600, not
# committed); _load_dotenv below reads that file if the variable is unset.
API_KEY    = os.environ.get("AI_RPG_API_KEY", "")
# Served by the radiance gateway (2.8.0): qwen4-35b, 262144 context.
# Thinking is OFF by default; sampling params agreed for the January release.
# Radiance accepts the full legacy payload (id_slot, chat_template_kwargs).
MODEL      = "qwen4-35b"
LOG_PATH   = str(HERE / "llm_log.jsonl")
SLOT_ID    = 0          # pinned server slot
TIMEOUT    = 300


def generate(prompt, *, model=None, use_reasoning=False, system=None,
             temperature=0.7, top_p=0.80, top_k=20, min_p=0.0,
             repeat_penalty=1.0, presence_penalty=1.5, max_tokens=None,
             json_mode=False):
    """One prompt in, one completion out.

    Hybrid reasoning: use_reasoning=True only *permits* thinking — the model
    may still answer directly, in which case reply["thinking"] is None.
    `model` overrides MODEL for this call (the pregeneration harness uses it
    to point at a stronger model)."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model or MODEL,
        "messages": messages,
        "stream": False,
        "id_slot": SLOT_ID,
        "temperature": temperature,
        "top_p": top_p,
        "top_k": top_k,
        "min_p": min_p,
        "repeat_penalty": repeat_penalty,
        "presence_penalty": presence_penalty,
        # Thinking toggle (off for play; pregeneration may opt in):
        "chat_template_kwargs": {"enable_thinking": use_reasoning},
    }
    if json_mode:
        # Server-enforced JSON output: the model cannot emit non-JSON.
        payload["response_format"] = {"type": "json_object"}
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    r = requests.post(
        f"{SERVER_URL}/v1/chat/completions",
        headers={"Authorization": f"Bearer {API_KEY}"},
        json=payload,
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    msg = r.json()["choices"][0]["message"]

    thinking = msg.get("reasoning_content") or None
    text = (msg.get("content") or "").strip()

    entry = {
        "time": datetime.datetime.now().isoformat(),
        "model": payload["model"],
        "system": system,
        "prompt": prompt,
        "params": {"use_reasoning": use_reasoning, "temperature": temperature,
                   "max_tokens": max_tokens, "json_mode": json_mode},
        "thinking": thinking,
        "text": text,
    }
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")

    return {"thinking": thinking, "text": text}


if __name__ == "__main__":
    reply = generate("What is 27 * 43? Answer with the number only.")
    print(reply["text"])
