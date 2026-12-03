"""RuleSpec schema, strict validator and deterministic interpreter.

A RuleSpec is JSON:

    {"version": 1,
     "problem_id": "store-review",
     "items": {"<item_id>": [<rule>, ...], ...},
     "sources": [{"url": "https://...", "used_for": "..."}]}

For each item, rules run in order; the first verdict that is not "unsure" wins.
The default is "unsure". Rule types:

- host_suffix_in: {"type", "suffixes": [str], "verdict", "else"}
  The case URL host equals or ends with "." + a suffix -> verdict, otherwise else.
- page_role_present: {"type", "roles": [str], "verdict", "else"}
  A page with one of the roles exists and has non-empty text -> verdict, otherwise else.
- regex_any: {"type", "pattern": str (<= 200 chars), "target": "text" | "url" | "page_urls",
  "roles": [str] | null, "ignore_case": bool, "verdict", "else"}
- keywords_any: {"type", "keywords": [str], "roles": [str] | null, "verdict", "else"}
  Case-insensitive substring match on page text.
- model: {"type", "tier": "light" | "big", "prompt": str, "roles": [str] | null, "max_chars": int}
  Sends the prompt and an excerpt of the pages with those roles to the model tier;
  the model answers pass, fail or unsure.

"verdict" and "else" take pass, fail or unsure ("else" defaults to unsure).
Optional on every rule: "source_url" (where a list or constant came from) and "note".
"""
import re
from urllib.parse import urlparse

VERDICTS = ("pass", "fail", "unsure")
MAX_TEXT = 100_000
MAX_REGEX = 200
MAX_RULES = 30
MAX_PROMPT = 4000
MAX_LIST = 300
TIERS = ("light", "big")

_COMMON = {"type", "source_url", "note"}
_FIELDS = {
    "host_suffix_in": {"suffixes", "verdict", "else"},
    "page_role_present": {"roles", "verdict", "else"},
    "regex_any": {"pattern", "target", "roles", "ignore_case", "verdict", "else"},
    "keywords_any": {"keywords", "roles", "verdict", "else"},
    "model": {"tier", "prompt", "roles", "max_chars"},
}
_REQUIRED = {
    "host_suffix_in": {"suffixes", "verdict"},
    "page_role_present": {"roles", "verdict"},
    "regex_any": {"pattern", "verdict"},
    "keywords_any": {"keywords", "verdict"},
    "model": {"tier", "prompt"},
}


class SpecError(ValueError):
    pass


def _str_list(v, name, where):
    if not isinstance(v, list) or not v or len(v) > MAX_LIST or not all(isinstance(s, str) and s for s in v):
        raise SpecError(f"{where}: {name} must be a non-empty list of at most {MAX_LIST} non-empty strings")


def validate_rule(rule, where="rule"):
    if not isinstance(rule, dict):
        raise SpecError(f"{where}: a rule must be an object")
    t = rule.get("type")
    if t not in _FIELDS:
        raise SpecError(f"{where}: unknown rule type {t!r}")
    extra = set(rule) - _FIELDS[t] - _COMMON
    if extra:
        raise SpecError(f"{where}: unknown fields {sorted(extra)} for {t}")
    missing = _REQUIRED[t] - set(rule)
    if missing:
        raise SpecError(f"{where}: missing fields {sorted(missing)} for {t}")
    for k in ("verdict", "else"):
        if k in rule and rule[k] not in VERDICTS:
            raise SpecError(f"{where}: {k} must be one of {VERDICTS}")
    if "source_url" in rule and not (isinstance(rule["source_url"], str) and rule["source_url"].startswith(("http://", "https://"))):
        raise SpecError(f"{where}: source_url must be an http(s) URL")
    if "note" in rule and not isinstance(rule["note"], str):
        raise SpecError(f"{where}: note must be a string")
    roles = rule.get("roles")
    if roles is not None and t != "page_role_present":
        _str_list(roles, "roles", where)
    if t == "host_suffix_in":
        _str_list(rule["suffixes"], "suffixes", where)
    elif t == "page_role_present":
        _str_list(rule["roles"], "roles", where)
    elif t == "keywords_any":
        _str_list(rule["keywords"], "keywords", where)
    elif t == "regex_any":
        p = rule["pattern"]
        if not isinstance(p, str) or not p:
            raise SpecError(f"{where}: pattern must be a non-empty string")
        if len(p) > MAX_REGEX:
            raise SpecError(f"{where}: regex longer than {MAX_REGEX} characters")
        try:
            re.compile(p)
        except re.error as e:
            raise SpecError(f"{where}: invalid regex: {e}") from None
        if rule.get("target", "text") not in ("text", "url", "page_urls"):
            raise SpecError(f"{where}: target must be text, url or page_urls")
        if "ignore_case" in rule and not isinstance(rule["ignore_case"], bool):
            raise SpecError(f"{where}: ignore_case must be a boolean")
    elif t == "model":
        if rule["tier"] not in TIERS:
            raise SpecError(f"{where}: tier must be light or big")
        if not isinstance(rule["prompt"], str) or not rule["prompt"].strip() or len(rule["prompt"]) > MAX_PROMPT:
            raise SpecError(f"{where}: prompt must be a non-empty string of at most {MAX_PROMPT} characters")
        mc = rule.get("max_chars", 4000)
        if not isinstance(mc, int) or isinstance(mc, bool) or not 1 <= mc <= MAX_TEXT:
            raise SpecError(f"{where}: max_chars must be an integer from 1 to {MAX_TEXT}")


