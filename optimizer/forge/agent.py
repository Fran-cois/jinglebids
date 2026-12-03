"""Forge agent: a tool-use loop with the big model that writes, tests and submits a RuleSpec."""
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from review.checkers import llm

from . import REPO, ROOT, agent_model, bare_model, cost_usd, load_prices, tier_model
from . import dsl
from . import keenable as keenable_mod
from .run import create_message, default_call, review

MAX_TOKENS = 6000
# Verda's reasoning models count reasoning in completion tokens, so the answer needs more room.
OPENAI_MAX_TOKENS = 12000
MISTAKES_SHOWN = 25


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- problem and development data ----------

def data_dir(problem):
    """Folder with sites.csv, labels.json and snapshots/ for this problem (None means review/data)."""
    return REPO / problem["data_dir"] if problem.get("data_dir") else None


def load_problem(path, fixture=False):
    problem = json.loads(Path(path).read_text())
    sites_csv = REPO / "review" / "data" / "sites.csv"
    if data_dir(problem) is not None:
        sites_csv = data_dir(problem) / "sites.csv"
    if not fixture and data_dir(problem) is not None and sites_csv.exists():
        with sites_csv.open() as f:
            ids = [r["site_id"] for r in csv.DictReader(f) if r.get("split") == "dev"]
        if ids:
            problem["dev_case_ids"] = ids
    elif not fixture and problem.get("dev_case_source", "").startswith("review/data/sites.csv") and sites_csv.exists():
        with sites_csv.open() as f:
            ids = [r["site_id"] for r in csv.DictReader(f) if r.get("split") == "dev"]
        if ids:
            problem["dev_case_ids"] = ids
    return problem


def local_grade(result, labels):
    lab = labels.get(result.site_id, {})
    correct = {i: (r.verdict != "unsure" and r.verdict == lab.get(i)) for i, r in result.items.items()}
    n_unsure = sum(r.verdict == "unsure" for r in result.items.values())
    return {"correct": correct, "n_correct": sum(correct.values()), "n_unsure": n_unsure,
            "all_correct": all(correct.values())}


def load_dev(problem, fixture=False):
    """Return (cases, labels, grade_fn, source_name)."""
    if fixture:
        from .fixture import fake_labels, fake_sites
        return fake_sites(), fake_labels(), local_grade, "fixture"
    from review.data.loader import load_labels, load_sites
    try:
        from review.score.grader import grade
    except ImportError:
        grade = local_grade
    ids = set(problem["dev_case_ids"])
    folder = data_dir(problem)
    if folder is not None:
        from functools import partial
        item_ids = tuple(it["id"] for it in problem["items"])
        cases = [s for s in load_sites("dev", "keenable", folder) if s.site_id in ids]
        return cases, load_labels(folder), partial(grade, items=item_ids), problem["data_dir"]
    cases = [s for s in load_sites("dev", "keenable") if s.site_id in ids]
    return cases, load_labels(), grade, "review.data"


def case_overview(cases, head=160):
    out = []
    for c in cases:
        pages = [{"role": p.role, "url": p.url, "chars": len(p.text or ""),
                  "head": " ".join((p.text or "").split())[:head]} for p in c.pages]
        out.append({"case_id": c.site_id, "url": c.url, "pages": pages, "fetch_errors": list(c.fetch_errors)})
    return out


# ---------- evaluation ----------

