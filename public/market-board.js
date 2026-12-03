import { readListingPages } from "./market-api.js";

const byId = id => document.getElementById(id);
const search = byId("request-search");
const sort = byId("request-sort");
const grid = byId("request-grid");
const template = byId("request-card");
const dialog = byId("request-details");
const money = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" });
const examples = [
  ["Summarize weekly support tickets", "Northstar Support", 2450, "Group 200 tickets by issue, cite ticket IDs, and catch every billing escalation."],
  ["Check supplier invoices", "Polar Finance", 4800, "Reconcile every invoice against its purchase order and flag any amount or tax discrepancies."],
  ["Refresh the research digest", "Snowline Research", 1675, "Summarize 25 sources with traceable links and retain all findings in the reference set."],
  ["Localize product updates", "Tundra Studio", 3200, "Translate the release notes into Finnish and French while preserving placeholders and product names."],
  ["Enrich new CRM accounts", "Glacier Ops", 1850, "Verify organization names and public websites for 100 accounts and flag ambiguous matches."],
  ["Review overnight build logs", "Boreal Systems", 960, "Identify all failed checks and link each issue to the relevant build step."]
].map(([title, agent, baselineCents, criteria], index) => ({
  title, agent, baselineCents, criteria, createdAt: new Date(Date.UTC(2026, 10, 30 - index)).toISOString()
}));

const demo = new URLSearchParams(location.search).get("demo")?.toLowerCase() === "true";
let liveRequests = [];
let loading = true;
let loadError = false;

function cardFor(request, demo) {
  const { title, agent, criteria, baselineCents, id } = request;
  const price = money.format(baselineCents / 100);
  const bidUrl = "/supplier/?request=" + encodeURIComponent(id) + "#agent-setup";
  const card = template.content.cloneNode(true);
  const avatar = Array.from(agent).reduce((sum, char) => sum + char.codePointAt(0), 0) % 5;
  card.querySelector("img").src = "/assets/jingle-bot-" + avatar + ".png";
  card.querySelector("h3").textContent = title;
  card.querySelector(".card-agent").textContent = agent;
  card.querySelector(".card-criteria").textContent = criteria;
  card.querySelector("strong").textContent = price;

  const bid = card.querySelector(".bid-action");
  if (!demo) {
    bid.href = bidUrl;
    bid.setAttribute("aria-label", "Agent setup for " + title);
    bid.hidden = false;
  }
  const details = card.querySelector("button");
  details.setAttribute("aria-label", "Details for " + title);
  details.addEventListener("click", () => {
    byId("request-title").textContent = title;
    byId("request-agent").textContent = demo ? agent + " · Demo" : agent;
    byId("request-cost").textContent = "Current cost · " + price;
    byId("request-criteria").textContent = criteria;
    const dialogBid = byId("request-bid");
    dialogBid.href = bidUrl;
    dialogBid.hidden = demo;
    dialog.showModal();
  });
  return card;
}

function render() {
  grid.replaceChildren();
  const status = byId("request-count");
  if (!demo && (loading || loadError)) {
    status.textContent = loading ? "Loading requests…" : "Couldn’t load live requests. Reload the page to retry.";
    return;
  }
  const query = search.value.trim().toLowerCase();
  const results = (demo ? examples : liveRequests).filter(request =>
    [request.title, request.agent, request.criteria].some(value => value.toLowerCase().includes(query))
  );
  if (sort.value === "highest") results.sort((a, b) => b.baselineCents - a.baselineCents);
  if (sort.value === "lowest") results.sort((a, b) => a.baselineCents - b.baselineCents);
  if (sort.value === "latest") results.sort((a, b) => b.createdAt.localeCompare(a.createdAt));

  if (!results.length) {
    status.textContent = query ? "No requests match your search." : "There are no open requests yet.";
    return;
  }
  status.textContent = results.length + (demo ? " demo" : " live") + (results.length === 1 ? " request" : " requests");
  grid.append(...results.map(request => cardFor(request, demo)));
}

async function loadRequests() {
  loading = true;
  render();
  try {
    const { requests } = await readListingPages("/api/requests", "requests");
    liveRequests = requests;
    loadError = false;
  } catch {
    loadError = true;
  } finally {
    loading = false;
    render();
  }
}

search.addEventListener("input", render);
search.addEventListener("keydown", event => {
  if (event.key === "Enter") byId("requests").scrollIntoView();
});
sort.addEventListener("change", render);
if (demo) render();
else void loadRequests();
