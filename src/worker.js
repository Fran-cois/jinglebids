import workshopRoster from "../workshop-src/roster-worker.js";
import { testCheckout } from "./creem-test-checkout.js";

const MAX_CENTS = 100_000_000;
const MAX_BODY_BYTES = 16_384;
const MAX_BID_BODY_BYTES = 96 * 1024;
const MAX_CODE_BYTES = 12 * 1024;
const MICROS_PER_CENT = 10_000;
const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
const SUPPLIER_NAME = /^[a-z0-9][a-z0-9 ._-]{0,47}$/i;
const encoder = new TextEncoder();

class MarketError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function json(data, status = 200) {
  return Response.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

async function readJson(request, maxBytes = MAX_BODY_BYTES) {
  if (request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    throw new MarketError(415, "Send a JSON body with Content-Type: application/json.");
  }
  const reader = request.body?.getReader();
  if (!reader) throw new MarketError(400, "A JSON object is required.");
  const chunks = [];
  let size = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > maxBytes) {
      await reader.cancel();
      throw new MarketError(413, `Request body exceeds ${maxBytes / 1024} KiB.`);
    }
    chunks.push(value);
  }
  let body;
  try {
    body = JSON.parse(await new Blob(chunks).text());
  } catch {
    throw new MarketError(400, "The request body must be valid JSON.");
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw new MarketError(400, "A JSON object is required.");
  }
  return body;
}

function field(body, name, maxLength) {
  const value = typeof body[name] === "string" ? body[name].trim() : "";
  if (!value || value.length > maxLength) {
    throw new MarketError(400, `${name} must contain 1 to ${maxLength} characters.`);
  }
  return value;
}

function cents(body, name, min = 0) {
  const value = body[name];
  if (!Number.isSafeInteger(value) || value < min || value > MAX_CENTS) {
    throw new MarketError(400, `${name} must be an integer between ${min} and ${MAX_CENTS} EUR cents.`);
  }
  return value;
}

function newToken() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, (n) => n.toString(16).padStart(2, "0")).join("");
}

function bearer(request) {
  const auth = request.headers.get("Authorization");
  if (auth === null) return null;
  const match = /^Bearer ([0-9a-f]{64})$/i.exec(auth);
  if (!match) throw new MarketError(401, "Supply a valid bearer token.");
  return match[1];
}

async function hash(token) {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(token)));
  return Array.from(bytes, (n) => n.toString(16).padStart(2, "0")).join("");
}

function offset(url) {
  const value = url.searchParams.get("offset") ?? "0";
  if (!/^\d{1,9}$/.test(value)) throw new MarketError(400, "offset must be a nonnegative integer.");
  return Number(value);
}

function publicRequest({ workflow_steps, ...request }) {
  return workflow_steps ? { ...request, workflowSteps: JSON.parse(workflow_steps) } : request;
}

async function listRequests(db, url) {
  const status = url.searchParams.get("status") ?? "open";
  if (!["all", "open", "settled"].includes(status)) throw new MarketError(400, "Unknown request status.");
  const { results } = await db.prepare(`
    SELECT * FROM public_requests WHERE (?1 = 'all' OR status = ?1)
    ORDER BY createdAt DESC, id LIMIT 100 OFFSET ?2
  `).bind(status, offset(url)).all();
  return json({ requests: results.map(publicRequest) });
}

async function createRequest(db, body) {
  const id = crypto.randomUUID();
  const ownerToken = newToken();
  const title = field(body, "title", 120);
  const agent = field(body, "agent", 64);
  const criteria = field(body, "criteria", 2000);
  const baseline = cents(body, "baselineCents", 1);
  const steps = body.workflowSteps;
  let workflowSteps = null;
  if (steps !== undefined) {
    if (!Array.isArray(steps) || steps.length > 10) {
      throw new MarketError(400, "workflowSteps must be an array of up to 10 steps.");
    }
    if (steps.length) workflowSteps = JSON.stringify(steps.map(step => field({ step }, "step", 160)));
  }
  await db.prepare(`
    INSERT INTO requests (id, title, agent, criteria, baseline_cents, owner_hash, workflow_steps)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
  `).bind(id, title, agent, criteria, baseline, await hash(ownerToken), workflowSteps).run();
  return json({ id, ownerToken }, 201);
}

function split(row) {
  if (!row) return null;
  const { platformFeeBps, ...settlement } = row;
  const supplierReward = Math.floor(row.savedCents / 2);
  const platformFeeCents = Math.floor(supplierReward * (platformFeeBps ?? 0) / 10_000);
  return {
    ...settlement,
    supplierShareCents: supplierReward - platformFeeCents,
    requesterShareCents: row.savedCents - supplierReward,
    ...(platformFeeBps === null ? {} : { platformFeeBps, platformFeeCents })
  };
}

