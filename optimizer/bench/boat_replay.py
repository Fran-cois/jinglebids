"""Replay the rules-only part of our proof in a fresh Boat sandbox. No keys go into the sandbox.

Usage: BOAT_API_KEY=... python3 bench/boat_replay.py BUNDLE.tgz RESULT.json
The bundle holds this folder plus review/data/snapshots and specs/f_nok_spec.json.

Steps: create a sandbox, upload the bundle, run the tests, rerun variants B and F_nok on the
10 held-out stores, read the sandbox cost, delete the sandbox. Prints results only.
"""
import base64
import json
import os
import sys
import time
import urllib.request

API = "https://boat.dev/api/v1"
KEY = os.environ["BOAT_API_KEY"]
BUNDLE = sys.argv[1] if len(sys.argv) > 1 else "boat_bundle.tgz"
OUT = sys.argv[2] if len(sys.argv) > 2 else "boat_result.json"


def call(method, path, body=None, timeout=660):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + KEY, "Content-Type": "application/json", "User-Agent": "santa-claude/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            return e.code, {"error": e.read().decode()[:500]}
        except OSError as e:
            print("network retry", attempt + 1, type(e).__name__, flush=True)
            time.sleep(5)
    raise SystemExit("network failed 3 times")


def run(sid, command, timeout=600):
    t0 = time.time()
    s, d = call("POST", f"/sandboxes/{sid}/commands", {"command": command, "timeoutSeconds": timeout})
    return s, d, round(time.time() - t0, 2)


result = {"started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
s, d = call("POST", "/sandboxes", {"type": "small"})
if s >= 300:
    print("create small failed", s, d.get("error", "")[:200], "; trying default", flush=True)
    s, d = call("POST", "/sandboxes", {"type": "default"})
print("create HTTP", s, {k: d.get(k) for k in ("id", "status", "type")}, flush=True)
sid = d.get("id") or (d.get("sandbox") or {}).get("id")
if not sid:
    print(json.dumps(d)[:800]); sys.exit(1)
result["sandbox_type"] = d.get("type") or (d.get("sandbox") or {}).get("type")
try:
    for _ in range(60):
        s, g = call("GET", f"/sandboxes/{sid}")
        st = g.get("status") or (g.get("sandbox") or {}).get("status")
        if st in ("ready", "idle", "running"):
            break
        time.sleep(5)
    print("status", st, flush=True)
    content = base64.b64encode(open(BUNDLE, "rb").read()).decode()
    s, w = call("PUT", f"/sandboxes/{sid}/files", {"path": "bundle.tgz", "content": content, "encoding": "base64"})
    print("upload HTTP", s, flush=True)
    s, r, t = run(sid, "mkdir -p proof && tar xzf bundle.tgz -C proof && python3 --version && nproc && uname -sr")
    print("unpack", s, r.get("exitCode"), (r.get("stdout") or "").strip().replace("\n", " | "), flush=True)
    result["environment"] = (r.get("stdout") or "").strip()
    s, r, t = run(sid, "cd proof && python3 -m unittest discover -s tests > ut.log 2>&1; echo exit=$?; grep -E '^Ran|^OK|FAILED' ut.log")
    print("tests", r.get("exitCode"), (r.get("stdout") or "").strip().replace("\n", " | "), "wall", t, flush=True)
    result["tests"] = {"output": (r.get("stdout") or "").strip(), "wall_s": t}
    cmd = ("cd proof && python3 -m bench.run run --variants B,F_nok=specs/f_nok_spec.json --split heldout "
           "--reps 1 --run-id boat-proof > run.log 2>&1; tail -2 run.log; "
           "python3 -c \"import json\nrows=[json.loads(l) for l in open('bench/results/boat-proof/rows.jsonl')]\n"
           "for v in ('B','F_nok'):\n rs=[r for r in rows if r['variant']==v]\n"
           " print(v, sum(r['n_correct'] for r in rs), '/', sum(r.get('n_labeled',7) for r in rs), 'errors', sum(1 for r in rs if r['error']))\"")
    s, r, t = run(sid, cmd)
    print("bench", r.get("exitCode"), (r.get("stdout") or "").strip().replace("\n", " | "), "wall", t, flush=True)
    result["bench"] = {"output": (r.get("stdout") or "").strip(), "wall_s": t}
    s, u = call("GET", f"/sandboxes/{sid}/usage")
    print("usage", s, {k: u.get(k) for k in ("dollars", "billableSeconds", "seconds")}, flush=True)
    result["usage"] = u
finally:
    call("POST", f"/sandboxes/{sid}/stop", {})
    time.sleep(25)
    req = urllib.request.Request(f"{API}/sandboxes/{sid}", method="DELETE", headers={
        "Authorization": "Bearer " + KEY, "User-Agent": "santa-claude/1.0", "X-Ascii-Confirm-Delete": sid})
    try:
        with urllib.request.urlopen(req, timeout=60) as rr:
            s = rr.status
    except urllib.error.HTTPError as e:
        s = e.code
    print("delete HTTP", s, flush=True)
    result["deleted_http"] = s
    json.dump(result, open(OUT, "w"), indent=2, default=str)
