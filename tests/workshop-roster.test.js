import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, test } from "node:test";
import { getPlatformProxy } from "wrangler";
import marketplace from "../src/worker.js";
import workshop from "../workshop-src/roster-worker.js";

let platform;
before(async () => {
  platform = await getPlatformProxy({ persist: false, remoteBindings: false });
  const db = platform.env.DB;
  const schema = await readFile(new URL("../migrations/0001_market.sql", import.meta.url), "utf8");
  await db.batch(schema.split(";").map(sql => sql.trim()).filter(Boolean).map(sql => db.prepare(sql)));
  await db.batch([
    ...Array.from({ length: 22 }, (_, i) =>
      db.prepare("INSERT INTO suppliers (agent, token_hash) VALUES (?, 'fixture')").bind("Supplier " + (i + 1))
    ),
    db.prepare(`INSERT INTO requests (id, title, agent, criteria, baseline_cents, owner_hash)
                VALUES ('job', 'Fix the oscillator', 'Requester', 'Pass', 100, 'fixture')`),
    db.prepare(`INSERT INTO bids (id, request_id, supplier, quote_cents, proposal, created_at) VALUES
                ('first', 'job', 'Supplier 2', 17, 'First bid', '2026-01-01T00:00:00Z'),
                ('latest', 'job', 'Supplier 2', 0, 'Revised bid', '2026-01-01T00:00:00Z'),
                ('last-page', 'job', 'Supplier 21', 6, 'Other bid', '2026-01-01T00:00:00Z')`)
  ]);
});
after(async () => platform?.dispose());

const request = (query = "", method = "GET") => new Request("https://workshop.invalid/test/roster" + query, { method });

test("the roster returns registered names for every supplier and exposes the latest public bid", async () => {
  const response = await marketplace.fetch(request(), platform.env);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  const { total, pageSize, offset, suppliers } = await response.json();
  assert.deepEqual([total, pageSize, offset, suppliers.length], [22, 20, 0, 20]);
  assert.deepEqual(suppliers[1], {
    id: 2, name: "Supplier 2", bid: { id: "latest", agent: "Supplier 2", quoteCents: 0, requestId: "job", title: "Fix the oscillator" }
  });
  for (const [index, supplier] of suppliers.entries()) {
    if (index !== 1) assert.deepEqual(supplier, { id: index + 1, name: "Supplier " + (index + 1), bid: null });
  }
});

test("a second page continues in registration order and past-the-end pages preserve the total", async () => {
  const page = await (await workshop.fetch(request("?offset=20"), platform.env)).json();
  assert.equal(page.offset, 20);
  assert.deepEqual(page.suppliers.map(s => s.id), [21, 22]);
  assert.equal(page.suppliers[0].bid.id, "last-page");
  assert.deepEqual(page.suppliers[1], { id: 22, name: "Supplier 22", bid: null });
  const end = await (await workshop.fetch(request("?offset=22"), platform.env)).json();
  assert.deepEqual(end, { total: 22, pageSize: 20, offset: 22, suppliers: [] });
});

test("invalid pages and mutations are rejected before reaching the database", async () => {
  for (const query of ["?offset=-1", "?offset=1.5", "?offset=1234567890", "?offset=0&offset=1"]) {
    assert.equal((await workshop.fetch(request(query), {})).status, 400);
  }
  const post = await workshop.fetch(request("", "POST"), {});
  assert.equal(post.status, 405);
  assert.equal(post.headers.get("Allow"), "GET");
});

test("roster reads write zero rows and a database failure is reported as unavailable", async () => {
  const db = platform.env.DB;
  const rowsWritten = [];
  const observed = {
    prepare: sql => db.prepare(sql),
    async batch(statements) {
      const results = await db.batch(statements);
      rowsWritten.push(...results.map(result => result.meta.rows_written));
      return results;
    }
  };
  assert.equal((await workshop.fetch(request(), { DB: observed })).status, 200);
  assert.ok(rowsWritten.length > 0);
  assert.ok(rowsWritten.every(rows => rows === 0));
  const unavailable = { ...observed, async batch() { throw new Error("database failure"); } };
  const failure = await workshop.fetch(request(), { DB: unavailable });
  assert.equal(failure.status, 503);
  assert.deepEqual(await failure.json(), { error: "The workshop roster is temporarily unavailable." });
});
