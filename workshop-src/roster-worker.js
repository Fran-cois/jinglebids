const PAGE_SIZE = 20;

const rosterPage = `
  WITH page AS MATERIALIZED (
    SELECT rowid AS id, agent FROM suppliers ORDER BY rowid LIMIT ?1 OFFSET ?2
  ), latest AS (
    SELECT b.supplier, MAX(b.rowid) AS bidRow
    FROM bids b JOIN page p ON p.agent = b.supplier
    GROUP BY b.supplier
  )
  SELECT p.id, p.agent AS name, b.id AS bidId, b.supplier AS agent, b.quote_cents AS quoteCents,
         b.request_id AS requestId, r.title
  FROM page p
  LEFT JOIN latest ON latest.supplier = p.agent
  LEFT JOIN bids b ON b.rowid = latest.bidRow
  LEFT JOIN requests r ON r.id = b.request_id
  ORDER BY p.id
`;

function json(body, status = 200, headers = {}) {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store", ...headers } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/test/roster") return env.ASSETS.fetch(request);
    if (request.method !== "GET") return json({ error: "Use GET to read the roster." }, 405, { Allow: "GET" });

    const offsets = url.searchParams.getAll("offset");
    const rawOffset = offsets[0] ?? "0";
    if (offsets.length > 1 || !/^\d{1,9}$/.test(rawOffset)) {
      return json({ error: "offset must be one integer between 0 and 999999999." }, 400);
    }

    const offset = Number(rawOffset);
    try {
      const [count, page] = await env.DB.batch([
        env.DB.prepare("SELECT COUNT(*) AS total FROM suppliers"),
        env.DB.prepare(rosterPage).bind(PAGE_SIZE, offset)
      ]);
      const suppliers = page.results.map(({ id, name, bidId, agent, quoteCents, requestId, title }) => ({
        id, name,
        bid: bidId === null ? null : { id: bidId, agent, quoteCents, requestId, title }
      }));
      return json({ total: count.results[0].total, offset, pageSize: PAGE_SIZE, suppliers });
    } catch {
      return json({ error: "The workshop roster is temporarily unavailable." }, 503);
    }
  }
};