def evaluate(spec, cases, labels, grade_fn, item_ids, call, prices=None):
    """Run the spec on every case and return measured metrics plus a list of mistakes."""
    prices = prices if prices is not None else load_prices()
    correct = {i: 0 for i in item_ids}
    unsure = {i: 0 for i in item_ids}
    calls, cost, cost_known, lat, mistakes, errors = 0, 0.0, True, [], [], []
    by_tier = {}
    for c in cases:
        r = review(c, None, variant="F", call=call, spec=spec, item_ids=item_ids)
        if r.error:
            errors.append(f"{c.site_id}: {r.error}")
        g = grade_fn(r, labels)
        lat.append(r.latency_s)
        for u in r.usage:
            calls += u.calls
            by_tier[u.model] = by_tier.get(u.model, 0) + u.calls
            cu = cost_usd(u.model, u.input_tokens, u.output_tokens, prices)
            if cu is None:
                cost_known = False
            else:
                cost += cu
        for i in item_ids:
            ir = r.items[i]
            unsure[i] += ir.verdict == "unsure"
            if g["correct"].get(i):
                correct[i] += 1
            elif len(mistakes) < MISTAKES_SHOWN:
                mistakes.append({"case_id": c.site_id, "item": i, "expected": labels.get(c.site_id, {}).get(i),
                                 "got": ir.verdict, "decided_by": ir.decided_by, "evidence": ir.evidence[:160]})
    n = max(len(cases), 1)
    return {
        "n_cases": len(cases),
        "item_accuracy": {i: round(correct[i] / n, 4) for i in item_ids},
        "unsure_rate": {i: round(unsure[i] / n, 4) for i in item_ids},
        "mean_item_accuracy": round(sum(correct.values()) / (n * len(item_ids)), 4),
        "model_calls": calls,
        "model_calls_by_model": by_tier,
        "cost_usd": round(cost, 6) if cost_known else None,
        "cost_per_case_usd": round(cost / n, 6) if cost_known else None,
        "max_latency_s": round(max(lat), 4) if lat else 0.0,
        "mean_latency_s": round(sum(lat) / n, 4),
        "errors": errors[:5],
        "mistakes": mistakes,
    }


def score_key(metrics, floor):
    meets = sum(a >= floor for a in metrics["item_accuracy"].values())
    cost = metrics["cost_usd"] if metrics["cost_usd"] is not None else float("inf")
    return (meets, metrics["mean_item_accuracy"], -cost, -metrics["max_latency_s"])


# ---------- tools ----------

SPEC_PARAM = {"type": "object", "description": "A RuleSpec object (see the RuleSpec reference)."}


def tool_defs(keenable_on):
    tools = []
    if keenable_on:
        tools += [
            {"name": "keenable_search", "description": "Search the web with Keenable. Returns title, url and snippet per result.",
             "input_schema": {"type": "object", "properties": {
                 "query": {"type": "string", "description": "Describe the page you want, in plain words."},
                 "site": {"type": "string", "description": "Optional domain to restrict results to."},
                 "max_results": {"type": "integer", "minimum": 1, "maximum": 10}}, "required": ["query"]}},
            {"name": "keenable_fetch", "description": "Fetch one page as clean Markdown with Keenable.",
             "input_schema": {"type": "object", "properties": {
                 "url": {"type": "string"},
                 "max_chars": {"type": "integer", "minimum": 500, "maximum": 12000}}, "required": ["url"]}},
        ]
    tools += [
        {"name": "evaluate_spec", "description": "Run a RuleSpec on the development cases and return per-item accuracy, unsure rate, model calls, cost, latency and mistakes. Counts as one iteration.",
         "input_schema": {"type": "object", "properties": {"spec": SPEC_PARAM}, "required": ["spec"]}},
        {"name": "submit_spec", "description": "Submit the final RuleSpec. Ends the run if the spec is valid.",
         "input_schema": {"type": "object", "properties": {"spec": SPEC_PARAM, "notes": {"type": "string"}}, "required": ["spec"]}},
    ]
    return tools


def openai_tools(tools):
    """The same tools in the OpenAI function-calling shape."""
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in tools]


