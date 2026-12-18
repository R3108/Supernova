// Landing v6 data: the business lifecycle and the industry starting points.
// Every tool name here must also appear in the landing's TOOL_GROUPS (Landing.test.tsx checks it),
// and every tab name must be a real workspace tab.

export type JourneyStage = {
  id: string;
  label: string;
  title: string;
  tabs: string[];
  tools: string[];
  ask: string;
  answer: string;
};

export const JOURNEY: JourneyStage[] = [
  {
    id: "discover",
    label: "Discover",
    title: "Find the market and size it",
    tabs: ["Research", "Strategy & ops"],
    tools: [
      "Market sizing (TAM/SAM/SOM)",
      "Country market scan",
      "Competitor landscape",
      "Interview synthesis",
      "Price sensitivity (Van Westendorp)",
    ],
    ask: "Which three countries should we launch in next?",
    answer: "A ranked market scan on World Bank data, with the weights it used and the sources cited.",
  },
  {
    id: "win",
    label: "Win",
    title: "Win the deal at the right price",
    tabs: ["Sales & customers", "Growth", "Product & governance"],
    tools: [
      "Lead scoring",
      "Pipeline forecast",
      "Pricing optimizer",
      "Deal desk quote",
      "Commission calculator",
    ],
    ask: "Which leads should the team call first this week?",
    answer: "Every lead graded on fit and intent, with the reasons and a next step for each.",
  },
  {
    id: "deliver",
    label: "Deliver",
    title: "Deliver, staff and supply",
    tabs: ["People & supply chain", "Forecasts & AI", "Product & governance"],
    tools: [
      "Shift scheduler",
      "Delivery route optimizer",
      "Supplier scorecard",
      "Inventory optimizer",
      "Support ticket triage",
    ],
    ask: "Plan tomorrow's deliveries for two vans.",
    answer: "Ordered routes within each van's capacity, total distance, and a Maps link per route.",
  },
  {
    id: "paid",
    label: "Get paid",
    title: "Bill, collect and close the books",
    tabs: ["Finance ops", "Growth", "Vision lab"],
    tools: [
      "Invoice builder",
      "Receivables & collections",
      "Bank statement analyzer",
      "Financial statements",
      "Receipt & invoice scanner",
    ],
    ask: "Who owes us money, and who do we chase today?",
    answer: "An ageing table, expected credit loss, DSO and the dunning step for each customer.",
  },
  {
    id: "grow",
    label: "Grow",
    title: "Forecast, plan and raise",
    tabs: ["Forecasts & AI", "Finance ops", "Growth", "Sales & customers"],
    tools: [
      "Time-series forecast",
      "13-week cash flow",
      "Churn early warning",
      "Funding round",
      "Business health & investor update",
    ],
    ask: "Draft this month's investor update.",
    answer: "A health score across growth, cash and customers, and an update ready to edit.",
  },
  {
    id: "protect",
    label: "Protect",
    title: "Stay compliant and secure",
    tabs: ["Security lab", "Product & governance", "Strategy & ops"],
    tools: [
      "Phishing analyzer",
      "Look-alike domains",
      "Contract risk scanner",
      "Privacy data map (GDPR / DPDP)",
      "Risk register",
    ],
    ask: "Is this payment-change email from our supplier real?",
    answer: "A verdict from the headers, links and wording, read offline, with what to check next.",
  },
];

export type Industry = {
  id: string;
  label: string;
  icon: string;
  pitch: string;
  tabs: string[];
  tools: string[];
  week: string[];
};

