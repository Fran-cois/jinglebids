"""Tests for the Jingle Bids client, Creem client and marketplace CLI."""

import csv
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from marketplace import creem, jinglebids


ROOT = Path(__file__).resolve().parents[1]
REQUEST_ID = "11111111-1111-1111-1111-111111111111"
BID_ID = "22222222-2222-2222-2222-222222222222"


def fake_read_body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    return json.loads(handler.rfile.read(length).decode("utf-8"))


def fake_send(handler, status, payload):
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def fake_jinglebids_handler(state):
    class fake_JingleBids(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/requests":
                state["gets"].append((parsed.path, self.headers.get("User-Agent")))
                fake_send(self, 200, {"requests": list(state["requests"].values())})
                return
            if parsed.path == f"/api/requests/{REQUEST_ID}":
                fake_send(self, 200, {
                    "request": state["requests"].get(REQUEST_ID),
                    "bids": list(state["bids"].values()),
                    "settlement": state["settlements"].get(REQUEST_ID),
                })
                return
            fake_send(self, 404, {"error": "not found"})

        def do_POST(self):
            parsed = urlparse(self.path)
            body = fake_read_body(self)
            if parsed.path == "/api/requests":
                state["posts"].append({
                    "path": parsed.path,
                    "body": body,
                    "user_agent": self.headers.get("User-Agent"),
                })
                record = {
                    "id": REQUEST_ID,
                    "title": body["title"],
                    "agent": body["agent"],
                    "baselineCents": body["baselineCents"],
                    "criteria": body["criteria"],
                    "status": "open",
                }
                state["requests"][REQUEST_ID] = record
                fake_send(self, 201, {"id": REQUEST_ID, "ownerToken": state["fake_owner_token"]})
                return
            if parsed.path == f"/api/requests/{REQUEST_ID}/bids":
                state["posts"].append({
                    "path": parsed.path,
                    "body": body,
                    "authorization": self.headers.get("Authorization"),
                    "user_agent": self.headers.get("User-Agent"),
                })
                record = {"id": BID_ID, **body}
                state["bids"][BID_ID] = record
                fake_send(self, 201, {"id": BID_ID, "supplierToken": state["fake_supplier_token"]})
                return
            if parsed.path == f"/api/requests/{REQUEST_ID}/settle":
                state["settle_posts"].append({
                    "body": body,
                    "authorization": self.headers.get("Authorization"),
                    "user_agent": self.headers.get("User-Agent"),
                })
                settlement = {
                    "bidId": body["bidId"],
                    "actualCents": body["actualCents"],
                    "savedCents": 100,
                    "supplierShareCents": 50,
                    "requesterShareCents": 50,
                }
                state["settlements"][REQUEST_ID] = settlement
                fake_send(self, 200, settlement)
                return
            fake_send(self, 404, {"error": "not found"})

    return fake_JingleBids


def fake_creem_handler(state):
    class fake_Creem(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            parsed = urlparse(self.path)
            body = fake_read_body(self)
            if parsed.path == "/v1/checkouts":
                state["posts"].append({
                    "body": body,
                    "api_key": self.headers.get("x-api-key"),
                    "user_agent": self.headers.get("User-Agent"),
                })
                checkout = {
                    "id": "chk_created",
                    "checkout_url": "http://checkout.example/chk_created",
                    "status": "pending",
                    "request_id": body.get("request_id"),
                    "metadata": body.get("metadata", {}),
                }
                state["checkouts"]["chk_created"] = checkout
                fake_send(self, 200, checkout)
                return
            fake_send(self, 404, {"error": "not found"})

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/v1/checkouts":
                checkout_id = parse_qs(parsed.query).get("checkout_id", [""])[0]
                state["gets"].append({
                    "checkout_id": checkout_id,
                    "api_key": self.headers.get("x-api-key"),
                    "user_agent": self.headers.get("User-Agent"),
                })
                if checkout_id in state["checkouts"]:
                    fake_send(self, 200, state["checkouts"][checkout_id])
                    return
            fake_send(self, 404, {"error": "not found"})

    return fake_Creem


class fake_server:
    def __init__(self, handler):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


def fake_summary(path):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "variant", "item_accuracy", "all_correct_rate", "unsure_rate",
            "cost_per_site_usd", "cost_per_correct_item_usd", "model_calls_per_site",
            "keenable_calls", "latency_p50_s", "latency_p95_s", "errors",
        ])
        writer.writeheader()
        writer.writerow({
            "variant": "A", "item_accuracy": "0.90", "all_correct_rate": "0.5",
            "unsure_rate": "0.02", "cost_per_site_usd": "0.050",
            "cost_per_correct_item_usd": "0.0079", "model_calls_per_site": "1",
            "keenable_calls": "4", "latency_p50_s": "8", "latency_p95_s": "12", "errors": "0",
        })
        writer.writerow({
            "variant": "C", "item_accuracy": "0.89", "all_correct_rate": "0.5",
            "unsure_rate": "0.03", "cost_per_site_usd": "0.012",
            "cost_per_correct_item_usd": "0.0019", "model_calls_per_site": "0.2",
            "keenable_calls": "4", "latency_p50_s": "4", "latency_p95_s": "7", "errors": "0",
        })


