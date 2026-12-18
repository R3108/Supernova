import { useState } from "react";
import { csvToToolRecords } from "../lib/records";
import { base64ToBytes, downloadBytes, type AudioPayload } from "../lib/media";
import { Card, Stat, fmt, money, useToolForm } from "./toolkit";
import { ErrorLine, useTool } from "./securityKit";
import { Bars, Insights, MiniField, Pill, TextForm, pct } from "./bizKit";
import { Table, TwoTableForm, isoDay } from "./opsKit";
import { AudioPicker, Sparkline, fmtTime } from "./mediaKit";

// ------------------------------------------------------------------ audio analyzer
interface AudioResult {
  filename: string;
  duration_s: number;
  analysed_s: number;
  integrated_lufs: number | null;
  short_term_max_lufs: number | null;
  loudness_range_lu: number | null;
  true_peak_dbtp: number;
  plr_db: number | null;
  tempo_bpm: number | null;
  tempo_alternatives: number[];
  tempo_confidence: number;
  key: string | null;
  camelot: string | null;
  key_confidence: number;
  key_alternatives: string[];
  stereo_correlation: number | null;
  stereo_width_pct: number | null;
  spectral_balance_pct: Record<string, number>;
  energy_curve: number[][];
  sections: { start_s: number; end_s: number; level: string; avg_lufs: number }[];
  platforms: { platform: string; reference_lufs: number; gain_db: number; effect: string }[];
  insights: string[];
}

function AudioCard() {
  const [audio, setAudio] = useState<AudioPayload | null>(null);
  const { data, error, loading, run } = useTool<AudioResult>("audio_analyzer");
  return (
    <Card title="Audio analyzer" subtitle="Loudness (LUFS) and true peak against streaming targets, tempo, key with Camelot code, stereo and mono safety, tonal balance and energy map.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (audio)
            void run({
              audio_wav_b64: audio.b64,
              filename: audio.name,
              source_peak_dbfs: Math.max(-120, Math.min(24, audio.peakDbfs)),
              source_clipped_samples: audio.clipped,
              source_duration_s: audio.durationS,
              analysed_offset_s: audio.offsetS,
            });
        }}
      >
        <AudioPicker id="audio-file" value={audio} onChange={setAudio} />
        <p className="small muted">The track is decoded in your browser; up to 2 minutes are sent as 16 kHz WAV for analysis.</p>
        <div className="form-actions">
          <button className="btn primary" disabled={loading || !audio}>
            {loading ? "Analysing…" : "Analyse track"}
          </button>
        </div>
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Integrated loudness" value={data.integrated_lufs == null ? "—" : `${fmt(data.integrated_lufs, 1)} LUFS`} />
            <Stat label="True peak" value={`${fmt(data.true_peak_dbtp, 1)} dBTP`} tone={data.true_peak_dbtp > -1 ? "warn" : "good"} />
            <Stat label="Tempo" value={data.tempo_bpm == null ? "—" : `${fmt(data.tempo_bpm, 1)} BPM`} />
            <Stat label="Key" value={data.key ? `${data.key} · ${data.camelot}` : "—"} />
            <Stat label="Loudness range" value={data.loudness_range_lu == null ? "—" : `${fmt(data.loudness_range_lu, 1)} LU`} />
            <Stat label="Stereo correlation" value={data.stereo_correlation == null ? "mono" : fmt(data.stereo_correlation, 2)} tone={data.stereo_correlation != null && data.stereo_correlation < 0 ? "bad" : undefined} />
          </div>
          {data.tempo_alternatives.length > 0 && (
            <p className="small muted">
              Tempo could also read as {data.tempo_alternatives.join(" or ")} BPM (confidence {fmt(data.tempo_confidence * 100)}%). Other keys: {data.key_alternatives.join(", ")}.
            </p>
          )}
          <Table
            label="Streaming platform playback"
            head={["Platform", "Reference", "Gain", "What listeners hear"]}
            rows={data.platforms.map((p) => [p.platform, `${p.reference_lufs} LUFS`, `${p.gain_db > 0 ? "+" : ""}${fmt(p.gain_db, 1)} dB`, p.effect])}
          />
          <Bars label="Tonal balance" items={Object.entries(data.spectral_balance_pct).map(([k, v]) => ({ key: k, label: k, value: v, display: pct(v, 1) }))} />
          <Sparkline points={data.energy_curve} label="Short-term loudness over time" unit=" LUFS" minRange={12} />
          {data.sections.length > 0 && (
            <p className="small">
              Sections:{" "}
              {data.sections.map((s, i) => (
                <span key={i}>
                  <Pill tone={s.level === "full" ? "warn" : s.level === "quiet" ? "neutral" : "good"}>
                    {fmtTime(s.start_s)} {s.level}
                  </Pill>{" "}
                </span>
              ))}
            </p>
          )}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ midi composer