export const INDUSTRIES: Industry[] = [
  {
    id: "saas",
    label: "SaaS & software",
    icon: "◆",
    pitch: "Know your runway, retention and next round before the board asks.",
    tabs: ["Growth", "Sales & customers", "Finance ops", "Product & governance"],
    tools: [
      "SaaS metrics",
      "Cohort retention & LTV",
      "Churn early warning",
      "Funding round",
      "13-week cash flow",
      "Feature prioritizer (RICE)",
    ],
    week: [
      "Paste twelve months of MRR for a forecast with an honest interval.",
      "Drop in a CRM export to grade leads and rank churn risk.",
      "Model the next round's dilution before the term sheet arrives.",
    ],
  },
  {
    id: "retail",
    label: "Retail & e-commerce",
    icon: "▣",
    pitch: "Listings that pass, stock that turns and customers who come back.",
    tabs: ["Vision lab", "Forecasts & AI", "People & supply chain"],
    tools: [
      "Product photo audit",
      "Ad creative scorer",
      "Inventory optimizer",
      "ABC-XYZ inventory",
      "Customer segments (RFM)",
      "Receipt & invoice scanner",
    ],
    week: [
      "Audit the catalogue's photos against marketplace rules.",
      "Set reorder points and safety stock from your sales history.",
      "Find who to reward and who to win back with RFM segments.",
    ],
  },
  {
    id: "music",
    label: "Music & media",
    icon: "♫",
    pitch: "From the master to the royalty statement, for artists, labels and managers.",
    tabs: ["Music studio"],
    tools: [
      "Audio analyzer (LUFS, BPM, key)",
      "Royalty splits",
      "Streaming revenue",
      "Release planner",
      "Sync licence quote",
      "Tour planner",
    ],
    week: [
      "Check the master's loudness against every streaming platform.",
      "Agree the splits and see what a million streams really pays.",
      "Plan the release backwards from the date, pitch window included.",
    ],
  },
  {
    id: "labs",
    label: "Life sciences & labs",
    icon: "⌬",
    pitch: "Trial budgets, pipeline values and bench maths the board can follow.",
    tabs: ["Science lab"],
    tools: [
      "Clinical trial planner",
      "Drug pipeline valuation (rNPV)",
      "Diagnostic test evaluator",
      "Solution & buffer prep",
      "Shelf-life predictor",
      "Chemical storage planner",
    ],
    week: [
      "Size the trial and its budget at the power you need.",
      "Value the pipeline with phase odds priced in.",
      "Check the store room for incompatible chemicals kept together.",
    ],
  },
  {
    id: "industry",
    label: "Manufacturing & logistics",
    icon: "⬢",
    pitch: "Suppliers, shifts, routes and energy, planned on numbers you can check.",
    tabs: ["People & supply chain", "Science lab", "Vision lab"],
    tools: [
      "Supplier scorecard",
      "Delivery route optimizer",
      "Shift scheduler",
      "Visual inspection",
      "Building energy audit",
      "Pipe & pump calculator",
    ],
    week: [
      "Score suppliers on on-time, quality, cost and lead time.",
      "Build a fair shift rota that respects skills and rest rules.",
      "Rank energy upgrades by payback, heat pump included.",
    ],
  },
  {
    id: "services",
    label: "Agencies & services",
    icon: "●",
    pitch: "Quote, deliver on time, invoice and get paid without the spreadsheet juggling.",
    tabs: ["Finance ops", "Growth", "Strategy & ops", "Sales & customers"],
    tools: [
      "Invoice builder",
      "Receivables & collections",
      "Budget vs actual",
      "Project risk estimator",
      "Meeting planner",
      "NPS & feedback themes",
    ],
    week: [
      "Simulate the project before promising the client a date.",
      "Send invoices with tax and terms, then chase what's overdue.",
      "Compare each project's budget with what it actually cost.",
    ],
  },
];

export const WORKSPACE_TABS = [
  "Assistant",
  "Tasks",
  "Finance",
  "Growth",
  "Finance ops",
  "Sales & customers",
  "Strategy & ops",
  "People & supply chain",
  "Product & governance",
  "Music studio",
  "Vision lab",
  "Science lab",
  "Research",
  "Forecasts & AI",
  "Automation",
  "Security lab",
  "Phone line",
];
