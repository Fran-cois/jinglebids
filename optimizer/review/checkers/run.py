"""Entry point: review(site, variant) -> ReviewResult. Never raises."""
import os
import re
import time

from review.types import ITEMS, VERDICTS, ItemResult, ReviewResult, Usage
from review.checkers import llm, models
from review.checkers.items import ITEM_DEFS, ROLE_ORDER
from review.checkers.rules import review_rules, host_of

PAGE_CAP = 60_000
EXCERPT_CAP = 6_000
# Verda's default models reason before answering and the reasoning counts as output tokens.
A_MAX_TOKENS = {"anthropic": 1500, "verda": 8000}
ITEM_MAX_TOKENS = {"anthropic": 300, "verda": 2000}

SYSTEM = ("You review an online store before it may take payments through Creem, a merchant of record. "
          "Judge only from the page text given. Answer with JSON only, no prose.")

# Default callers; tests replace them with fakes through the `callers` argument.
DEFAULT_CALLERS = {"anthropic": llm.anthropic_call, "verda": llm.verda_call}

ITEM_KEYWORDS = {
    "own_domain": (),
    "product_live": ("coming soon", "waitlist", "launch", "sign up", "get started", "log in", "try",
                     "download", "buy", "start free"),
    "privacy_policy": ("privacy",),
    "terms_of_service": ("terms", "conditions", "legal"),
    "pricing_visible": ("pricing", "price", "plan", "$", "\u20ac", "\u00a3", "per month", "/mo"),
    "support_email": ("@", "email", "contact", "support", "mailto"),
    "acceptable_product": ("shipping", "cart", "size", "buy", "product", "sell", "shop", "order"),
}
ITEM_ROLES = {
    "product_live": ("home",), "privacy_policy": ("privacy",), "terms_of_service": ("terms",),
    "pricing_visible": ("pricing",), "support_email": ("contact",), "acceptable_product": ("home", "pricing"),
}


def strip_html(text):
    text = re.sub(r"<script\b[^>]*>.*?</script\s*>", " ", text, flags=re.I | re.S)
    return re.sub(r"<style\b[^>]*>.*?</style\s*>", " ", text, flags=re.I | re.S)


def ordered_pages(site):
    rank = {r: i for i, r in enumerate(ROLE_ORDER)}
    return sorted(site.pages, key=lambda p: rank.get(p.role, len(ROLE_ORDER)))


def pages_block(site, raw=False, cap=PAGE_CAP):
    parts, total = [], 0
    for p in ordered_pages(site):
        text = strip_html(p.text) if raw else p.text
        chunk = f"\n=== PAGE role={p.role} url={p.url} ===\n{text}\n"
        if total + len(chunk) > cap:
            chunk = chunk[: cap - total]
        parts.append(chunk)
        total += len(chunk)
        if total >= cap:
            break
    return "".join(parts)


def item_defs_text(items):
    return "\n".join(f"- {i}: pass means: {ITEM_DEFS[i]}" for i in items)


def excerpts(site, item, cap=EXCERPT_CAP):
    """Only the parts of the snapshot relevant to one item, at most `cap` characters."""
    out = [f"Site URL: {site.url} (host {host_of(site.url)})\n"]
    roles = ITEM_ROLES.get(item, ())
    pages = ordered_pages(site)
    for p in pages:
        if p.role in roles:
            out.append(f"\n=== {p.role} page {p.url} (start) ===\n{p.text[:1500]}\n")
    kws = ITEM_KEYWORDS.get(item, ())
    for p in pages:
        low = p.text.lower()
        spans = []
        for kw in kws:
            start = 0
            while len(spans) < 6:
                i = low.find(kw, start)
                if i < 0:
                    break
                spans.append((max(0, i - 200), i + 200))
                start = i + len(kw)
        spans.sort()
        merged = []
        for s, e in spans:
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
            else:
                merged.append((s, e))
        for s, e in merged[:8]:
            out.append(f"\n--- {p.role} {p.url} ---\n{p.text[s:e]}\n")
    return "".join(out)[:cap]


class _Usage:
    def __init__(self):
        self.rows = {}

    def add(self, provider, model, tin, tout):
        u = self.rows.setdefault((provider, model), Usage(provider=provider, model=model))
        u.calls += 1
        u.input_tokens += tin
        u.output_tokens += tout

    def list(self):
        return list(self.rows.values())


def _clean(item, d, decided_by):
    d = d if isinstance(d, dict) else {}
    v = str(d.get("verdict", "unsure")).strip().lower()
    return ItemResult(item=item, verdict=v if v in VERDICTS else "unsure",
                      evidence=str(d.get("evidence", ""))[:300], decided_by=decided_by)


def run_a(site, callers, usage, raw=False):
    prompt = (f"Store URL: {site.url}\n\nChecklist items:\n{item_defs_text(ITEMS)}\n\n"
              "For each item answer pass, fail or unsure (only if the pages do not let you decide), "
              "with a short evidence quote or URL (at most 300 characters).\n"
              'Answer exactly: {"items": {"<item_id>": {"verdict": "...", "evidence": "..."}, ...}}\n\n'
              f"Pages:\n{pages_block(site, raw=raw)}")
    provider, model = models.big()
    text, tin, tout = callers[provider](model, SYSTEM, prompt, A_MAX_TOKENS[provider])
    usage.add(provider, model, tin, tout)
    data = llm.parse_json(text)
    data = data.get("items", data)
    return {i: _clean(i, data.get(i), model) for i in ITEMS}


