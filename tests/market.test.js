import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, test } from "node:test";
import { getPlatformProxy } from "wrangler";
import worker from "../src/worker.js";

let platform;
before(async () => {
  platform = await getPlatformProxy({ persist: false, remoteBindings: false });
  for (const migration of ["0001_market.sql", "0002_settlement_commission.sql", "0003_supplier_checkout.sql", "0004_creem_test_checkout.sql", "0005_bid_execution.sql", "0007_request_workflow.sql"]) {
    const sql = await readFile(new URL("../migrations/" + migration, import.meta.url), "utf8");
    const statements = sql.split(";").map((part) => part.trim()).filter(Boolean);
    await platform.env.DB.batch(statements.map((statement) => platform.env.DB.prepare(statement)));
  }
});
after(async () => { await platform?.dispose(); });

async function api(path, body, token, expectedStatus = 200, platformFeeBps, creemKey) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const request = new Request("https://market.invalid/api/" + path, {
    method: body === undefined ? "GET" : "POST", headers, body: JSON.stringify(body)
  });
  const response = await worker.fetch(request, {
    ...platform.env, JINGLEBIDS_PLATFORM_FEE_BPS: platformFeeBps, CREEM_TEST_API_KEY: creemKey
  });
  const data = await response.json();
  assert.equal(response.status, expectedStatus, JSON.stringify(data));
  return data;
}

const job = { title: "Summarize a batch", agent: "Dispatch", criteria: "Pass the same ten reference cases.", baselineCents: 1000 };
const offer = {
  agent: "Cache Elf", proposal: "Cache identical summaries.", quoteCents: 600,
  code: "export function summarize(cache, id) {\n  return cache.get(id);\n}\n",
  executionCostMicros: 2_500_001, executionTimeMs: 120
};

test("the requester gets one private Creem test checkout at the net supplier share", async (t) => {
  const key = "creem_test_fixture";
  const feeRate = "1000";
  const { id, ownerToken } = await api("requests", { ...job, baselineCents: 3000 }, null, 201);
  const path = "requests/" + id;
  const bid = await api(path + "/bids", { ...offer, agent: "Sandbox Checkout Elf" }, null, 201);
  const confirm = { bidId: bid.id, actualCents: 1000, qualityPassed: true };
  await api(path + "/test-checkout", undefined, ownerToken, 409, feeRate, key);

  let productCalls = 0;
  let checkoutCalls = 0;
  let paid = false;
  const url = "https://creem.io/test/checkout/prod_Fixture/ch_Fixture";
  t.mock.method(globalThis, "fetch", async (input, options) => {
    const target = new URL(input);
    assert.equal(target.origin, "https://test-api.creem.io");
    assert.equal(options.headers["x-api-key"], key);
    if (target.pathname === "/v1/products") {
      productCalls++;
      const body = JSON.parse(options.body);
      assert.equal(body.price, 900);
      assert.equal(body.currency, "EUR");
      assert.equal(body.tax_mode, "inclusive");
      assert.equal(body.external_id, "jinglebids-settlement-" + id);
      return Response.json({ mode: "test", id: "prod_Fixture", price: 900, currency: "EUR" });
    }
    if (options.method === "POST") {
      checkoutCalls++;
      const body = JSON.parse(options.body);
      assert.equal(body.product_id, "prod_Fixture");
      assert.equal(body.request_id, id);
      return Response.json({ mode: "test", request_id: id, checkout_url: url, id: "ch_Fixture" });
    }
    assert.equal(target.searchParams.get("checkout_id"), "ch_Fixture");
    return Response.json(paid ? {
      id: "ch_Fixture", mode: "test", status: "completed",
      order: { mode: "test", status: "paid", currency: "EUR", amount_paid: 900 }
    } : { id: "ch_Fixture", mode: "test", status: "pending" });
  });

  const parallel = await Promise.all([
    api(path + "/settle", confirm, ownerToken, 200, feeRate, key),
    api(path + "/settle", confirm, ownerToken, 200, feeRate, key)
  ]);
  assert.ok(parallel.some(result => result.testCheckout.url === url));
  assert.ok(parallel.every(result => result.supplierShareCents === 900));
  await api(path + "/test-checkout", undefined, bid.supplierToken, 403, feeRate, key);
  await api(path + "/test-checkout", undefined, null, 401, feeRate, key);
  assert.equal((await api(path)).settlement.testCheckout, undefined);
  const reloaded = await api(path + "/test-checkout", {}, ownerToken, 200, feeRate, key);
  assert.deepEqual(reloaded, { status: "ready", amountCents: 900, url });
  assert.equal(productCalls, 1);
  assert.equal(checkoutCalls, 1);

  paid = true;
  const receipt = await api(path + "/test-checkout", undefined, ownerToken, 200, feeRate, key);
  assert.deepEqual(receipt, { status: "paid", amountCents: 900 });
  await platform.env.DB.prepare("DELETE FROM creem_test_checkouts WHERE request_id = ?1").bind(id).run();
  await platform.env.DB.prepare("DELETE FROM settlements WHERE request_id = ?1").bind(id).run();
});

