import { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Easing,
  Sequence,
  continueRender,
  delayRender,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const FPS = 30;
const C = {
  paper: "#f4f3ee",
  ink: "#26221f",
  muted: "#675a53",
  line: "#e2d5ce",
  primary: "#a94312",
  hero: "#7e3415",
  blue: "#2a78d6",
  orange: "#eb6834",
  white: "#ffffff",
};
const FONT = '"DM Sans", "Helvetica Neue", Helvetica, Arial, sans-serif';

const SCENES = [
  { id: "job", seconds: 20 },
  { id: "market", seconds: 24 },
  { id: "forge", seconds: 20 },
  { id: "chart", seconds: 12 },
  { id: "gate", seconds: 9 },
  { id: "keenable", seconds: 9 },
  { id: "close", seconds: 8 },
];
export const TOTAL_FRAMES = SCENES.reduce((s, x) => s + x.seconds * FPS, 0);

const ITEMS = [
  ["own_domain", "Own domain"],
  ["product_live", "Product is live"],
  ["privacy_policy", "Privacy policy"],
  ["terms_of_service", "Terms of service"],
  ["pricing_visible", "Pricing visible"],
  ["support_email", "Support email"],
  ["acceptable_product", "Allowed product"],
];

const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const pct = (v) => (isNum(v) ? `${(v * 100).toFixed(1)}%` : "n/a");
const usd = (v) => (isNum(v) ? `$${v.toFixed(v < 0.1 ? 4 : 3)}` : "n/a");
const eur = (v, cur) => (isNum(v) ? `${cur || "EUR"} ${v.toFixed(2)}` : "n/a");
const num = (v, d = 0) => (isNum(v) ? v.toLocaleString("en-US", { maximumFractionDigits: d }) : "n/a");

const ease = (frame, from, to, outFrom = 0, outTo = 1) =>
  interpolate(frame, [from, to], [outFrom, outTo], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.16, 1, 0.3, 1),
  });

const useFont = () => {
  const [handle] = useState(() => delayRender("font"));
  useEffect(() => {
    const face = new FontFace("DM Sans", `url(${staticFile("jingle-sans.woff2")}) format("woff2")`, {
      weight: "100 1000",
    });
    face
      .load()
      .then((f) => document.fonts.add(f))
      .catch(() => undefined)
      .finally(() => continueRender(handle));
  }, [handle]);
};

const Watermark = () => (
  <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", pointerEvents: "none", zIndex: 50 }}>
    <div
      style={{
        transform: "rotate(-18deg)",
        fontSize: 120,
        fontWeight: 900,
        color: "rgba(200, 0, 0, 0.22)",
        border: "12px solid rgba(200, 0, 0, 0.22)",
        padding: "10px 50px",
        borderRadius: 24,
        whiteSpace: "nowrap",
        letterSpacing: "-0.02em",
      }}
    >
      FIXTURE, not real results
    </div>
  </AbsoluteFill>
);

const Caption = ({ lines }) => {
  const frame = useCurrentFrame();
  const current = [...lines].reverse().find((l) => frame >= l.at * FPS);
  if (!current) return null;
  const opacity = ease(frame, current.at * FPS, current.at * FPS + 10);
  return (
    <div
      style={{
        position: "absolute",
        left: 160,
        right: 160,
        bottom: 56,
        textAlign: "center",
        zIndex: 40,
        opacity,
      }}
    >
      <span
        style={{
          display: "inline-block",
          background: "rgba(38, 34, 31, 0.88)",
          color: C.white,
          fontSize: 44,
          fontWeight: 600,
          lineHeight: 1.3,
          padding: "14px 30px",
          borderRadius: 14,
        }}
      >
        {current.text}
      </span>
    </div>
  );
};

const Title = ({ children, sub }) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ position: "absolute", left: 120, top: 80, right: 120, opacity: ease(frame, 0, 15) }}>
      <div style={{ fontSize: 76, fontWeight: 850, letterSpacing: "-0.04em", color: C.ink, lineHeight: 1.05 }}>
        {children}
      </div>
      {sub ? <div style={{ fontSize: 38, color: C.muted, marginTop: 14, fontWeight: 500 }}>{sub}</div> : null}
    </div>
  );
};