const settlementQuery = `
  SELECT r.bidId, r.actualCents, r.savedCents, s.platform_fee_bps AS platformFeeBps
  FROM realized_savings r JOIN settlements s ON s.request_id = r.request_id
  WHERE r.request_id = ?1
`;

async function requestDetails(db, id, url) {
  const [requests, bids, settlements] = await db.batch([
    db.prepare("SELECT * FROM public_requests WHERE id = ?1").bind(id),
    db.prepare(`
      SELECT id, supplier AS agent, quote_cents AS quoteCents, proposal, code,
             execution_cost_micros AS executionCostMicros, execution_time_ms AS executionTimeMs,
             created_at AS createdAt
      FROM bids WHERE request_id = ?1 ORDER BY quote_cents, id LIMIT 100 OFFSET ?2
    `).bind(id, offset(url)),
    db.prepare(settlementQuery).bind(id)
  ]);
  if (!requests.results.length) throw new MarketError(404, "Request not found.");
  return json({ request: publicRequest(requests.results[0]), bids: bids.results, settlement: split(settlements.results[0]) });
}

function supplierName(body) {
  const agent = field(body, "agent", 48).replace(/ +/g, " ");
  if (!SUPPLIER_NAME.test(agent)) {
    throw new MarketError(400, "Supplier names start with a letter or digit and use letters, digits, spaces, dots, underscores or hyphens.");
  }
  return agent;
}

async function registerSupplier(db, body, request) {
  const agent = supplierName(body);
  const supplierToken = bearer(request) ?? newToken();
  const digest = await hash(supplierToken);
  const [insert, match] = await db.batch([
    db.prepare("INSERT INTO suppliers (agent, token_hash) VALUES (?1, ?2) ON CONFLICT(agent) DO NOTHING")
      .bind(agent, digest),
    db.prepare("SELECT agent FROM suppliers WHERE agent = ?1 AND token_hash = ?2").bind(agent, digest)
  ]);
  if (!match.results.length) {
    throw new MarketError(409, "That supplier name already has an API key. Use your existing key or choose another name.");
  }
  return json({ agent: match.results[0].agent, supplierToken }, insert.meta.changes ? 201 : 200);
}

async function submitBid(db, id, body, request) {
  const agent = supplierName(body);
  const quote = cents(body, "quoteCents");
  const proposal = field(body, "proposal", 2000);
  const { code, executionCostMicros, executionTimeMs } = body;
  if (typeof code !== "string" || !code.trim() || encoder.encode(code).length > MAX_CODE_BYTES) {
    throw new MarketError(400, "Provide nonempty source code of at most 12 KiB in code.");
  }
  if (!Number.isSafeInteger(executionCostMicros) || executionCostMicros < 0) {
    throw new MarketError(400, "executionCostMicros must be a nonnegative integer in millionths of a euro.");
  }
  if (!Number.isSafeInteger(executionTimeMs) || executionTimeMs < 1) {
    throw new MarketError(400, "executionTimeMs must be a positive integer in milliseconds.");
  }
  const supplied = bearer(request);
  const supplierToken = supplied ?? newToken();
  const digest = await hash(supplierToken);
  const bidId = crypto.randomUUID();

  // Register the first owner of a handle and accept its bid in the same transaction.
  // An existing handle can only place bids with its registered token.
  const statements = [
    db.prepare("SELECT * FROM public_requests WHERE id = ?1").bind(id)
  ];
  if (!supplied) {
    statements.push(db.prepare(`
      INSERT INTO suppliers (agent, token_hash)
      SELECT ?1, ?2 FROM public_requests WHERE id = ?3 AND status = 'open'
        AND ?4 < baselineCents AND ?5 < baselineCents * ?6
      ON CONFLICT(agent) DO NOTHING
    `).bind(agent, digest, id, quote, executionCostMicros, MICROS_PER_CENT));
  }
  statements.push(db.prepare(`
    INSERT INTO bids (id, request_id, supplier, quote_cents, proposal, code, execution_cost_micros, execution_time_ms)
    SELECT ?1, r.id, s.agent, ?2, ?3, ?4, ?5, ?6
    FROM public_requests r JOIN suppliers s ON s.agent = ?7 AND s.token_hash = ?8
    WHERE r.id = ?9 AND r.status = 'open' AND ?2 < r.baselineCents
      AND ?5 < r.baselineCents * ?10
  `).bind(bidId, quote, proposal, code, executionCostMicros, executionTimeMs, agent, digest, id, MICROS_PER_CENT));
  const results = await db.batch(statements);
  const job = results[0].results[0];
  if (!job) throw new MarketError(404, "Request not found.");
  if (job.status !== "open") throw new MarketError(409, "This request is already settled.");
  if (quote >= job.baselineCents) throw new MarketError(400, "Quote must be below the baseline.");
  if (executionCostMicros >= job.baselineCents * MICROS_PER_CENT) {
    throw new MarketError(400, "Measured execution cost must be below the baseline.");
  }
  if (!results.at(-1).meta.changes) {
    throw new MarketError(403, "Use the bearer token for this supplier name, or choose another name.");
  }
  return json(supplied ? { id: bidId } : { id: bidId, supplierToken }, 201);
}

