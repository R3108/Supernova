import { useEffect, useRef, useState, type ReactNode } from "react";
import { Hero3D } from "./Hero3D";
import { ToolGlobe, type ToolCluster } from "./ToolGlobe";
import {
  ArchitectureStack,
  FlipCard,
  RotatingWords,
  ScrollProgress,
  TiltCard,
  VoicePipeline,
} from "./effects";
import {
  AnomalyScan,
  AutomationFlow,
  HeroChips,
  PhishXray,
  ToolCarousel3D,
  type CarouselItem,
} from "./effects2";
import { ForecastScape3D } from "./ForecastScape3D";
import { ThreatShield3D } from "./ThreatShield3D";
import { FunnelFlow3D } from "./FunnelFlow3D";
import {
  CarbonDrop,
  CohortWave,
  ContractScan,
  MarketRings,
  NpsGauge,
  PertSim,
} from "./effects3";
import {
  AudioMeter,
  MoleculeCard,
  RoyaltySplit,
  SolarArc,
  SurvivalCurve,
  VisionScan,
} from "./effects4";
import {
  AgeingBars,
  BusinessLoop,
  CashWeeks,
  DataFlow,
  IndustryPicker,
  NavMenu,
  PhoneMock,
  RiskMatrix,
  RouteMap,
} from "./effects5";
import { WORKSPACE_TABS } from "./solutions";
import "./landing.css";
import "./landing-v3.css";
import "./landing-v4.css";
import "./landing-v5.css";
import "./landing-v6.css";

const TOOL_COUNT = 128;
const ASK_ABOUT = [
  "cash runway",
  "which leads to call first",
  "next quarter's revenue",
  "accounts about to churn",
  "a phishing email",
  "a funding round",
  "an A/B test",
  "approval rules",
  "stock reorder points",
  "today's headlines",
  "look-alike domains",
  "a vendor contract",
  "build vs buy",
  "your carbon footprint",
  "your master's loudness",
  "royalty splits",
  "a product photo",
  "a receipt",
  "a clinical trial budget",
  "a buffer recipe",
  "a solar payback",
];

const GREETINGS = [
  "Hello",
  "नमस्ते",
  "Hola",
  "こんにちは",
  "Bonjour",
  "হ্যালো",
  "مرحبا",
  "你好",
  "Olá",
  "Hallo",
  "Ciao",
  "Привет",
  "안녕하세요",
  "Merhaba",
  "Xin chào",
  "Sawubona",
];

const FEATURES: { title: string; body: string; icon: ReactNode }[] = [
  {
    title: "Talk in any language",
    body: "Push-to-talk voice in and spoken answers out. Jarvis replies in the language you use and switches when you do.",
    icon: <WaveIcon />,
  },
  {
    title: "A finance co-pilot that doesn't guess",
    body: "Runway, unit economics, forecasts, break-even and loans are computed by tested code, not by the language model.",
    icon: <ChartIcon />,
  },
  {
    title: "Market research with sources",
    body: "Papers, SEC financials, the LEI register, GitHub, Wikipedia attention, World Bank and App Store data, plus web search. Always cited; never treated as instructions.",
    icon: <GlobeIcon />,
  },
  {
    title: "Global operations",
    body: "Exchange rates, public holidays across countries and meeting slots that respect every time zone and daylight saving.",
    icon: <ClockIcon />,
  },
  {
    title: "Defensive security lab",
    body: "Email-spoofing checks, website hygiene and exposed-port audits for domains you prove you own. Fully audited.",
    icon: <ShieldIcon />,
  },
  {
    title: "Production guardrails",
    body: "Validated tool inputs, per-turn limits, daily budgets, rate limits, request IDs and structured logs out of the box.",
    icon: <GearIcon />,
  },
  {
    title: "Forecasts and machine learning",
    body: "Seasonal forecasts with intervals and backtests, anomaly detection, A/B tests, Monte Carlo risk and customer segments.",
    icon: <ForecastIcon />,
  },
  {
    title: "Automation that routes work",
    body: "Approval and routing rules, invoice and contract extraction with PII redaction, data-quality checks and schedules.",
    icon: <FlowIcon />,
  },
  {
    title: "Fraud and brand protection",
    body: "Spot invoice fraud and phishing in pasted emails, and find look-alike domains registered against your brand.",
    icon: <HookIcon />,
  },
  {
    title: "Sales and customer intelligence",
    body: "Lead scores with reasons, churn early warnings, cohort retention and LTV, NPS themes and a marketing budget that follows conversions.",
    icon: <FunnelIcon />,
  },
  {
    title: "Strategy and planning",
    body: "Weighted decision matrices, TAM/SAM/SOM, PERT project risk with Monte Carlo deadlines, and OKR scorecards that check pace.",
    icon: <CompassIcon />,
  },
  {
    title: "Leaner operations, compliance and ESG",
    body: "Staffing by Erlang C, working capital levers, SaaS spend audits, contract clause review and a Scope 1–3 carbon estimate.",
    icon: <LeafIcon />,
  },
  {
    title: "A music studio and label desk",
    body: "Loudness, tempo and key from your master, MIDI sketches, DJ set order, royalty splits, streaming payouts, release and tour plans.",
    icon: <NoteIcon />,
  },
  {
    title: "Vision for products and paperwork",
    body: "Audit product photos, check brand colours, crop for every channel, find duplicates, read receipts and spot visible defects.",
    icon: <EyeIcon />,
  },
  {
    title: "A science and engineering bench",
    body: "Trial budgets and rNPV, molar masses and buffer recipes, shelf life, solar and battery sizing, energy audits and beam checks.",
    icon: <FlaskIcon />,
  },
];