const Card = ({ children, style, appear = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - appear, fps, config: { damping: 200 } });
  return (
    <div
      style={{
        background: C.white,
        border: `2px solid ${C.line}`,
        borderRadius: 20,
        padding: "26px 30px",
        opacity: s,
        transform: `translateY(${(1 - s) * 30}px)`,
        boxShadow: "0 8px 24px rgba(38,34,31,0.08)",
        ...style,
      }}
    >
      {children}
    </div>
  );
};

const SceneJob = () => {
  const frame = useCurrentFrame();
  const pages = 6;
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub="Creem reviews every store before it can take live payments">A store must pass review first</Title>
      <div style={{ position: "absolute", left: 120, top: 300, width: 760 }}>
        {ITEMS.map(([id, label], i) => (
          <Card key={id} appear={30 + i * 12} style={{ padding: "14px 24px", marginBottom: 14, display: "flex", alignItems: "center", gap: 20 }}>
            <div style={{ width: 40, height: 40, borderRadius: 10, background: C.primary, color: C.white, fontSize: 28, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>
              {i + 1}
            </div>
            <div style={{ fontSize: 38, fontWeight: 650, color: C.ink }}>{label}</div>
          </Card>
        ))}
      </div>
      <div style={{ position: "absolute", left: 1000, top: 300, width: 800 }}>
        <Card appear={150} style={{ marginBottom: 30 }}>
          <div style={{ fontSize: 34, color: C.muted, fontWeight: 600 }}>Public checklist, typical wait</div>
          <div style={{ fontSize: 88, fontWeight: 900, color: C.primary, letterSpacing: "-0.03em" }}>1 to 2 working days</div>
        </Card>
        <Card appear={300}>
          <div style={{ fontSize: 34, color: C.muted, fontWeight: 600, marginBottom: 18 }}>Today: one big model reads the whole site</div>
          <div style={{ display: "flex", gap: 14 }}>
            {Array.from({ length: pages }).map((_, i) => (
              <div
                key={i}
                style={{
                  width: 100,
                  height: 130,
                  borderRadius: 10,
                  background: C.orange,
                  opacity: ease(frame, 320 + i * 15, 335 + i * 15),
                  transform: `translateY(${ease(frame, 320 + i * 15, 335 + i * 15, -40, 0)}px)`,
                }}
              />
            ))}
          </div>
          <div style={{ fontSize: 36, fontWeight: 750, color: C.ink, marginTop: 18 }}>Every page, every store, every time</div>
        </Card>
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "Before a store can take payments, Creem reviews it." },
          { at: 5, text: "The checklist is public: domain, live product, policies, prices, email, allowed product." },
          { at: 10, text: "Reviews typically take 1 to 2 working days." },
          { at: 14, text: "An agent reads whole websites with a big model, every time." },
        ]}
      />
    </AbsoluteFill>
  );
};

