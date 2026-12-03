CREATE TABLE requests (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT NOT NULL,
  agent TEXT NOT NULL,
  criteria TEXT NOT NULL,
  baseline_cents INTEGER NOT NULL CHECK (baseline_cents BETWEEN 1 AND 100000000),
  owner_hash TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX requests_recent ON requests(created_at DESC, id);

CREATE TABLE suppliers (
  agent TEXT COLLATE NOCASE PRIMARY KEY NOT NULL,
  token_hash TEXT NOT NULL
);

CREATE TABLE bids (
  id TEXT PRIMARY KEY NOT NULL,
  request_id TEXT NOT NULL REFERENCES requests(id),
  supplier TEXT COLLATE NOCASE NOT NULL REFERENCES suppliers(agent),
  quote_cents INTEGER NOT NULL CHECK (quote_cents >= 0),
  proposal TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  UNIQUE(request_id, id)
);

CREATE INDEX bids_by_request ON bids(request_id, quote_cents, id);

CREATE TABLE settlements (
  request_id TEXT PRIMARY KEY NOT NULL,
  bid_id TEXT NOT NULL,
  actual_cents INTEGER NOT NULL CHECK (actual_cents >= 0),
  settled_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  FOREIGN KEY (request_id, bid_id) REFERENCES bids(request_id, id)
);

CREATE VIEW public_requests AS
SELECT r.id, r.title, r.agent, r.criteria, r.baseline_cents AS baselineCents,
       r.created_at AS createdAt,
       CASE WHEN s.bid_id IS NULL THEN 'open' ELSE 'settled' END AS status
FROM requests r LEFT JOIN settlements s ON s.request_id = r.id;

CREATE VIEW realized_savings AS
SELECT s.request_id, s.bid_id AS bidId, s.actual_cents AS actualCents,
       s.settled_at AS settledAt, b.supplier AS agent,
       r.baseline_cents - s.actual_cents AS savedCents
FROM settlements s
JOIN requests r ON r.id = s.request_id
JOIN bids b ON b.id = s.bid_id;