def validate_spec(spec, item_ids=None):
    """Raise SpecError unless spec is a valid RuleSpec. Returns the spec."""
    if not isinstance(spec, dict):
        raise SpecError("spec must be an object")
    extra = set(spec) - {"version", "problem_id", "items", "sources"}
    if extra:
        raise SpecError(f"unknown top-level fields {sorted(extra)}")
    if spec.get("version") != 1:
        raise SpecError("version must be 1")
    items = spec.get("items")
    if not isinstance(items, dict) or not items:
        raise SpecError("items must be a non-empty object")
    for item, rules in items.items():
        if item_ids is not None and item not in item_ids:
            raise SpecError(f"unknown item {item!r}")
        if not isinstance(rules, list):
            raise SpecError(f"items.{item} must be a list of rules")
        if len(rules) > MAX_RULES:
            raise SpecError(f"items.{item}: more than {MAX_RULES} rules")
        for i, r in enumerate(rules):
            validate_rule(r, f"items.{item}[{i}]")
    sources = spec.get("sources", [])
    if not isinstance(sources, list) or not all(
            isinstance(s, dict) and isinstance(s.get("url"), str) and s["url"].startswith(("http://", "https://"))
            for s in sources):
        raise SpecError("sources must be a list of objects with an http(s) url")
    return spec


def _host(url):
    h = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _pages(case, roles):
    return [p for p in case.pages if roles is None or p.role in roles]


def _text(p):
    return (p.text or "")[:MAX_TEXT]


def _clip(s, n=300):
    s = " ".join(str(s).split())
    return s[:n]


def run_rule(rule, case, model_fn=None):
    """Return (verdict, evidence, decided_by) for one rule on one case."""
    t = rule["type"]
    hit, miss = rule.get("verdict"), rule.get("else", "unsure")
    roles = rule.get("roles")
    if t == "host_suffix_in":
        host = _host(case.url)
        for s in rule["suffixes"]:
            s = s.lower().lstrip(".")
            if host == s or host.endswith("." + s):
                return hit, _clip(f"{host} matches {s}"), "rule"
        return miss, _clip(host), "rule"
    if t == "page_role_present":
        for p in case.pages:
            if p.role in rule["roles"] and (p.text or "").strip():
                return hit, _clip(p.url), "rule"
        return miss, "", "rule"
    if t == "regex_any":
        rx = re.compile(rule["pattern"], re.IGNORECASE if rule.get("ignore_case", True) else 0)
        target = rule.get("target", "text")
        if target == "url":
            hay = [(case.url, case.url[:MAX_TEXT])]
        elif target == "page_urls":
            hay = [(p.url, p.url[:MAX_TEXT]) for p in _pages(case, roles)]
        else:
            hay = [(p.url, _text(p)) for p in _pages(case, roles)]
        for src, h in hay:
            m = rx.search(h)
            if m:
                return hit, _clip(f"{m.group(0)} ({src})"), "rule"
        return miss, "", "rule"
    if t == "keywords_any":
        kws = [k.lower() for k in rule["keywords"]]
        for p in _pages(case, roles):
            low = _text(p).lower()
            for k in kws:
                if k in low:
                    return hit, _clip(f"{k} ({p.url})"), "rule"
        return miss, "", "rule"
    if t == "model":
        if model_fn is None:
            return "unsure", "no model available", ""
        cap = rule.get("max_chars", 4000)
        parts, used = [], 0
        for p in _pages(case, roles):
            if used >= cap:
                break
            chunk = _text(p)[: cap - used]
            parts.append(f"--- page role={p.role} url={p.url}\n{chunk}")
            used += len(chunk)
        excerpt = f"Case URL: {case.url}\n" + "\n".join(parts)
        verdict, evidence, model_id = model_fn(rule["tier"], rule["prompt"], excerpt)
        if verdict not in VERDICTS:
            verdict = "unsure"
        return verdict, _clip(evidence), model_id
    raise SpecError(f"unknown rule type {t!r}")


def run_item(rules, case, model_fn=None):
    """Run rules in order; the first answer that is not unsure wins."""
    last = ("unsure", "", "")
    for r in rules:
        v, ev, by = run_rule(r, case, model_fn)
        if v != "unsure":
            return v, ev, by
        if by and by != "rule":
            last = ("unsure", ev, by)
    return last


def interpret(spec, case, item_ids, model_fn=None):
    """Return {item: (verdict, evidence, decided_by)} for every item in item_ids."""
    return {item: run_item(spec["items"].get(item, []), case, model_fn) for item in item_ids}