const SceneMarket = ({ data }) => {
  const frame = useCurrentFrame();
  const s = data.savings || {};
  const money = (v) => eur(v, s.currency);
  const steps = [
    ["Request", `Current cost ${money(s.baseline_eur)}`, s.period || ""],
    ["Our bid", `New cost ${money(s.actual_eur)}`, `Variant ${(data.gate && data.gate.candidate) || "C"} as a new resource`],
    ["Proof", `Run ${data.run_id || "n/a"}`, "Measured on frozen snapshots"],
    ["Creem checkout", "TEST mode", "Bound to the offer ID"],
    ["Settlement", "Paid, then adopted", "Profile revision goes up"],
  ];
  const req = isNum(s.requester_share_eur) ? s.requester_share_eur : 0;
  const sup = isNum(s.supplier_share_eur) ? s.supplier_share_eur : 0;
  const share = req + sup > 0 ? req / (req + sup) : 0.5;
  const splitIn = ease(frame, 15 * FPS, 17 * FPS);
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub="An agent posts its costly recurring job; our agent bids">The marketplace: Jingle Bids</Title>
      <div style={{ position: "absolute", left: 120, right: 120, top: 310, display: "flex", gap: 22 }}>
        {steps.map(([head, big, small], i) => (
          <Card key={head} appear={20 + i * 70} style={{ flex: 1, padding: "24px 22px", minHeight: 250 }}>
            <div style={{ fontSize: 26, fontWeight: 800, color: C.white, background: C.primary, display: "inline-block", padding: "4px 14px", borderRadius: 8 }}>
              {i + 1}. {head}
            </div>
            <div style={{ fontSize: 36, fontWeight: 800, color: C.ink, marginTop: 18, lineHeight: 1.15, wordBreak: "break-word" }}>{big}</div>
            <div style={{ fontSize: 26, color: C.muted, marginTop: 10, fontWeight: 500 }}>{small}</div>
          </Card>
        ))}
      </div>
      <div style={{ position: "absolute", left: 120, right: 120, top: 640, opacity: splitIn }}>
        <div style={{ fontSize: 36, fontWeight: 750, color: C.ink, marginBottom: 14 }}>
          Savings {money(isNum(s.baseline_eur) && isNum(s.actual_eur) ? s.baseline_eur - s.actual_eur : null)}, split 50/50
        </div>
        <div style={{ display: "flex", height: 110, borderRadius: 16, overflow: "hidden", fontSize: 36, fontWeight: 800, color: C.white }}>
          <div style={{ width: `${share * 100 * splitIn}%`, background: C.blue, display: "flex", alignItems: "center", paddingLeft: 30, whiteSpace: "nowrap" }}>
            Requester {money(s.requester_share_eur)}
          </div>
          <div style={{ flex: 1, background: C.orange, display: "flex", alignItems: "center", justifyContent: "flex-end", paddingRight: 30, whiteSpace: "nowrap" }}>
            Our agent {money(s.supplier_share_eur)}
          </div>
        </div>
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "On Jingle Bids, the review agent posts its job with its current cost." },
          { at: 5, text: "Our agent bids a cheaper way to do the same job." },
          { at: 9, text: "The bid carries proof: a measured run on frozen snapshots." },
          { at: 13, text: "The requester pays through a Creem TEST checkout, then adopts." },
          { at: 18, text: "The savings are split 50/50 between requester and supplier." },
        ]}
      />
    </AbsoluteFill>
  );
};

const STEP_COLORS = [C.blue, C.orange, C.primary];

const SceneForge = () => {
  const frame = useCurrentFrame();
  const steps = [
    ["1. Rules", "URL, links, keywords, email regex", "free"],
    ["2. Light model", "Only where rules cannot decide", "cheap"],
    ["3. Big model", "Last resort", "expensive"],
  ];
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub="Forge, our generic solver agent, writes the cheapest checker that still passes">Rules first, models last</Title>
      <div style={{ position: "absolute", left: 120, top: 320, width: 1000 }}>
        {steps.map(([head, desc, tag], i) => (
          <Card key={head} appear={20 + i * 60} style={{ marginBottom: 24, marginLeft: i * 90, display: "flex", alignItems: "center", gap: 26, borderLeft: `14px solid ${STEP_COLORS[i]}` }}>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 46, fontWeight: 850, color: C.ink }}>{head}</div>
              <div style={{ fontSize: 30, color: C.muted, fontWeight: 500 }}>{desc}</div>
            </div>
            <div style={{ fontSize: 30, fontWeight: 800, color: STEP_COLORS[i] }}>{tag}</div>
          </Card>
        ))}
      </div>
      <div style={{ position: "absolute", left: 1230, top: 320, width: 570 }}>
        <Card appear={240} style={{ marginBottom: 26 }}>
          <div style={{ fontSize: 40, fontWeight: 850, color: C.blue }}>Researches with Keenable</div>
          <div style={{ fontSize: 30, color: C.muted, marginTop: 8 }}>Reads Creem's public rules and real pages</div>
        </Card>
        <Card appear={330}>
          <div style={{ fontSize: 40, fontWeight: 850, color: C.orange }}>Tests itself</div>
          <div style={{ fontSize: 30, color: C.muted, marginTop: 8 }}>Runs its spec on dev cases, keeps what passes</div>
        </Card>
      </div>
      <div style={{ position: "absolute", left: 120, top: 860, fontSize: 30, color: C.muted, opacity: ease(frame, 420, 440) }}>
        For each item, the first answer that is not "unsure" wins.
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "Forge builds the cheaper checker." },
          { at: 4, text: "Rules first. A light model only where rules cannot decide." },
          { at: 9, text: "The big model comes last." },
          { at: 12, text: "It researches with Keenable and tests itself on development cases." },
        ]}
      />
    </AbsoluteFill>
  );
};