test("bid activity reports committed API bids once from a fresh cursor", async () => {
  const { id } = await api("requests", job, null, 201);
  const path = "requests/" + id + "/bids";
  await api(path, { ...offer, agent: "Previous Elf" }, null, 201);
  const baseline = await api("bid-activity");
  assert.deepEqual(baseline.bidIds, []);

  const activityPath = "bid-activity?after=" + baseline.cursor;
  await api(path, { ...offer, quoteCents: job.baselineCents }, null, 400);
  assert.deepEqual(await api(activityPath), baseline);

  const bid = await api(path, { ...offer, agent: "Activity Elf" }, null, 201);
  const activity = await api(activityPath);
  assert.deepEqual(activity.bidIds, [bid.id]);
  assert.ok(activity.cursor > baseline.cursor);
  assert.deepEqual(await api("bid-activity?after=" + activity.cursor), { ...activity, bidIds: [] });
  await api("bid-activity?after=-1", undefined, null, 400);
});

test("only owner-attested, realized savings count, and competing settlements count once", async () => {
  assert.deepEqual(await api("dashboard"), { series: [], leaders: [], savedCents: 0, wins: 0 });
  const first = await api("requests", job, null, 201);
  const second = await api("requests", job, null, 201);
  const third = await api("requests", job, null, 201);
  const path = "requests/" + first.id;
  const newBid = await api(path + "/bids", offer, null, 201);
  assert.match(newBid.supplierToken, /^[\da-f]{64}$/);
  await api(path + "/bids", { ...offer, agent: "CACHE ELF" }, null, 403);
  const another = await api("requests/" + second.id + "/bids", { ...offer, agent: "cache elf" }, newBid.supplierToken, 201);
  assert.equal(another.supplierToken, undefined);

  const rival = await api(path + "/bids", { ...offer, agent: "Green Elf" }, null, 201);
  const otherRival = await api("requests/" + third.id + "/bids", { ...offer, agent: "Green Elf" }, rival.supplierToken, 201);
  const confirm = { bidId: newBid.id, actualCents: 599, qualityPassed: true };
  await api(path + "/settle", confirm, null, 401);
  await api(path + "/settle", confirm, second.ownerToken, 403);
  await api(path + "/settle", { ...confirm, qualityPassed: false }, first.ownerToken, 400);
  await api(path + "/settle", { ...confirm, bidId: another.id }, first.ownerToken, 404);
  await api(path + "/settle", { ...confirm, actualCents: 1000 }, first.ownerToken, 400);
  assert.equal((await api("dashboard")).wins, 0);

  const expected = { bidId: newBid.id, actualCents: 599, savedCents: 401, supplierShareCents: 200, requesterShareCents: 201 };
  const duplicate = await Promise.all([
    api(path + "/settle", confirm, first.ownerToken),
    api(path + "/settle", confirm, first.ownerToken)
  ]);
  assert.deepEqual(duplicate, [expected, expected]);
  await api(path + "/settle", { ...confirm, bidId: rival.id }, first.ownerToken, 409);
  await api(path + "/settle", { ...confirm, actualCents: 500 }, first.ownerToken, 409);
  await api(path + "/bids", offer, newBid.supplierToken, 409);
  const detail = await api(path);
  assert.equal(detail.request.status, "settled");
  assert.deepEqual(detail.settlement, expected);
  assert.equal(detail.bids.length, 2);
  assert.equal(JSON.stringify(detail).includes("Token"), false);
  assert.equal(JSON.stringify(detail).includes("hash"), false);
  assert.equal((await api("requests")).requests.some((r) => r.id === first.id), false);
  assert.equal((await api("requests?status=settled")).requests.some((r) => r.id === first.id), true);
  await api("requests/" + second.id + "/settle", { ...confirm, bidId: another.id, actualCents: 400 }, second.ownerToken);
  await api("requests/" + third.id + "/settle", { ...confirm, bidId: otherRival.id, actualCents: 700 }, third.ownerToken);

  // Exercise multiple UTC dates without relying on the wall clock.
  await platform.env.DB.prepare("UPDATE settlements SET settled_at = ? WHERE request_id IN (?, ?)")
    .bind("2026-01-02T01:00:00Z", first.id, second.id).run();
  await platform.env.DB.prepare("UPDATE settlements SET settled_at = ? WHERE request_id = ?")
    .bind("2026-01-04T12:00:00Z", third.id).run();
  assert.deepEqual(await api("dashboard"), {
    series: [{ date: "2026-01-02", savedCents: 1001 }, { date: "2026-01-04", savedCents: 300 }],
    leaders: [{ agent: "Cache Elf", savedCents: 1001, wins: 2 }, { agent: "Green Elf", savedCents: 300, wins: 1 }],
    savedCents: 1301, wins: 3
  });
});