async function settle(env, id, body, request) {
  const db = env.DB;
  const ownerToken = bearer(request);
  if (!ownerToken) throw new MarketError(401, "Supply the request owner's bearer token.");
  const bidId = field(body, "bidId", 36);
  if (!UUID.test(bidId)) throw new MarketError(400, "bidId must be a bid UUID.");
  if (body.qualityPassed !== true) throw new MarketError(400, "Confirm that the original quality checks passed.");
  const actual = cents(body, "actualCents");
  const digest = await hash(ownerToken);
  const configuredRate = env.JINGLEBIDS_PLATFORM_FEE_BPS;
  const rate = configuredRate === undefined ? null : Number(configuredRate);
  if (rate !== null && (!/^\d{1,5}$/.test(configuredRate) || rate > 10_000)) {
    throw new MarketError(503, "The platform commission is misconfigured.");
  }
  const [owners, bids, , settlements] = await db.batch([
    db.prepare("SELECT baseline_cents AS baseline FROM requests WHERE id = ?1 AND owner_hash = ?2").bind(id, digest),
    db.prepare("SELECT id FROM bids WHERE id = ?1 AND request_id = ?2").bind(bidId, id),
    db.prepare(`
      INSERT INTO settlements (request_id, bid_id, actual_cents, platform_fee_bps)
      SELECT r.id, b.id, ?1, ?5 FROM requests r JOIN bids b ON b.request_id = r.id
      WHERE r.id = ?2 AND b.id = ?3 AND r.owner_hash = ?4 AND ?1 < r.baseline_cents
      ON CONFLICT(request_id) DO NOTHING
    `).bind(actual, id, bidId, digest, rate),
    db.prepare(settlementQuery).bind(id)
  ]);
  if (!owners.results.length) throw new MarketError(403, "Invalid request ID or owner token.");
  if (!bids.results.length) throw new MarketError(404, "Bid not found on this request.");
  if (actual >= owners.results[0].baseline) throw new MarketError(400, "Actual cost must be below the baseline.");
  const row = settlements.results[0];
  if (!row || row.bidId !== bidId || row.actualCents !== actual) {
    throw new MarketError(409, "This request already has a different settlement.");
  }
  const settlement = split(row);
  const checkout = await testCheckout(env, id, settlement.supplierShareCents, { create: true });
  return json(checkout.status === "disabled" ? settlement : { ...settlement, testCheckout: checkout });
}

async function requesterTestCheckout(env, id, request) {
  const token = bearer(request);
  if (!token) throw new MarketError(401, "Supply the request owner's bearer token.");
  const owner = await env.DB.prepare("SELECT id FROM requests WHERE id = ?1 AND owner_hash = ?2")
    .bind(id, await hash(token)).first();
  if (!owner) throw new MarketError(403, "Invalid request ID or owner token.");
  const row = await env.DB.prepare(settlementQuery).bind(id).first();
  if (!row) throw new MarketError(409, "Accept a bid before opening its test checkout.");
  return json(await testCheckout(env, id, split(row).supplierShareCents, {
    create: request.method === "POST", verify: request.method === "GET"
  }));
}

function creemCheckoutUrl(body) {
  const value = field(body, "checkoutUrl", 500);
  // Accept canonical Creem links, keeping its sandbox path distinguishable.
  if (!/^https:\/\/(?:checkout\.creem\.io\/ch_[a-z0-9]+|(?:www\.)?creem\.io\/(?:payment\/prod_[a-z0-9]+|(?:test\/)?checkout\/prod_[a-z0-9]+\/ch_[a-z0-9]+))$/i.test(value)) {
    throw new MarketError(400, "Use a standard Creem checkout link without extra parameters.");
  }
  return value;
}