const BarGroup = ({ title, rows, field, color, fmt, max, start }) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ flex: 1 }}>
      <div style={{ fontSize: 40, fontWeight: 800, color, marginBottom: 20 }}>{title}</div>
      {rows.map((r, i) => {
        const v = r[field];
        const w = isNum(v) && max > 0 ? (v / max) * 100 : 0;
        const grow = ease(frame, start + i * 8, start + i * 8 + 30);
        return (
          <div key={r.variant} style={{ display: "flex", alignItems: "center", marginBottom: 16, height: 62 }}>
            <div style={{ width: 150, fontSize: 32, fontWeight: 750, color: C.ink }}>{r.variant}</div>
            <div style={{ flex: 1, position: "relative", height: 56, background: "#ebe6df", borderRadius: 10 }}>
              <div style={{ width: `${w * grow}%`, height: "100%", background: color, borderRadius: 10 }} />
            </div>
            <div style={{ width: 190, textAlign: "right", fontSize: 34, fontWeight: 800, color: C.ink }}>{fmt(v)}</div>
          </div>
        );
      })}
    </div>
  );
};

const SceneChart = ({ data }) => {
  const rows = data.variants || [];
  const maxCost = Math.max(0, ...rows.map((r) => (isNum(r.cost_per_site_usd) ? r.cost_per_site_usd : 0)));
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub={`Run ${data.run_id || "n/a"}`}>Accuracy and cost per variant</Title>
      <div style={{ position: "absolute", left: 120, right: 120, top: 290, display: "flex", gap: 80 }}>
        <BarGroup title="Item accuracy" rows={rows} field="item_accuracy" color={C.blue} fmt={pct} max={1} start={15} />
        <BarGroup title="Cost per site (USD)" rows={rows} field="cost_per_site_usd" color={C.orange} fmt={usd} max={maxCost} start={45} />
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "Same frozen sites, same labels, every variant." },
          { at: 6, text: "Accuracy in blue, cost per site in orange." },
        ]}
      />
    </AbsoluteFill>
  );
};

const Stamp = ({ ok, appear }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - appear, fps, config: { damping: 12 } });
  return (
    <div
      style={{
        display: "inline-block",
        fontSize: 64,
        fontWeight: 900,
        color: ok ? C.blue : C.orange,
        border: `8px solid ${ok ? C.blue : C.orange}`,
        borderRadius: 16,
        padding: "4px 28px",
        transform: `rotate(-6deg) scale(${0.4 + 0.6 * s})`,
        opacity: Math.min(1, s * 1.5),
      }}
    >
      {ok ? "ACCEPTED" : "REJECTED"}
    </div>
  );
};

const SceneGate = ({ data }) => {
  const g = data.gate || {};
  const rej = data.rejected;
  const byId = Object.fromEntries((data.variants || []).map((r) => [r.variant, r]));
  const base = byId[g.baseline] || {};
  const cand = byId[g.candidate] || {};
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub="Eligible only if accuracy stays within 2 points, no prohibited product is missed, and cost drops">The gate decides</Title>
      <div style={{ position: "absolute", left: 120, right: 120, top: 330, display: "flex", gap: 40 }}>
        <Card appear={10} style={{ flex: 1.3 }}>
          <div style={{ fontSize: 36, fontWeight: 800, color: C.ink }}>
            Candidate {g.candidate || "n/a"} vs baseline {g.baseline || "n/a"}
          </div>
          <div style={{ fontSize: 32, color: C.muted, marginTop: 12 }}>
            Accuracy {pct(cand.item_accuracy)} vs {pct(base.item_accuracy)}; cost {usd(cand.cost_per_site_usd)} vs {usd(base.cost_per_site_usd)}
          </div>
          {(g.reasons || []).slice(0, 3).map((r) => (
            <div key={r} style={{ fontSize: 28, color: C.ink, marginTop: 10 }}>- {r}</div>
          ))}
          <div style={{ marginTop: 24 }}>
            <Stamp ok={Boolean(g.eligible)} appear={60} />
          </div>
        </Card>
        {rej ? (
          <Card appear={120} style={{ flex: 1 }}>
            <div style={{ fontSize: 36, fontWeight: 800, color: C.ink }}>Rejected: {rej.variant}</div>
            <div style={{ fontSize: 32, color: C.muted, marginTop: 12 }}>{rej.reason}</div>
            <div style={{ marginTop: 24 }}>
              <Stamp ok={false} appear={160} />
            </div>
          </Card>
        ) : null}
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "A candidate ships only if it passes the gate." },
          { at: 4.5, text: "A failed gate is a valid result, and we show it." },
        ]}
      />
    </AbsoluteFill>
  );
};

