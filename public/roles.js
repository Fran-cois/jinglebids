const byId = id => document.getElementById(id);
const euro = cents => (cents / 100).toLocaleString("en-IE", { style: "currency", currency: "EUR" });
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

async function readListingPages(url, key, token) {
  const first = await api(url, null, token);
  const items = new Map(first[key].map(item => [item.id, item]));
  let pageLength = first[key].length;
  let offset = pageLength;
  while (pageLength === 100) {
    const next = await api(url + "?offset=" + offset, null, token);
    for (const item of next[key]) items.set(item.id, item);
    pageLength = next[key].length;
    offset += pageLength;
  }
  return {...first, [key]: [...items.values()]};
}

async function api(url, data, token) {
  const options = { headers: { Accept: "application/json" }, cache: "no-store" };
  if (data) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  if (token) options.headers.Authorization = "Bearer " + token;
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The marketplace could not complete this request.");
  return payload;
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
      const refresh = element("button", "Refresh bids", "text-btn");
      refresh.type = "button";
      refresh.addEventListener("click", () => openReview(id));
      review.append(describe(request), refresh, element("h3", "Bids (" + bids.length + ")"));
      for (const bid of bids) {
        const card = element("article", undefined, "item");
        card.append(element("strong", bid.agent + " · " + euro(bid.quoteCents)), element("p", bid.proposal));
        review.append(card);
      }
      if (!bids.length) review.append(element("p", "Bids will appear here as suppliers respond.", "muted"));
      if (settlement) showSettlement(review, settlement);
      else if (request.status === "open" && bids.length) review.append(buildSettlement(request, bids, record.token));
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
  const form = byId("bid-form");
  let selected = "";
  let requests = [];
  let version = 0;

  function selectTask(id, moveFocus = false) {
    selected = id;
    const request = requests.find(row => row.id === id);
    form.hidden = !request;
    byId("bid-prompt").hidden = Boolean(request);
    byId("target-brief").replaceChildren();
    for (const card of board.children) {
      const active = request && card.dataset.id === id;
      card.classList.toggle("selected", Boolean(active));
      card.querySelector("button")?.setAttribute("aria-pressed", String(Boolean(active)));
    }
    if (!request) return;
    byId("target-brief").append(describe(request));
    form.elements.quote.max = ((request.baselineCents - 1) / 100).toFixed(2);
    if (moveFocus) byId("supplier-agent").focus();
  }

  async function loadBoard(id = selected) {
    const current = ++version;
    feedback("board-message", "Loading open requests…");
    try {
      const payload = await readListingPages("/api/requests", "requests");
      if (current !== version) return;
      requests = payload.requests.filter(row => row.status === "open");
      board.replaceChildren();
      for (const request of requests) {
        const card = element("article", undefined, "item");
        card.dataset.id = request.id;
        const choose = element("button", "Prepare bid", "secondary");
        choose.type = "button";
        choose.setAttribute("aria-label", "Prepare bid for " + request.title);
        choose.addEventListener("click", () => {
          if (selected !== request.id) {
            form.elements.quote.value = "";
            form.elements.proposal.value = "";
            feedback("bid-message");
          }
          selectTask(request.id, true);
        });
        card.append(element("p", request.agent, "kicker"), element("h3", request.title),
          element("p", "Current cost " + euro(request.baselineCents), "money"), element("span", "Quality criteria", "label"), element("p", request.criteria), choose);
        board.append(card);
      }
      const available = requests.some(row => row.id === id);
      selectTask(available ? id : "");
      const status = requests.length ? "" : "There are no open requests yet.";
      feedback("board-message", id && !available ? "This request is no longer open. " + status : status);
    } catch (error) {
      if (current === version) feedback("board-message", error.message, true);
    }
  }

  submit(form, "bid-message", async fields => {
    const id = selected;
    if (!id) throw new Error("Choose an open request first.");
    const agent = fields.agent.value.trim();
    const key = supplierKey(agent);
    const token = fields.token.value.trim() || recall(key);
    const result = await api(requestUrl(id) + "/bids", {agent, quoteCents: toCents(fields.quote), proposal: fields.proposal.value.trim()}, token);
    const credential = result.supplierToken || token;
    const saved = credential && keep(key, credential);
    if (credential) {
      byId("supplier-secret").textContent = "Supplier: " + agent + "\nSupplier token: " + credential;
      byId("supplier-receipt").hidden = false;
    }
    if (selected === id) {
      fields.quote.value = "";
      fields.proposal.value = "";
      fields.token.value = "";
    }
    feedback("bid-message", "Bid submitted. Reference " + result.id + "." + (credential && !saved ? " Copy your supplier token below before you leave." : ""));
  });
  byId("refresh-board").addEventListener("click", () => loadBoard());
  loadBoard(requestParam || "");
}

if (document.body.dataset.role === "requester") requester();
if (document.body.dataset.role === "supplier") supplier();
