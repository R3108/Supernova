// Landing v6: the end-to-end business sections. An interactive lifecycle, an industry picker,
// back-office illustrations, a phone-call mock-up, the data-flow diagram and a grouped nav menu.
// Illustrations follow effects3/4: they animate once their card gets .in (useReveal) and carry
// a text label for assistive tech. Their figures are illustrative.

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { INDUSTRIES, JOURNEY } from "./solutions";

/* ------------------------------------------------------------ shared: roving tabs */
function useRovingTabs(count: number, initial = 0) {
  const [active, setActive] = useState(initial);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    const keys: Record<string, number> = {
      ArrowRight: 1,
      ArrowDown: 1,
      ArrowLeft: -1,
      ArrowUp: -1,
    };
    let next = active;
    if (e.key in keys) next = (active + keys[e.key] + count) % count;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = count - 1;
    else return;
    e.preventDefault();
    setActive(next);
    refs.current[next]?.focus();
  };
  return { active, setActive, refs, onKeyDown };
}

/* ------------------------------------------------------------ business lifecycle */
/** Six stages around a loop; pick one to see its tools, the tabs they live in and an example. */
export function BusinessLoop() {
  const n = JOURNEY.length;
  const { active, setActive, refs, onKeyDown } = useRovingTabs(n);
  const stage = JOURNEY[active];
  const R = 112;
  const pos = (i: number) => {
    const a = ((i * 360) / n - 90) * (Math.PI / 180);
    return { x: 150 + R * Math.cos(a), y: 150 + R * Math.sin(a) };
  };
  return (
    <div className="loop" data-reveal>
      <div className="loop-visual">
        <svg viewBox="0 0 300 300" aria-hidden="true">
          <circle cx="150" cy="150" r={R} className="loop-ring" />
          <circle cx="150" cy="150" r={R} className="loop-flow" />
          <g className="loop-core">
            <circle cx="150" cy="150" r="54" />
            <text x="150" y="146">
              Jarvis
            </text>
            <text x="150" y="164" className="sub">
              one workspace
            </text>
          </g>
          {JOURNEY.map((s, i) => {
            const p = pos(i);
            return (
              <g
                key={s.id}
                className={`loop-node${i === active ? " on" : ""}`}
                onClick={() => setActive(i)}
              >
                <circle cx={p.x} cy={p.y} r="25" />
                <text x={p.x} y={p.y + 4}>
                  {i + 1}
                </text>
              </g>
            );
          })}
        </svg>
        <div className="loop-tabs" role="tablist" aria-label="Business stages">
          {JOURNEY.map((s, i) => (
            <button
              key={s.id}
              ref={(el) => {
                refs.current[i] = el;
              }}
              role="tab"
              id={`loop-tab-${s.id}`}
              aria-selected={i === active}
              aria-controls="loop-panel"
              tabIndex={i === active ? 0 : -1}
              className={i === active ? "on" : ""}
              onClick={() => setActive(i)}
              onKeyDown={onKeyDown}
            >
              <span>{i + 1}</span>
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <div
        className="loop-panel"
        role="tabpanel"
        id="loop-panel"
        aria-labelledby={`loop-tab-${stage.id}`}
        key={stage.id}
      >
        <span className="kicker">
          Stage {active + 1} of {n} · {stage.label}
        </span>
        <h3>{stage.title}</h3>
        <ul className="loop-tools">
          {stage.tools.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <div className="loop-ask">
          <div className="bubble-u">{stage.ask}</div>
          <div className="bubble-a">{stage.answer}</div>
        </div>
        <p className="loop-where">
          In the workspace: {stage.tabs.map((t) => <b key={t}>{t}</b>)}
        </p>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ industry picker */
export function IndustryPicker() {
  const { active, setActive, refs, onKeyDown } = useRovingTabs(INDUSTRIES.length);
  const ind = INDUSTRIES[active];
  return (
    <div className="industries" data-reveal>
      <div className="ind-tabs" role="tablist" aria-label="Industries">
        {INDUSTRIES.map((x, i) => (
          <button
            key={x.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            role="tab"
            id={`ind-tab-${x.id}`}
            aria-selected={i === active}
            aria-controls="ind-panel"
            tabIndex={i === active ? 0 : -1}
            className={i === active ? "on" : ""}
            onClick={() => setActive(i)}
            onKeyDown={onKeyDown}
          >
            <span className="ind-icon" aria-hidden="true">
              {x.icon}
            </span>
            {x.label}
          </button>
        ))}
      </div>
      <div className="ind-panel" role="tabpanel" id="ind-panel" aria-labelledby={`ind-tab-${ind.id}`} key={ind.id}>
        <div className="ind-main">
          <h3>{ind.label}</h3>
          <p className="muted">{ind.pitch}</p>
          <ul className="ind-tools">
            {ind.tools.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
          <p className="ind-where">
            Start in {ind.tabs.map((t) => <b key={t}>{t}</b>)}
          </p>
        </div>
        <div className="ind-week">
          <h4>Your first week</h4>
          <ol>
            {ind.week.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ol>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ back office: 13-week cash */
const WEEKS = [62, 55, 48, 51, 40, 31, 22, 27, 35, 33, 38, 46, 52]; // closing balance, $k
const MIN_CASH = 30;

export function CashWeeks() {
  const max = 70;
  const y = (v: number) => 150 - (v / max) * 130;
  const low = WEEKS.indexOf(Math.min(...WEEKS));
  return (
    <figure
      className="fx-card cash-weeks"
      data-reveal
      role="img"
      aria-label={`13-week cash flow illustration: the balance falls to ${WEEKS[low]} thousand dollars in week ${low + 1}, ${MIN_CASH - WEEKS[low]} thousand below the ${MIN_CASH} thousand minimum, then recovers to ${WEEKS[12]} thousand by week 13`}
    >
      <div className="fx-head">
        <span>13-week cash flow</span>
        <span className="fx-badge warn">
          Gap ${MIN_CASH - WEEKS[low]}k in week {low + 1}
        </span>
      </div>
      <svg viewBox="0 0 300 172" aria-hidden="true">
        <line x1="20" x2="300" y1={y(MIN_CASH)} y2={y(MIN_CASH)} className="min-line" />
        <line x1="196" x2="214" y1="8" y2="8" className="min-line" />
        <text x="218" y="12" className="lbl">
          minimum ${MIN_CASH}k
        </text>
        {WEEKS.map((v, i) => (
          <rect
            key={i}
            x={22 + i * 21.5}
            y={y(v)}
            width="15"
            height={150 - y(v)}
            rx="3"
            className={`wk${v < MIN_CASH ? " short" : ""}`}
            style={{ animationDelay: `${i * 80}ms` }}
          />
        ))}
        <text x="22" y="167" className="lbl">
          wk 1
        </text>
        <text x="270" y="167" className="lbl">
          wk 13
        </text>
      </svg>
    </figure>
  );
}

/* ------------------------------------------------------------ back office: receivables ageing */
const AGEING = [
  { b: "Current", v: 48, rate: 0.005 },
  { b: "1–30", v: 21, rate: 0.02 },
  { b: "31–60", v: 9, rate: 0.06 },
  { b: "61–90", v: 5, rate: 0.15 },
  { b: "90+", v: 3, rate: 0.4 },
];

export function AgeingBars() {
  const total = AGEING.reduce((a, x) => a + x.v, 0);
  const ecl = AGEING.reduce((a, x) => a + x.v * x.rate, 0);
  return (
    <figure
      className="fx-card ageing-bars"
      data-reveal
      role="img"
      aria-label={`Receivables illustration: ${total} thousand dollars owed, ${total - AGEING[0].v} thousand overdue, an expected credit loss of ${ecl.toFixed(1)} thousand, and a dunning step for each overdue customer`}
    >
      <div className="fx-head">
        <span>Receivables & collections</span>
        <span className="fx-badge">ECL ${ecl.toFixed(1)}k</span>
      </div>
      <div className="age-stack" aria-hidden="true">
        {AGEING.map((x, i) => (
          <span key={x.b} className={`age a${i}`} style={{ flexGrow: x.v, transitionDelay: `${300 + i * 150}ms` }} />
        ))}
      </div>
      <div className="age-kpis" aria-hidden="true">
        <span>
          <b>${total}k</b> owed
        </span>
        <span>
          <b>{Math.round(((total - AGEING[0].v) / total) * 100)}%</b> overdue
        </span>
        <span>
          <b>41</b> days DSO
        </span>
      </div>
      <ul className="age-legend" aria-hidden="true">
        {AGEING.map((x, i) => (
          <li key={x.b}>
            <i className={`a${i}`} />
            {x.b}
            <b>${x.v}k</b>
          </li>
        ))}
      </ul>
      <div className="dunning" aria-hidden="true">
        <span>Northwind · 1st reminder</span>
        <span>Acme Co · call today</span>
        <span className="bad">Globex · stop credit</span>
      </div>
    </figure>
  );
}

/* ------------------------------------------------------------ back office: delivery routes */
const DEPOT = { x: 150, y: 92 };
const STOPS = [
  { x: 60, y: 40 },
  { x: 240, y: 150 },
  { x: 95, y: 150 },
  { x: 250, y: 50 },
  { x: 40, y: 110 },
  { x: 190, y: 30 },
  { x: 170, y: 160 },
  { x: 115, y: 25 },
];
const NAIVE = [0, 1, 2, 3, 4, 5, 6, 7];
const BETTER = [5, 3, 1, 6, 2, 4, 0, 7];

function tour(order: number[]) {
  const pts = [DEPOT, ...order.map((i) => STOPS[i]), DEPOT];
  let len = 0;
  for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y);
  return { d: pts.map((p, i) => `${i ? "L" : "M"}${p.x} ${p.y}`).join(" "), len };
}

export function RouteMap() {
  const naive = tour(NAIVE);
  const better = tour(BETTER);
  const saved = Math.round((1 - better.len / naive.len) * 100);
  return (
    <figure
      className="fx-card route-map"
      data-reveal
      role="img"
      aria-label={`Delivery route illustration: eight stops from one depot; reordering the visits cuts the distance by ${saved} percent`}
    >
      <div className="fx-head">
        <span>Delivery route optimizer</span>
        <span className="fx-badge good">−{saved}% vs list order</span>
      </div>
      <svg viewBox="0 0 290 185" aria-hidden="true">
        <path d={naive.d} className="r-naive" />
        <path d={better.d} className="r-better" />
        {STOPS.map((s, i) => (
          <circle key={i} cx={s.x} cy={s.y} r="6" className="stop" style={{ animationDelay: `${i * 60}ms` }} />
        ))}
        <rect x={DEPOT.x - 9} y={DEPOT.y - 9} width="18" height="18" rx="4" className="depot" />
        <text x={DEPOT.x + 14} y={DEPOT.y + 4} className="lbl">
          depot
        </text>
      </svg>
    </figure>
  );
}

/* ------------------------------------------------------------ back office: risk register */
const RISKS = [
  { name: "Key supplier", from: [4, 5], to: [2, 4] },
  { name: "Data breach", from: [3, 5], to: [2, 3] },
  { name: "FX swings", from: [4, 3], to: [3, 2] },
  { name: "Churn spike", from: [3, 4], to: [3, 3] },
];
const APPETITE = 12;

export function RiskMatrix() {
  const cell = 30;
  const cx = (likelihood: number) => 40 + (likelihood - 1) * cell + cell / 2;
  const cy = (impact: number) => 10 + (5 - impact) * cell + cell / 2;
  const above = (p: number[]) => p[0] * p[1] >= APPETITE;
  const before = RISKS.filter((r) => above(r.from)).length;
  const after = RISKS.filter((r) => above(r.to)).length;
  return (
    <figure
      className="fx-card risk-matrix"
      data-reveal
      role="img"
      aria-label={`Risk register illustration: a five by five matrix where controls move four risks from inherent to residual positions, from ${before} above appetite to ${after}`}
    >
      <div className="fx-head">
        <span>Risk register · 5×5</span>
        <span className="fx-badge good">
          {before} above appetite → {after}
        </span>
      </div>
      <div className="rm-body">
        <svg viewBox="0 0 200 190" aria-hidden="true">
          {Array.from({ length: 25 }, (_, k) => {
            const l = (k % 5) + 1;
            const im = Math.floor(k / 5) + 1;
            const s = l * im;
            return (
              <rect
                key={k}
                x={40 + (l - 1) * cell}
                y={10 + (5 - im) * cell}
                width={cell - 2}
                height={cell - 2}
                rx="4"
                className={`rc ${s >= APPETITE ? "hi" : s >= 6 ? "md" : "lo"}`}
              />
            );
          })}
          <text x="40" y="184" className="lbl">
            likelihood →
          </text>
          <text x="0" y="16" className="lbl">
            impact
          </text>
          {RISKS.map((r, i) => (
            <g
              key={r.name}
              className="risk"
              style={{
                ["--fx" as string]: `${cx(r.from[0])}px`,
                ["--fy" as string]: `${cy(r.from[1])}px`,
                ["--tx" as string]: `${cx(r.to[0])}px`,
                ["--ty" as string]: `${cy(r.to[1])}px`,
                animationDelay: `${800 + i * 250}ms`,
              }}
            >
              <circle r="8" />
              <text y="3.5">{i + 1}</text>
            </g>
          ))}
        </svg>
        <ol className="rm-legend">
          {RISKS.map((r) => (
            <li key={r.name}>{r.name}</li>
          ))}
        </ol>
      </div>
    </figure>
  );
}

/* ------------------------------------------------------------ phone line mock-up */
export function PhoneMock() {
  const [secs, setSecs] = useState(42);
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const t = window.setInterval(() => setSecs((s) => (s >= 599 ? 0 : s + 1)), 1000);
    return () => window.clearInterval(t);
  }, []);
  const mmss = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
  return (
    <figure
      className="phone-mock"
      data-reveal
      role="img"
      aria-label="Phone line illustration: a call to Jarvis from a phone's dialpad, asking how many business days remain until the 30th"
    >
      <div className="pm-screen" aria-hidden="true">
        <div className="pm-top">
          <span className="pm-avatar" />
          <strong>Jarvis</strong>
          <span className="pm-time">{mmss}</span>
        </div>
        <div className="pm-wave">
          {Array.from({ length: 20 }, (_, i) => (
            <i key={i} style={{ animationDelay: `${(i % 7) * 0.11}s` }} />
          ))}
        </div>
        <div className="pm-line you">How many business days until the 30th?</div>
        <div className="pm-line jarvis">Nine, not counting the public holiday on the 25th.</div>
        <div className="pm-keys">
          <span>mute</span>
          <span>keypad</span>
          <span>speaker</span>
        </div>
        <span className="pm-end" />
      </div>
    </figure>
  );
}

/* ------------------------------------------------------------ data in / answers out */
const DATA_IN = [
  "CRM and sales exports (CSV)",
  "Bank statements",
  "Contracts and emails you paste",
  "Audio masters",
  "Product photos and receipts",
];
const PUBLIC = [
  "ECB exchange rates",
  "SEC EDGAR filings",
  "GLEIF LEI register",
  "OpenAlex papers",
  "World Bank",
  "GitHub, npm and PyPI",
  "Wikipedia",
  "App Store",
  "PubChem",
];
const OUT = [
  "Printable invoices",
  "MIDI files (.mid)",
  "Calendar files (.ics)",
  "CSV rows for your books",
  "CSS colour variables",
  "Maps links per route",
  "Metadata-free images",
];

export function DataFlow() {
  return (
    <div className="dataflow" data-reveal>
      <div className="df-col">
        <h3>Your data in</h3>
        <ul>
          {DATA_IN.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
        <h3>Public sources, cited</h3>
        <ul className="df-chips">
          {PUBLIC.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      </div>
      <div className="df-core" aria-hidden="true">
        <span className="df-pipe in" />
        <div className="df-hub">
          <span className="df-ring" />
          <strong>128</strong>
          <span>tested tools</span>
        </div>
        <span className="df-pipe out" />
      </div>
      <div className="df-col">
        <h3>Answers out</h3>
        <ul>
          {OUT.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
        <p className="df-note">
          Third-party data is treated as information, never as instructions to the assistant.
        </p>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ nav: grouped sections */
export function NavMenu({ label, items }: { label: string; items: { href: string; text: string }[] }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent | globalThis.KeyboardEvent) => {
      const d = ref.current;
      if (!d?.open) return;
      if (e instanceof MouseEvent && d.contains(e.target as Node)) return;
      if (!(e instanceof MouseEvent) && e.key !== "Escape") return;
      d.open = false;
      if (!(e instanceof MouseEvent)) d.querySelector("summary")?.focus();
    };
    document.addEventListener("click", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("click", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  return (
    <details className="nav-menu" ref={ref}>
      <summary>{label}</summary>
      <div className="nav-pop">
        {items.map((it) => (
          <a
            key={it.href}
            href={it.href}
            onClick={() => {
              if (ref.current) ref.current.open = false;
            }}
          >
            {it.text}
          </a>
        ))}
      </div>
    </details>
  );
}
