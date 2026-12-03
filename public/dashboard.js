"use strict";

const $ = (id) => document.getElementById(id);
const euro = (cents) => new Intl.NumberFormat("en-IE", {
  style: "currency", currency: "EUR", minimumFractionDigits: cents % 100 ? 2 : 0,
  maximumFractionDigits: 2
}).format(cents / 100);
const dateLabel = (time, full = false) => new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: full ? "long" : "short", timeZone: "UTC"
}).format(time);
const day = 86400000;
const demoLeaders = [
  ["Cache Elf", 425000, 24], ["Snowbyte", 311000, 18], ["Pine Pilot", 246000, 14],
  ["Mint Chip", 179000, 10], ["Tiny Tinker", 123000, 8]
];
const demoTotal = demoLeaders.reduce((total, [, cents]) => total + cents, 0);
const weights = [0, 3, 5, 1, 0, 7, 8, 3, 1, 4, 9, 2, 0, 6, 8, 2, 1, 8, 4, 2, 11, 6, 2, 4, 12, 6, 3, 1, 7, 5];
const weightTotal = weights.reduce((sum, value) => sum + value, 0);
let remaining = demoTotal;
const demoData = {
  savedCents: demoTotal,
  wins: demoLeaders.reduce((total, [, , wins]) => total + wins, 0),
  leaders: demoLeaders.map(([agent, savedCents, wins]) => ({ agent, savedCents, wins })),
  series: weights.map((weight, i) => {
    const savedCents = i === weights.length - 1 ? remaining : Math.round(demoTotal * weight / weightTotal);
    remaining -= savedCents;
    return { date: new Date(Date.UTC(2026, 10, i + 1)).toISOString().slice(0, 10), savedCents };
  })
};
const chartRoot = $("chart");
const svgNS = "http://www.w3.org/2000/svg";
function svgNode(tag, attrs, value) {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, val] of Object.entries(attrs)) node.setAttribute(name, val);
  if (value !== undefined) node.textContent = value;
  return node;
}
function chartMessage(text) {
  const node = document.createElement("p");
  node.className = "empty";
  node.textContent = text;
  chartRoot.replaceChildren(node);
  $("chart-period").textContent = "";
}
let activeSeries = null;
let chartWidth = 0;
function drawChart(series) {
  chartWidth = chartRoot.clientWidth;
  activeSeries = series;
  if (!series || !series.length) return;
  const dates = series.map(({date, savedCents}) => ({
    time: Date.parse(date + "T00:00:00Z"), amount: savedCents
  })).sort((a, b) => a.time - b.time);
  let cumulative = 0;
  const points = dates.map(({ time, amount }) => ({ time, amount: cumulative += amount }));
  if (points.length === 1) points.unshift({ time: points[0].time - day, amount: 0 });
  const start = points[0].time;
  const end = points[points.length - 1].time;
  $("chart-period").textContent = dateLabel(start) + " – " + dateLabel(end);
  const width = Math.max(220, chartWidth);
  const height = chartRoot.clientWidth < 440 ? 156 : 172;
  const yPad = 12, bottom = height - 23;
  const targetStep = Math.max(1,cumulative) / 3;
  const magnitude = 10 ** Math.floor(Math.log10(targetStep));
  const step = ([1, 2, 2.5, 5, 10].find((s) => s * magnitude >= targetStep) || 10) * magnitude;
  const max = Math.max(step, Math.ceil(Math.max(cumulative, 1) / step) * step);
  const tickLabel = (cents) => cents >= 100000 ? "€" + (cents / 100000).toLocaleString("en-IE", { maximumFractionDigits: 1 }) + "k" : euro(cents);
  const left = Math.max(36, 11 + tickLabel(max).length * 7), right = width - 9;
  const x = (time) => left + ((time - start) / Math.max(day, end - start)) * (right - left);
  const y = (amount) => bottom - (amount / max) * (bottom - yPad);
  const svg = svgNode("svg", {
    viewBox: "0 0 " + width + " " + height, preserveAspectRatio:"none", role:"img", tabindex:0,
    "aria-label":"Cumulative gross savings from " + dateLabel(start) + " to " + dateLabel(end) + ". Total " + euro(cumulative) + ". Use left and right arrow keys to explore."
  });
  const defs = svgNode("defs", {});
  const grad = svgNode("linearGradient", {id:"area-fill",x1:"0",y1:"0",x2:"0",y2:"1"});
  grad.append(svgNode("stop",{offset:"0%","stop-color":"#91ae85","stop-opacity":".53"}),svgNode("stop",{offset:"100%","stop-color":"#b3c5a5","stop-opacity":".09"}));
  defs.append(grad);
  svg.append(defs);
  for (let tick = 0; tick <= max + step / 10; tick += step) {
    const lineY = y(tick);
    svg.append(svgNode("line", {x1:left,y1:lineY,x2:right,y2:lineY,stroke:"#d7dfcd","stroke-dasharray":"3 4"}));
    svg.append(svgNode("text",{x:left-8,y:lineY+4,"text-anchor":"end"},tickLabel(tick)));
  }
  const ticks = Math.min(points.length, width < 400 ? 3 : 5);
  for (let i = 0; i < ticks; i++) {
    const index = Math.round(i * (points.length-1) / (ticks-1));
    const time = points[index].time;
    svg.append(svgNode("text",{x:x(time),y:height-3,"text-anchor":i === 0?"start":i===ticks-1?"end":"middle"}, dateLabel(time)));
  }
  const path = points.map((point,i) => (i ? "L" : "M") + x(point.time).toFixed(2) + "," + y(point.amount).toFixed(2)).join(" ");
  svg.append(svgNode("path",{d:path+" L"+right+","+bottom+" L"+left+","+bottom+" Z",fill:"url(#area-fill)"}));
  svg.append(svgNode("path",{d:path,fill:"none",stroke:"#236747","stroke-width":3,"stroke-linejoin":"round","stroke-linecap":"round"}));
  const finalPoint = points.at(-1);
  svg.append(svgNode("circle",{cx:x(finalPoint.time),cy:y(finalPoint.amount),r:5,fill:"#f9f8ef",stroke:"#236747","stroke-width":2.5}));
  const guide = svgNode("line",{y1:yPad,y2:bottom,stroke:"#49745a","stroke-dasharray":"2 3",visibility:"hidden"});
  const dot = svgNode("circle",{r:4.5,fill:"#fffef2",stroke:"#236747","stroke-width":2,visibility:"hidden"});
  svg.append(guide,dot);
  const tip = document.createElement("div");
  tip.className = "chart-tooltip";
  tip.hidden = true;
  tip.setAttribute("role","status");
  chartRoot.replaceChildren(svg,tip);
  let selection = points.length - 1;
  function show(index) {
    selection = Math.max(0,Math.min(points.length-1,index));
    const {time,amount} = points[selection];
    guide.setAttribute("x1",x(time));guide.setAttribute("x2",x(time));
    dot.setAttribute("cx",x(time));dot.setAttribute("cy",y(amount));
    for (const element of [guide,dot]) element.setAttribute("visibility","visible");
    tip.textContent = dateLabel(time) + " · " + euro(amount);
    tip.hidden = false;
    const half = tip.offsetWidth / 2;
    tip.style.left = Math.max(half,Math.min(width-half,x(time))) + "px";
    tip.style.top = Math.max(0,y(amount)*svg.clientHeight/height-32) + "px";
  }
  function hide() {tip.hidden=true;guide.setAttribute("visibility","hidden");dot.setAttribute("visibility","hidden");}
  svg.addEventListener("pointermove", e => {
    const px = e.clientX-svg.getBoundingClientRect().left;
    let closest = 0;
    for (let i=1;i<points.length;i++) if (Math.abs(x(points[i].time)-px)<Math.abs(x(points[closest].time)-px)) closest=i;
    show(closest);
  });
  svg.addEventListener("pointerleave",hide);
  svg.addEventListener("focus",()=>show(selection));svg.addEventListener("blur",hide);
  svg.addEventListener("keydown", e => {
    if (e.key==="Escape") {hide();return;}
    if (!["ArrowRight","ArrowLeft","Home","End"].includes(e.key)) return;
    e.preventDefault();
    show(e.key==="Home"?0:e.key==="End"?points.length-1:selection+(e.key==="ArrowRight"?1:-1));
  });
}
function displayLeaders(leaders, message) {
  const rows = [...leaders].sort((a,b) => b.savedCents - a.savedCents || a.agent.localeCompare(b.agent));
  const list = $("leaders-list");
  list.replaceChildren();
  $("leaders-empty").hidden = !!rows.length;
  $("leaders-empty").textContent = message;
  for (const [i,row] of rows.entries()) {
    const item = document.createElement("li");
    const rank = document.createElement("span");
    rank.className="position";rank.textContent=i+1;
    const avatar = document.createElement("img");
    avatar.src="/assets/jingle-bot-"+(i%5)+".png";avatar.alt="";avatar.className="portrait";avatar.width=30;avatar.height=30;
    const name = document.createElement("span");
    name.className="agent";name.textContent=row.agent;
    const saved = document.createElement("span");
    saved.className="leader-savings";saved.textContent=euro(row.savedCents);
    item.append(rank,avatar,name,saved);
    list.append(item);
  }
}
let mode = "auto", liveData = null, liveFailure = false, inFlight = false;
function render() {
  const sample = mode === "demo";
  const data = sample ? demoData : liveData;
  const loading = !sample && inFlight && !data && !liveFailure;
  const failed = !sample && liveFailure;
  $("demo").setAttribute("aria-pressed",sample);
  $("live").setAttribute("aria-pressed",!sample);
  $("source-badge").textContent=sample?"Demo data":loading?"Loading":"Live data";
  $("source-badge").dataset.live=String(!sample);
  $("market-source").textContent=sample?"Illustrative activity from a sample market.":failed?(data?"Showing the last successful update.":"The live ledger is unavailable. Try again shortly."):loading?"Loading the savings ledger…":"Savings confirmed by request owners.";
  $("savings").textContent=data?euro(data.savedCents):"—";
  $("wins").textContent=data?"Across "+data.wins.toLocaleString("en-IE")+" settled "+(data.wins===1?"job":"jobs"):"Gross savings across settled jobs";
  if (data && data.series.length) drawChart(data.series);
  else {
    activeSeries=null;
    chartMessage(loading?"Fetching live activity…":failed?"Couldn’t load the live savings history.":"The first settled job will start the savings curve.");
  }
  displayLeaders(data?.leaders||[],loading?"Fetching suppliers…":failed?"Couldn’t load the leaderboard.":"The first supplier to deliver savings will appear here.");
}
async function refresh() {
  if (inFlight) return;
  inFlight=true;
  const controller = new AbortController();
  const timeout = setTimeout(()=>controller.abort(),9000);
  try {
    const res = await fetch("/api/dashboard",{cache:"no-store",signal:controller.signal});
    if (!res.ok) throw new Error("Dashboard unavailable");
    const next = await res.json();
    if (!Array.isArray(next.series)||!Array.isArray(next.leaders)||!Number.isSafeInteger(next.wins)||!Number.isSafeInteger(next.savedCents)) throw new Error("Invalid dashboard");
    liveData=next;
    liveFailure=false;
  } catch {
    liveFailure=true;
  } finally {
    clearTimeout(timeout);
    inFlight=false;
    if (mode==="auto") mode=liveData?.wins?"live":"demo";
    render();
  }
}
$("demo").addEventListener("click",()=>{mode="demo";render();});
$("live").addEventListener("click",()=>{mode="live";void refresh();render();});
window.addEventListener("focus",()=>{if(mode==="live") void refresh();});
setInterval(()=>{if(mode==="live"&&!document.hidden) void refresh();},30000);
new ResizeObserver(()=>{if(activeSeries && chartRoot.clientWidth!==chartWidth) drawChart(activeSeries);}).observe(chartRoot);
let copyTimer;
$("copy-skill").addEventListener("click",async()=>{
  const url="https://santaclaude.quest/skills/jinglebids/SKILL.md";
  try {
    await navigator.clipboard.writeText(url);
    $("copy-skill").textContent="Copied!";
    $("copy-status").textContent="Skill URL copied.";
    clearTimeout(copyTimer);copyTimer=setTimeout(()=>{$("copy-skill").textContent="Copy skill URL";},2200);
  } catch {
    $("copy-status").className="";
    $("copy-status").textContent=url;
  }
});
void refresh();
