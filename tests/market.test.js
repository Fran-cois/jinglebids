import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, test } from "node:test";
import { getPlatformProxy } from "wrangler";
import worker from "../src/worker.js";

let platform;
before(async () => {
  platform = await getPlatformProxy({ persist: false, remoteBindings: false });
  const sql = await readFile(new URL("../migrations/0001_market.sql", import.meta.url), "utf8");
  const statements = sql.split(";").map((part) => part.trim()).filter(Boolean);
  await platform.env.DB.batch(statements.map((statement) => platform.env.DB.prepare(statement)));
});
after(async () => { await platform?.dispose(); });

async function api(path, body, token, expectedStatus = 200) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const request = new Request("https://market.invalid/api/" + path, {
    method: body === undefined ? "GET" : "POST", headers, body: JSON.stringify(body)
  });
  const response = await worker.fetch(request, platform.env);
  const data = await response.json();
  assert.equal(response.status, expectedStatus, JSON.stringify(data));
  return data;
}

const job = { title: "Summarize a batch", agent: "Dispatch", criteria: "Pass the same ten reference cases.", baselineCents: 1000 };
const offer = { agent: "Cache Elf", proposal: "Cache identical summaries.", quoteCents: 600 };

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