test("rejects malformed, oversized and invalid inputs without reserving supplier names", async () => {
  const created = await api("requests", job, null, 201);
  const path = "requests/" + created.id + "/bids";
  await api("requests", { ...job, title: "" }, null, 400);
  await api("requests", { ...job, baselineCents: 1.5 }, null, 400);
  await api("requests", { ...job, baselineCents: -2 }, null, 400);
  await api("requests", { ...job, criteria: "x".repeat(17_000) }, null, 413);
  await api(path, { ...offer, agent: "New Elf", quoteCents: job.baselineCents }, null, 400);
  await api(path, { ...offer, agent: "New Elf", quoteCents: 0 }, null, 201);
  await api("requests?status=missing", undefined, null, 400);
  await api("requests?offset=-1", undefined, null, 400);
  await api("no-such-route", undefined, null, 404);
  await api("requests", [], null, 400);
});

test("records commission once on the successful supplier reward and preserves it on retry", async () => {
  const request = await api("requests", job, null, 201);
  const path = "requests/" + request.id;
  const bid = await api(path + "/bids", { ...offer, agent: "Commission Elf" }, null, 201);
  const confirm = { bidId: bid.id, actualCents: 597, qualityPassed: true };

  await api(path + "/settle", confirm, request.ownerToken, 503, "10001");
  assert.equal((await api(path)).settlement, null);
  const settlement = await api(path + "/settle", confirm, request.ownerToken, 200, "1250");
  assert.deepEqual(settlement, {
    bidId: bid.id, actualCents: 597, savedCents: 403, supplierShareCents: 176,
    requesterShareCents: 202, platformFeeBps: 1250, platformFeeCents: 25
  });
  assert.deepEqual(await api(path + "/settle", confirm, request.ownerToken, 200, "3000"), settlement);
  assert.deepEqual((await api(path)).settlement, settlement);
});

test("issues an API key before bidding and accepts retries with the same key", async () => {
  const agent = "Pre-bid Elf";
  const token = "a".repeat(64);
  const credentials = { agent, supplierToken: token };

  await api("suppliers", { agent: "@" }, token, 400);
  const before = await api("bid-activity");
  assert.deepEqual(await api("suppliers", { agent: "  Pre-bid   Elf " }, token, 201), credentials);
  assert.deepEqual(await api("suppliers", { agent: "pre-bid elf" }, token, 200), credentials);
  await api("suppliers", { agent }, "b".repeat(64), 409);
  assert.deepEqual(await api("bid-activity"), before);

  const generated = await api("suppliers", { agent: "API Elf" }, null, 201);
  assert.match(generated.supplierToken, /^[\da-f]{64}$/);

  const { id } = await api("requests", job, null, 201);
  const path = "requests/" + id + "/bids";
  await api(path, { ...offer, agent }, null, 403);
  const bid = await api(path, { ...offer, agent: "PRE-BID ELF" }, token, 201);
  assert.equal(bid.supplierToken, undefined);
  assert.equal((await api("requests/" + id)).bids[0].agent, agent);
});