interface ComposerResult {
  title: string;
  key: string;
  camelot: string;
  bpm: number;
  bars: number;
  duration_s: number;
  progression: { roman: string; name: string; notes: string[] }[];
  tracks: { name: string; channel: number; program: number; notes: number }[];
  midi_file_b64: string | null;
  midi_bytes: number;
  insights: string[];
}

const KEYS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];

function ComposerCard() {
  const [key, setKey] = useState("A");
  const [mode, setMode] = useState("minor");
  const [genre, setGenre] = useState("lofi");
  const [mood, setMood] = useState("chill");
  const [bpm, setBpm] = useState("84");
  const [bars, setBars] = useState("8");
  const [prog, setProg] = useState("");
  const [seed, setSeed] = useState(7);
  const { data, error, loading, run } = useTool<ComposerResult>("midi_composer");
  const go = (s: number) =>
    void run({
      key,
      mode,
      genre,
      mood,
      bpm: Number(bpm),
      bars: Number(bars),
      seed: s,
      ...(prog.trim() ? { progression: prog.split(/[\s,–-]+/).filter(Boolean) } : {}),
    });
  const opts = (xs: string[]) => xs.map((x) => [x, x] as [string, string]);
  return (
    <Card title="MIDI composer" subtitle="An original chord progression, bassline, melody and drum groove in any key, tempo and style, as a multi-track .mid for your DAW.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          go(seed);
        }}
      >
        <div className="inline-fields">
          <MiniField id="mc-key" label="Key" value={key} onChange={setKey} options={opts(KEYS)} />
          <MiniField id="mc-mode" label="Mode" value={mode} onChange={setMode} options={opts(["major", "minor", "dorian", "mixolydian", "lydian", "phrygian"])} />
          <MiniField id="mc-genre" label="Genre" value={genre} onChange={setGenre} options={opts(["pop", "edm", "hiphop", "lofi", "rock", "jazz", "rnb", "cinematic"])} />
          <MiniField id="mc-mood" label="Mood" value={mood} onChange={setMood} options={opts(["uplifting", "melancholic", "dark", "dreamy", "energetic", "chill"])} />
          <MiniField id="mc-bpm" label="BPM" value={bpm} onChange={setBpm} />
          <MiniField id="mc-bars" label="Bars" value={bars} onChange={setBars} />
          <MiniField id="mc-prog" label="Own progression (roman numerals)" value={prog} onChange={setProg} placeholder="optional, e.g. i bVI bIII bVII" />
        </div>
        <div className="form-actions">
          <button className="btn primary" disabled={loading}>
            {loading ? "Composing…" : "Compose"}
          </button>
          {data && (
            <button
              type="button"
              className="btn"
              disabled={loading}
              onClick={() => {
                setSeed(seed + 1);
                go(seed + 1);
              }}
            >
              New take
            </button>
          )}
        </div>
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Key" value={`${data.key} · ${data.camelot}`} />
            <Stat label="Length" value={`${data.bars} bars · ${fmt(data.duration_s)} s`} />
            <Stat label="Tempo" value={`${fmt(data.bpm)} BPM`} />
          </div>
          <ul className="chord-row" aria-label="Chord progression">
            {data.progression.map((c, i) => (
              <li key={i}>
                <strong>{c.name}</strong>
                <span className="small muted">{c.roman}</span>
              </li>
            ))}
          </ul>
          <Table label="Tracks" head={["Track", "MIDI channel", "Program", "Notes"]} rows={data.tracks.map((t) => [t.name, t.channel, t.program, t.notes])} />
          {data.midi_file_b64 && (
            <div className="form-actions">
              <button type="button" className="btn primary" onClick={() => downloadBytes(base64ToBytes(data.midi_file_b64!), "audio/midi", `${data.title.replace(/[^\w-]+/g, "-").toLowerCase()}.mid`)}>
                Download .mid ({fmt(data.midi_bytes / 1024, 1)} KB)
              </button>
            </div>
          )}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ harmonic mix
