const CREEM_TEST_API = "https://test-api.creem.io/v1";
const MINIMUM_CENTS = 100;
const CHECKOUT_LEASE_MS = 60_000;

async function creem(env, path, body) {
  const headers = { "x-api-key": env.CREEM_TEST_API_KEY, Accept: "application/json" };
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(CREEM_TEST_API + path, {
    headers, method: body ? "POST" : "GET",
    body: body && JSON.stringify(body), signal: AbortSignal.timeout(8_000),
    redirect: "manual"
  });
  if (!response.ok) throw new Error("Creem test API returned HTTP " + response.status);
  return response.json();
}

async function readCheckout(db, requestId) {
  return db.prepare(`
    SELECT checkout_id AS id, checkout_url AS url, lease_until AS leaseUntil
    FROM creem_test_checkouts WHERE request_id = ?1
  `).bind(requestId).first();
}

async function checkoutStatus(env, amountCents, checkout, verify) {
  if (!checkout?.url) {
    return { status: checkout?.leaseUntil > Date.now() ? "preparing" : "retry", amountCents };
  }
  if (verify) {
    try {
      const current = await creem(env, "/checkouts?checkout_id=" + encodeURIComponent(checkout.id));
      if (current.mode !== "test" || current.id !== checkout.id) return { status: "unverified", amountCents };
      if (current.status === "completed") {
        const order = current.order;
        const paid = order?.mode === "test" && order.status === "paid" &&
          order.currency === "EUR" && order.amount_paid === amountCents;
        return { status: paid ? "paid" : "unverified", amountCents };
      }
    } catch {
      return { status: "unverified", amountCents };
    }
  }
  return { status: "ready", amountCents, url: checkout.url };
}

export async function testCheckout(env, requestId, amountCents, { create = false, verify = false } = {}) {
  if (!env.CREEM_TEST_API_KEY?.startsWith("creem_test_")) return { status: "disabled" };
  if (amountCents < MINIMUM_CENTS) return { status: "below_minimum", amountCents };
  const db = env.DB;
  const existing = await readCheckout(db, requestId);
  if (existing?.url || !create) return checkoutStatus(env, amountCents, existing, verify);

  const leaseId = crypto.randomUUID();
  const now = Date.now();
  const claimed = await db.prepare(`
    INSERT INTO creem_test_checkouts (request_id, lease_id, lease_until) VALUES (?1, ?2, ?3)
    ON CONFLICT(request_id) DO UPDATE SET lease_id = excluded.lease_id, lease_until = excluded.lease_until
    WHERE checkout_id IS NULL AND lease_until <= ?4
  `).bind(requestId, leaseId, now + CHECKOUT_LEASE_MS, now).run();
  if (!claimed.meta.changes) return checkoutStatus(env, amountCents, await readCheckout(db, requestId), verify);

  try {
    const result = await creem(env, "/products", {
      external_id: "jinglebids-settlement-" + requestId,
      name: "Jingle Bids supplier share",
      description: "Test payment for an accepted Jingle Bids workflow.",
      price: amountCents, currency: "EUR", billing_type: "onetime",
      tax_mode: "inclusive", tax_category: "saas", business_net_pricing: false
    });
    const product = result.product ?? result;
    if (product.mode !== "test" || !/^prod_[a-z0-9]+$/i.test(product.id) ||
        product.price !== amountCents || product.currency !== "EUR") {
      throw new Error("Invalid Creem test product");
    }
    await db.prepare("UPDATE creem_test_checkouts SET product_id = ?1 WHERE request_id = ?2 AND lease_id = ?3")
      .bind(product.id, requestId, leaseId).run();
    const checkout = await creem(env, "/checkouts", {
      product_id: product.id, units: 1, request_id: requestId,
      success_url: "https://santaclaude.quest/requester/?request=" + requestId
    });
    const url = new URL(checkout.checkout_url);
    if (checkout.mode !== "test" || checkout.request_id !== requestId || !/^ch_[a-z0-9]+$/i.test(checkout.id) ||
        !["https://creem.io", "https://www.creem.io"].includes(url.origin) ||
        url.pathname !== `/test/checkout/${product.id}/${checkout.id}` || url.search || url.hash) {
      throw new Error("Invalid Creem test checkout");
    }
    await db.prepare(`
      UPDATE creem_test_checkouts SET checkout_id = ?1, checkout_url = ?2, lease_id = NULL, lease_until = 0
      WHERE request_id = ?3 AND lease_id = ?4
    `).bind(checkout.id, url.href, requestId, leaseId).run();
  } catch (error) {
    console.warn("Creem test checkout creation failed", error.message);
    await db.prepare(`
      UPDATE creem_test_checkouts SET lease_id = NULL, lease_until = 0 WHERE request_id = ?1 AND lease_id = ?2
    `).bind(requestId, leaseId).run();
  }
  return checkoutStatus(env, amountCents, await readCheckout(db, requestId), false);
}