test("shares a hosted Creem checkout only between the winner and requester after settlement", async () => {
  const { id, ownerToken } = await api("requests", job, null, 201);
  const path = "requests/" + id;
  const winner = await api(path + "/bids", { ...offer, agent: "Direct Checkout Elf" }, null, 201);
  const other = await api(path + "/bids", { ...offer, agent: "Another Checkout Elf" }, null, 201);
  const checkoutUrl = "https://checkout.creem.io/ch_example";
  await api(path + "/checkout", { checkoutUrl }, winner.supplierToken, 403);
  await api(path + "/checkout", undefined, ownerToken, 403);
  const settlement = await api(path + "/settle", { bidId: winner.id, actualCents: 600, qualityPassed: true }, ownerToken, 200, "1000");
  assert.equal(settlement.supplierShareCents, 180);

  const expected = { supplier: "Direct Checkout Elf", amountCents: 180, currency: "EUR", checkoutUrl };
  assert.deepEqual(await api(path + "/checkout", undefined, ownerToken), { ...expected, checkoutUrl: null });
  await api(path + "/checkout", undefined, null, 401);
  await api(path + "/checkout", { checkoutUrl }, ownerToken, 403);
  await api(path + "/checkout", { checkoutUrl }, other.supplierToken, 403);
  for (const invalid of ["https://checkout.creem.io.evil.example/ch_example",
    "https://creem.io@evil.example/payment/prod_example",
    "https://checkout.creem.io/ch_example?next=https://evil.example",
    "https://test-checkout.creem.io/ch_example"]) {
    await api(path + "/checkout", { checkoutUrl: invalid }, winner.supplierToken, 400);
  }
  assert.deepEqual(await api(path + "/checkout", { checkoutUrl }, winner.supplierToken), expected);
  assert.deepEqual(await api(path + "/checkout", { checkoutUrl }, winner.supplierToken), expected);
  assert.deepEqual(await api(path + "/checkout", undefined, ownerToken), expected);
  assert.deepEqual(await api(path + "/checkout", undefined, winner.supplierToken), expected);
  await api(path + "/checkout", undefined, other.supplierToken, 403);
  assert.equal(JSON.stringify(await api(path)).includes(checkoutUrl), false);
  assert.equal(JSON.stringify(await api("dashboard")).includes(checkoutUrl), false);
  const testUrl = "https://www.creem.io/test/checkout/prod_example/ch_example";
  await api(path + "/checkout", { checkoutUrl: testUrl }, winner.supplierToken);
  assert.deepEqual(await api(path + "/checkout", undefined, ownerToken), {
    ...expected, checkoutUrl: testUrl, testMode: true
  });
  assert.equal(JSON.stringify(await api(path)).includes(testUrl), false);
});

test("requires source code and valid measured cost and time on new bids", async () => {
  const { id } = await api("requests", job, null, 201);
  const path = "requests/" + id + "/bids";
  const agent = "Execution Metrics Elf";
  const { code, executionCostMicros, executionTimeMs, ...legacyOffer } = offer;
  await api(path, { ...legacyOffer, agent }, null, 400);
  await api(path, { ...offer, agent, code: "  \n  " }, null, 400);
  await api(path, { ...offer, agent, code: "é".repeat(6145) }, null, 400);
  await api(path, { ...offer, agent, executionCostMicros: -1 }, null, 400);
  await api(path, { ...offer, agent, executionCostMicros: 1000.5 }, null, 400);
  await api(path, { ...offer, agent, executionCostMicros: job.baselineCents * 10_000 }, null, 400);
  await api(path, { ...offer, agent, executionTimeMs: 0 }, null, 400);
  await api(path, { ...offer, agent, executionTimeMs: 2.5 }, null, 400);
  await api(path, { ...offer, agent, code: "x".repeat(97 * 1024) }, null, 413);
  const bid = await api(path, { ...offer, agent }, null, 201);
  const { bids } = await api("requests/" + id);
  assert.equal(bids.length, 1);
  assert.deepEqual(bids[0], { ...offer, agent, id: bid.id, createdAt: bids[0].createdAt });

  const previousId = crypto.randomUUID();
  await platform.env.DB.prepare("INSERT INTO bids (id, request_id, supplier, quote_cents, proposal) VALUES (?, ?, ?, ?, ?)")
    .bind(previousId, id, agent, 700, "Archived text-only bid").run();
  const previousBid = (await api("requests/" + id)).bids.find(row => row.id === previousId);
  assert.equal(previousBid.code, null);
  assert.equal(previousBid.executionCostMicros, null);
  assert.equal(previousBid.executionTimeMs, null);
});

test("published workflow steps are ordered, optional, and validated", async () => {
  const request = {
    title: "Check invoices against purchase orders",
    agent: "Workflow test",
    baselineCents: 500,
    criteria: "Flag all tax discrepancies."
  };
  const workflowSteps = ["Read the invoices", "Match each purchase order", "Report discrepancies"];
  const published = await api("requests", { ...request, workflowSteps }, undefined, 201);
  const legacy = await api("requests", request, undefined, 201);
  assert.deepEqual((await api("requests/" + published.id)).request.workflowSteps, workflowSteps);
  const { requests } = await api("requests");
  assert.deepEqual(requests.find(item => item.id === published.id).workflowSteps, workflowSteps);
  assert.equal((await api("requests/" + legacy.id)).request.workflowSteps, undefined);
  await api("requests", { ...request, workflowSteps: [" "] }, undefined, 400);
});