const Compare = ({ title, a, b, appear }) => (
  <Card appear={appear} style={{ flex: 1 }}>
    <div style={{ fontSize: 40, fontWeight: 850, color: C.ink, marginBottom: 18 }}>{title}</div>
    {[a, b].map((x, i) => (
      <div key={i} style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 14, borderLeft: `12px solid ${i === 0 ? C.blue : C.orange}`, paddingLeft: 18 }}>
        <div style={{ fontSize: 32, fontWeight: 700, color: C.ink }}>{x.label}</div>
        <div style={{ fontSize: 32, fontWeight: 800, color: C.ink, whiteSpace: "nowrap", marginLeft: 20 }}>{x.value}</div>
      </div>
    ))}
  </Card>
);

const SceneKeenable = ({ data }) => {
  const k = data.keenable || {};
  const w = k.with || {};
  const wo = k.without || {};
  const f = data.forge || {};
  const fw = f.with_keenable || {};
  const fwo = f.without_keenable || {};
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Title sub="Same model and prompt; only the input changes">Without versus with Keenable</Title>
      <div style={{ position: "absolute", left: 120, right: 120, top: 320, display: "flex", gap: 40 }}>
        <Compare
          title="Fetching pages"
          appear={10}
          a={{ label: `With: ${pct(w.item_accuracy)}`, value: `${num(w.input_tokens_per_site)} tok, ${usd(w.cost_per_site_usd)}` }}
          b={{ label: `Without: ${pct(wo.item_accuracy)}`, value: `${num(wo.input_tokens_per_site)} tok, ${usd(wo.cost_per_site_usd)}` }}
        />
        <Compare
          title="Forge research"
          appear={60}
          a={{ label: "With Keenable", value: `${pct(fw.item_accuracy)}, ${usd(fw.cost_per_site_usd)}` }}
          b={{ label: "Without Keenable", value: `${pct(fwo.item_accuracy)}, ${usd(fwo.cost_per_site_usd)}` }}
        />
      </div>
      <Caption
        lines={[
          { at: 0.5, text: "Clean Markdown from Keenable versus raw HTML, same model." },
          { at: 4.5, text: "And Forge, with and without Keenable research." },
        ]}
      />
    </AbsoluteFill>
  );
};

const SceneClose = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ background: C.hero, justifyContent: "center", alignItems: "center" }}>
      <div style={{ fontSize: 130, fontWeight: 900, color: C.white, letterSpacing: "-0.04em", opacity: ease(frame, 0, 20), transform: `scale(${ease(frame, 0, 30, 0.92, 1)})` }}>
        Cheaper agents, with proof.
      </div>
      <div style={{ fontSize: 40, color: "#f3d9cc", marginTop: 30, opacity: ease(frame, 40, 60), fontWeight: 600 }}>
        Store Review Optimizer, team Santa Claude
      </div>
    </AbsoluteFill>
  );
};

const COMPONENTS = {
  job: SceneJob,
  market: SceneMarket,
  forge: SceneForge,
  chart: SceneChart,
  gate: SceneGate,
  keenable: SceneKeenable,
  close: SceneClose,
};

export const Explainer = (data) => {
  useFont();
  let from = 0;
  return (
    <AbsoluteFill style={{ fontFamily: FONT, background: C.paper }}>
      {SCENES.map(({ id, seconds }) => {
        const Comp = COMPONENTS[id];
        const seq = (
          <Sequence key={id} from={from} durationInFrames={seconds * FPS} name={id}>
            <Comp data={data} />
          </Sequence>
        );
        from += seconds * FPS;
        return seq;
      })}
      {data.fixture ? <Watermark /> : null}
    </AbsoluteFill>
  );
};
