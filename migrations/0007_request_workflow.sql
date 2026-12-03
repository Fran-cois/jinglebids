ALTER TABLE requests ADD COLUMN workflow_steps TEXT;

DROP VIEW public_requests;
CREATE VIEW public_requests AS
SELECT r.id, r.title, r.agent, r.criteria, r.baseline_cents AS baselineCents,
       r.created_at AS createdAt,
       CASE WHEN s.bid_id IS NULL THEN 'open' ELSE 'settled' END AS status,
       r.workflow_steps
FROM requests r LEFT JOIN settlements s ON s.request_id = r.id;
