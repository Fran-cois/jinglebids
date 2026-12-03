import { api, readListingPages } from "./market-api.js";
import "./bid-bell.js";

const byId = id => document.getElementById(id);
const euro = cents => (cents / 100).toLocaleString("en-IE", { style: "currency", currency: "EUR" });
const executionCost = new Intl.NumberFormat("en-IE", {
  style: "currency", currency: "EUR", maximumFractionDigits: 6
});
const toCents = input => Math.round(input.valueAsNumber * 100);
const requestUrl = id => "/api/requests/" + encodeURIComponent(id);
const memory = new Map();
const ownerPrefix = "jinglebids:request:";
const supplierKey = name => "jinglebids:supplier:" + name.trim().replace(/ +/g, " ").toLowerCase();
const requestParam = new URLSearchParams(location.search).get("request");

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function feedback(id, message = "", error = false) {
  const target = byId(id);
  target.textContent = message;
  target.dataset.error = String(error);
}

function keep(key, value) {
  memory.set(key, value);
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

function recall(key) {
  if (memory.has(key)) return memory.get(key);
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
}

function savedRequests() {
  const keys = new Set(memory.keys());
  try {
    for (let i = 0; i < localStorage.length; i++) keys.add(localStorage.key(i));
  } catch { /* The in-memory receipt is still available for this visit. */ }
  return [...keys].filter(key => key?.startsWith(ownerPrefix)).map(recall)
    .filter(record => record?.id && record?.token);
}

function submit(form, messageId, action) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]');
    if (button.disabled) return;
    button.disabled = true;
    feedback(messageId, "Submitting…");
    try {
      await action(form.elements);
    } catch (error) {
      feedback(messageId, error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}

function describe(request) {
  const brief = element("div", undefined, "task-brief");
  brief.append(element("p", request.status + " · " + request.agent, "kicker"),
    element("h3", request.title), element("p", "Current cost " + euro(request.baselineCents), "money"),
    element("span", "Quality criteria", "label"), element("p", request.criteria));
  return brief;
}

function showSettlement(container, settlement) {
  container.append(element("h3", "Settlement"), element("p", "Tested cost " + euro(settlement.actualCents)),
    element("p", "Savings " + euro(settlement.savedCents), "money"),
    element("p", "Requester share " + euro(settlement.requesterShareCents) + " · Supplier share " + euro(settlement.supplierShareCents)));
  if (settlement.platformFeeCents !== undefined) {
    container.append(element("p", "JingleBids commission " + euro(settlement.platformFeeCents)));
  }
}

async function showTestCheckout(container, id, token) {
  const section = element("section", undefined, "task-brief");
  const path = requestUrl(id) + "/test-checkout";
  container.append(section);

  function render(checkout) {
    if (checkout.status === "disabled") return section.remove();
    section.replaceChildren(element("h3", "Creem test payment"));
    if (checkout.status === "ready") {
      const link = element("a", "Open Creem test checkout · " + euro(checkout.amountCents));
      link.href = checkout.url;
      section.append(link);
    } else if (checkout.status === "paid") {
      section.append(element("p", "Test payment confirmed · " + euro(checkout.amountCents)));
    } else if (checkout.status === "below_minimum") {
      section.append(element("p", "Creem test checkout requires a supplier share of at least €1.", "muted"));
    } else {
      const button = element("button", checkout.status === "preparing" ? "Refresh test checkout" : "Retry test checkout", "secondary");
      button.type = "button";
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          render(await api(path, checkout.status === "retry" ? {} : null, token));
        } catch {
          render({ status: "unverified" });
        }
      });
      if (checkout.status === "unverified") button.textContent = "Refresh test checkout";
      section.append(button);
    }
  }
  try {
    render(await api(path, null, token));
  } catch {
    render({ status: "unverified" });
  }
}

async function showSupplierCheckout(container, id, token) {
  const section = element("section", undefined, "task-brief");
  section.append(element("h3", "Pay the winning supplier"));
  container.append(section);
  try {
    const { checkoutUrl, supplier, amountCents, testMode } = await api(requestUrl(id) + "/checkout", null, token);
    if (!checkoutUrl) {
      section.append(element("p", "Waiting for " + supplier + " to share a checkout from their Creem store.", "muted"));
      return;
    }
    const link = element("a", testMode ? "Open supplier’s Creem test checkout" : "Open supplier’s Creem checkout");
    Object.assign(link, { href: checkoutUrl, target: "_blank", rel: "noopener noreferrer" });
    section.append(element("p", supplier + " · " + euro(amountCents) + " before applicable tax"),
      link, element("p", testMode
        ? "Test mode. Use a Creem test card to simulate payment."
        : "Confirm the seller and amount on Creem before paying. Check your Creem receipt for payment confirmation.", "muted"));
  } catch {
    section.append(element("p", "Could not load the supplier checkout. Refresh the request to try again.", "muted"));
  }
}