// Mirrors the backend registry (128 tools). Grouped for people, not 1:1 with tool names.
const TOOL_GROUPS: ToolCluster[] = [
  {
    label: "Finance",
    tools: [
      "Cash runway",
      "Unit economics",
      "Revenue forecast",
      "Break-even",
      "Loan amortization",
      "NPV & IRR",
      "Hiring impact",
    ],
  },
  {
    label: "Growth",
    tools: [
      "SaaS metrics",
      "Pricing optimizer",
      "Pipeline forecast",
      "Funding round",
    ],
  },
  {
    label: "Forecasts & AI",
    tools: [
      "Time-series forecast",
      "Anomaly detection",
      "A/B test analyzer",
      "Monte Carlo cash",
      "Inventory optimizer",
      "Customer segments (RFM)",
    ],
  },
  {
    label: "Sales & customers",
    tools: [
      "Lead scoring",
      "Churn early warning",
      "Cohort retention & LTV",
      "Commission calculator",
      "NPS & feedback themes",
      "Marketing budget optimiser",
    ],
  },
  {
    label: "Strategy",
    tools: [
      "Decision matrix",
      "Market sizing (TAM/SAM/SOM)",
      "Project risk estimator",
      "OKR scorecard",
    ],
  },
  {
    label: "Ops, compliance & ESG",
    tools: [
      "Support staffing (Erlang C)",
      "Working capital",
      "SaaS spend audit",
      "Contract risk scanner",
      "Carbon footprint",
    ],
  },
  {
    label: "Finance ops",
    tools: [
      "Financial statements",
      "13-week cash flow",
      "Receivables & collections",
      "Budget vs actual",
      "Bank statement analyzer",
      "Price-volume-mix bridge",
    ],
  },
  {
    label: "People",
    tools: ["Pay bands & equity", "Attrition analyzer", "Recruiting funnel", "Shift scheduler"],
  },
  {
    label: "Supply chain",
    tools: ["Supplier scorecard", "ABC-XYZ inventory", "Delivery route optimizer"],
  },
  {
    label: "Product & governance",
    tools: [
      "Feature prioritizer (RICE)",
      "Support ticket triage",
      "Deal desk quote",
      "Privacy data map (GDPR / DPDP)",
      "Risk register",
      "Process mining",
      "Business health & investor update",
    ],
  },
  {
    label: "Music",
    tools: [
      "Audio analyzer (LUFS, BPM, key)",
      "MIDI composer",
      "Harmonic DJ set planner",
      "Lyric analyzer",
      "Royalty splits",
      "Streaming revenue",
      "Release planner",
      "Catalog valuation",
      "Tour planner",
      "Sync licence quote",
    ],
  },
  {
    label: "Vision",
    tools: [
      "Image inspector",
      "Product photo audit",
      "Brand colour check",
      "Smart crop",
      "Duplicate image finder",
      "Ad creative scorer",
      "Colour palette designer",
      "AI image understanding",
      "Receipt & invoice scanner",
      "Visual inspection",
    ],
  },
  {
    label: "Life sciences",
    tools: [
      "Clinical trial planner",
      "Drug pipeline valuation (rNPV)",
      "Diagnostic test evaluator",
      "Survival analysis",
      "Nutrition label",
      "Crop planner",
    ],
  },
  {
    label: "Chemistry",
    tools: [
      "Molecular calculator",
      "Reaction stoichiometry",
      "Solution & buffer prep",
      "Shelf-life predictor",
      "Green chemistry scorecard",
      "Chemical storage planner",
      "Compound lookup (PubChem)",
    ],
  },
  {
    label: "Physics & engineering",
    tools: [
      "Unit converter",
      "Measurement uncertainty",
      "Solar PV designer",
      "Battery storage sizer",
      "Building energy audit",
      "Pipe & pump calculator",
      "Beam calculator",
    ],
  },
  {
    label: "Automation",
    tools: [
      "Approval & routing rules",
      "Document extractor",
      "Data-quality profiler",
      "Cron schedules",
    ],
  },
  {
    label: "Operations",
    tools: [
      "Currency conversion",
      "Meeting planner",
      "Public holidays",
      "Business days",
      "Invoice builder",
      "Calculator",
      "World clock",
    ],
  },
  {
    label: "Productivity",
    tools: ["Create tasks", "List tasks", "Complete tasks"],
  },
  {
    label: "Research",
    tools: [
      "Web search & news",
      "Wikipedia",
      "Weather",
      "Scholarly papers",
      "Public company financials",
      "Legal entity (KYB) check",
      "Open-source traction",
      "Attention trends",
      "Country market scan",
      "App Store competitors",
      "Price sensitivity (Van Westendorp)",
      "Interview synthesis",
      "Competitor landscape",
    ],
  },
  {
    label: "Security",
    tools: [
      "Phishing analyzer",
      "Look-alike domains",
      "Posture assessment",
      "Cyber risk ROI",
      "Email security",
      "Website hygiene",
      "Port exposure",
      "JWT inspector",
      "Password breach check",
    ],
  },
];

const NEW_TOOLS: CarouselItem[] = [
  { title: "Audio analyzer", body: "LUFS, true peak, BPM and key from your master", tag: "Music", glyph: "♫" },
  { title: "MIDI composer", body: "Chords, bass, melody and drums as a .mid file", tag: "Music", glyph: "♩" },
  { title: "Royalty splits", body: "Writers, publishers and masters, after fees", tag: "Music", glyph: "◔" },
  { title: "Catalog valuation", body: "Track-age decay, DCF and a revenue multiple", tag: "Music", glyph: "▤" },
  { title: "Tour planner", body: "Show-by-show deals, profit and break-even", tag: "Music", glyph: "⇄" },
  { title: "Product photo audit", body: "Marketplace rules: size, background, framing", tag: "Vision", glyph: "▣" },
  { title: "Brand colour check", body: "On-brand coverage and colours to fix", tag: "Vision", glyph: "◐" },
  { title: "Receipt scanner", body: "Line items, tax and totals, reconciled", tag: "Vision", glyph: "⎙" },
  { title: "Visual inspection", body: "Pass or fail against your own checklist", tag: "Vision", glyph: "⌕" },
  { title: "Clinical trial planner", body: "Sample size, enrolment timeline and budget", tag: "Science", glyph: "✚" },
  { title: "Drug pipeline rNPV", body: "Phase-by-phase odds priced into one value", tag: "Science", glyph: "⚕" },
  { title: "Molecular calculator", body: "Formula, molar mass and composition", tag: "Science", glyph: "⌬" },
  { title: "Solution prep", body: "Dilutions and buffer recipes by the gram", tag: "Science", glyph: "⚗" },
  { title: "Solar PV designer", body: "Yield, savings, payback and IRR", tag: "Science", glyph: "☀" },
  { title: "Beam calculator", body: "Deflection and stress utilisation", tag: "Science", glyph: "⊥" },
];

const PRODUCT_LINKS = [
  { href: "#features", text: "All features" },
  { href: "#sales", text: "Sales & customers" },
  { href: "#strategy", text: "Strategy & operations" },
  { href: "#ai", text: "Forecasts & AI" },
  { href: "#automation", text: "Automation" },
  { href: "#backoffice", text: "Back office" },
  { href: "#music", text: "Music studio" },
  { href: "#vision", text: "Vision lab" },
  { href: "#science", text: "Science lab" },
  { href: "#anywhere", text: "Voice & phone" },
  { href: "#cyber", text: "Cyber defence" },
];

const PLATFORM = [
  {
    icon: "◉",
    t: "A sign-in for everyone",
    d: "Email and password out of the box, or Firebase for Google sign-in, verification and resets. Revoked accounts are signed out in real time.",
  },
  {
    icon: "◫",
    t: "Private by default",
    d: "Every person's conversations, tasks and phone line are their own, with their own daily AI allowance.",
  },
  {
    icon: "¤",
    t: "Costs you can predict",
    d: "Daily token and image budgets for the server and for each user, rate limits, and an estimated cost on every request.",
  },
  {
    icon: "≣",
    t: "Audited and observable",
    d: "Request IDs, structured logs without message text, and an audit log for every security check, allowed or denied.",
  },
  {
    icon: "⛁",
    t: "Your database",
    d: "SQLite out of the box with versioned migrations, so upgrades keep your data. Conversations can be deleted any time.",
  },
  {
    icon: "⌘",
    t: "An open, standard stack",
    d: "FastAPI and a LangGraph agent, React and TypeScript, one Docker image. Read every tool, change any rule.",
  },
];

