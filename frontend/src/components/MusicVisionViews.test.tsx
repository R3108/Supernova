import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MusicView } from "./MusicView";
import { VisionView, parseBrandColors } from "./VisionView";
import { base64ToBytes, bytesToBase64, encodeWav, sampleSong } from "../lib/media";

class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function mockTool(responses: Record<string, unknown>) {
  const calls: { tool: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("ResizeObserver", RO);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const tool = decodeURIComponent(url.split("/")[3]);
      calls.push({ tool, body: JSON.parse(String(init?.body ?? "{}")) });
      const data = responses[tool];
      return new Response(JSON.stringify(data ? { tool, ok: true, data } : { tool, ok: false, error: { code: "x", message: "nope" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const card = (name: string) => screen.getByRole("heading", { name }).closest("section") as HTMLElement;

describe("media helpers", () => {
  it("encodes 16-bit PCM WAV with a correct header", () => {
    const wav = encodeWav([new Float32Array([0, 1, -1]), new Float32Array([0.5, -0.5, 0])], 16000);
    const v = new DataView(wav.buffer);
    expect(new TextDecoder().decode(wav.slice(0, 4))).toBe("RIFF");
    expect(new TextDecoder().decode(wav.slice(8, 12))).toBe("WAVE");
    expect(v.getUint16(22, true)).toBe(2); // channels
    expect(v.getUint32(24, true)).toBe(16000);
    expect(v.getUint32(40, true)).toBe(3 * 2 * 2); // data bytes
    expect(wav.length).toBe(44 + 12);
    expect(v.getInt16(46, true)).toBe(16383); // 0.5 on the right channel
    expect(v.getInt16(48, true)).toBe(32767);
    expect(v.getInt16(52, true)).toBe(-32768);
  });

  it("round-trips base64 and makes a decodable demo loop", () => {
    const bytes = new Uint8Array([0, 1, 2, 250, 255]);
    expect(Array.from(base64ToBytes(bytesToBase64(bytes)))).toEqual([0, 1, 2, 250, 255]);
    const song = sampleSong(2);
    const head = base64ToBytes(song.b64).slice(0, 4);
    expect(new TextDecoder().decode(head)).toBe("RIFF");
    expect(song.durationS).toBe(2);
    expect(song.peakDbfs).toBeLessThan(0);
  });

  it("parses brand palettes", () => {
    expect(parseBrandColors("Primary=#1E88E5; Accent=#FF7043")).toEqual([
      { name: "Primary", hex: "#1E88E5" },
      { name: "Accent", hex: "#FF7043" },
    ]);
    expect(parseBrandColors("#111, #222")).toEqual([
      { name: "", hex: "#111" },
      { name: "", hex: "#222" },
    ]);
  });
});

describe("Music studio tab", () => {
  it("renders all ten cards", () => {
    mockTool({});
    render(<MusicView />);
    for (const name of ["Audio analyzer", "MIDI composer", "Harmonic DJ set planner", "Lyric analyzer", "Royalty splits", "Streaming revenue", "Release planner", "Catalog valuation", "Tour planner", "Sync licence quote"])
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  });

  it("analyses the demo loop and shows platform playback", async () => {
    const calls = mockTool({
      audio_analyzer: {
        filename: "demo-loop-a-minor-124bpm.wav",
        duration_s: 16,
        analysed_s: 16,
        integrated_lufs: -12.4,
        short_term_max_lufs: -11.8,
        loudness_range_lu: 1.2,
        true_peak_dbtp: -0.4,
        plr_db: 12,
        tempo_bpm: 124,
        tempo_alternatives: [62],
        tempo_confidence: 0.9,
        key: "A minor",
        camelot: "8A",
        key_confidence: 0.4,
        key_alternatives: ["C major"],
        stereo_correlation: 1,
        stereo_width_pct: 4,
        spectral_balance_pct: { "bass (60-250)": 60 },
        energy_curve: [
          [1.5, -13],
          [2.5, -12],
        ],
        sections: [{ start_s: 0, end_s: 16, level: "full", avg_lufs: -12.4 }],
        platforms: [{ platform: "Spotify", reference_lufs: -14, gain_db: -1.6, effect: "turned down 1.6 dB" }],
        insights: ["Tag the release with 124 BPM and A minor (8A)."],
      },
    });
    render(<MusicView />);
    const c = card("Audio analyzer");
    const run = within(c).getByRole("button", { name: "Analyse track" });
    expect(run).toBeDisabled();
    fireEvent.click(within(c).getByRole("button", { name: "Use the demo loop" }));
    fireEvent.click(run);
    expect(await within(c).findByText("A minor · 8A")).toBeInTheDocument();
    expect(within(c).getByRole("table", { name: "Streaming platform playback" })).toHaveTextContent("turned down 1.6 dB");
    expect(within(c).getByRole("img", { name: /Short-term loudness/ })).toBeInTheDocument();
    const body = calls[0].body;
    expect(calls[0].tool).toBe("audio_analyzer");
    expect(String(body.audio_wav_b64).length).toBeGreaterThan(1000);
    expect(body.filename).toBe("demo-loop-a-minor-124bpm.wav");
    expect(body.analysed_offset_s).toBe(0);
  });

  it("composes with a custom progression and offers the .mid download", async () => {
    const calls = mockTool({
      midi_composer: {
        title: "Lofi chill idea in A minor",
        key: "A minor",
        camelot: "8A",
        bpm: 84,
        bars: 8,
        duration_s: 22.9,
        progression: [{ roman: "i", name: "Am", notes: ["A3", "C4", "E4"] }],
        tracks: [{ name: "chords", channel: 1, program: 4, notes: 24 }],
        midi_file_b64: "TVRoZAAAAAY=",
        midi_bytes: 2048,
        insights: [],
      },
    });
    render(<MusicView />);
    const c = card("MIDI composer");
    fireEvent.change(within(c).getByLabelText("Own progression (roman numerals)"), { target: { value: "i bVI bIII bVII" } });
    fireEvent.click(within(c).getByRole("button", { name: "Compose" }));
    expect(await within(c).findByRole("button", { name: /Download \.mid/ })).toBeInTheDocument();
    expect(calls[0].body).toMatchObject({ key: "A", mode: "minor", genre: "lofi", bpm: 84, bars: 8, progression: ["i", "bVI", "bIII", "bVII"] });
    fireEvent.click(within(c).getByRole("button", { name: "New take" }));
    await vi.waitFor(() => expect(calls.length).toBe(2));
    expect(calls[1].body.seed).toBe(8);
  });

  it("sends typed royalty split sheets", async () => {
    const calls = mockTool({
      royalty_splits: {
        total_income: 51500,
        distributor_fee: 6300,
        writer_pool: 4750,
        publisher_pool: 4750,
        master_pool: 35700,
        parties: [{ name: "Lumen Records", roles: ["master"], writer_income: 0, publisher_income: 0, master_income: 28560, gross: 28560, recouped: 0, payable: 28560, advance_remaining: 0 }],
        insights: [],
      },
    });
    render(<MusicView />);
    fireEvent.click(within(card("Royalty splits")).getByRole("button", { name: "Split income" }));
    expect(await screen.findByRole("table", { name: "Payouts" })).toHaveTextContent("Lumen Records");
    const body = calls[0].body as { writers: Record<string, unknown>[]; master_parties: Record<string, unknown>[]; distributor_fee_pct: number };
    expect(body.writers[0]).toEqual({ name: "Maya Cole", share_pct: 50, publisher: "Northside Music", publisher_keeps_pct: 50 });
    expect(body.writers[1]).toEqual({ name: "Leo Park", share_pct: 30 });
    expect(body.master_parties[1]).toEqual({ name: "Maya Cole", share_pct: 20, unrecouped_advance: 6000 });
    expect(body.distributor_fee_pct).toBe(15);
  });

  it("lyric analyzer shows rhyme schemes and hooks", async () => {
    mockTool({
      lyric_analyzer: {
        title: "Hold On To The Night",
        lines: 16,
        words: 90,
        unique_words: 50,
        lexical_diversity_pct: 55,
        repetition_pct: 40,
        reading_grade: 2,
        sections: [{ label: "Chorus", lines: 4, rhyme_scheme: "AAAA", avg_syllables: 5, syllable_spread: 0.5 }],
        hooks: ["hold on to the night"],
        title_candidates: [],
        explicit_words: [],
        clean_version_needed: false,
        sentiment: 0.5,
        point_of_view: {},
        insights: [],
      },
    });
    render(<MusicView />);
    fireEvent.click(within(card("Lyric analyzer")).getByRole("button", { name: "Analyse lyrics" }));
    expect(await screen.findByText("AAAA")).toBeInTheDocument();
    expect(screen.getByText("hold on to the night")).toBeInTheDocument();
  });

  it("release planner sends a boolean for the video", async () => {
    const calls = mockTool({});
    render(<MusicView />);
    fireEvent.click(within(card("Release planner")).getByRole("button", { name: "Calculate" }));
    await vi.waitFor(() => expect(calls.length).toBe(1));
    expect(calls[0].body.music_video).toBe(true);
    expect(String(calls[0].body.release_date)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});

describe("Vision lab tab", () => {
  it("renders all ten cards with run buttons disabled until an image is chosen", () => {
    mockTool({});
    render(<VisionView />);
    for (const name of ["Image inspector", "Product photo audit", "Brand colour check", "Smart crop", "Duplicate image finder", "Ad creative scorer", "Colour palette designer", "AI image understanding", "Receipt & invoice scanner", "Visual inspection"])
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    expect(within(card("Image inspector")).getByRole("button", { name: "Inspect image" })).toBeDisabled();
    expect(within(card("Receipt & invoice scanner")).getByText(/daily allowance/)).toBeInTheDocument();
  });

  it("designs a palette from hex codes", async () => {
    const calls = mockTool({
      color_palette_designer: {
        colors: [{ role: "primary", hex: "#1e88e5", name: "blue", contrast_on_white: 3.68, contrast_on_black: 5.7, text_color: "#000000", wcag_text: "AA" }],
        ui_roles: {},
        scales: [{ role: "primary", steps: [{ step: 50, hex: "#eef6ff" }] }],
        color_blindness: [{ vision: "deuteranopia", min_delta_e: 4, hardest_pair: ["#d32f2f", "#388e3c"], ok: false }],
        css: ":root {}",
        insights: [],
      },
    });
    render(<VisionView />);
    const c = card("Colour palette designer");
    fireEvent.change(within(c).getByLabelText("Base colour(s), hex"), { target: { value: "#1E88E5, #FF7043" } });
    fireEvent.click(within(c).getByRole("button", { name: "Design palette" }));
    expect(await within(c).findByRole("list", { name: "Palette" })).toHaveTextContent("#1e88e5");
    expect(within(c).getByText("confusable")).toBeInTheDocument();
    expect(within(c).getByRole("button", { name: "Copy CSS variables" })).toBeInTheDocument();
    expect(calls[0].body).toEqual({ base_colors: ["#1E88E5", "#FF7043"], harmony: "split_complementary", size: 5 });
  });
});