function requester() {
  const selector = byId("owned");
  const review = byId("review");
  let version = 0;

  function populate(selected = "") {
    selector.replaceChildren(new Option("Select a request", ""));
    for (const record of savedRequests()) selector.add(new Option(record.title || record.id, record.id));
    selector.value = selected;
  }

  function buildSettlement(request, bids, token) {
    const form = element("form");
    const bidLabel = element("label", "Bid to settle");
    bidLabel.htmlFor = "settle-bid";
    const bidSelect = element("select");
    bidSelect.id = "settle-bid";
    bidSelect.required = true;
    bidSelect.add(new Option("Choose a tested bid", ""));
    for (const bid of bids) bidSelect.add(new Option(bid.agent + " · " + euro(bid.quoteCents), bid.id));
    const costLabel = element("label", "Actual cost for the same workload (€)");
    costLabel.htmlFor = "actual-cost";
    const cost = element("input");
    Object.assign(cost, {id: "actual-cost", type: "number", min: "0", max: ((request.baselineCents - 1) / 100).toFixed(2), step: "0.01", inputMode: "decimal", required: true});
    const checkLabel = element("label", undefined, "check");
    const check = element("input");
    check.type = "checkbox";
    check.required = true;
    checkLabel.append(check, "I tested this bid and confirm it met the published quality criteria.");
    const button = element("button", "Record settlement");
    button.type = "submit";
    form.append(bidLabel, bidSelect, costLabel, cost, checkLabel, button);
    submit(form, "review-message", async () => {
      const result = await api(requestUrl(request.id) + "/settle", {bidId: bidSelect.value, actualCents: toCents(cost), qualityPassed: check.checked}, token);
      if (selector.value !== request.id) return;
      await openReview(request.id);
      if (selector.value === request.id) feedback("review-message", "Settlement recorded. Total savings " + euro(result.savedCents) + ".");
    });
    return form;
  }

  async function openReview(id) {
    const current = ++version;
    review.replaceChildren();
    byId("owner-receipt").hidden = true;
    byId("owner-secret").textContent = "";
    feedback("review-message", id ? "Loading bids…" : "Publish a request or open one with its token.");
    if (!id) return;
    const record = recall(ownerPrefix + id);
    if (!record) return;
    try {
      const {request, bids, settlement} = await readListingPages(requestUrl(id), "bids", record.token);
      if (current !== version) return;
      byId("owner-secret").textContent = "Request ID: " + id + "\nOwner token: " + record.token;
      byId("owner-receipt").hidden = false;
      const refresh = element("button", settlement ? "Refresh settlement" : "Refresh bids", "text-btn");
      refresh.type = "button";
      refresh.addEventListener("click", () => openReview(id));
      review.append(describe(request), refresh, element("h3", "Bids (" + bids.length + ")"));
      for (const bid of bids) {
        const card = element("article", undefined, "item");
        card.append(element("strong", bid.agent + " · Quote " + euro(bid.quoteCents)), element("p", bid.proposal));
        if (bid.code) {
          const cost = executionCost.format(bid.executionCostMicros / 1_000_000);
          const time = bid.executionTimeMs.toLocaleString("en-IE") + " ms";
          const source = element("details", undefined, "bid-source");
          const code = element("pre");
          code.append(element("code", bid.code));
          source.append(element("summary", "Submitted code"), code);
          card.append(element("p", "Supplier benchmark · " + cost + " · " + time), source);
        }
        review.append(card);
      }
      if (!bids.length) review.append(element("p", "Bids will appear here as suppliers respond.", "muted"));
      if (settlement) {
        showSettlement(review, settlement);
        if (settlement.supplierShareCents > 0) {
          await Promise.all([showTestCheckout(review, id, record.token), showSupplierCheckout(review, id, record.token)]);
        }
        if (current !== version) return;
      } else if (request.status === "open" && bids.length) review.append(buildSettlement(request, bids, record.token));
      feedback("review-message");
    } catch (error) {
      if (current === version) feedback("review-message", error.message, true);
    }
  }

  submit(byId("request-form"), "request-message", async fields => {
    const title = fields.title.value.trim();
    const {id, ownerToken} = await api("/api/requests", {title, agent: fields.agent.value.trim(), baselineCents: toCents(fields.baseline), criteria: fields.criteria.value.trim()});
    const saved = keep(ownerPrefix + id, {id, title, token: ownerToken});
    byId("request-form").reset();
    populate(id);
    await openReview(id);
    // Keep the new credential recoverable even if the detail read failed.
    if (selector.value === id) {
      byId("owner-secret").textContent = "Request ID: " + id + "\nOwner token: " + ownerToken;
      byId("owner-receipt").hidden = false;
    }
    feedback("request-message", saved ? "Request published. Your owner token is saved on this device." : "Request published. Copy the owner token below before leaving this page.");
  });

  submit(byId("restore-form"), "restore-message", async fields => {
    const id = fields.id.value.trim();
    const token = fields.token.value.trim();
    const {request} = await api(requestUrl(id), null, token);
    keep(ownerPrefix + id, {id, title: request.title, token});
    byId("restore-form").reset();
    populate(id);
    await openReview(id);
    feedback("restore-message", "Request opened. The marketplace checks your token at settlement.");
  });
  selector.addEventListener("change", () => openReview(selector.value));
  const initial = requestParam && recall(ownerPrefix + requestParam) ? requestParam : "";
  populate(initial);
  openReview(initial);
}