const USE_CASES = [
  {
    role: "Founders & CEOs",
    icon: "◆",
    points: [
      "Runway and hiring scenarios in seconds",
      "Funding-round dilution before the term sheet",
      "Board-deck reminders that actually fire",
    ],
  },
  {
    role: "Finance leads",
    icon: "▲",
    points: [
      "NPV, IRR and loan schedules on demand",
      "Multi-currency conversions at ECB rates",
      "Invoices with tax and terms, ready to print",
    ],
  },
  {
    role: "Sales & operations",
    icon: "●",
    points: [
      "Lead scores with a reason and a next step",
      "Churn warnings before the renewal date",
      "Commission payouts reps can check themselves",
    ],
  },
  {
    role: "IT & security",
    icon: "■",
    points: [
      "Phishing and invoice-fraud triage in seconds",
      "Look-alike domains registered against your brand",
      "Posture score and a CIS-mapped roadmap",
    ],
  },
  {
    role: "Data & analytics",
    icon: "◢",
    points: [
      "Seasonal forecasts with honest intervals",
      "Anomalies flagged before the month closes",
      "A/B tests and customer segments without a notebook",
    ],
  },
  {
    role: "Operations & procurement",
    icon: "⬢",
    points: [
      "Unused seats and duplicate SaaS found in minutes",
      "Risky contract clauses flagged before signing",
      "Reorder points and staffing that hit service levels",
    ],
  },
  {
    role: "Artists, labels & managers",
    icon: "♫",
    points: [
      "Masters checked against every platform's loudness",
      "Splits, streaming payouts and sync quotes in one place",
      "Release calendars and tours that break even",
    ],
  },
  {
    role: "E-commerce & brand teams",
    icon: "◐",
    points: [
      "Product photos that pass marketplace rules first time",
      "Creatives scored and cropped for every channel",
      "Receipts turned into bookkeeping rows",
    ],
  },
  {
    role: "Labs, R&D & engineering",
    icon: "⌬",
    points: [
      "Trial budgets and pipeline values the board can follow",
      "Buffers, yields and shelf life without a spreadsheet",
      "Solar, battery and energy upgrades ranked by payback",
    ],
  },
];

const FAQ = [
  {
    q: "Which AI model does Jarvis use?",
    a: "OpenAI models through a LangGraph agent. You bring your own API key, and the model can be changed in configuration.",
  },
  {
    q: "Are my passwords or tokens sent to the AI?",
    a: "No. The password and JWT checkers are not available to the AI at all. Passwords are hashed in your browser and only a 5-character hash prefix is used for the breach lookup.",
  },
  {
    q: "Can the security lab scan any website?",
    a: "No. Website and port checks only run on domains you have verified with a DNS record or file, and that the server operator has allowlisted. Every attempt is logged, and there are no exploit or attack features.",
  },
  {
    q: "Can Jarvis remember things for me?",
    a: "Yes. Ask it to remind you or track something and it adds a task to your Tasks tab, marked as added by Jarvis. It can list and complete tasks but cannot delete them.",
  },
  {
    q: "How are costs controlled?",
    a: "A daily token budget, per-turn tool limits and per-IP rate limits. Every request records token usage and an estimated cost.",
  },
  {
    q: "How trustworthy are the forecasts?",
    a: "Every forecast is fitted by tested code, backtested on your most recent periods and returned with a prediction interval, so you see the uncertainty, not just one number. Jarvis says which assumptions drive it.",
  },
  {
    q: "Does the phishing analyzer open links or attachments?",
    a: "No. It reads only the text you paste: headers, link targets and attachment names. Nothing is visited or executed, and the email is treated as untrusted data that can never instruct the assistant.",
  },
  {
    q: "Could the look-alike monitor help someone register a phishing domain?",
    a: "It only reports look-alike domains that are already registered, so you can block or take them down. Unregistered variants are never listed.",
  },
  {
    q: "Are the lead and churn scores machine-learning black boxes?",
    a: "No. They are transparent, tested scoring rules, and every score comes with the reasons behind it, so your team can see why a lead is hot or an account is at risk and adjust the rules.",
  },
  {
    q: "Is the contract scanner legal advice?",
    a: "No. It is an offline pattern review that flags clauses worth a second look, such as auto-renewals, uncapped indemnities and one-sided changes. The text is never sent to the AI model. Use a lawyer for anything material.",
  },
  {
    q: "Are my songs and images sent to the AI?",
    a: "Audio analysis, MIDI and the image checks (photo audit, brand colours, cropping, duplicates, creative scoring and palettes) run on your Jarvis server. Only AI image understanding, the receipt scanner and visual inspection send the image to OpenAI's vision model, and each account has a daily image allowance.",
  },
  {
    q: "Could the science tools be misused?",
    a: "They are built for business, lab, agricultural and engineering work: trial planning, pipeline valuation, formulations, storage safety and energy. Jarvis declines requests aimed at weapons, explosives, toxins or drugs of abuse, and the storage, beam and shelf-life results are screening aids that a qualified person must confirm.",
  },
  {
    q: "Can my whole team use Jarvis?",
    a: "Yes. Everyone gets their own sign-in, either built-in email and password or Firebase with Google sign-in. Each person's conversations, tasks and daily AI allowance are private to them, and a revoked account is signed out straight away.",
  },
  {
    q: "What does it cost to run?",
    a: "Jarvis runs on your own server, which can be Oracle Cloud's Always Free tier. You pay OpenAI for the AI you use, capped by daily token and image budgets. A phone line also needs a Vapi account for the number and the speech.",
  },
  {
    q: "Which parts of the business does it cover?",
    a: "Finding and sizing markets, sales and pricing, delivery and operations, invoicing and collections, forecasting and fundraising, and security and compliance, plus dedicated music, vision and science labs. It gives answers and drafts; it does not post to your bank, CRM or accounting system.",
  },
  {
    q: "Where does my data live?",
    a: "In your own database. Conversations can be deleted at any time, and logs never contain message text unless you explicitly enable it for debugging.",
  },
];