interface MixResult {
  order: { position: number; title: string; bpm: number; camelot: string; energy: number; key_move: string; tempo_change_pct: number; score: number }[];
  average_score: number;
  harmonic_pct: number;
  clashes: number;
  insights: string[];
}

const SAMPLE_SET = `title,bpm,key,energy
Midnight Drive,122,Am,4
Glass Hearts,124,Em,6
Solar Flare,126,8B,8
Undertow,123,Dm,5
Run It Back,128,Bm,9
Low Tide,120,C,3
Afterglow,125,G,7
Static Bloom,127,F#m,8`;

function MixCard() {
  const [csv, setCsv] = useState(SAMPLE_SET);
  const [arc, setArc] = useState("build");
  const { data, error, loading, run } = useTool<MixResult>("harmonic_mix_planner");
  return (
    <Card title="Harmonic DJ set planner" subtitle="Orders tracks for smooth mixes on the Camelot wheel, with tempo jumps (half and double time) and an energy arc.">
      <TextForm id="mix-csv" label="Tracks (CSV): title, bpm, key (Am, F# major or 8A), energy 1-10" value={csv} onChange={setCsv} busy={loading} action="Plan the set" onSubmit={() => void run({ tracks: csvToToolRecords(csv, { text: ["title", "key"] }), energy_arc: arc })}>
        <MiniField id="mix-arc" label="Energy arc" value={arc} onChange={setArc} options={[["build", "Build up"], ["peak_middle", "Peak in the middle"], ["wave", "Waves"], ["free", "Keys and tempo only"]]} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Average mix score" value={`${fmt(data.average_score)}/100`} tone={data.average_score >= 75 ? "good" : data.average_score >= 55 ? "warn" : "bad"} />
            <Stat label="Harmonic transitions" value={pct(data.harmonic_pct)} />
            <Stat label="Key clashes" value={fmt(data.clashes)} tone={data.clashes ? "warn" : "good"} />
          </div>
          <Table
            label="Running order"
            head={["#", "Track", "BPM", "Key", "Energy", "Move", "Tempo", "Score"]}
            rows={data.order.map((t) => [t.position, t.title, fmt(t.bpm, 1), t.camelot, t.energy, t.key_move, t.position === 1 ? "—" : `${t.tempo_change_pct > 0 ? "+" : ""}${fmt(t.tempo_change_pct, 1)}%`, <Pill tone={t.score >= 80 ? "good" : t.score >= 55 ? "warn" : "bad"}>{t.score}</Pill>])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ lyrics
interface LyricResult {
  title: string;
  lines: number;
  words: number;
  lexical_diversity_pct: number;
  repetition_pct: number;
  reading_grade: number;
  sections: { label: string; lines: number; rhyme_scheme: string; avg_syllables: number; syllable_spread: number }[];
  hooks: string[];
  title_candidates: string[];
  explicit_words: string[];
  clean_version_needed: boolean;
  sentiment: number;
  point_of_view: Record<string, number>;
  insights: string[];
}

const SAMPLE_LYRICS = `[Verse 1]
Streetlights hum a quiet tune
Painting shadows on the moon
Every corner knows your name
Every window feels the same

[Chorus]
Hold on to the night
Hold on, hold on tight
We were made of light
Hold on to the night

[Verse 2]
Coffee cups and paper planes
Racing down the morning trains
You said forever, I said soon
Still I'm singing out of tune

[Chorus]
Hold on to the night
Hold on, hold on tight
We were made of light
Hold on to the night`;

function LyricCard() {
  const [text, setText] = useState(SAMPLE_LYRICS);
  const { data, error, loading, run } = useTool<LyricResult>("lyric_analyzer");
  return (
    <Card title="Lyric analyzer" subtitle="Structure, rhyme schemes, syllable balance, hooks and title ideas, explicit words for clean edits, readability and mood.">
      <TextForm id="lyrics" label="Lyrics ([Verse]/[Chorus] labels or blank lines between sections)" value={text} onChange={setText} busy={loading} action="Analyse lyrics" rows={9} mono={false} onSubmit={() => void run({ lyrics: text })} />
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Title idea" value={data.title || "—"} />
            <Stat label="Lines / words" value={`${data.lines} / ${data.words}`} />
            <Stat label="Repetition" value={pct(data.repetition_pct)} />
            <Stat label="Explicit" value={data.clean_version_needed ? data.explicit_words.join(", ") : "Clean"} tone={data.clean_version_needed ? "warn" : "good"} />
          </div>
          <Table label="Sections" head={["Section", "Lines", "Rhyme scheme", "Syllables/line", "Spread"]} rows={data.sections.map((s) => [s.label, s.lines, <code>{s.rhyme_scheme}</code>, fmt(s.avg_syllables, 1), fmt(s.syllable_spread, 1)])} />
          {data.hooks.length > 0 && (
            <p className="small">
              Hooks:{" "}
              {data.hooks.map((h) => (
                <span key={h}>
                  <Pill tone="good">{h}</Pill>{" "}
                </span>
              ))}
            </p>
          )}
          <p className="small muted">
            Mood {data.sentiment > 0.2 ? "positive" : data.sentiment < -0.2 ? "dark" : "mixed"} ({fmt(data.sentiment, 2)}) · reading grade {fmt(data.reading_grade, 1)} · vocabulary diversity {pct(data.lexical_diversity_pct)}
          </p>
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ royalty splits
interface RoyaltyResult {
  total_income: number;
  distributor_fee: number;
  writer_pool: number;
  publisher_pool: number;
  master_pool: number;
  parties: { name: string; roles: string[]; writer_income: number; publisher_income: number; master_income: number; gross: number; recouped: number; payable: number; advance_remaining: number }[];
  insights: string[];
}

function RoyaltyCard() {
  const [writers, setWriters] = useState(`name,share_pct,publisher,publisher_keeps_pct
Maya Cole,50,Northside Music,50
Leo Park,30,,
Ava Reyes,20,Blue Tower Pub,100`);
  const [master, setMaster] = useState(`name,share_pct,unrecouped_advance
Lumen Records,80,
Maya Cole,20,6000`);
  const [mrev, setMrev] = useState("42000");
  const [prev, setPrev] = useState("9500");
  const [fee, setFee] = useState("15");
  const { data, error, loading, run } = useTool<RoyaltyResult>("royalty_splits");
  return (
    <Card title="Royalty splits" subtitle="Who gets paid what: writer and publisher shares (traditional, co-pub, admin deals), master splits, distributor fee and advance recoupment.">
      <TwoTableForm
        idA="roy-writers"
        labelA="Writers (CSV): name, share_pct, publisher (blank = self), publisher_keeps_pct"
        valueA={writers}
        onChangeA={setWriters}
        idB="roy-master"
        labelB="Master owners (CSV): name, share_pct, unrecouped_advance"
        valueB={master}
        onChangeB={setMaster}
        busy={loading}
        action="Split income"
        onSubmit={() =>
          void run({
            master_revenue: Number(mrev),
            publishing_revenue: Number(prev),
            distributor_fee_pct: Number(fee),
            writers: csvToToolRecords(writers, { text: ["name", "publisher"] }),
            master_parties: csvToToolRecords(master, { text: ["name"] }),
          })
        }
      >
        <MiniField id="roy-mrev" label="Master income" value={mrev} onChange={setMrev} />
        <MiniField id="roy-prev" label="Publishing income" value={prev} onChange={setPrev} />
        <MiniField id="roy-fee" label="Distributor fee %" value={fee} onChange={setFee} />
      </TwoTableForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Total income" value={money.format(data.total_income)} />
            <Stat label="Distributor fee" value={money.format(data.distributor_fee)} />
            <Stat label="Master pool" value={money.format(data.master_pool)} />
            <Stat label="Publishing (writer + publisher)" value={money.format(data.writer_pool + data.publisher_pool)} />
          </div>
          <Table
            label="Payouts"
            head={["Party", "Roles", "Writer", "Publisher", "Master", "Recouped", "Pay now", "Still owed back"]}
            rows={data.parties.map((p) => [p.name, p.roles.join(", "), money.format(p.writer_income), money.format(p.publisher_income), money.format(p.master_income), money.format(p.recouped), <strong>{money.format(p.payable)}</strong>, p.advance_remaining ? money.format(p.advance_remaining) : "—"])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ streaming revenue
interface StreamingResult {
  platforms: { platform: string; monthly_streams: number; rate_used: number; gross_low: number; gross_typical: number; gross_high: number; share_pct: number }[];
  gross_monthly: number;
  gross_range: number[];
  to_artist_master: number;
  to_artist_publishing: number;
  artist_monthly: number;
  artist_annual: number;
  effective_rate_per_stream: number;
  streams_needed_for_target: number | null;
  insights: string[];
}

function StreamingCard() {
  const [csv, setCsv] = useState(`platform,monthly_streams
spotify,420000
apple_music,95000
youtube_music,60000
amazon_music,40000
tiktok,800000`);
  const [share, setShare] = useState("100");
  const [fee, setFee] = useState("0");
  const [writer, setWriter] = useState("100");
  const [target, setTarget] = useState("5000");
  const { data, error, loading, run } = useTool<StreamingResult>("streaming_revenue");
  return (
    <Card title="Streaming revenue" subtitle="Monthly income by platform with low/typical/high per-stream rates, what reaches the artist, and the streams needed for an income goal.">
      <TextForm
        id="str-csv"
        label="Monthly streams (CSV): platform (spotify, apple_music, youtube_music, youtube_content_id, amazon_music, tidal, deezer, tiktok, soundcloud, pandora), monthly_streams, rate_override"
        value={csv}
        onChange={setCsv}
        busy={loading}
        action="Estimate income"
        onSubmit={() =>
          void run({
            platforms: csvToToolRecords(csv, { text: ["platform"] }),
            artist_master_share_pct: Number(share),
            distributor_fee_pct: Number(fee),
            writer_share_pct: Number(writer),
            ...(target.trim() ? { target_monthly_income: Number(target) } : {}),
          })
        }
      >
        <MiniField id="str-share" label="Artist master share %" value={share} onChange={setShare} />
        <MiniField id="str-fee" label="Distributor fee %" value={fee} onChange={setFee} />
        <MiniField id="str-writer" label="Songwriting share %" value={writer} onChange={setWriter} />
        <MiniField id="str-target" label="Monthly goal" value={target} onChange={setTarget} placeholder="optional" />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Artist income / month" value={money.format(data.artist_monthly)} />
            <Stat label="Per year" value={money.format(data.artist_annual)} />
            <Stat label="Gross range / month" value={`${money.format(data.gross_range[0])}–${money.format(data.gross_range[1])}`} />
            <Stat label="Streams for the goal" value={data.streams_needed_for_target == null ? "—" : money.format(data.streams_needed_for_target)} />
          </div>
          <Bars label="Income by platform" items={data.platforms.map((p) => ({ key: p.platform, label: p.platform.replace(/_/g, " "), value: p.gross_typical, display: `${money.format(p.gross_typical)} · ${pct(p.share_pct)}` }))} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ release planner
interface ReleaseResult {
  title: string;
  release_date: string;
  weekday: string;
  days_until: number;
  milestones: { date: string; weeks_out: number; task: string; owner: string; status: string }[];
  budget: { item: string; amount: number; share_pct: number }[];
  ics: string;
  insights: string[];
}

const nextFriday = (weeks: number) => {
  const d = new Date();
  d.setDate(d.getDate() + ((5 - d.getDay() + 7) % 7) + weeks * 7);
  return isoDay(Math.round((d.getTime() - Date.now()) / 86_400_000));
};

function ReleaseCard() {
  const { form, result } = useToolForm<ReleaseResult>(
    "release_planner",
    [
      { name: "title", label: "Release title", initial: "Neon Hearts", kind: "text" },
      { name: "release_date", label: "Release date", initial: nextFriday(8), kind: "text" },
      { name: "release_type", label: "Format", initial: "single", options: ["single", "ep", "album"] },
      { name: "focus_singles", label: "Focus singles before", initial: 0 },
      { name: "music_video", label: "Music video", initial: "yes", options: ["yes", "no"] },
      { name: "budget", label: "Marketing budget", initial: 5000, optional: true },
    ],
    (a) => ({ ...a, music_video: a.music_video === "yes" }),
  );
  return (
    <Card title="Release planner" subtitle="A campaign scheduled back from release day: delivery, editorial pitch window, pre-saves, press, content waves, budget split and a calendar file.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Release" value={`${result.weekday} ${result.release_date}`} tone={result.weekday === "Friday" ? "good" : "warn"} />
            <Stat label="Days to go" value={fmt(result.days_until)} />
            <Stat label="Milestones" value={fmt(result.milestones.length)} />
          </div>
          <Table tall label="Campaign plan" head={["Date", "Weeks out", "Task", "Owner", "Status"]} rows={result.milestones.map((m) => [m.date, fmt(m.weeks_out, 1), m.task, m.owner, <Pill tone={m.status === "done window passed" ? "bad" : m.status === "due soon" ? "warn" : "neutral"}>{m.status}</Pill>])} />
          {result.budget.length > 0 && <Bars label="Budget split" items={result.budget.map((b) => ({ key: b.item, label: b.item, value: b.amount, display: `${money.format(b.amount)} · ${b.share_pct}%` }))} />}
          <div className="form-actions">
            <button type="button" className="btn" onClick={() => downloadBytes(result.ics, "text/calendar", `${result.title.replace(/[^\w-]+/g, "-").toLowerCase()}-release.ics`)}>
              Download calendar (.ics)
            </button>
          </div>
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ catalog valuation
interface CatalogResult {
  ttm_revenue: number;
  dcf_value: number;
  multiple_value_range: number[];
  blended_value: number;
  implied_multiple: number;
  weighted_age_years: number;
  top_track_share_pct: number;
  projection: { year: number; revenue: number; discounted: number }[];
  sensitivity: { discount_rate_pct: number; dcf_value: number }[];
  insights: string[];
}

function CatalogCard() {
  const y = new Date().getFullYear();
  const [csv, setCsv] = useState(`title,annual_revenue,release_year
Golden Hour,84000,${y - 12}
Paper Moon,31000,${y - 8}
Wildfire,22000,${y - 3}
Echoes,9000,${y - 1}
Late Bloom,5500,${y}`);
  const [rights, setRights] = useState("both");
  const [rate, setRate] = useState("10");
  const { data, error, loading, run } = useTool<CatalogResult>("catalog_valuation");
  return (
    <Card title="Catalog valuation" subtitle="What a buyer might pay for masters or publishing: age-based decay, DCF with terminal value, market multiples and concentration risk.">
      <TextForm id="cat-csv" label="Tracks (CSV): title, annual_revenue (last 12 months), release_year" value={csv} onChange={setCsv} busy={loading} action="Value catalog" onSubmit={() => void run({ tracks: csvToToolRecords(csv, { text: ["title"] }), rights, discount_rate_pct: Number(rate) })}>
        <MiniField id="cat-rights" label="Rights" value={rights} onChange={setRights} options={[["both", "Masters + publishing"], ["master", "Masters"], ["publishing", "Publishing"]]} />
        <MiniField id="cat-rate" label="Discount rate %" value={rate} onChange={setRate} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Blended value" value={money.format(data.blended_value)} />
            <Stat label="Implied multiple" value={`${fmt(data.implied_multiple, 1)}×`} />
            <Stat label="DCF" value={money.format(data.dcf_value)} />
            <Stat label="Market range" value={`${money.format(data.multiple_value_range[0])}–${money.format(data.multiple_value_range[1])}`} />
          </div>
          <Bars label="Projected income" items={data.projection.map((p) => ({ key: String(p.year), label: p.year, value: p.revenue, display: money.format(p.revenue) }))} />
          <Table label="Sensitivity" head={["Discount rate", "DCF value"]} rows={data.sensitivity.map((s) => [`${s.discount_rate_pct}%`, money.format(s.dcf_value)])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ tour planner
interface TourResult {
  shows: { city: string; date: string; tickets: number; box_office: number; artist_fee: number; deal_used: string; merch_profit: number; travel_km: number | null; costs: number; profit: number; break_even_sell_through_pct: number | null }[];
  days: number;
  total_km: number | null;
  gross_income: number;
  total_costs: number;
  commissions: number;
  net_profit: number;
  profit_per_show: number;
  insights: string[];
}

const sampleTour = () => `city,date,capacity,ticket_price,expected_sell_through_pct,deal,guarantee,door_split_pct,venue_costs,lat,lon
London,${isoDay(60)},600,22,85,versus,2500,80,3000,51.507,-0.128
Manchester,${isoDay(61)},450,18,70,versus,1500,80,2000,53.481,-2.243
Glasgow,${isoDay(63)},350,18,60,door_split,,75,1500,55.864,-4.252
Dublin,${isoDay(65)},500,25,75,guarantee,3000,,,53.350,-6.260
Bristol,${isoDay(67)},300,16,55,versus,800,80,1200,51.455,-2.588`;

function TourCard() {
  const [csv, setCsv] = useState(sampleTour);
  const [crew, setCrew] = useState("5");
  const [merch, setMerch] = useState("7");
  const { data, error, loading, run } = useTool<TourResult>("tour_planner");
  return (
    <Card title="Tour planner" subtitle="Show-by-show P&L: guarantee, door split or versus deals, merch, travel between cities, crew costs, commissions and break-even sell-through.">
      <TextForm id="tour-csv" label="Shows (CSV): city, date, capacity, ticket_price, expected_sell_through_pct, deal, guarantee, door_split_pct, venue_costs, lat, lon" value={csv} onChange={setCsv} busy={loading} action="Budget the tour" onSubmit={() => void run({ shows: csvToToolRecords(csv, { text: ["city", "date", "deal"] }), crew_size: Number(crew), merch_spend_per_head: Number(merch) })}>
        <MiniField id="tour-crew" label="People on the road" value={crew} onChange={setCrew} />
        <MiniField id="tour-merch" label="Merch per head" value={merch} onChange={setMerch} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Net profit" value={money.format(data.net_profit)} tone={data.net_profit >= 0 ? "good" : "bad"} />
            <Stat label="Per show" value={money.format(data.profit_per_show)} />
            <Stat label="Days" value={fmt(data.days)} />
            <Stat label="Driving" value={data.total_km == null ? "—" : `${fmt(data.total_km)} km`} />
          </div>
          <Table
            label="Shows"
            head={["City", "Date", "Tickets", "Fee", "Deal", "Merch", "Costs", "Profit", "Break-even"]}
            rows={data.shows.map((s) => [s.city, s.date, s.tickets, money.format(s.artist_fee), s.deal_used, money.format(s.merch_profit), money.format(s.costs), <Pill tone={s.profit >= 0 ? "good" : "bad"}>{money.format(s.profit)}</Pill>, s.break_even_sell_through_pct == null ? "never" : `${s.break_even_sell_through_pct}%`])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ sync quote
interface SyncResult {
  per_side_low: number;
  per_side_mid: number;
  per_side_high: number;
  total_low: number;
  total_mid: number;
  total_high: number;
  multipliers: Record<string, number>;
  renewal_option_fee: number;
  checklist: string[];
  insights: string[];
}

function SyncCard() {
  const { form, result } = useToolForm<SyncResult>(
    "sync_license_quote",
    [
      { name: "media", label: "Media", initial: "tv_streaming", options: ["advertising_national", "advertising_regional", "advertising_online", "film_studio", "film_indie", "trailer", "tv_network", "tv_streaming", "video_game", "corporate", "social_influencer", "podcast"] },
      { name: "use", label: "Use", initial: "featured", options: ["background", "featured", "theme", "end_credits", "lip_sync_performance"] },
      { name: "duration_s", label: "Seconds used", initial: 45 },
      { name: "term_months", label: "Term (months, blank = perpetuity)", initial: 36, optional: true },
      { name: "territory", label: "Territory", initial: "worldwide", options: ["local", "national", "regional", "worldwide"] },
      { name: "track_tier", label: "Song tier", initial: "established", options: ["emerging", "established", "hit", "iconic"] },
      { name: "exclusivity", label: "Exclusive", initial: "no", options: ["no", "yes"] },
      { name: "cutdowns", label: "Extra cutdowns", initial: 0 },
    ],
    (a) => ({ ...a, exclusivity: a.exclusivity === "yes", term_months: a.term_months ?? null }),
  );
  return (
    <Card title="Sync licence quote" subtitle="Indicative fees for placing a song in ads, film, TV, trailers, games or social, per side and in total, with MFN and a clearance checklist.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Quote (both sides)" value={`${money.format(result.total_low)}–${money.format(result.total_high)}`} />
            <Stat label="Midpoint" value={money.format(result.total_mid)} />
            <Stat label="Per side, mid" value={money.format(result.per_side_mid)} />
            <Stat label="Renewal option" value={money.format(result.renewal_option_fee)} />
          </div>
          <Bars label="Fee multipliers" items={Object.entries(result.multipliers).map(([k, v]) => ({ key: k, label: k, value: v, display: `${fmt(v, 2)}×`, tone: v > 1 ? "warn" : v < 1 ? "good" : "neutral" }))} />
          <ul className="notes">
            {result.checklist.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

export function MusicView() {
  return (
    <section className="finance" aria-label="Music studio">
      <header className="page-head">
        <h1>Music studio</h1>
        <p className="muted">
          Analyse tracks, compose MIDI ideas, plan DJ sets and releases, split royalties, forecast streaming and tour income, value catalogs and quote sync
          licences. Every card runs on sample data; paste your own, or ask Jarvis in chat.
        </p>
      </header>
      <div className="card-grid">
        <AudioCard />
        <ComposerCard />
        <MixCard />
        <LyricCard />
        <RoyaltyCard />
        <StreamingCard />
        <ReleaseCard />
        <CatalogCard />
        <TourCard />
        <SyncCard />
      </div>
    </section>
  );
}

