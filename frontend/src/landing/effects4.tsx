// Landing v5: 2D SVG/CSS animations for the Music studio, Vision lab and Science lab sections.
// Like effects3, every animation starts when its card gets the .in class from useReveal
// (data-reveal), and every illustration carries a text label for assistive tech.
// All figures are illustrative; they are not output from a real run.

// Deterministic "song" envelope: quiet intro, build, drop, outro.
const WAVE = Array.from({ length: 56 }, (_, i) => {
  const env = i < 8 ? 0.3 + i * 0.04 : i < 20 ? 0.6 : i < 44 ? 0.95 : 0.95 - (i - 44) * 0.06;
  const wobble = 0.55 + 0.45 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.6));
  return Math.max(0.08, env * wobble);
});

/** Audio analyzer: a waveform pulses in, a loudness meter fills to the streaming target. */
export function AudioMeter() {
  return (
    <figure
      className="fx-card audio-meter"
      data-reveal
      role="img"
      aria-label="Audio analyzer illustration: a track measured at minus 14 LUFS integrated loudness, 124 BPM, in A minor (Camelot 8A), with a true peak of minus 1 dBTP"
    >
      <div className="fx-head">
        <span>Audio analyzer · master_v3.wav</span>
        <span className="fx-badge good">Streaming-ready</span>
      </div>
      <svg viewBox="0 0 448 150" aria-hidden="true">
        <line x1="0" y1="70" x2="448" y2="70" className="mid" />
        {WAVE.map((h, i) => (
          <rect
            key={i}
            x={i * 8 + 1}
            y={70 - h * 60}
            width="5"
            height={h * 120}
            rx="2.5"
            className="wbar"
            style={{ animationDelay: `${i * 22}ms` }}
          />
        ))}
        <rect x="0" y="0" width="3" height="140" className="playhead" />
      </svg>
      <div className="lufs" aria-hidden="true">
        <span className="lufs-l">Integrated loudness</span>
        <span className="lufs-track">
          <span className="lufs-fill" />
          <span className="lufs-target" title="−14 LUFS target" />
        </span>
        <span className="lufs-v">−14.0 LUFS</span>
      </div>
      <div className="readouts" aria-hidden="true">
        <span>
          <b>124</b> BPM
        </span>
        <span>
          <b>A minor</b> · 8A
        </span>
        <span>
          <b>−1.0</b> dBTP peak
        </span>
        <span>
          <b>9.2</b> LU range
        </span>
      </div>
    </figure>
  );
}

const SPLITS = [
  { who: "Maya (topline)", pct: 40, cls: "s1" },
  { who: "Leo (lyrics)", pct: 35, cls: "s2" },
  { who: "Producer", pct: 25, cls: "s3" },
];

