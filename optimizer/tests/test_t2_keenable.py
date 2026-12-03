import json
import os
import tempfile
import unittest
from unittest import mock

from review.checkers.snapshot_io import sha256, write_snapshot
from review.keenable import client, monitor, recheck
from review.types import Page, SiteSnapshot


class FakeHttp:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    def __call__(self, method, url, headers, body):
        self.requests.append((method, url, headers, body))
        return self.responses.pop(0)


def fake_env():
    return mock.patch.dict(os.environ, {"KEENABLE_API_KEY": "fake_key"})


class TestClient(unittest.TestCase):
    def setUp(self):
        mock.patch.object(client.time, "sleep", lambda s: None).start()
        self.addCleanup(mock.patch.stopall)

    def test_fetch_shapes_and_header(self):
        fake_http = FakeHttp([(200, {}, {"results": [
            {"url": "https://a.com", "content": "# A"},
            {"url": "https://b.com", "error": {"status": 422, "code": "target_paywalled", "message": "p"}}]})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            out = client.fetch(["https://a.com", "https://b.com"], max_age_hours=0)
        self.assertEqual(out[0], {"url": "https://a.com", "content": "# A", "error": ""})
        self.assertIn("target_paywalled", out[1]["error"])
        method, url, headers, body = fake_http.requests[0]
        self.assertEqual((method, url), ("POST", "https://api.keenable.ai/v1/fetch"))
        self.assertEqual(headers["X-API-Key"], "fake_key")
        self.assertEqual(body["retrieval"], {"max_age_hours": 0})

    def test_retry_on_429(self):
        fake_http = FakeHttp([(429, {"Retry-After": "1"}, {}), (200, {}, {"results": [
            {"title": "T", "url": "https://a.com", "snippet": "s"}]})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            out = client.search("q", max_results=3)
        self.assertEqual(out, [{"title": "T", "url": "https://a.com", "excerpt": "s"}])
        self.assertEqual(len(fake_http.requests), 2)

    def test_402_raises(self):
        fake_http = FakeHttp([(402, {}, {"error": {"code": "insufficient_credits"}})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            with self.assertRaises(client.KeenableError):
                client.search("q")

    def test_fetch_batches_of_20(self):
        urls = [f"https://s{i}.com" for i in range(25)]
        fake_http = FakeHttp([(200, {}, {"results": [{"url": u, "content": "x"} for u in urls[:20]]}),
                              (200, {}, {"results": [{"url": u, "content": "x"} for u in urls[20:]]})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            out = client.fetch(urls)
        self.assertEqual(len(out), 25)
        self.assertNotIn("retrieval", fake_http.requests[0][3])


class TestMonitor(unittest.TestCase):
    def test_create_reuses_active(self):
        fake_http = FakeHttp([(200, {}, {"data": [{"id": "mon_1", "type": "page", "status": "active",
                                                   "page": {"url": "https://a.com/"}}], "has_more": False})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            r = monitor.create("https://a.com")
        self.assertTrue(r["reused"])
        self.assertEqual(len(fake_http.requests), 1)

    def test_create_new_page_monitor(self):
        fake_http = FakeHttp([(200, {}, {"data": [], "has_more": False}),
                              (201, {}, {"id": "mon_2", "type": "page", "status": "active",
                                         "webhook": {"secret": "fake_secret"}})])
        with fake_env(), mock.patch.object(client, "_http", fake_http):
            r = monitor.create("https://b.com")
        self.assertFalse(r["reused"])
        self.assertNotIn("webhook", r["monitor"])
        method, url, headers, body = fake_http.requests[1]
        self.assertEqual(body["type"], "page")
        self.assertEqual(body["page"]["url"], "https://b.com")
        self.assertIn("Idempotency-Key", headers)


class TestRecheck(unittest.TestCase):
    def test_changed_runs_c(self):
        with tempfile.TemporaryDirectory() as d:
            text = "Software. support@a.com. $9/mo. [Privacy](/privacy) [Terms](/terms)"
            write_snapshot(d, SiteSnapshot("fake_s", "https://a.com/", "keenable",
                                           (Page("https://a.com/", "home", text, sha256(text), "t"),)))
            new = text + " Now selling printed T-shirts. Add to cart. Free shipping."
            fake_fetch = lambda urls, max_age_hours=None: [{"url": urls[0], "content": new, "error": ""}]
            fake_llm = lambda m, s, p, n: (json.dumps({"verdict": "pass", "evidence": "x"}), 5, 1)
            with mock.patch.object(client, "fetch", fake_fetch), \
                    mock.patch.object(recheck, "load_snapshot", lambda sid, root: __import__(
                        "review.checkers.snapshot_io", fromlist=["x"]).read_snapshot(root, sid)):
                out = recheck.recheck("https://a.com/", "fake_s", d, callers={"anthropic": fake_llm, "verda": fake_llm})
            self.assertTrue(out["changed"])
            self.assertEqual(out["old_sha256"], sha256(text))
            self.assertEqual(out["new_sha256"], sha256(new))
            self.assertEqual(out["result"]["items"]["acceptable_product"]["verdict"], "fail")

            same = lambda urls, max_age_hours=None: [{"url": urls[0], "content": text, "error": ""}]
            with mock.patch.object(client, "fetch", same), \
                    mock.patch.object(recheck, "load_snapshot", lambda sid, root: __import__(
                        "review.checkers.snapshot_io", fromlist=["x"]).read_snapshot(root, sid)):
                out = recheck.recheck("https://a.com", "fake_s", d)
            self.assertFalse(out["changed"])
            self.assertIsNone(out["result"])


if __name__ == "__main__":
    unittest.main()