class Forge:
    def __init__(self, problem, keenable_on, max_iterations, budget_usd, out_dir, fixture=False,
                 client=None, model_call=None, keenable=None, cases=None, agent_model_ref=None):
        self.problem = problem
        self.item_ids = tuple(it["id"] for it in problem["items"])
        self.keenable_on = keenable_on
        self.max_iterations = max_iterations
        self.budget = budget_usd
        self.out = Path(out_dir)
        self.fixture = fixture
        self.client = client
        self.agent_model = agent_model_ref or agent_model()
        self.agent_provider = self.agent_model.split(":", 1)[0]
        self.agent_bare = bare_model(self.agent_model)
        self.agent_cost_known = True
        self.model_call = model_call or default_call
        self.keenable = keenable or keenable_mod
        self.prices = load_prices()
        if cases is None:
            cases = load_dev(problem, fixture)
        self.cases, self.labels, self.grade_fn, self.data_source = cases
        self.floor = problem["constraints"]["min_item_accuracy"]
        self.spend = {"agent_usd": 0.0, "eval_usd": 0.0, "keenable_reported_usd": 0.0}
        self.agent_usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
        self.eval_usage = {}
        self.keenable_calls = {"search": 0, "fetch": 0}
        self.keenable_urls = {"searched_results": [], "fetched": []}
        self.iterations = []
        self.submitted = None
        self.best = None
        self.last_agent_call_usd = 0.0
        self.budget_hit = False
        self.api_error = ""
        self.step = 0
        self.out.mkdir(parents=True, exist_ok=True)
        self.trace_f = (self.out / "trace.jsonl").open("w")

    # spend accounting
    def total_spend(self):
        return self.spend["agent_usd"] + self.spend["eval_usd"] + self.spend["keenable_reported_usd"]

    def remaining(self):
        return self.budget - self.total_spend()

    def trace(self, **rec):
        rec = {"ts": now(), "step": self.step, **rec}
        self.trace_f.write(json.dumps(rec, default=str) + "\n")
        self.trace_f.flush()

    def counted_model_call(self, model, prompt, excerpt):
        """Model call used inside evaluations; refuses to spend past the budget."""
        if self.remaining() <= 0:
            self.budget_hit = True
            return '{"verdict": "unsure", "evidence": "budget reached"}', 0, 0
        text, tin, tout = self.model_call(model, prompt, excerpt)
        u = self.eval_usage.setdefault(model, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        u["calls"] += 1
        u["input_tokens"] += tin
        u["output_tokens"] += tout
        self.spend["eval_usd"] += cost_usd(model, tin, tout, self.prices) or 0.0
        return text, tin, tout

    # tools
    def t_keenable_search(self, inp):
        self.keenable_calls["search"] += 1
        r = self.keenable.search(inp.get("query", ""), inp.get("max_results", 8), inp.get("site"))
        self.spend["keenable_reported_usd"] += r.get("cost_usd") or 0.0
        urls = [x["url"] for x in r["results"]]
        self.keenable_urls["searched_results"] += [u for u in urls if u not in self.keenable_urls["searched_results"]]
        return {"results": r["results"], "error": r.get("error", "")}, urls

    def t_keenable_fetch(self, inp):
        self.keenable_calls["fetch"] += 1
        r = self.keenable.fetch(inp.get("url", ""), inp.get("max_chars", 8000))
        self.spend["keenable_reported_usd"] += r.get("cost_usd") or 0.0
        if r["url"] not in self.keenable_urls["fetched"] and not r.get("error"):
            self.keenable_urls["fetched"].append(r["url"])
        return {"url": r["url"], "content": r["content"][:12000], "error": r.get("error", "")}, [r["url"]]

    def t_evaluate_spec(self, inp):
        if len(self.iterations) >= self.max_iterations:
            return {"error": f"evaluation limit of {self.max_iterations} reached; call submit_spec now"}, []
        spec = inp.get("spec")
        try:
            dsl.validate_spec(spec, set(self.item_ids))
        except dsl.SpecError as e:
            return {"error": f"invalid spec: {e}"}, []
        before = self.spend["eval_usd"]
        m = evaluate(spec, self.cases, self.labels, self.grade_fn, self.item_ids, self.counted_model_call, self.prices)
        m["iteration"] = len(self.iterations) + 1
        m["eval_spend_usd"] = round(self.spend["eval_usd"] - before, 6)
        m["budget_reached_during_eval"] = self.budget_hit
        self.iterations.append({k: v for k, v in m.items() if k != "mistakes"})
        if self.best is None or score_key(m, self.floor) > score_key(self.best[1], self.floor):
            self.best = (spec, m)
        m["evaluations_left"] = self.max_iterations - len(self.iterations)
        m["budget_left_usd"] = round(self.remaining(), 4)
        return m, []

    def t_submit_spec(self, inp):
        spec = inp.get("spec")
        try:
            dsl.validate_spec(spec, set(self.item_ids))
        except dsl.SpecError as e:
            return {"error": f"invalid spec: {e}"}, []
        self.submitted = spec
        return {"ok": True}, []

    def run_tool(self, name, inp):
        allowed = {"evaluate_spec", "submit_spec"} | ({"keenable_search", "keenable_fetch"} if self.keenable_on else set())
        if name not in allowed:
            out, urls = {"error": f"tool {name} is not available"}, []
        else:
            try:
                out, urls = getattr(self, "t_" + name)(inp)
            except Exception as e:  # noqa: BLE001 - tool errors go back to the agent
                out, urls = {"error": f"{type(e).__name__}: {e}"[:300]}, []
        summary = {k: v for k, v in out.items() if k not in ("content", "mistakes", "results")}
        if "content" in out:
            summary["content_chars"] = len(out["content"])
        if "results" in out:
            summary["n_results"] = len(out["results"])
        inp_log = {k: v for k, v in inp.items() if k != "spec"}
        if "spec" in inp:
            inp_log["spec_items"] = {k: len(v) for k, v in (inp["spec"].get("items") or {}).items()} if isinstance(inp["spec"], dict) else "invalid"
        self.trace(kind="tool", tool=name, input=inp_log, output=summary, keenable_urls=urls)
        return out

    # agent loop
    def system_prompt(self):
        base = (ROOT / "system_prompt.md").read_text()
        research = ("You can research with keenable_search and keenable_fetch." if self.keenable_on
                    else "You have no web research tools in this run: use only the problem and the development cases.")
        return f"{base}\n\n## RuleSpec reference\n\n{dsl.__doc__}\n\n## This run\n\n{research}"

    def first_message(self):
        p = {k: v for k, v in self.problem.items() if k != "dev_case_ids"}
        return (f"Problem:\n{json.dumps(p, indent=1)}\n\n"
                f"Development cases ({len(self.cases)}), page overview only (labels are hidden; evaluate_spec shows mistakes):\n"
                f"{json.dumps(case_overview(self.cases))}\n\n"
                f"Limits: at most {self.max_iterations} evaluate_spec calls; total budget {self.budget} USD "
                f"(your own tokens, model rules during evaluations and Keenable). Set \"problem_id\": \"{self.problem['id']}\".")

    def blocks(self, content):
        out = []
        for b in content:
            t = getattr(b, "type", None)
            if t == "text":
                out.append({"type": "text", "text": b.text})
            elif t == "tool_use":
                out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return out

    # provider adapters: each turn returns (tin, tout, cut_off, finish, text, uses) and keeps its own message list
    def anthropic_turn(self, messages, system, tools):
        if self.client is None:
            import anthropic
            self.client = anthropic.Anthropic()
        if not messages:
            messages.append({"role": "user", "content": self.first_message()})
        r = create_message(self.client, model=self.agent_bare, max_tokens=MAX_TOKENS,
                           system=system, tools=tools, messages=messages)
        blocks = self.blocks(r.content)
        messages.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "(empty)"}]})
        text = " ".join(b["text"] for b in blocks if b["type"] == "text")
        uses = [{"id": b["id"], "name": b["name"], "input": b["input"]} for b in blocks if b["type"] == "tool_use"]
        return (r.usage.input_tokens, r.usage.output_tokens, r.stop_reason == "max_tokens", r.stop_reason, text, uses)

    def anthropic_results(self, messages, results):
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": c} for i, c in results]})

    def openai_turn(self, messages, system, tools):
        """OpenAI-compatible chat completion with tools (Verda)."""
        if not messages:
            messages += [{"role": "system", "content": system}, {"role": "user", "content": self.first_message()}]
        chat = self.client or llm.verda_chat
        r = chat({"model": self.agent_bare, "max_tokens": OPENAI_MAX_TOKENS, "messages": messages,
                  "tools": openai_tools(tools), "tool_choice": "auto"})
        choice = (r.get("choices") or [{}])[0]
        msg, finish = choice.get("message") or {}, choice.get("finish_reason")
        uses = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError as e:
                args = {"_bad_arguments": f"arguments were not valid JSON: {e}"[:200]}
            uses.append({"id": tc.get("id"), "name": fn.get("name"), "input": args})
        keep = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("tool_calls"):
            keep["tool_calls"] = msg["tool_calls"]
        if msg.get("reasoning_content"):
            keep["reasoning_content"] = msg["reasoning_content"]
        messages.append(keep)
        u = r.get("usage") or {}
        return (int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)), finish == "length",
                finish, msg.get("content") or "", uses)

    def openai_results(self, messages, results):
        messages += [{"role": "tool", "tool_call_id": i, "content": c} for i, c in results]

    def solve(self):
        verda = self.agent_provider == "verda"
        turn, add_results = ((self.openai_turn, self.openai_results) if verda
                             else (self.anthropic_turn, self.anthropic_results))
        messages = []
        system, tools = self.system_prompt(), tool_defs(self.keenable_on)
        stop_reason, max_turns = "max_turns", 4 * self.max_iterations + 8
        for _ in range(max_turns):
            if self.remaining() <= 1.5 * self.last_agent_call_usd or self.remaining() <= 0:
                stop_reason = "budget"
                break
            self.step += 1
            try:
                tin, tout, cut_off, finish, text, uses = turn(messages, system, tools)
            except Exception as e:  # noqa: BLE001 - an API failure ends the run with a report
                self.api_error = f"{type(e).__name__}: {e}"[:400]
                self.trace(kind="agent_model_call", model=self.agent_model, error=self.api_error)
                stop_reason = "api_error"
                break
            c = cost_usd(self.agent_model, tin, tout, self.prices)
            if c is None:
                self.agent_cost_known, c = False, 0.0
            self.last_agent_call_usd = c
            self.spend["agent_usd"] += c
            for k, v in (("calls", 1), ("input_tokens", tin), ("output_tokens", tout)):
                self.agent_usage[k] += v
            self.trace(kind="agent_model_call", model=self.agent_model, input_tokens=tin, output_tokens=tout,
                       cost_usd=round(c, 6) if self.agent_cost_known else None, stop_reason=finish, text=text[:500])
            if not uses:
                nudge = ("Your reply was cut off. Keep specs compact and call a tool." if cut_off
                         else "Call evaluate_spec or submit_spec with a RuleSpec.")
                messages.append({"role": "user", "content": nudge})
                continue
            results = []
            for u in uses:
                out = self.run_tool(u["name"], u["input"] if isinstance(u["input"], dict) else {})
                results.append((u["id"], json.dumps(out, default=str)))
            add_results(messages, results)
            if self.submitted is not None:
                stop_reason = "submitted"
                break
        return self.finish(stop_reason)

    def finish(self, stop_reason):
        if self.submitted is not None:
            spec, src = self.submitted, "submitted"
        elif self.best is not None:
            spec, src = self.best[0], "best_evaluated"
        else:
            spec, src = None, "none"
        if spec is not None:
            (self.out / "spec.json").write_text(json.dumps(spec, indent=2) + "\n")
        evaluated = any(spec is not None and spec == s for s in ([self.best[0]] if self.best else []))
        report = {
            "run_id": self.out.name,
            "problem_id": self.problem["id"],
            "keenable": "on" if self.keenable_on else "off",
            "fixture": self.fixture,
            "fixture_note": "fixture results are loop tests only and are never reported" if self.fixture else "",
            "data_source": self.data_source,
            "agent_model": self.agent_model,
            "agent_cost_known": self.agent_cost_known,
            "eval_models": {"light": tier_model("light"), "big": tier_model("big")},
            "max_iterations": self.max_iterations,
            "budget_usd": self.budget,
            "stop_reason": stop_reason,
            "api_error": self.api_error,
            "final_spec_source": src,
            "final_spec_was_evaluated": evaluated,
            "n_iterations": len(self.iterations),
            "iterations": self.iterations,
            "best_iteration": self.best[1]["iteration"] if self.best else None,
            "spend_usd": {**{k: round(v, 6) for k, v in self.spend.items()}, "total_usd": round(self.total_spend(), 6)},
            "price_source": "forge/prices.json or bench/config/prices.json",
            "agent_usage": self.agent_usage,
            "eval_model_usage": self.eval_usage,
            "keenable_calls": self.keenable_calls,
            "keenable_urls": self.keenable_urls,
            "spec_sources": (spec or {}).get("sources", []),
            "finished_at": now(),
        }
        (self.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        self.trace(kind="finish", stop_reason=stop_reason, final_spec_source=src)
        self.trace_f.close()
        return report


def solve(problem_path, keenable_on, max_iterations, budget_usd, run_id, fixture=False, out_root=None, **kw):
    problem = load_problem(problem_path, fixture)
    out_dir = Path(out_root or ROOT / "out") / run_id
    t0 = time.monotonic()
    rep = Forge(problem, keenable_on, max_iterations, budget_usd, out_dir, fixture=fixture, **kw).solve()
    rep["wall_s"] = round(time.monotonic() - t0, 2)
    (out_dir / "report.json").write_text(json.dumps(rep, indent=2) + "\n")
    return rep
