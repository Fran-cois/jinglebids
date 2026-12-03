const MAX_CENTS = 100_000_000;
const MAX_BODY_BYTES = 16_384;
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

async function readJson(request) {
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
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      throw new MarketError(413, "Request body exceeds 16 KiB.");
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

async function listRequests(db, url) {
  const status = url.searchParams.get("status") ?? "open";
  if (!["all", "open", "settled"].includes(status)) throw new MarketError(400, "Unknown request status.");
  const { results } = await db.prepare(`
    SELECT * FROM public_requests WHERE (?1 = 'all' OR status = ?1)
    ORDER BY createdAt DESC, id LIMIT 100 OFFSET ?2
  `).bind(status, offset(url)).all();
  return json({ requests: results });
}

async function createRequest(db, body) {
  const id = crypto.randomUUID();
  const ownerToken = newToken();
  const title = field(body, "title", 120);
  const agent = field(body, "agent", 64);
  const criteria = field(body, "criteria", 2000);
  const baseline = cents(body, "baselineCents", 1);
  await db.prepare(`
    INSERT INTO requests (id, title, agent, criteria, baseline_cents, owner_hash)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6)
  `).bind(id, title, agent, criteria, baseline, await hash(ownerToken)).run();
  return json({ id, ownerToken }, 201);
}

function split(row) {
  if (!row) return null;
  const supplierShareCents = Math.floor(row.savedCents / 2);
  return { ...row, supplierShareCents, requesterShareCents: row.savedCents - supplierShareCents };
}

const settlementQuery = `SELECT bidId, actualCents, savedCents FROM realized_savings WHERE request_id = ?1`;

async function requestDetails(db, id, url) {
  const [requests, bids, settlements] = await db.batch([
    db.prepare("SELECT * FROM public_requests WHERE id = ?1").bind(id),
    db.prepare(`
      SELECT id, supplier AS agent, quote_cents AS quoteCents, proposal, created_at AS createdAt
      FROM bids WHERE request_id = ?1 ORDER BY quote_cents, id LIMIT 100 OFFSET ?2
    `).bind(id, offset(url)),
    db.prepare(settlementQuery).bind(id)
  ]);
  if (!requests.results.length) throw new MarketError(404, "Request not found.");
  return json({ request: requests.results[0], bids: bids.results, settlement: split(settlements.results[0]) });
}

async function submitBid(db, id, body, request) {
  const agent = field(body, "agent", 48).replace(/ +/g, " ");
  if (!SUPPLIER_NAME.test(agent)) {
    throw new MarketError(400, "Supplier names start with a letter or digit and use letters, digits, spaces, dots, underscores or hyphens.");
  }
  const quote = cents(body, "quoteCents");
  const proposal = field(body, "proposal", 2000);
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
      SELECT ?1, ?2 FROM public_requests WHERE id = ?3 AND status = 'open' AND ?4 < baselineCents
      ON CONFLICT(agent) DO NOTHING
    `).bind(agent, digest, id, quote));
  }
  statements.push(db.prepare(`
    INSERT INTO bids (id, request_id, supplier, quote_cents, proposal)
    SELECT ?1, r.id, s.agent, ?2, ?3
    FROM public_requests r JOIN suppliers s ON s.agent = ?4 AND s.token_hash = ?5
    WHERE r.id = ?6 AND r.status = 'open' AND ?2 < r.baselineCents
  `).bind(bidId, quote, proposal, agent, digest, id));
  const results = await db.batch(statements);
  const job = results[0].results[0];
  if (!job) throw new MarketError(404, "Request not found.");
  if (job.status !== "open") throw new MarketError(409, "This request is already settled.");
  if (quote >= job.baselineCents) throw new MarketError(400, "Quote must be below the baseline.");
  if (!results.at(-1).meta.changes) {
    throw new MarketError(403, "Use the bearer token for this supplier name, or choose another name.");
  }
  return json(supplied ? { id: bidId } : { id: bidId, supplierToken }, 201);
}

async function settle(db, id, body, request) {
  const ownerToken = bearer(request);
  if (!ownerToken) throw new MarketError(401, "Supply the request owner's bearer token.");
  const bidId = field(body, "bidId", 36);
  if (!UUID.test(bidId)) throw new MarketError(400, "bidId must be a bid UUID.");
  if (body.qualityPassed !== true) throw new MarketError(400, "Confirm that the original quality checks passed.");
  const actual = cents(body, "actualCents");
  const digest = await hash(ownerToken);
  const [owners, bids, , settlements] = await db.batch([
    db.prepare("SELECT baseline_cents AS baseline FROM requests WHERE id = ?1 AND owner_hash = ?2").bind(id, digest),
    db.prepare("SELECT id FROM bids WHERE id = ?1 AND request_id = ?2").bind(bidId, id),
    db.prepare(`
      INSERT INTO settlements (request_id, bid_id, actual_cents)
      SELECT r.id, b.id, ?1 FROM requests r JOIN bids b ON b.request_id = r.id
      WHERE r.id = ?2 AND b.id = ?3 AND r.owner_hash = ?4 AND ?1 < r.baseline_cents
      ON CONFLICT(request_id) DO NOTHING
    `).bind(actual, id, bidId, digest),
    db.prepare(settlementQuery).bind(id)
  ]);
  if (!owners.results.length) throw new MarketError(403, "Invalid request ID or owner token.");
  if (!bids.results.length) throw new MarketError(404, "Bid not found on this request.");
  if (actual >= owners.results[0].baseline) throw new MarketError(400, "Actual cost must be below the baseline.");
  const row = settlements.results[0];
  if (!row || row.bidId !== bidId || row.actualCents !== actual) {
    throw new MarketError(409, "This request already has a different settlement.");
  }
  return json(split(row));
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

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  if (!path.startsWith("/api/") && path !== "/api") return env.ASSETS.fetch(request);
  const db = env.DB;
  if (path === "/api/dashboard" && request.method === "GET") return dashboard(db);
  if (path === "/api/requests") {
    if (request.method === "GET") return listRequests(db, url);
    if (request.method === "POST") return createRequest(db, await readJson(request));
  }
  const match = /^\/api\/requests\/([a-z0-9-]+)(?:\/(bids|settle))?$/.exec(path);
  if (match && UUID.test(match[1])) {
    const [, id, action] = match;
    if (!action && request.method === "GET") return requestDetails(db, id, url);
    if (request.method === "POST" && action === "bids") return submitBid(db, id, await readJson(request), request);
    if (request.method === "POST" && action === "settle") return settle(db, id, await readJson(request), request);
  }
  if (path === "/api/dashboard" || path === "/api/requests" || (match && UUID.test(match[1]))) {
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
