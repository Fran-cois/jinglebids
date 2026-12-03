CREATE TABLE creem_test_checkouts (
  request_id TEXT PRIMARY KEY NOT NULL REFERENCES settlements(request_id) ON DELETE CASCADE,
  product_id TEXT,
  checkout_id TEXT UNIQUE,
  checkout_url TEXT,
  lease_id TEXT,
  lease_until INTEGER NOT NULL DEFAULT 0
);