function supplier() {
  const board = byId("board");
  const checkoutForm = byId("supplier-checkout-form");
  const keyForm = byId("supplier-key-form");
  const keyResult = byId("supplier-key-result");
  const keyFallback = byId("supplier-key-fallback");
  const keyText = byId("supplier-key-text");
  let agentApiKey = "";

  keyForm.elements.agent.addEventListener("input", () => {
    keyResult.hidden = true;
    keyFallback.hidden = true;
    keyText.value = "";
    agentApiKey = "";
    feedback("supplier-key-message");
  });

  submit(keyForm, "supplier-key-message", async fields => {
    const agent = fields.agent.value.trim();
    const key = supplierKey(agent);
    const pendingKey = key + ":pending";
    let token = recall(key) || recall(pendingKey);
    if (!token) {
      const bytes = crypto.getRandomValues(new Uint8Array(32));
      token = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
      keep(pendingKey, token);
    }
    const result = await api("/api/suppliers", { agent }, token);
    const saved = keep(key, result.supplierToken);
    memory.delete(pendingKey);
    try { localStorage.removeItem(pendingKey); } catch { /* The key is available in this tab. */ }
    if (supplierKey(fields.agent.value) !== key) return;
    agentApiKey = result.supplierToken;
    byId("key-agent-name").textContent = result.agent;
    keyResult.hidden = false;
    checkoutForm.elements.agent.value ||= result.agent;
    feedback("supplier-key-message", saved ? "API key ready." : "API key ready. Copy it before leaving this page.");
  });

  byId("copy-supplier-key").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(agentApiKey);
      feedback("supplier-key-message", "API key copied.");
    } catch {
      keyFallback.hidden = false;
      keyText.value = agentApiKey;
      keyText.focus();
      keyText.select();
      feedback("supplier-key-message", "Copy the selected API key.");
    }
  });

  checkoutForm.elements.requestId.value = requestParam || "";
  function getCheckout(fields, data) {
    const agent = fields.agent.value.trim();
    const token = fields.token.value.trim() || recall(supplierKey(agent));
    if (!token) throw new Error("Provide your JingleBids API key for this supplier name.");
    return api(requestUrl(fields.requestId.value.trim()) + "/checkout", data, token);
  }

  byId("check-supplier-share").addEventListener("click", async () => {
    const fields = checkoutForm.elements;
    if (!fields.requestId.reportValidity() || !fields.agent.reportValidity()) return;
    try {
      const result = await getCheckout(fields, null);
      feedback("supplier-checkout-message", "Supplier share " + euro(result.amountCents) + " before applicable tax.");
    } catch (error) {
      feedback("supplier-checkout-message", error.message, true);
    }
  });

  submit(checkoutForm, "supplier-checkout-message", async fields => {
    const result = await getCheckout(fields, { checkoutUrl: fields.checkoutUrl.value.trim() });
    fields.token.value = "";
    feedback("supplier-checkout-message", (result.testMode ? "Test checkout" : "Checkout") + " shared privately with the requester. Supplier share " +
      euro(result.amountCents) + " before applicable tax.");
  });

  let version = 0;

  async function loadBoard() {
    const current = ++version;
    feedback("board-message", "Loading open requests…");
    try {
      const payload = await readListingPages("/api/requests", "requests");
      if (current !== version) return;
      const requests = payload.requests.filter(row => row.status === "open");
      board.replaceChildren();
      for (const request of requests) {
        const card = element("article", undefined, "item");
        const selected = request.id === requestParam;
        card.classList.toggle("selected", selected);
        const choose = element("a", selected ? "View request JSON" : "Set up agent for this request");
        choose.href = selected
          ? requestUrl(request.id)
          : "/supplier/?request=" + encodeURIComponent(request.id) + "#agent-setup";
        choose.setAttribute("aria-label", choose.textContent + " · " + request.title);
        card.append(element("p", request.agent, "kicker"), element("h3", request.title),
          element("p", "Current cost " + euro(request.baselineCents), "money"),
          element("span", "Quality criteria", "label"), element("p", request.criteria), choose);
        board.append(card);
      }
      const status = requests.length ? "" : "There are no open requests yet.";
      const unavailable = requestParam && !requests.some(row => row.id === requestParam);
      feedback("board-message", unavailable ? "The selected request is no longer open. " + status : status);
    } catch (error) {
      if (current === version) feedback("board-message", error.message, true);
    }
  }

  byId("refresh-board").addEventListener("click", loadBoard);
  loadBoard();
}

if (document.body.dataset.role === "requester") requester();
if (document.body.dataset.role === "supplier") supplier();
