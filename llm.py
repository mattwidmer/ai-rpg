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
import requests
from pathlib import Path

HERE = Path(__file__).parent

SERVER_URL = "http://100.111.82.35:8080"
API_KEY    = "sk-local-0915d4b965142f8d7c97e8ad5e4"
# Served by llama-server on matthew-desktop-2: Nemotron-3.5-Bolt-E4B Q4_K_M,
# full GPU offload, Q8_0 KV caches, 51200 context.
MODEL      = "/home/matthew/Downloads/Nemotron-3.5-Bolt-E4B-Q4_K_M.gguf"
LOG_PATH   = str(HERE / "llm_log.jsonl")
SLOT_ID    = 0          # pinned llama-server slot
TIMEOUT    = 300


def generate(prompt, *, model=None, use_reasoning=True, system=None,
             temperature=0.1, top_p=0.95, top_k=40, min_p=0.05,
             repeat_penalty=1.1, presence_penalty=1.5, max_tokens=None):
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
        # The real thinking toggle for this GGUF chat template:
        "chat_template_kwargs": {"enable_thinking": use_reasoning},
    }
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
                   "max_tokens": max_tokens},
        "thinking": thinking,
        "text": text,
    }
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")

    return {"thinking": thinking, "text": text}


if __name__ == "__main__":
    reply = generate("What is 27 * 43? Answer with the number only.")
    print(reply["text"])