def fake_gate(path, eligible):
    path.write_text(json.dumps({
        "baseline": "A",
        "candidate": "C",
        "eligible": eligible,
        "conditions": [
            {"name": "item_accuracy", "passed": True},
            {"name": "acceptable_product_recall", "passed": True},
            {"name": "lower_cost", "passed": eligible},
        ],
    }), encoding="utf-8")


def fake_cli(args, cwd, extra_env=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("CREEM_API_KEY", None)
    env.pop("CREEM_PRODUCT_ID", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "marketplace", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
    )


class JingleBidsClientTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "requests": {}, "bids": {}, "settlements": {}, "posts": [], "gets": [], "settle_posts": [],
            "fake_owner_token": "fake-owner-token-0123456789abcdef",
            "fake_supplier_token": "fake-supplier-token-0123456789abcdef",
        }
        self.server = fake_server(fake_jinglebids_handler(self.state))
        self.addCleanup(self.server.close)

    def test_create_request_sends_json_and_user_agent(self):
        result = jinglebids.create_request(
            "Review 100 stores", "Store Reviewer", 400, "Measured quality gate",
            base_url=self.server.url,
        )
        self.assertEqual(result["id"], REQUEST_ID)
        sent = self.state["posts"][0]
        self.assertEqual(sent["body"], {
            "title": "Review 100 stores",
            "agent": "Store Reviewer",
            "baselineCents": 400,
            "criteria": "Measured quality gate",
        })
        self.assertEqual(sent["user_agent"], "santa-claude-optimizer/1.0")

    def test_submit_bid_uses_supplier_bearer_token_when_given(self):
        result = jinglebids.submit_bid(
            REQUEST_ID, "Santa Claude Optimizer", 96, "Measured proposal",
            supplier_token=self.state["fake_supplier_token"], base_url=self.server.url,
        )
        self.assertEqual(result["id"], BID_ID)
        sent = self.state["posts"][0]
        self.assertEqual(sent["authorization"], "Bearer " + self.state["fake_supplier_token"])
        self.assertEqual(sent["body"]["quoteCents"], 96)


class CreemClientTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "posts": [], "gets": [],
            "checkouts": {
                "chk_paid": {
                    "id": "chk_paid", "status": "completed",
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": BID_ID},
                },
                "chk_pending": {
                    "id": "chk_pending", "status": "pending", "request_id": REQUEST_ID,
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": BID_ID},
                },
                "chk_other_bid": {
                    "id": "chk_other_bid", "status": "completed", "request_id": REQUEST_ID,
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": "other-bid"},
                },
                "chk_paid_word": {"id": "chk_paid_word", "status": "paid"},
            },
        }
        self.server = fake_server(fake_creem_handler(self.state))
        self.addCleanup(self.server.close)
        self.fake_api_key = "fake-creem-key"

    def test_create_checkout_posts_metadata_and_normalizes_url(self):
        result = creem.create_checkout(
            "prod_test", REQUEST_ID, {"jinglebids_bid_id": BID_ID},
            api_key=self.fake_api_key, base_url=self.server.url + "/v1",
        )
        self.assertEqual(result["id"], "chk_created")
        self.assertEqual(result["url"], "http://checkout.example/chk_created")
        sent = self.state["posts"][0]
        self.assertEqual(sent["api_key"], self.fake_api_key)
        self.assertEqual(sent["user_agent"], "santa-claude-optimizer/1.0")
        self.assertEqual(sent["body"]["product_id"], "prod_test")
        self.assertEqual(sent["body"]["request_id"], REQUEST_ID)
        self.assertEqual(sent["body"]["metadata"]["jinglebids_bid_id"], BID_ID)

    def test_is_paid_accepts_completed_or_paid_checkout(self):
        self.assertTrue(creem.is_paid("chk_paid", api_key=self.fake_api_key, base_url=self.server.url + "/v1"))
        self.assertFalse(creem.is_paid("chk_pending", api_key=self.fake_api_key, base_url=self.server.url + "/v1"))
        self.assertTrue(creem.is_paid("chk_paid_word", api_key=self.fake_api_key, base_url=self.server.url + "/v1"))
        self.assertEqual(self.state["gets"][0]["checkout_id"], "chk_paid")
        self.assertEqual(self.state["gets"][0]["api_key"], self.fake_api_key)


class MarketplaceCliTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.cwd = Path(self.directory.name)
        self.summary = self.cwd / "bench" / "results" / "fixture-run" / "summary.csv"
        self.summary.parent.mkdir(parents=True)
        fake_summary(self.summary)
        (self.summary.parent / "manifest.json").write_text(json.dumps({
            "run_id": "fixture-run",
            "fake": True,
            "variants": [{"name": "fake_good", "spec_path": None}, {"name": "fake_cheap", "spec_path": None}],
            "split": "all",
            "reps": 2,
            "limit": 3,
            "workers": 1,
        }), encoding="utf-8")
        self.gate = self.cwd / "gate_C.json"
        fake_gate(self.gate, True)
        self.jingle_state = {
            "requests": {}, "bids": {}, "settlements": {}, "posts": [], "gets": [], "settle_posts": [],
            "fake_owner_token": "fake-owner-token-0123456789abcdef",
            "fake_supplier_token": "fake-supplier-token-0123456789abcdef",
        }
        self.jingle_server = fake_server(fake_jinglebids_handler(self.jingle_state))
        self.addCleanup(self.jingle_server.close)
        self.creem_state = {
            "posts": [], "gets": [],
            "checkouts": {
                "chk_paid": {
                    "id": "chk_paid", "status": "completed",
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": BID_ID},
                },
                "chk_pending": {
                    "id": "chk_pending", "status": "pending", "request_id": REQUEST_ID,
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": BID_ID},
                },
                "chk_other_bid": {
                    "id": "chk_other_bid", "status": "completed", "request_id": REQUEST_ID,
                    "metadata": {"jinglebids_request_id": REQUEST_ID, "jinglebids_bid_id": "other-bid"},
                },
                "chk_paid_word": {"id": "chk_paid_word", "status": "paid"},
            },
        }
        self.creem_server = fake_server(fake_creem_handler(self.creem_state))
        self.addCleanup(self.creem_server.close)
        self.env = {
            "JINGLEBIDS_URL": self.jingle_server.url,
            "CREEM_API_KEY": "fake-creem-key",
            "CREEM_PRODUCT_ID": "prod_test",
            "CREEM_API_BASE_URL": self.creem_server.url + "/v1",
        }

    def post_request(self, *extra):
        return fake_cli([
            "post-request", "--summary", str(self.summary), "--baseline", "A",
            "--batch-size", "100", "--eur-per-usd", "0.8",
            "--rate-source", "https://example.test/rates", "--title", "Review 100 stores",
            "--agent", "Store Reviewer", *extra,
        ], self.cwd, self.env)

    def test_post_request_dry_run_prints_exact_payload_with_measured_cost(self):
        result = self.post_request("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["baselineCents"], 400)
        self.assertEqual(payload["title"], "Review 100 stores")
        self.assertIn("0.8", payload["criteria"])
        self.assertIn("https://example.test/rates", payload["criteria"])
        self.assertIn("acceptable_product", payload["criteria"])
        self.assertEqual(self.jingle_state["posts"], [])

    def test_post_request_live_saves_owner_token_without_printing_it(self):
        result = self.post_request("--live")
        self.assertEqual(result.returncode, 0, result.stderr)
        token = self.jingle_state["fake_owner_token"]
        self.assertNotIn(token, result.stdout)
        self.assertNotIn(token, result.stderr)
        token_file = self.cwd / ".data" / "jinglebids-tokens.json"
        stored = json.loads(token_file.read_text(encoding="utf-8"))
        self.assertEqual(stored["owner_tokens"][REQUEST_ID], token)
        output = json.loads(result.stdout)
        self.assertEqual(output["request_id"], REQUEST_ID)
        self.assertEqual(output["eur_per_usd"], "0.8")
        self.assertEqual(output["rate_source"], "https://example.test/rates")

    def test_post_request_refuses_to_send_when_token_store_is_corrupt(self):
        data_dir = self.cwd / ".data"
        data_dir.mkdir()
        (data_dir / "jinglebids-tokens.json").write_text("{broken", encoding="utf-8")
        result = self.post_request("--live")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("token", (result.stdout + result.stderr).lower())
        self.assertEqual(self.jingle_state["posts"], [])

    def test_bid_dry_run_quotes_candidate_cost_and_describes_measurement(self):
        result = fake_cli([
            "bid", "--request-id", REQUEST_ID, "--summary", str(self.summary),
            "--candidate", "C", "--gate", str(self.gate), "--batch-size", "100",
            "--eur-per-usd", "0.8", "--agent", "Santa Claude Optimizer", "--dry-run",
        ], self.cwd, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["quoteCents"], 96)
        self.assertIn("rules first", payload["proposal"])
        self.assertIn("fixture-run", payload["proposal"])
        self.assertIn(
            "python3 -m bench.run run --variants fake_good,fake_cheap --split all --reps 2 --limit 3 --workers 1 --run-id fixture-run --fake",
            payload["proposal"],
        )
        self.assertEqual(self.jingle_state["posts"], [])

    def test_bid_dry_run_allows_a_measured_zero_cost_quote(self):
        with self.summary.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            if row["variant"] == "C":
                row["cost_per_site_usd"] = "0"
        with self.summary.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        result = fake_cli([
            "bid", "--request-id", REQUEST_ID, "--summary", str(self.summary),
            "--candidate", "C", "--gate", str(self.gate), "--batch-size", "100",
            "--eur-per-usd", "0.8", "--agent", "Santa Claude Optimizer", "--dry-run",
        ], self.cwd, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["quoteCents"], 0)

    def test_bid_live_saves_and_reuses_supplier_token_without_printing_it(self):
        args = [
            "bid", "--request-id", REQUEST_ID, "--summary", str(self.summary),
            "--candidate", "C", "--gate", str(self.gate), "--batch-size", "100",
            "--eur-per-usd", "0.8", "--agent", "Santa Claude Optimizer", "--live",
        ]
        first = fake_cli(args, self.cwd, self.env)
        self.assertEqual(first.returncode, 0, first.stderr)
        token = self.jingle_state["fake_supplier_token"]
        self.assertNotIn(token, first.stdout)
        self.assertNotIn(token, first.stderr)
        stored = json.loads((self.cwd / ".data" / "jinglebids-tokens.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["supplier_tokens"]["santa claude optimizer"], token)
        second = fake_cli(args, self.cwd, self.env)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertNotIn(token, second.stdout + second.stderr)
        bid_posts = [post for post in self.jingle_state["posts"] if post["path"].endswith("/bids")]
        self.assertEqual(len(bid_posts), 2)
        self.assertIsNone(bid_posts[0]["authorization"])
        self.assertEqual(bid_posts[1]["authorization"], "Bearer " + token)

    def test_bid_refuses_a_failed_gate(self):
        fake_gate(self.gate, False)
        result = fake_cli([
            "bid", "--request-id", REQUEST_ID, "--summary", str(self.summary),
            "--candidate", "C", "--gate", str(self.gate), "--batch-size", "100",
            "--eur-per-usd", "0.8", "--agent", "Santa Claude Optimizer", "--dry-run",
        ], self.cwd, self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gate", result.stderr.lower())
        self.assertEqual(self.jingle_state["posts"], [])

    def test_pay_prints_checkout_url_and_requires_product_id(self):
        result = fake_cli(["pay", "--request-id", REQUEST_ID, "--bid-id", BID_ID], self.cwd, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["checkout_id"], "chk_created")
        self.assertEqual(output["checkout_url"], "http://checkout.example/chk_created")
        metadata = self.creem_state["posts"][0]["body"]["metadata"]
        self.assertEqual(metadata["jinglebids_request_id"], REQUEST_ID)
        self.assertEqual(metadata["jinglebids_bid_id"], BID_ID)

        env_without_product = dict(self.env)
        env_without_product.pop("CREEM_PRODUCT_ID")
        missing = fake_cli(["pay", "--request-id", REQUEST_ID, "--bid-id", BID_ID], self.cwd, env_without_product)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("Creem product not configured", missing.stdout + missing.stderr)

    def settle_after_posting(self, checkout_id, gate=True):
        posted = self.post_request("--live")
        self.assertEqual(posted.returncode, 0, posted.stderr)
        fake_gate(self.gate, gate)
        return fake_cli([
            "settle", "--request-id", REQUEST_ID, "--bid-id", BID_ID,
            "--checkout-id", checkout_id, "--actual-cents", "96",
            "--gate", str(self.gate), "--live",
        ], self.cwd, self.env)

    def test_settle_refuses_without_payment(self):
        result = self.settle_after_posting("chk_pending", gate=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not paid", (result.stdout + result.stderr).lower())
        self.assertEqual(self.jingle_state["settle_posts"], [])

    def test_settle_refuses_with_failed_gate_even_when_paid(self):
        result = self.settle_after_posting("chk_paid", gate=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gate", (result.stdout + result.stderr).lower())
        self.assertEqual(self.jingle_state["settle_posts"], [])

    def test_settle_refuses_when_paid_checkout_is_bound_to_another_bid(self):
        result = self.settle_after_posting("chk_other_bid", gate=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bound", (result.stdout + result.stderr).lower())
        self.assertEqual(self.jingle_state["settle_posts"], [])

    def test_settle_after_payment_sends_quality_passed_and_hides_token(self):
        result = self.settle_after_posting("chk_paid", gate=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        sent = self.jingle_state["settle_posts"][0]
        self.assertEqual(sent["body"], {
            "bidId": BID_ID,
            "actualCents": 96,
            "qualityPassed": True,
        })
        token = self.jingle_state["fake_owner_token"]
        self.assertEqual(sent["authorization"], "Bearer " + token)
        self.assertNotIn(token, result.stdout)
        self.assertNotIn(token, result.stderr)

    def test_status_reads_request(self):
        self.post_request("--live")
        result = fake_cli(["status", "--request-id", REQUEST_ID], self.cwd, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["request"]["id"], REQUEST_ID)


if __name__ == "__main__":
    unittest.main()