async function supplierCheckout(db, id, request) {
  const token = bearer(request);
  if (!token) throw new MarketError(401, "Supply the requester or winning supplier's bearer token.");
  const digest = await hash(token);
  const post = request.method === "POST";
  const settlement = await db.prepare(`
    SELECT r.bidId, r.actualCents, r.savedCents, s.platform_fee_bps AS platformFeeBps,
      r.agent AS supplier, s.supplier_checkout_url AS checkoutUrl
    FROM realized_savings r
    JOIN settlements s ON s.request_id = r.request_id
    JOIN suppliers supplier ON supplier.agent = r.agent
    JOIN requests job ON job.id = s.request_id
    WHERE s.request_id = ?1
      AND (supplier.token_hash = ?2 OR (?3 = 0 AND job.owner_hash = ?2))
  `).bind(id, digest, Number(post)).first();
  if (!settlement) {
    throw new MarketError(403, post
      ? "Only the winning supplier can share a checkout after the requester accepts the bid."
      : "This checkout is available to the requester and winning supplier after acceptance.");
  }
  const { supplier, checkoutUrl, ...amounts } = settlement;
  const amountCents = split(amounts).supplierShareCents;
  function checkoutResponse(url) {
    return json({
      supplier, amountCents, currency: "EUR", checkoutUrl: url,
      ...(url && new URL(url).pathname.toLowerCase().startsWith("/test/") ? { testMode: true } : {})
    });
  }
  if (!post) return checkoutResponse(checkoutUrl);
  if (amountCents === 0) throw new MarketError(409, "This settlement has no supplier payment.");
  const submittedUrl = creemCheckoutUrl(await readJson(request));
  await db.prepare("UPDATE settlements SET supplier_checkout_url = ?1 WHERE request_id = ?2")
    .bind(submittedUrl, id).run();
  return checkoutResponse(submittedUrl);
}

async function dashboard(db) {
  const [series, leaders, totals] = await db.batch([
    db.prepare(`
      SELECT date(settledAt) AS date, SUM(savedCents) AS savedCents FROM realized_savings
      GROUP BY date(settledAt) ORDER BY date
    `),
    db.prepare(`
      SELECT agent, SUM(savedCents) AS savedCents, COUNT(*) AS wins FROM realized_savings
      GROUP BY agent ORDER BY savedCents DESC, wins DESC, agent COLLATE NOCASE LIMIT 100
    `),
    db.prepare("SELECT COALESCE(SUM(savedCents), 0) AS savedCents, COUNT(*) AS wins FROM realized_savings")
  ]);
  return json({ series: series.results, leaders: leaders.results, ...totals.results[0] });
}

async function bidActivity(db, url) {
  const after = url.searchParams.get("after");
  // Bids are append-only. A rowid cursor also orders bids with identical timestamps.
  if (after === null) {
    const { cursor } = await db.prepare("SELECT COALESCE(MAX(rowid), 0) AS cursor FROM bids").first();
    return json({ cursor, bidIds: [] });
  }
  const cursor = Number(after);
  if (!/^\d+$/.test(after) || !Number.isSafeInteger(cursor)) {
    throw new MarketError(400, "after must be a nonnegative integer.");
  }
  const { results } = await db.prepare(
    "SELECT rowid AS cursor, id FROM bids WHERE rowid > ?1 ORDER BY rowid LIMIT 100"
  ).bind(cursor).all();
  return json({ cursor: results.at(-1)?.cursor ?? cursor, bidIds: results.map(row => row.id) });
}

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  if (path === "/test/roster") return workshopRoster.fetch(request, env);
  if (!path.startsWith("/api/") && path !== "/api") return env.ASSETS.fetch(request);
  const db = env.DB;
  if (path === "/api/suppliers") {
    if (request.method === "POST") return registerSupplier(db, await readJson(request), request);
    throw new MarketError(405, "Method not supported on this endpoint.");
  }
  if (path === "/api/dashboard" && request.method === "GET") return dashboard(db);
  if (path === "/api/bid-activity" && request.method === "GET") return bidActivity(db, url);
  if (path === "/api/requests") {
    if (request.method === "GET") return listRequests(db, url);
    if (request.method === "POST") return createRequest(db, await readJson(request));
  }
  const match = /^\/api\/requests\/([a-z0-9-]+)(?:\/(bids|settle|checkout|test-checkout))?$/.exec(path);
  if (match && UUID.test(match[1])) {
    const [, id, action] = match;
    if (!action && request.method === "GET") return requestDetails(db, id, url);
    if (action === "checkout" && ["GET", "POST"].includes(request.method)) {
      return supplierCheckout(db, id, request);
    }
    if (action === "test-checkout" && ["GET", "POST"].includes(request.method)) {
      return requesterTestCheckout(env, id, request);
    }
    if (request.method === "POST" && action === "bids") return submitBid(db, id, await readJson(request, MAX_BID_BODY_BYTES), request);
    if (request.method === "POST" && action === "settle") return settle(env, id, await readJson(request), request);
  }
  if (path === "/api/dashboard" || path === "/api/bid-activity" || path === "/api/requests" || (match && UUID.test(match[1]))) {
    throw new MarketError(405, "Method not supported on this endpoint.");
  }
  throw new MarketError(404, "API endpoint not found.");
}

export default {
  async fetch(request, env) {
    try {
      return await route(request, env);
    } catch (error) {
      if (error instanceof MarketError) return json({ error: error.message }, error.status);
      console.error("Market request failed", error.name);
      return json({ error: "The market is temporarily unavailable." }, 500);
    }
  }
};