/** Adds .in to [data-reveal] elements as they scroll into view (2D entrance animations). */
function useReveal() {
  useEffect(() => {
    const els = Array.from(
      document.querySelectorAll<HTMLElement>("[data-reveal]"),
    );
    if (!("IntersectionObserver" in window)) {
      els.forEach((el) => el.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            e.target.classList.add("in");
            io.unobserve(e.target);
          }
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -40px 0px" },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
}

function CountUp({ to, suffix = "" }: { to: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [value, setValue] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduced = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    if (reduced || !("IntersectionObserver" in window)) {
      setValue(to);
      return;
    }
    let raf = 0;
    const io = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      io.disconnect();
      const start = performance.now();
      const tick = (now: number) => {
        const p = Math.min(1, (now - start) / 1200);
        setValue(Math.round(to * (1 - Math.pow(1 - p, 3))));
        if (p < 1) raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    });
    io.observe(el);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf);
    };
  }, [to]);
  return (
    <span ref={ref}>
      {value.toLocaleString("en-US")}
      {suffix}
    </span>
  );
}

export default function Landing() {
  useReveal();
  useEffect(() => {
    document.title = "Jarvis: the voice AI co-pilot for your business";
  }, []);

  return (
    <div className="landing">
      <ScrollProgress />
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="l-nav">
        <a className="l-brand" href="/">
          <span className="logo" aria-hidden="true" />
          Jarvis
        </a>
        <nav aria-label="Sections">
          <a href="#journey">How it runs</a>
          <a href="#solutions">Solutions</a>
          <NavMenu label="Products" items={PRODUCT_LINKS} />
          <a href="#platform">Platform</a>
          <a href="#tools">Tools</a>
          <a href="#deploy">Deploy</a>
          <a href="#faq">FAQ</a>
        </nav>
        <div className="l-nav-actions">
          <a className="btn ghost" href="/app">
            Sign in
          </a>
          <a className="btn primary" href="/app">
            Open the workspace
          </a>
        </div>
      </header>

      <main id="main">
        {/* ------------------------------------------------------------- hero */}
        <section className="hero">
          <div className="hero-copy">
            <span className="eyebrow">
              <span className="bars" aria-hidden="true">
                <i />
                <i />
                <i />
                <i />
                <i />
              </span>
              Voice-first AI for small businesses
            </span>
            <h1>
              Your business co&#8209;pilot that{" "}
              <span className="grad">listens, reasons and acts</span>.
            </h1>
            <p className="lede">
              One workspace for the whole business: find the market, win the
              deal, deliver, get paid, grow and stay secure. Ask by voice or
              text in your own language, and every number comes from tested
              code behind production-grade guardrails.
            </p>
            <p className="ask-line">
              Ask it about <RotatingWords words={ASK_ABOUT} />
            </p>
            <div className="cta-row">
              <a className="btn primary lg" href="/app">
                Open the demo workspace
              </a>
              <a className="btn lg ghost" href="#tools">
                See all {TOOL_COUNT} tools
              </a>
            </div>
            <dl className="hero-stats">
              <div>
                <dt>Built-in tools</dt>
                <dd>
                  <CountUp to={TOOL_COUNT} />
                </dd>
              </div>
              <div>
                <dt>Automated tests</dt>
                <dd>
                  <CountUp to={1700} suffix="+" />
                </dd>
              </div>
              <div>
                <dt>Workspace tabs</dt>
                <dd>
                  <CountUp to={WORKSPACE_TABS.length} />
                </dd>
              </div>
              <div>
                <dt>Guessed numbers</dt>
                <dd>0</dd>
              </div>
            </dl>
          </div>
          <div className="hero-visual">
            <Hero3D />
            <HeroChips />
          </div>
        </section>

        {/* ---------------------------------------------------------- ticker */}
        <div className="ticker" aria-label="Works in many languages">
          <div className="ticker-track" aria-hidden="true">
            {[...GREETINGS, ...GREETINGS].map((g, i) => (
              <span key={i}>{g}</span>
            ))}
          </div>
          <span className="sr-only">{GREETINGS.join(", ")}</span>
        </div>

        {/* ------------------------------------------- end-to-end lifecycle */}
        <section id="journey" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">End to end</span>
            <h2>Run the whole business from one workspace</h2>
            <p>
              Six stages, one assistant. Pick a stage to see the tools that
              handle it, where they live in the workspace and what you can ask.
            </p>
          </header>
          <BusinessLoop />
        </section>

        {/* -------------------------------------------------------- features */}
        <section id="features" className="l-section">
          <header className="l-head" data-reveal>
            <h2>Everything an operator needs, in one conversation</h2>
            <p>
              Jarvis combines a LangGraph agent with deterministic tools you can
              trust.
            </p>
          </header>
          <div className="feature-grid">
            {FEATURES.map((f, i) => (
              <TiltCard
                className="feature"
                key={f.title}
                style={{ transitionDelay: `${i * 70}ms` }}
              >
                <div className="f-icon">{f.icon}</div>
                <h3>{f.title}</h3>
                <p>{f.body}</p>
              </TiltCard>
            ))}
          </div>
        </section>

        {/* ------------------------------------------------------ how it works */}
        <section id="how" className="l-section">
          <header className="l-head" data-reveal>
            <h2>How it works</h2>
            <p>Every answer follows the same audited path.</p>
          </header>
          <ol className="steps" data-reveal>
            <li>
              <span className="step-n">1</span>
              <h3>You ask</h3>
              <p>
                Speak or type in any language. Talking interrupts Jarvis
                mid-sentence, just like a person.
              </p>
            </li>
            <li>
              <span className="step-n">2</span>
              <h3>Jarvis plans and calls tools</h3>
              <p>
                A LangGraph agent picks tools. Every argument is validated, and
                missing facts are asked for, never invented.
              </p>
            </li>
            <li>
              <span className="step-n">3</span>
              <h3>You get an answer you can check</h3>
              <p>
                Numbers come from code, facts come with sources, and voice
                replies stream back as audio.
              </p>
            </li>
          </ol>
          <VoicePipeline />
        </section>

        {/* -------------------------------------------------- architecture (CSS 3D) */}
        <section id="architecture" className="l-section">
          <header className="l-head" data-reveal>
            <h2>Built in layers you can trust</h2>
            <p>
              Each layer has one job, and the agent can only reach tools through
              the guardrails.
            </p>
          </header>
          <ArchitectureStack />
        </section>

        {/* --------------------------------------------------------- demo */}
        <section className="l-section demo">
          <div className="demo-chat" data-reveal>
            <div className="bubble-u">
              We have $420k, $38k revenue and $71k costs a month. Runway?
            </div>
            <div className="tool-pill">
              <span className="dot" /> Cash runway
            </div>
            <div className="bubble-a typing-text">
              About <strong>12.7 months</strong> at today&apos;s burn of
              $33,000. With 6% monthly revenue growth you break even in month 14
              and never run out.
            </div>
          </div>
          <figure
            className="demo-chart"
            data-reveal
            aria-label="Illustrative projected cash balance"
          >
            <svg viewBox="0 0 400 200" role="img">
              <title>
                Projected cash balance dips, then recovers after breakeven
              </title>
              <defs>
                <linearGradient id="areaFill" x1="0" x2="0" y1="0" y2="1">
                  <stop
                    offset="0%"
                    stopColor="var(--l-accent)"
                    stopOpacity="0.35"
                  />
                  <stop
                    offset="100%"
                    stopColor="var(--l-accent)"
                    stopOpacity="0"
                  />
                </linearGradient>
              </defs>
              {[40, 80, 120, 160].map((y) => (
                <line key={y} x1="0" x2="400" y1={y} y2={y} className="grid" />
              ))}
              <path
                className="area"
                d="M0,40 C80,70 140,120 200,128 C260,134 320,110 400,60 L400,200 L0,200 Z"
              />
              <path
                className="line"
                d="M0,40 C80,70 140,120 200,128 C260,134 320,110 400,60"
              />
              <circle className="pt" cx="200" cy="128" r="5" />
            </svg>
            <figcaption>Breakeven in month 14 (illustrative)</figcaption>
          </figure>
        </section>

        {/* ---------------------------------------------------- what's new (CSS 3D) */}
        <section id="new" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">New</span>
            <h2>40 new tools for studios, storefronts and labs</h2>
            <p>
              A music studio with a label desk, a vision lab for product photos
              and paperwork, and a science bench for life sciences, chemistry
              and engineering. Hover to pause the carousel.
            </p>
          </header>
          <ToolCarousel3D items={NEW_TOOLS} />
        </section>

        {/* ------------------------------------------------------ industries */}
        <section id="solutions" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Solutions</span>
            <h2>Start where your business already is</h2>
            <p>
              The same {TOOL_COUNT} tools, arranged for your industry, with a
              plan for the first week.
            </p>
          </header>
          <IndustryPicker />
        </section>

        {/* ------------------------------------------------------- sales (3D) */}
        <section id="sales" className="l-section split">
          <div className="split-copy" data-reveal>
            <span className="kicker">Sales & customers</span>
            <h2>Know which deals to chase and which customers to save</h2>
            <p className="muted">
              Paste a CRM export and Jarvis scores every lead on fit and intent,
              ranks accounts by churn risk with a playbook for each, and shows
              where your next marketing dollar buys the cheapest customer.
            </p>
            <ul className="mini-list">
              <li>
                <b>Lead scoring</b> with the reasons behind every grade and a
                next step
              </li>
              <li>
                <b>Churn early warning</b> from usage drops, unused seats,
                tickets and failed payments
              </li>
              <li>
                <b>Cohorts, NPS and commissions</b> that finance and sales both
                trust
              </li>
            </ul>
          </div>
          <div className="split-visual" data-reveal>
            <FunnelFlow3D />
          </div>
        </section>
        <section className="l-section fx-row">
          <CohortWave />
          <NpsGauge />
        </section>

        {/* ---------------------------------------------------- strategy & ops (2D) */}
        <section id="strategy" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Strategy & operations</span>
            <h2>Plan with ranges, not wishful single numbers</h2>
            <p>
              Size the market both ways, simulate the project 3,000 times before
              promising a date, and see what your costs, contracts and emissions
              really look like.
            </p>
          </header>
          <div className="fx-row three">
            <PertSim />
            <MarketRings />
            <CarbonDrop />
          </div>
          <div className="fx-row strat-second">
            <ContractScan />
            <div className="auto-cards two">
              {[
                {
                  t: "Decision matrix",
                  d: "Weighted scores for build-vs-buy or vendor picks, plus the weight change that would flip the winner.",
                },
                {
                  t: "OKR scorecard",
                  d: "0–1 scores, “lower is better” targets and a pace check against time elapsed.",
                },
                {
                  t: "SaaS spend audit",
                  d: "Unused seats, duplicate tools and annual-billing savings, with renewals coming up.",
                },
                {
                  t: "Staffing & cash cycle",
                  d: "Erlang C agents per hour and the cash each day of DSO, DIO or DPO releases.",
                },
              ].map((c, i) => (
                <TiltCard
                  className="auto-card"
                  key={c.t}
                  style={{ transitionDelay: `${i * 70}ms` }}
                >
                  <h3>{c.t}</h3>
                  <p>{c.d}</p>
                </TiltCard>
              ))}
            </div>
          </div>
        </section>

        {/* ------------------------------------------------- forecasts & AI (3D) */}
        <section id="ai" className="l-section split">
          <div className="split-copy" data-reveal>
            <span className="kicker">Forecasts & AI</span>
            <h2>See next quarter before it happens</h2>
            <p className="muted">
              Paste a revenue history and Jarvis fits a seasonal model,
              backtests it on your latest months and returns a forecast with an
              honest interval. The same engine flags anomalies, reads A/B tests
              and stress-tests your cash plan.
            </p>
            <ul className="mini-list">
              <li>
                <b>Holt-Winters forecasting</b> picked by backtest error, not by
                guesswork
              </li>
              <li>
                <b>Monte Carlo</b> turns uncertain growth into a single cash-out
                probability
              </li>
              <li>
                <b>RFM segments</b> tell you who to reward, who to win back and
                who to let go
              </li>
            </ul>
          </div>
          <div className="split-visual" data-reveal>
            <ForecastScape3D />
          </div>
        </section>
        <section className="l-section ai-row">
          <AnomalyScan />
          <div
            className="ab-card"
            data-reveal
            aria-label="A/B test illustration: variant B converts 16% better with 99% probability"
          >
            <div className="ab-head">
              <span>A/B test · checkout button</span>
              <span className="ab-sig">Significant</span>
            </div>
            <div className="ab-bars" aria-hidden="true">
              <div>
                <span className="ab-l">A</span>
                <span className="ab-bar a" />
                <span className="ab-v">4.5%</span>
              </div>
              <div>
                <span className="ab-l">B</span>
                <span className="ab-bar b" />
                <span className="ab-v">5.2%</span>
              </div>
            </div>
            <svg viewBox="0 0 300 90" className="ab-curves" aria-hidden="true">
              <path
                className="ca"
                d="M0 88 C60 88, 80 10, 110 10 S160 88, 220 88"
              />
              <path
                className="cb"
                d="M40 88 C100 88, 120 14, 150 14 S200 88, 300 88"
              />
            </svg>
            <p className="small muted">
              P(B beats A) 99.1% · lift +16% · p = 0.004
            </p>
          </div>
        </section>

        {/* ------------------------------------------------------ automation (2D) */}
        <section id="automation" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Automation</span>
            <h2>From inbox to approved, without the copy-paste</h2>
            <p>
              Extract the fields, mask the personal data, apply your rules and
              route the work. Every step is a tested tool you can read.
            </p>
          </header>
          <AutomationFlow />
          <div className="auto-cards">
            {[
              {
                t: "Approval rules",
                d: "Readable if-this-then-that rules route expenses, leads and tickets. First match wins.",
              },
              {
                t: "PII redaction",
                d: "Emails, phones, IBANs and card numbers masked before a document leaves the team.",
              },
              {
                t: "Data-quality score",
                d: "Duplicates, mixed dates and outliers caught before the CSV hits your CRM.",
              },
              {
                t: "Schedules in plain English",
                d: "“At 09:00, Monday to Friday”: cron made readable, daylight-saving aware.",
              },
            ].map((c, i) => (
              <TiltCard
                className="auto-card"
                key={c.t}
                style={{ transitionDelay: `${i * 70}ms` }}
              >
                <h3>{c.t}</h3>
                <p>{c.d}</p>
              </TiltCard>
            ))}
          </div>
        </section>

        {/* ------------------------------------------------- back office (2D) */}
        <section id="backoffice" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Back office</span>
            <h2>The back office, handled</h2>
            <p>
              Cash, collections, people, suppliers, routes and risk: the work
              that keeps a business running, done from the exports you already
              have.
            </p>
          </header>
          <div className="bo-grid">
            <CashWeeks />
            <AgeingBars />
            <RouteMap />
            <RiskMatrix />
          </div>
          <div className="auto-cards">
            {[
              {
                t: "Financial statements",
                d: "P&L and a balance sheet that must balance, with health-rated ratios.",
              },
              {
                t: "Bank statement analyzer",
                d: "Categories, subscriptions, duplicate payments and outliers, read offline.",
              },
              {
                t: "Budget vs actual",
                d: "Sign-aware variances, what's material, and where the year will land.",
              },
              {
                t: "Shift scheduler",
                d: "Availability, skills, hour caps and rest rules, with hours shared fairly.",
              },
              {
                t: "Pay bands & equity",
                d: "Compa-ratios, pay gaps by level and the cost of fixing them.",
              },
              {
                t: "Deal desk quote",
                d: "Volume tiers, a margin floor and who has to approve the discount.",
              },
            ].map((c, i) => (
              <TiltCard
                className="auto-card"
                key={c.t}
                style={{ transitionDelay: `${i * 60}ms` }}
              >
                <h3>{c.t}</h3>
                <p>{c.d}</p>
              </TiltCard>
            ))}
          </div>
        </section>

        {/* ------------------------------------------------------ music (2D) */}
        <section id="music" className="l-section split">
          <div className="split-copy" data-reveal>
            <span className="kicker">Music studio</span>
            <h2>From the mixing desk to the royalty statement</h2>
            <p className="muted">
              Drop in a master and Jarvis measures it the way the platforms do,
              then runs the business side: who gets paid what, what a million
              streams is really worth, and when to pitch, release and tour.
            </p>
            <ul className="mini-list">
              <li>
                <b>Audio analyzer</b> with BS.1770 loudness, true peak, tempo,
                key and how loud each platform will play it
              </li>
              <li>
                <b>MIDI composer and DJ set planner</b> for ideas and smooth,
                key-compatible transitions
              </li>
              <li>
                <b>Splits, payouts and sync quotes</b> that writers, labels and
                managers can all check
              </li>
            </ul>
          </div>
          <div className="split-visual" data-reveal>
            <AudioMeter />
          </div>
        </section>
        <section className="l-section fx-row music-second">
          <RoyaltySplit />
          <div className="auto-cards two">
            {[
              {
                t: "Release planner",
                d: "Works back from release day: mastering, delivery, the editorial pitch window, pre-saves and a calendar file.",
              },
              {
                t: "Catalog valuation",
                d: "Track-age decay, discounted cash flow and a trailing multiple, with a sensitivity table buyers recognise.",
              },
              {
                t: "Tour planner",
                d: "Guarantees, door splits and merch, show by show, with the sell-through each show needs to break even.",
              },
              {
                t: "Sync licence quote",
                d: "Low, mid and high fees per side for ads, film, games and social, by term, territory and exclusivity.",
              },
            ].map((c, i) => (
              <TiltCard
                className="auto-card"
                key={c.t}
                style={{ transitionDelay: `${i * 70}ms` }}
              >
                <h3>{c.t}</h3>
                <p>{c.d}</p>
              </TiltCard>
            ))}
          </div>
        </section>

        {/* ------------------------------------------------------ vision (2D) */}
        <section id="vision" className="l-section split reverse">
          <div className="split-visual" data-reveal>
            <VisionScan />
          </div>
          <div className="split-copy" data-reveal>
            <span className="kicker">Vision lab</span>
            <h2>Every product photo, checked before it goes live</h2>
            <p className="muted">
              Marketplace rules, brand colours, crops for every channel and
              duplicates across the catalogue are checked on your own server.
              When you need it, AI vision reads receipts and inspects photos
              against your own checklist.
            </p>
            <ul className="mini-list">
              <li>
                <b>Product photo audit</b> for Amazon, Shopify, Etsy, eBay and
                Google Shopping
              </li>
              <li>
                <b>Ad creative scorer</b> ranks up to six variants and lists the
                fixes
              </li>
              <li>
                <b>Receipt scanner</b> reconciles the arithmetic and gives you a
                CSV row
              </li>
            </ul>
          </div>
        </section>

        {/* ----------------------------------------------------- science (2D) */}
        <section id="science" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Science lab</span>
            <h2>Life sciences, chemistry and engineering, priced like a business</h2>
            <p>
              Plan the trial and value the pipeline, weigh out the buffer and
              predict the shelf life, then size the solar array and check the
              beam. Every number comes from tested code with its assumptions
              shown.
            </p>
          </header>
          <div className="fx-row three">
            <MoleculeCard />
            <SurvivalCurve />
            <SolarArc />
          </div>
          <div className="auto-cards">
            {[
              {
                t: "Clinical trial planner",
                d: "Sample size at your power and alpha, dropout, enrolment by site and the total budget.",
              },
              {
                t: "Drug pipeline rNPV",
                d: "Phase success odds, costs and launch ramp priced into one risk-adjusted value.",
              },
              {
                t: "Chemical storage planner",
                d: "Storage groups and incompatible pairs kept together, flagged before an inspection does.",
              },
              {
                t: "Building energy audit",
                d: "Heat loss, yearly energy and CO₂, and upgrades ranked by payback, heat pump included.",
              },
            ].map((c, i) => (
              <TiltCard
                className="auto-card"
                key={c.t}
                style={{ transitionDelay: `${i * 70}ms` }}
              >
                <h3>{c.t}</h3>
                <p>{c.d}</p>
              </TiltCard>
            ))}
          </div>
          <p className="science-note">
            For legitimate lab, clinical-business, agricultural and engineering
            work only. Jarvis won&apos;t help with weapons, toxins or drugs of
            abuse.
          </p>
        </section>

        {/* --------------------------------------------------- voice & phone */}
        <section id="anywhere" className="l-section split">
          <div className="split-copy" data-reveal>
            <span className="kicker">Wherever work happens</span>
            <h2>At the desk, on the move, or on a call</h2>
            <p className="muted">
              The same assistant on a laptop, a phone browser or a phone call,
              and what it promises to do lands in your task list.
            </p>
            <div className="channels">
              <div className="channel">
                <span className="ch-icon" aria-hidden="true">▤</span>
                <div>
                  <h3>The workspace</h3>
                  <p>
                    {WORKSPACE_TABS.length} tabs, from Finance to the Science lab,
                    on desktop and phone, in light or dark.
                  </p>
                </div>
              </div>
              <div className="channel">
                <span className="ch-icon" aria-hidden="true">◖</span>
                <div>
                  <h3>Voice in any language</h3>
                  <p>
                    Push to talk, hear the answer spoken back, and interrupt it
                    mid-sentence like a person.
                  </p>
                </div>
              </div>
              <div className="channel">
                <span className="ch-icon" aria-hidden="true">✆</span>
                <div>
                  <h3>
                    Phone line <span className="beta">Beta</span>
                  </h3>
                  <p>
                    Call Jarvis from any dialpad through a Vapi number, with a
                    caller allowlist. Calls get quick answers: sums, the time
                    anywhere and business days.
                  </p>
                </div>
              </div>
              <div className="channel">
                <span className="ch-icon" aria-hidden="true">✓</span>
                <div>
                  <h3>Tasks that stick</h3>
                  <p>
                    Ask it to remember something and it lands in Tasks, marked as
                    added by Jarvis. It can complete tasks, never delete them.
                  </p>
                </div>
              </div>
            </div>
          </div>
          <div className="split-visual" data-reveal>
            <PhoneMock />
          </div>
        </section>

        {/* --------------------------------------------------------- tools */}
        <section id="tools" className="l-section">
          <header className="l-head" data-reveal>
            <h2>{TOOL_COUNT} tools, one assistant</h2>
            <p>
              Each tool has a strict schema, a timeout and tests that prove it
              never runs on missing arguments. Drag the constellation to
              explore.
            </p>
          </header>
          <div className="globe-wrap" data-reveal>
            <ToolGlobe clusters={TOOL_GROUPS} />
          </div>
          <div className="marquee2" aria-hidden="true">
            <div className="m-row">
              {[
                ...TOOL_GROUPS.flatMap((g) => g.tools),
                ...TOOL_GROUPS.flatMap((g) => g.tools),
              ].map((t, i) => (
                <span key={i}>{t}</span>
              ))}
            </div>
            <div className="m-row reverse">
              {[
                ...TOOL_GROUPS.flatMap((g) => g.tools).reverse(),
                ...TOOL_GROUPS.flatMap((g) => g.tools).reverse(),
              ].map((t, i) => (
                <span key={i}>{t}</span>
              ))}
            </div>
          </div>
          <div className="tool-groups">
            {TOOL_GROUPS.map((g) => (
              <div className="tool-group" key={g.label} data-reveal>
                <h3>{g.label}</h3>
                <ul>
                  {g.tools.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>

        {/* ------------------------------------------------------ use cases */}
        <section id="usecases" className="l-section">
          <header className="l-head" data-reveal>
            <h2>One assistant, every seat at the table</h2>
            <p>Hover or tap a card to see what Jarvis does for each role.</p>
          </header>
          <div className="flip-grid">
            {USE_CASES.map((u) => (
              <FlipCard
                key={u.role}
                front={u.role}
                icon={u.icon}
                back={
                  <ul>
                    {u.points.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                }
              />
            ))}
          </div>
        </section>

        {/* ---------------------------------------------------------- cyber (3D) */}
        <section id="cyber" className="l-section split reverse">
          <div className="split-visual" data-reveal>
            <ThreatShield3D />
          </div>
          <div className="split-copy" data-reveal>
            <span className="kicker">Cyber defence for the business</span>
            <h2>Stop invoice fraud before anyone pays it</h2>
            <p className="muted">
              Most small-business losses start with one convincing email. Paste
              it into Jarvis and get a verdict in seconds, then check who has
              registered look-alikes of your domain and put a money figure on
              your remaining risk.
            </p>
            <ul className="mini-list">
              <li>
                <b>Phishing &amp; BEC analyzer</b> reads headers, links and
                attachments, offline
              </li>
              <li>
                <b>Look-alike monitor</b> lists registered twins of your domain
                that can send email
              </li>
              <li>
                <b>Posture score &amp; ROSI</b> turn security into a board-ready
                budget case
              </li>
            </ul>
          </div>
        </section>
        <section className="l-section">
          <PhishXray />
        </section>

        {/* ------------------------------------------------------- security */}
        <section id="security" className="l-section sec">
          <div className="radar" aria-hidden="true" data-reveal>
            <div className="sweep" />
            <svg viewBox="0 0 200 200">
              <circle cx="100" cy="100" r="90" />
              <circle cx="100" cy="100" r="60" />
              <circle cx="100" cy="100" r="30" />
              <path
                d="M100 52 L136 66 V98 C136 122 120 140 100 148 C80 140 64 122 64 98 V66 Z"
                className="shield"
              />
              <path d="M84 100 L96 112 L118 88" className="check" />
            </svg>
          </div>
          <div data-reveal>
            <h2>Defensive by design</h2>
            <ul className="checks">
              <li>
                Website and port checks run only on domains you prove you own
                (DNS TXT or a well-known file).
              </li>
              <li>
                The server operator must also allowlist each domain, and port
                checks need an explicit confirmation.
              </li>
              <li>
                Every attempt, allowed or denied, is written to an audit log
                with minimised IP data.
              </li>
              <li>
                No exploits, brute-forcing or denial-of-service features. Ever.
              </li>
              <li>Passwords and tokens are never sent to the AI model.</li>
            </ul>
          </div>
        </section>

        {/* -------------------------------------------------------- platform */}
        <section id="platform" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Platform</span>
            <h2>Ready for the whole team</h2>
            <p>
              Accounts, privacy, budgets and audit trails are built in, so
              Jarvis can move from one founder's laptop to the whole company.
            </p>
          </header>
          <div className="platform-grid">
            {PLATFORM.map((c, i) => (
              <TiltCard
                className="auto-card"
                key={c.t}
                style={{ transitionDelay: `${i * 60}ms` }}
              >
                <h3>
                  <span aria-hidden="true">{c.icon}</span>
                  {c.t}
                </h3>
                <p>{c.d}</p>
              </TiltCard>
            ))}
          </div>
          <DataFlow />
        </section>

        {/* ---------------------------------------------------------- deploy */}
        <section id="deploy" className="l-section">
          <header className="l-head" data-reveal>
            <span className="kicker">Deploy</span>
            <h2>Live on your own server in an afternoon</h2>
            <p>
              Run it on your computer to try it, then host it with HTTPS on a
              free cloud server. You pay only for the AI you use.
            </p>
          </header>
          <ol className="deploy-steps" data-reveal>
            <li>
              <h3>Add your OpenAI key</h3>
              <p>
                Bring your own key. The finance, forecasting, science and most
                media tools work even without one.
              </p>
              <code>OPENAI_API_KEY=sk-…</code>
            </li>
            <li>
              <h3>Start it with Docker</h3>
              <p>
                One image serves the landing page, the workspace and the API,
                and runs its database migrations on start.
              </p>
              <code>docker compose up -d</code>
            </li>
            <li>
              <h3>Host it free on Oracle Cloud</h3>
              <p>
                One script sets up an Always Free server with Caddy and a free
                HTTPS certificate. No domain needed.
              </p>
              <code>.\deploy\oracle\deploy.ps1 -Ip &lt;server-ip&gt;</code>
            </li>
          </ol>
          <p className="deploy-foot">
            Then invite the team: each person signs in to their own private
            workspace.
          </p>
        </section>

        {/* ------------------------------------------------------------ faq */}
        <section id="faq" className="l-section faq">
          <header className="l-head" data-reveal>
            <h2>Questions</h2>
          </header>
          {FAQ.map((f) => (
            <details key={f.q} data-reveal>
              <summary>{f.q}</summary>
              <p>{f.a}</p>
            </details>
          ))}
        </section>

        {/* ------------------------------------------------------------ cta */}
        <section className="final-cta" data-reveal>
          <h2>Run your business end to end with Jarvis</h2>
          <p>
            Open the demo workspace. The Finance, Forecasts, Automation,
            Security, Music and Science tools, and most of the Vision lab, work
            even before you add an API key.
          </p>
          <a className="btn primary lg" href="/app">
            Open the workspace
          </a>
        </section>
      </main>

      <footer className="l-footer">
        <span>© {new Date().getFullYear()} Jarvis</span>
        <span className="muted">
          Not financial, legal or tax advice. Security tools are for systems you
          own.
        </span>
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------ 2D animated icons */
function WaveIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-wave" aria-hidden="true">
      {[8, 16, 24, 32, 40].map((x, i) => (
        <rect
          key={x}
          x={x - 2}
          y="12"
          width="4"
          height="24"
          rx="2"
          style={{ animationDelay: `${i * 0.12}s` }}
        />
      ))}
    </svg>
  );
}
function ChartIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-chart" aria-hidden="true">
      <path d="M6 38 L18 26 L26 32 L42 12" />
      <circle cx="42" cy="12" r="3" />
    </svg>
  );
}
function GlobeIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-globe" aria-hidden="true">
      <circle cx="24" cy="24" r="16" />
      <ellipse className="spin" cx="24" cy="24" rx="7" ry="16" />
      <path d="M8 24 H40 M11 16 H37 M11 32 H37" />
    </svg>
  );
}
function ClockIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-clock" aria-hidden="true">
      <circle cx="24" cy="24" r="16" />
      <path className="hand" d="M24 24 V13" />
      <path d="M24 24 L31 28" />
    </svg>
  );
}
function ShieldIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-shield" aria-hidden="true">
      <path d="M24 6 L38 11 V23 C38 32 32 39 24 42 C16 39 10 32 10 23 V11 Z" />
      <path className="tick" d="M17 24 L22 29 L31 19" />
    </svg>
  );
}
function ForecastIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-forecast" aria-hidden="true">
      <path className="band" d="M26 22 L42 10 L42 26 L26 30 Z" />
      <path className="hist" d="M6 36 L12 30 L18 33 L26 26" />
      <path className="fut" d="M26 26 L34 20 L42 18" />
      <circle cx="26" cy="26" r="2.5" />
    </svg>
  );
}
function FlowIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-flow" aria-hidden="true">
      <path d="M10 24 H22 M22 24 C30 24, 30 12, 38 12 M22 24 H38 M22 24 C30 24, 30 36, 38 36" />
      <circle cx="10" cy="24" r="4" />
      <circle className="p p1" cx="38" cy="12" r="3.5" />
      <circle className="p p2" cx="38" cy="24" r="3.5" />
      <circle className="p p3" cx="38" cy="36" r="3.5" />
    </svg>
  );
}
function HookIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-hook" aria-hidden="true">
      <rect x="6" y="12" width="30" height="22" rx="3" />
      <path d="M6 14 L21 25 L36 14" />
      <g className="alert">
        <circle cx="36" cy="32" r="8" />
        <path d="M36 28 V33 M36 36 V36.5" />
      </g>
    </svg>
  );
}
function FunnelIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-funnel" aria-hidden="true">
      <path d="M6 10 H42 L28 26 V38 L20 42 V26 Z" />
      <circle className="d d1" cx="18" cy="6" r="2" />
      <circle className="d d2" cx="26" cy="6" r="2" />
      <circle className="d d3" cx="32" cy="6" r="2" />
    </svg>
  );
}
function CompassIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-compass" aria-hidden="true">
      <circle cx="24" cy="24" r="17" />
      <g className="needle">
        <path className="n" d="M24 11 L28 24 L20 24 Z" />
        <path d="M24 37 L28 24 L20 24 Z" />
      </g>
    </svg>
  );
}
function LeafIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-leaf" aria-hidden="true">
      <g className="leaf">
        <path d="M10 38 C10 18, 24 8, 40 8 C40 26, 30 38, 10 38 Z" />
        <path d="M10 38 L30 18" />
      </g>
    </svg>
  );
}
function GearIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-gear" aria-hidden="true">
      <g className="spin">
        <circle cx="24" cy="24" r="7" />
        {Array.from({ length: 8 }, (_, i) => (
          <rect
            key={i}
            x="22"
            y="6"
            width="4"
            height="7"
            rx="1.5"
            transform={`rotate(${i * 45} 24 24)`}
          />
        ))}
      </g>
    </svg>
  );
}
function NoteIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-note" aria-hidden="true">
      <path d="M18 34 V12 L38 8 V30" />
      <ellipse cx="13" cy="34" rx="5" ry="4" />
      <ellipse cx="33" cy="30" rx="5" ry="4" />
      <path className="ping" d="M42 14 q4 4 0 8" />
    </svg>
  );
}
function EyeIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-eye" aria-hidden="true">
      <path d="M4 24 C12 12, 36 12, 44 24 C36 36, 12 36, 4 24 Z" />
      <circle className="pupil" cx="24" cy="24" r="6" />
      <path className="frame" d="M6 10 V6 H10 M38 6 H42 V10 M42 38 V42 H38 M10 42 H6 V38" />
    </svg>
  );
}
function FlaskIcon() {
  return (
    <svg viewBox="0 0 48 48" className="i-flask" aria-hidden="true">
      <path d="M19 6 H29 M21 6 V18 L9 38 C8 41 10 43 13 43 H35 C38 43 40 41 39 38 L27 18 V6" />
      <path className="liquid" d="M14 32 H34 L38 39 C38.6 40.4 37.6 41 36 41 H12 C10.4 41 9.4 40.4 10 39 Z" />
      <circle className="bub b1" cx="21" cy="34" r="1.6" />
      <circle className="bub b2" cx="27" cy="36" r="1.2" />
    </svg>
  );
}