def ask_item(site, item, provider, model, callers, usage):
    prompt = (f"Checklist item {item}: pass means: {ITEM_DEFS[item]}\n\n"
              "Answer pass, fail, or unsure if the excerpts do not let you decide, with a short "
              'evidence quote. Answer exactly: {"verdict": "...", "evidence": "..."}\n\n'
              f"Excerpts from the site:\n{excerpts(site, item)}")
    text, tin, tout = callers[provider](model, SYSTEM, prompt, ITEM_MAX_TOKENS[provider])
    usage.add(provider, model, tin, tout)
    return _clean(item, llm.parse_json(text), model)


def run_c(site, callers, usage, light=None):
    light = light or models.light()
    big = models.big()
    items = review_rules(site)
    for item in ITEMS:
        if items[item].verdict != "unsure":
            continue
        res = ask_item(site, item, light[0], light[1], callers, usage)
        if res.verdict == "unsure":
            res = ask_item(site, item, big[0], big[1], callers, usage)
        items[item] = res
    return items


def _verda_model_ready(callers, model):
    if "verda" not in callers or callers["verda"] is not llm.verda_call:
        return True
    if not os.environ.get("VERDA_INFERENCE_API_KEY"):
        return False
    return True


def review(site, variant, callers=None):
    callers = dict(DEFAULT_CALLERS, **(callers or {}))
    usage = _Usage()
    t0 = time.monotonic()
    site_id = getattr(site, "site_id", "")
    try:
        if variant == "A":
            items = run_a(site, callers, usage)
        elif variant == "A_raw":
            items = run_a(site, callers, usage, raw=True)
        elif variant == "B":
            items = review_rules(site)
        elif variant == "C":
            items = run_c(site, callers, usage)
        elif variant == "D":
            model = os.environ.get("VERDA_MODEL", llm.VERDA_DEFAULT_MODEL)
            if not _verda_model_ready(callers, model):
                raise llm.ModelError("Verda model not enabled")
            items = run_c(site, callers, usage, light=("verda", model))
        else:
            raise ValueError(f"unknown variant {variant!r}")
        missing = [i for i in ITEMS if i not in items]
        if missing:
            raise ValueError(f"missing items {missing}")
        return ReviewResult(site_id=site_id, variant=variant, items=items, usage=usage.list(),
                            latency_s=round(time.monotonic() - t0, 3))
    except Exception as e:  # review() never raises
        return ReviewResult(site_id=site_id, variant=variant,
                            items={i: ItemResult(item=i, verdict="unsure") for i in ITEMS},
                            usage=usage.list(), latency_s=round(time.monotonic() - t0, 3),
                            error=f"{type(e).__name__}: {e}"[:500])


# ---------- any problem.json (second use case and later) ----------

def problem_system(problem):
    return ("You answer a checklist for one case. Task: " + problem["description"] +
            " Judge only from the page text given. Answer with JSON only, no prose.")


def run_a_problem(site, problem, callers, usage, raw=False):
    """Baseline A for any problem: the big model reads all pages and answers every item."""
    ids = [it["id"] for it in problem["items"]]
    defs = "\n".join(f"- {it['id']}: {it['question']}" for it in problem["items"])
    prompt = (f"Case URL: {site.url}\n\nChecklist items:\n{defs}\n\n"
              "For each item answer pass, fail or unsure (only if the pages do not let you decide), "
              "with a short evidence quote (at most 300 characters).\n"
              'Answer exactly: {"items": {"<item_id>": {"verdict": "...", "evidence": "..."}, ...}}\n\n'
              f"Pages:\n{pages_block(site, raw=raw)}")
    provider, model = models.big()
    text, tin, tout = callers[provider](model, problem_system(problem), prompt, A_MAX_TOKENS[provider])
    usage.add(provider, model, tin, tout)
    data = llm.parse_json(text)
    data = data.get("items", data)
    return {i: _clean(i, data.get(i), model) for i in ids}


def review_problem(site, variant, problem, callers=None):
    """review() for any problem.json: variants A and A_raw. Never raises."""
    callers = dict(DEFAULT_CALLERS, **(callers or {}))
    ids = [it["id"] for it in problem["items"]]
    usage = _Usage()
    t0 = time.monotonic()
    site_id = getattr(site, "site_id", "")
    try:
        if variant not in ("A", "A_raw"):
            raise ValueError(f"variant {variant!r} is not available for problem {problem['id']}")
        items = run_a_problem(site, problem, callers, usage, raw=variant == "A_raw")
        return ReviewResult(site_id=site_id, variant=variant, items=items, usage=usage.list(),
                            latency_s=round(time.monotonic() - t0, 3))
    except Exception as e:  # review_problem() never raises
        return ReviewResult(site_id=site_id, variant=variant,
                            items={i: ItemResult(item=i, verdict="unsure") for i in ids},
                            usage=usage.list(), latency_s=round(time.monotonic() - t0, 3),
                            error=f"{type(e).__name__}: {e}"[:500])