/** Royalty split donut: each share draws in, then the "totals 100%" check lands. */
export function RoyaltySplit() {
  const r = 54;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <figure
      className="fx-card royalty-split"
      data-reveal
      role="img"
      aria-label="Royalty splits illustration: songwriting shares of 40, 35 and 25 percent that total 100 percent, and a payout of 1,850 dollars for 1 million streams"
    >
      <div className="fx-head">
        <span>Royalty splits · “Northern Lights”</span>
        <span className="fx-badge good">Totals 100% ✓</span>
      </div>
      <div className="rs-body">
        <svg viewBox="0 0 140 140" aria-hidden="true">
          <circle cx="70" cy="70" r={r} className="rs-track" />
          {SPLITS.map((s, i) => {
            const len = (s.pct / 100) * c;
            const el = (
              <circle
                key={s.cls}
                cx="70"
                cy="70"
                r={r}
                className={`rs-seg ${s.cls}`}
                style={{
                  strokeDasharray: `${len - 2} ${c}`,
                  ["--len" as string]: `${len}`,
                  ["--rot" as string]: `${(offset / c) * 360 - 90}deg`,
                  animationDelay: `${300 + i * 420}ms`,
                }}
              />
            );
            offset += len;
            return el;
          })}
          <text x="70" y="68" className="rs-big">
            $1,850
          </text>
          <text x="70" y="84" className="lbl rs-sub">
            per 1M streams
          </text>
        </svg>
        <ul className="rs-legend">
          {SPLITS.map((s) => (
            <li key={s.cls}>
              <i className={s.cls} />
              {s.who}
              <b>{s.pct}%</b>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  );
}

/** Product-photo inspection: a scan line passes, detection boxes and audit checks appear. */
export function VisionScan() {
  return (
    <figure
      className="fx-card vision-scan"
      data-reveal
      role="img"
      aria-label="Visual inspection illustration: a product photo is scanned, the bottle and its label are detected, one scuff near the base is flagged, and the photo passes resolution, background and framing checks"
    >
      <div className="fx-head">
        <span>Vision lab · product_0412.jpg</span>
        <span className="fx-badge warn">1 defect flagged</span>
      </div>
      <div className="vs-body">
        <svg viewBox="0 0 260 260" aria-hidden="true">
          <defs>
            <linearGradient id="vsBottle" x1="0" x2="1">
              <stop offset="0" stopColor="#2a78d6" />
              <stop offset="0.55" stopColor="#5aa0ff" />
              <stop offset="1" stopColor="#1d4f8f" />
            </linearGradient>
          </defs>
          <rect x="0" y="0" width="260" height="260" rx="14" className="photo" />
          <ellipse cx="130" cy="228" rx="54" ry="8" className="shadow" />
          <rect x="116" y="34" width="28" height="16" rx="3" className="cap" />
          <path d="M120 50 H140 V68 C140 76 166 82 166 100 V214 C166 222 160 228 152 228 H108 C100 228 94 222 94 214 V100 C94 82 120 76 120 68 Z" fill="url(#vsBottle)" />
          <rect x="100" y="120" width="60" height="56" rx="4" className="label" />
          <path d="M108 140 H152 M108 152 H144 M108 164 H136" className="label-lines" />
          <path d="M146 206 l6 4 l-3 5" className="scuff" />
          <g className="boxes">
            <g className="bx b1">
              <rect x="88" y="28" width="84" height="206" rx="4" />
              <text x="90" y="22">product 0.98</text>
            </g>
            <g className="bx b2">
              <rect x="96" y="116" width="68" height="64" rx="3" />
              <text x="98" y="112">label ✓</text>
            </g>
            <g className="bx b3 bad">
              <rect x="138" y="198" width="22" height="22" rx="3" />
              <text x="176" y="214">scuff</text>
            </g>
          </g>
          <rect x="0" y="0" width="260" height="3" className="scanline" />
        </svg>
        <ul className="vs-checks">
          <li className="ok">2,000 px, sharp</li>
          <li className="ok">White background 96%</li>
          <li className="ok">Product fills 81%</li>
          <li className="bad">Scuff near the base</li>
          <li className="pal">
            <span style={{ background: "#2a78d6" }} />
            <span style={{ background: "#5aa0ff" }} />
            <span style={{ background: "#1d4f8f" }} />
            <span style={{ background: "#f2efe6" }} />
            <span style={{ background: "#c9ccd3" }} />
          </li>
        </ul>
      </div>
    </figure>
  );
}

// Aspirin (C9H8O4): benzene ring with ortho COOH and acetyl ester groups.
const RING = Array.from({ length: 6 }, (_, i) => {
  const a = ((i * 60 - 90) * Math.PI) / 180;
  return [90 + 32 * Math.cos(a), 84 + 32 * Math.sin(a)] as const;
});
const ATOMS: { x: number; y: number; el: "C" | "O"; t?: string }[] = [
  { x: 146, y: 52, el: "C" },
  { x: 146, y: 20, el: "O", t: "O" },
  { x: 174, y: 68, el: "O", t: "OH" },
  { x: 146, y: 116, el: "O", t: "O" },
  { x: 174, y: 132, el: "C" },
  { x: 174, y: 164, el: "O", t: "O" },
  { x: 202, y: 116, el: "C", t: "CH₃" },
];
const BONDS: [number, number, number, number, boolean?][] = [
  [RING[1][0], RING[1][1], 146, 52],
  [146, 52, 146, 20, true],
  [146, 52, 174, 68],
  [RING[2][0], RING[2][1], 146, 116],
  [146, 116, 174, 132],
  [174, 132, 174, 164, true],
  [174, 132, 202, 116],
];

/** Molecular calculator: bonds draw, atoms pop in, then formula and mass read out. */
export function MoleculeCard() {
  return (
    <figure
      className="fx-card molecule-card"
      data-reveal
      role="img"
      aria-label="Molecular calculator illustration: aspirin, formula C9H8O4, molar mass 180.16 grams per mole, 60.0 percent carbon, 4.5 percent hydrogen and 35.5 percent oxygen by mass"
    >
      <div className="fx-head">
        <span>Molecular calculator</span>
        <span className="fx-badge">Aspirin</span>
      </div>
      <svg viewBox="0 0 230 180" aria-hidden="true">
        <g className="mol">
          <polygon points={RING.map((p) => p.join(",")).join(" ")} className="bond ring" />
          <circle cx="90" cy="84" r="19" className="bond arom" />
          {BONDS.map(([x1, y1, x2, y2, dbl], i) => (
            <g key={i}>
              <line x1={x1} y1={y1} x2={x2} y2={y2} className="bond" style={{ animationDelay: `${500 + i * 90}ms` }} />
              {dbl && <line x1={x1 + 5} y1={y1} x2={x2 + 5} y2={y2} className="bond" style={{ animationDelay: `${500 + i * 90}ms` }} />}
            </g>
          ))}
          {ATOMS.filter((a) => a.t).map((a, i) => (
            <g key={i} className={`atom ${a.el === "O" ? "o" : "c"}`} style={{ animationDelay: `${1100 + i * 100}ms` }}>
              <circle cx={a.x} cy={a.y} r="11" />
              <text x={a.x} y={a.y + 4}>
                {a.t}
              </text>
            </g>
          ))}
        </g>
      </svg>
      <div className="readouts" aria-hidden="true">
        <span>
          <b>C₉H₈O₄</b>
        </span>
        <span>
          <b>180.16</b> g/mol
        </span>
        <span>C 60.0% · H 4.5% · O 35.5%</span>
      </div>
    </figure>
  );
}

const ARM_A = [1, 0.96, 0.91, 0.87, 0.83, 0.8, 0.77, 0.75, 0.73];
const ARM_B = [1, 0.91, 0.8, 0.71, 0.63, 0.56, 0.5, 0.46, 0.42];

function stepPath(ys: number[]) {
  const x = (i: number) => 32 + i * 30;
  const y = (v: number) => 14 + (1 - v) * 150;
  return ys.map((v, i) => (i === 0 ? `M${x(0)} ${y(v)}` : `H${x(i)} V${y(v)}`)).join(" ") + ` H${x(ys.length - 1) + 14}`;
}

/** Kaplan–Meier survival curves for two trial arms draw in step by step. */
export function SurvivalCurve() {
  return (
    <figure
      className="fx-card survival-curve"
      data-reveal
      role="img"
      aria-label="Survival analysis illustration: Kaplan-Meier curves over 24 months; the treatment arm keeps 73 percent event-free against 42 percent for control, a hazard ratio of about 0.36"
    >
      <div className="fx-head">
        <span>Survival analysis · 24 months</span>
        <span className="fx-badge good">HR ≈ 0.36</span>
      </div>
      <svg viewBox="0 0 290 190" aria-hidden="true">
        {[0.25, 0.5, 0.75, 1].map((v) => (
          <g key={v}>
            <line x1="32" x2="286" y1={14 + (1 - v) * 150} y2={14 + (1 - v) * 150} className="grid" />
            <text x="0" y={18 + (1 - v) * 150} className="lbl">
              {v * 100}%
            </text>
          </g>
        ))}
        <path d={stepPath(ARM_B)} className="km b" />
        <path d={stepPath(ARM_A)} className="km a" />
        <text x="32" y="184" className="lbl">
          0
        </text>
        <text x="254" y="184" className="lbl">
          24 mo
        </text>
        <text x="200" y="40" className="lbl key-a">
          ● treatment 73%
        </text>
        <text x="200" y="138" className="lbl key-b">
          ● control 42%
        </text>
      </svg>
    </figure>
  );
}

const MONTHS_KWH = [210, 260, 360, 430, 500, 520, 530, 490, 410, 320, 230, 190];

/** Solar PV designer: the sun crosses the sky over the array, monthly yield bars grow. */
export function SolarArc() {
  const max = Math.max(...MONTHS_KWH);
  return (
    <figure
      className="fx-card solar-arc"
      data-reveal
      role="img"
      aria-label="Solar PV designer illustration: a 6 kilowatt rooftop array producing about 4,450 kilowatt hours a year, with a simple payback of about 6.4 years"
    >
      <div className="fx-head">
        <span>Solar PV · 6 kWp rooftop</span>
        <span className="fx-badge good">Payback 6.4 yrs</span>
      </div>
      <svg viewBox="0 0 290 190" aria-hidden="true">
        <path d="M30 96 A115 80 0 0 1 260 96" className="sky" />
        <g className="sun">
          <circle r="11" />
        </g>
        <g className="panels">
          {[0, 1, 2, 3].map((i) => (
            <path key={i} d={`M${70 + i * 40} 100 l34 0 l-8 -16 l-34 0 Z`} />
          ))}
        </g>
        {MONTHS_KWH.map((v, i) => (
          <rect
            key={i}
            x={30 + i * 19.5}
            y={182 - (v / max) * 66}
            width="13"
            height={(v / max) * 66}
            rx="2"
            className="mbar"
            style={{ animationDelay: `${600 + i * 70}ms` }}
          />
        ))}
        <text x="30" y="112" className="lbl">
          4,450 kWh / year
        </text>
      </svg>
    </figure>
  );
}
