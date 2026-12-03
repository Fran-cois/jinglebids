"""Model callers over plain HTTP (standard library only).

A caller is a function ``(model, system, prompt, max_tokens) -> (text, input_tokens, output_tokens)``.
Keys are read from environment variables by name and never logged.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
# OpenAI-compatible endpoint, from https://docs.verda.com/inference/quickstart/ (read 3 Dec 2026).
VERDA_URL = "https://inference.verda.com/v1/chat/completions"
VERDA_DEFAULT_MODEL = "kimi-k3-1-pro"
VERDA_MIN_MAX_TOKENS = 2000
USER_AGENT = "santa-claude-store-review/0.1 (Arctic Express hackathon)"


class ModelError(Exception):
    pass


def _post(url, headers, body, timeout=120, retries=4):
    data = json.dumps(body).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 529) and attempt < retries:
                try:
                    wait = float(e.headers.get("retry-after") or 2 ** attempt)
                except ValueError:
                    wait = 2 ** attempt
                time.sleep(min(wait, 30))
                continue
            raise ModelError(f"HTTP {e.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise ModelError(f"network error: {e}") from None


def anthropic_call(model, system, prompt, max_tokens=1024):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ModelError("ANTHROPIC_API_KEY is not set")
    out = _post(ANTHROPIC_URL,
                {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                {"model": model, "max_tokens": max_tokens, "temperature": 0, "system": system,
                 "messages": [{"role": "user", "content": prompt}]})
    text = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")
    usage = out.get("usage", {})
    return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


def verda_chat(body, timeout=240, retries=1):
    """POST an OpenAI-compatible chat completion body to Verda and return the parsed response."""
    key = os.environ.get("VERDA_INFERENCE_API_KEY")
    if not key:
        raise ModelError("Verda model not enabled: VERDA_INFERENCE_API_KEY is not set")
    try:
        return _post(VERDA_URL,
                     {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                      "User-Agent": USER_AGENT},
                     dict(body, temperature=0), timeout=timeout, retries=retries)
    except ModelError as e:
        raise ModelError(f"Verda model not enabled or not answering ({body.get('model')}): {e}") from None


def verda_call(model, system, prompt, max_tokens=1024):
    # Reasoning models spend completion tokens before answering: with 50 the answer was empty.
    out = verda_chat({"model": model, "max_tokens": max(max_tokens, VERDA_MIN_MAX_TOKENS),
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": prompt}]})
    choices = out.get("choices") or [{}]
    text = (choices[0].get("message") or {}).get("content") or ""
    usage = out.get("usage", {})
    return text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))


def parse_json(text):
    """Return the first JSON object found in a model answer, or raise ModelError."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    if start < 0:
        raise ModelError("no JSON object in model answer")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError as e:
                    raise ModelError(f"bad JSON in model answer: {e}") from None
    raise ModelError("unterminated JSON object in model answer")
