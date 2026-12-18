import { useState } from "react";
import { base64ToBytes, downloadBytes, downloadCrop, imageFromFile, sampleImage, type ImagePayload } from "../lib/media";
import { Card, Stat, fmt } from "./toolkit";
import { ErrorLine, Findings, Grade, useTool, type Finding } from "./securityKit";
import { Bars, Insights, MiniField, Pill, pct } from "./bizKit";
import { Table } from "./opsKit";
import { CopyButton, ImageOverlay, ImagePicker, Swatches, type Box } from "./mediaKit";

const MB = 1024 * 1024;

/** Run button row shared by the image cards. */
function RunRow({ busy, disabled, action }: { busy: boolean; disabled: boolean; action: string }) {
  return (
    <div className="form-actions">
      <button className="btn primary" disabled={busy || disabled}>
        {busy ? "Working…" : action}
      </button>
    </div>
  );
}

function AiNote() {
  return <p className="small muted">Uses the AI vision model: each run counts one image against your daily allowance.</p>;
}

// ------------------------------------------------------------------ inspector
interface InspectorResult {
  format: string;
  width: number;
  height: number;
  megapixels: number;
  file_bytes: number;
  aspect_ratio: string;
  camera: string | null;
  taken_at: string | null;
  has_gps: boolean;
  brightness_pct: number;
  contrast_pct: number;
  sharpness_label: string;
  noise: number;
  colorfulness: number;
  palette: { hex: string; name: string; share_pct: number }[];
  platforms: { platform: string; size: string; ratio_matches: boolean; resolution_ok: boolean }[];
  findings: Finding[];
  score: number;
  grade: string;
  clean_image_b64: string | null;
  clean_mime: string | null;
}

function InspectorCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [strip, setStrip] = useState(true);
  const { data, error, loading, run } = useTool<InspectorResult>("image_inspector");
  return (
    <Card title="Image inspector" subtitle="Quality grade, sharpness, exposure and noise, colour palette, camera and GPS metadata (privacy), format fit for every channel, and a metadata-free copy.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img) void run({ image_b64: img.b64, filename: img.name, strip_metadata: strip });
        }}
      >
        <ImagePicker id="insp-file" label="Choose a photo" value={img} onChange={setImg} sample="photo" maxSide={3000} keepOriginalBytes={8 * MB} note="Files up to 8 MB are sent unchanged so their metadata can be checked." />
        <label className="small check-row">
          <input type="checkbox" checked={strip} onChange={(e) => setStrip(e.target.checked)} /> Also make a copy without metadata
        </label>
        <RunRow busy={loading} disabled={!img} action="Inspect image" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="grade-row">
            <Grade grade={data.grade} score={data.score} />
            <div className="stats">
              <Stat label="Size" value={`${data.width}×${data.height} · ${data.aspect_ratio}`} />
              <Stat label="Sharpness" value={data.sharpness_label} tone={data.sharpness_label === "sharp" ? "good" : data.sharpness_label === "soft" ? "warn" : "bad"} />
              <Stat label="Location data" value={data.has_gps ? "GPS embedded" : "None"} tone={data.has_gps ? "bad" : "good"} />
              <Stat label="Camera" value={data.camera ?? "—"} />
            </div>
          </div>
          <Swatches label="Dominant colours" items={data.palette.map((p) => ({ hex: p.hex, caption: `${p.name} · ${pct(p.share_pct)}` }))} />
          <Findings findings={data.findings} />
          <Table label="Format fit" head={["Format", "Size", "Shape", "Resolution"]} rows={data.platforms.map((p) => [p.platform, p.size, p.ratio_matches ? <Pill tone="good">fits</Pill> : <Pill tone="neutral">crop</Pill>, p.resolution_ok ? <Pill tone="good">ok</Pill> : <Pill tone="warn">too small</Pill>])} />
          {data.clean_image_b64 && data.clean_mime && (
            <div className="form-actions">
              <button type="button" className="btn" onClick={() => downloadBytes(base64ToBytes(data.clean_image_b64!), data.clean_mime!, `clean-${img?.name.replace(/\.\w+$/, "") ?? "image"}.${data.clean_mime === "image/png" ? "png" : "jpg"}`)}>
                Download clean copy
              </button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ product photo
interface ProductResult {
  width: number;
  height: number;
  background_hex: string;
  background_pure_white_pct: number;
  product_box: number[] | null;
  product_fill_pct: number;
  center_offset_pct: number;
  findings: Finding[];
  score: number;
  grade: string;
  requirements: string[];
}

function ProductCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [mp, setMp] = useState("amazon");
  const [main, setMain] = useState("yes");
  const { data, error, loading, run } = useTool<ProductResult>("product_photo_audit");
  const box: Box[] = data?.product_box ? [{ x: data.product_box[0], y: data.product_box[1], width: data.product_box[2], height: data.product_box[3], label: `product ${fmt(data.product_fill_pct)}%`, tone: data.product_fill_pct >= 85 ? "good" : "warn" }] : [];
  return (
    <Card title="Product photo audit" subtitle="Marketplace image rules for Amazon, Shopify, Etsy, eBay and Google Shopping: white background, product fill, centring, zoom resolution, sharpness.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img) void run({ image_b64: img.b64, marketplace: mp, main_image: main === "yes" });
        }}
      >
        <ImagePicker id="prod-file" label="Choose a product photo" value={img} onChange={setImg} sample="product" maxSide={3000} keepOriginalBytes={8 * MB} />
        <div className="inline-fields">
          <MiniField id="prod-mp" label="Marketplace" value={mp} onChange={setMp} options={[["amazon", "Amazon"], ["shopify", "Shopify"], ["etsy", "Etsy"], ["ebay", "eBay"], ["google_shopping", "Google Shopping"]]} />
          <MiniField id="prod-main" label="Image" value={main} onChange={setMain} options={[["yes", "Main image"], ["no", "Secondary image"]]} />
        </div>
        <RunRow busy={loading} disabled={!img} action="Audit photo" />
      </form>
      <ErrorLine error={error} />
      {data && img && (
        <div className="result">
          <div className="grade-row">
            <Grade grade={data.grade} score={data.score} />
            <div className="stats">
              <Stat label="Background" value={`${data.background_hex} · ${fmt(data.background_pure_white_pct)}% pure white`} />
              <Stat label="Product fill" value={pct(data.product_fill_pct)} tone={data.product_fill_pct >= 85 ? "good" : "warn"} />
              <Stat label="Off centre" value={pct(data.center_offset_pct)} />
            </div>
          </div>
          <ImageOverlay src={img.url} srcWidth={data.width} srcHeight={data.height} boxes={box} alt="Product photo with the detected product outlined" />
          <Findings findings={data.findings} />
          <Insights items={data.requirements} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ brand colours
interface BrandResult {
  on_brand_pct: number;
  brand_usage: { name: string; hex: string; coverage_pct: number }[];
  off_brand_colors: { hex: string; name: string; share_pct: number; nearest_brand: string; delta_e: number }[];
  unused_brand_colors: string[];
  score: number;
  verdict: string;
  insights: string[];
}

/** "Primary=#1E88E5; Accent=#FF7043" or "#1E88E5, #FF7043" → brand colours. */
export function parseBrandColors(text: string) {
  return text
    .split(/[;\n,]/)
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => {
      const [a, b] = p.split("=").map((s) => s.trim());
      return b ? { name: a, hex: b } : { name: "", hex: a };
    });
}

function BrandCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [palette, setPalette] = useState("Cream=#FFF8E1; Signal red=#E53935; Ink=#212121; Sky=#1E88E5");
  const [tol, setTol] = useState("10");
  const { data, error, loading, run } = useTool<BrandResult>("brand_color_check");
  return (
    <Card title="Brand colour check" subtitle="How much of a design, ad or packaging shot uses the brand palette (perceptual ΔE2000), which brand colours are missing and which colours are off-brand.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img) void run({ image_b64: img.b64, brand_colors: parseBrandColors(palette), tolerance_delta_e: Number(tol) });
        }}
      >
        <ImagePicker id="brand-file" label="Choose a design" value={img} onChange={setImg} sample="ad" maxSide={1600} />
        <div className="inline-fields">
          <MiniField id="brand-pal" label="Brand palette (name=hex; …)" value={palette} onChange={setPalette} />
          <MiniField id="brand-tol" label="Tolerance ΔE" value={tol} onChange={setTol} options={[["5", "Strict (5)"], ["10", "Normal (10)"], ["15", "Loose (15)"]]} />
        </div>
        <RunRow busy={loading} disabled={!img} action="Check brand colours" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="On brand" value={pct(data.on_brand_pct)} tone={data.on_brand_pct >= 85 ? "good" : data.on_brand_pct >= 60 ? "warn" : "bad"} />
            <Stat label="Verdict" value={data.verdict} />
            <Stat label="Unused brand colours" value={data.unused_brand_colors.join(", ") || "None"} />
          </div>
          <Bars label="Brand colour coverage" items={data.brand_usage.map((u) => ({ key: u.hex, label: <><span className="swatch inline" style={{ background: u.hex }} aria-hidden="true" /> {u.name}</>, value: u.coverage_pct, display: pct(u.coverage_pct, 1) }))} />
          {data.off_brand_colors.length > 0 && <Swatches label="Off-brand colours" items={data.off_brand_colors.map((o) => ({ hex: o.hex, caption: `${o.name} ${pct(o.share_pct)} · nearest ${o.nearest_brand} (ΔE ${fmt(o.delta_e)})` }))} />}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ smart crop
interface CropResult {
  width: number;
  height: number;
  focal_point: number[];
  crops: { ratio: string; x: number; y: number; width: number; height: number; saliency_kept_pct: number; export_size: string; upscale_needed: boolean }[];
  insights: string[];
}

function CropCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [ratios, setRatios] = useState("1:1, 4:5, 9:16, 16:9, 1.91:1");
  const [active, setActive] = useState(0);
  const { data, error, loading, run } = useTool<CropResult>("smart_crop");
  const c = data?.crops[active];
  return (
    <Card title="Smart crop" subtitle="One image, every format: finds the subject and picks the best crop for square, portrait, story, widescreen and link-preview shapes.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          setActive(0);
          if (img) void run({ image_b64: img.b64, ratios: ratios.split(/[,;\s]+/).filter(Boolean) });
        }}
      >
        <ImagePicker id="crop-file" label="Choose an image" value={img} onChange={setImg} sample="photo" maxSide={2400} />
        <div className="inline-fields">
          <MiniField id="crop-ratios" label="Aspect ratios" value={ratios} onChange={setRatios} />
        </div>
        <RunRow busy={loading} disabled={!img} action="Find crops" />
      </form>
      <ErrorLine error={error} />
      {data && img && c && (
        <div className="result">
          <div className="segmented" role="group" aria-label="Crop shape">
            {data.crops.map((k, i) => (
              <button key={k.ratio} type="button" className={`btn${i === active ? " primary" : ""}`} aria-pressed={i === active} onClick={() => setActive(i)}>
                {k.ratio}
              </button>
            ))}
          </div>
          <ImageOverlay src={img.url} srcWidth={data.width} srcHeight={data.height} boxes={[{ x: c.x, y: c.y, width: c.width, height: c.height, label: `${c.ratio} · keeps ${fmt(c.saliency_kept_pct)}%`, tone: c.saliency_kept_pct >= 60 ? "good" : "warn" }]} point={[data.focal_point[0], data.focal_point[1]]} alt={`Image with the ${c.ratio} crop outlined`} />
          <Table label="Crops" head={["Shape", "Crop (px)", "Subject kept", "Export", ""]} rows={data.crops.map((k) => [k.ratio, `${k.width}×${k.height} at ${k.x},${k.y}`, pct(k.saliency_kept_pct), k.upscale_needed ? <Pill tone="warn">{k.export_size} · upscale</Pill> : k.export_size, <button type="button" className="link-btn" onClick={() => void downloadCrop(img.url, k, data.width, `crop-${k.ratio.replace(":", "x")}.jpg`)}>Download</button>])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ multi-image picker
function MultiImagePicker({ id, value, onChange, sample, max, maxSide }: { id: string; value: ImagePayload[]; onChange: (v: ImagePayload[]) => void; sample: () => ImagePayload[]; max: number; maxSide: number }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="media-picker">
      <div className="media-row">
        <label className="btn" htmlFor={id}>
          Choose images
        </label>
        <input
          id={id}
          className="sr-only"
          type="file"
          accept="image/*"
          multiple
          onChange={async (e) => {
            const files = [...(e.target.files ?? [])].slice(0, max);
            e.target.value = "";
            setError(null);
            try {
              onChange(await Promise.all(files.map((f) => imageFromFile(f, maxSide))));
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not read the images.");
            }
          }}
        />
        <button type="button" className="link-btn" onClick={() => onChange(sample())}>
          Use sample images
        </button>
      </div>
      {value.length > 0 && (
        <ul className="thumbs" aria-label="Selected images">
          {value.map((v) => (
            <li key={v.name}>
              <img src={v.url} alt={v.name} />
              <span className="small muted">{v.name}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="small muted">Up to {max} images.</p>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

const uniqueNames = (imgs: ImagePayload[]) => {
  const seen = new Map<string, number>();
  return imgs.map((i) => {
    const n = seen.get(i.name) ?? 0;
    seen.set(i.name, n + 1);
    return n ? `${i.name} (${n + 1})` : i.name;
  });
};

// ------------------------------------------------------------------ duplicates
interface DupResult {
  pairs: { a: string; b: string; phash_distance: number; dhash_distance: number; similarity_pct: number; relation: string }[];
  clusters: string[][];
  redundant: string[];
  insights: string[];
}

function sampleDuplicates(): ImagePayload[] {
  const a = sampleImage("product");
  const b = sampleImage("product", 1);
  return [a, { ...b, name: "product-copy-offwhite.png" }, sampleImage("photo"), sampleImage("ad")];
}

function DuplicateCard() {
  const [imgs, setImgs] = useState<ImagePayload[]>([]);
  const { data, error, loading, run } = useTool<DupResult>("duplicate_image_finder");
  return (
    <Card title="Duplicate image finder" subtitle="Perceptual hashing finds duplicates and near-duplicates in catalogs and asset libraries, even after resizing or recompression.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          const names = uniqueNames(imgs);
          void run({ images: imgs.map((i, k) => ({ name: names[k], image_b64: i.b64 })) });
        }}
      >
        <MultiImagePicker id="dup-files" value={imgs} onChange={setImgs} sample={sampleDuplicates} max={40} maxSide={384} />
        <RunRow busy={loading} disabled={imgs.length < 2} action="Find duplicates" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Duplicate groups" value={fmt(data.clusters.length)} />
            <Stat label="Redundant copies" value={fmt(data.redundant.length)} tone={data.redundant.length ? "warn" : "good"} />
          </div>
          {data.clusters.length > 0 && (
            <ul className="notes">
              {data.clusters.map((c) => (
                <li key={c.join("|")}>{c.join(" ≈ ")}</li>
              ))}
            </ul>
          )}
          {data.pairs.length > 0 && <Table label="Similar pairs" head={["Image", "Image", "Similarity", "Relation"]} rows={data.pairs.map((p) => [p.a, p.b, pct(p.similarity_pct), <Pill tone={p.relation === "similar" ? "neutral" : "warn"}>{p.relation}</Pill>])} />}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ creative scorer
interface CreativeResult {
  creatives: { name: string; rank: number; score: number; factors: Record<string, number>; strengths: string[]; fixes: string[] }[];
  winner: string;
  insights: string[];
}

function CreativeCard() {
  const [imgs, setImgs] = useState<ImagePayload[]>([]);
  const [placement, setPlacement] = useState("feed");
  const { data, error, loading, run } = useTool<CreativeResult>("creative_scorer");
  return (
    <Card title="Ad creative scorer" subtitle="Rank up to six ad or thumbnail variants on contrast, focal point, clutter, composition, copy space, thumbnail legibility and placement fit.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          const names = uniqueNames(imgs);
          void run({ images: imgs.map((i, k) => ({ name: names[k], image_b64: i.b64 })), placement });
        }}
      >
        <MultiImagePicker id="cre-files" value={imgs} onChange={setImgs} sample={() => [{ ...sampleImage("ad"), name: "variant-a.png" }, { ...sampleImage("ad", 1), name: "variant-b.png" }]} max={6} maxSide={1080} />
        <div className="inline-fields">
          <MiniField id="cre-place" label="Placement" value={placement} onChange={setPlacement} options={[["feed", "Social feed"], ["story", "Story / Reel"], ["thumbnail", "Video thumbnail"], ["display_banner", "Display banner"], ["print", "Print"]]} />
        </div>
        <RunRow busy={loading} disabled={!imgs.length} action="Score creatives" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Winner" value={data.winner} />
            <Stat label="Top score" value={`${data.creatives[0]?.score ?? 0}/100`} tone={(data.creatives[0]?.score ?? 0) >= 75 ? "good" : "warn"} />
          </div>
          {data.creatives.map((c) => (
            <div key={c.name} className="sub-result">
              <h3 className="small">
                #{c.rank} {c.name} · {c.score}/100
              </h3>
              <Bars label={`Factors for ${c.name}`} max={100} items={Object.entries(c.factors).map(([k, v]) => ({ key: k, label: k.replace(/_/g, " "), value: v, display: String(v), tone: v >= 75 ? "good" : v >= 50 ? "warn" : "bad" }))} />
              <Insights items={[...c.fixes, ...c.strengths]} />
            </div>
          ))}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ palette designer
interface PaletteResult {
  colors: { role: string; hex: string; name: string; contrast_on_white: number; contrast_on_black: number; text_color: string; wcag_text: string }[];
  ui_roles: Record<string, string>;
  scales: { role: string; steps: { step: number; hex: string }[] }[];
  color_blindness: { vision: string; min_delta_e: number; hardest_pair: string[]; ok: boolean }[];
  css: string;
  insights: string[];
}

function PaletteCard() {
  const [base, setBase] = useState("#1E88E5");
  const [harmony, setHarmony] = useState("split_complementary");
  const [size, setSize] = useState("5");
  const { data, error, loading, run } = useTool<PaletteResult>("color_palette_designer");
  return (
    <Card title="Colour palette designer" subtitle="A brand or UI colour system from your base colour: harmonies, 50–900 scales, WCAG contrast, colour-blindness checks and CSS variables.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run({ base_colors: base.split(/[,;\s]+/).filter(Boolean), harmony, size: Number(size) });
        }}
      >
        <div className="inline-fields">
          <MiniField id="pal-base" label="Base colour(s), hex" value={base} onChange={setBase} />
          <MiniField id="pal-harmony" label="Harmony" value={harmony} onChange={setHarmony} options={[["complementary", "Complementary"], ["analogous", "Analogous"], ["triadic", "Triadic"], ["split_complementary", "Split complementary"], ["tetradic", "Tetradic"], ["monochromatic", "Monochromatic"]]} />
          <MiniField id="pal-size" label="Colours" value={size} onChange={setSize} />
        </div>
        <RunRow busy={loading} disabled={!base.trim()} action="Design palette" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <ul className="palette-row" aria-label="Palette">
            {data.colors.map((c) => (
              <li key={c.hex} style={{ background: c.hex, color: c.text_color }}>
                <strong>{c.role}</strong>
                <code>{c.hex}</code>
                <span className="small">
                  {c.name} · {c.wcag_text}
                </span>
              </li>
            ))}
          </ul>
          <div className="scales" aria-label="Tint and shade scales">
            {data.scales.map((s) => (
              <div key={s.role} className="scale-row">
                <span className="small">{s.role}</span>
                {s.steps.map((st) => (
                  <span key={st.step} className="scale-chip" style={{ background: st.hex }} title={`${s.role} ${st.step} ${st.hex}`} />
                ))}
              </div>
            ))}
          </div>
          <Table label="Colour-blindness check" head={["Vision", "Closest pair", "ΔE", ""]} rows={data.color_blindness.map((c) => [c.vision, c.hardest_pair.join(" / "), fmt(c.min_delta_e, 1), <Pill tone={c.ok ? "good" : "bad"}>{c.ok ? "distinct" : "confusable"}</Pill>])} />
          <Table label="Colour contrast" head={["Colour", "On white", "On black", "Text"]} rows={data.colors.map((c) => [c.hex, `${fmt(c.contrast_on_white, 2)}:1`, `${fmt(c.contrast_on_black, 2)}:1`, c.wcag_text])} />
          <div className="form-actions">
            <CopyButton text={data.css} label="Copy CSS variables" />
          </div>
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ AI describe
interface DescribeResult {
  caption: string;
  alt_text: string;
  description: string;
  objects: { name: string; count: number; confidence: number }[];
  text_in_image: string[];
  tags: string[];
  setting: string;
  mood: string;
  brand_safe: boolean;
  safety_concerns: string[];
  listing: { title: string; bullets: string[]; attributes: Record<string, string> } | null;
  social_caption: string | null;
}

function DescribeCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [purpose, setPurpose] = useState("product_listing");
  const [language, setLanguage] = useState("English");
  const [context, setContext] = useState("");
  const { data, error, loading, run } = useTool<DescribeResult>("vision_describe");
  return (
    <Card title="AI image understanding" subtitle="Caption, accessible alt text, objects, visible text (OCR), tags, brand safety, and product-listing copy or a social caption.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img) void run({ image_b64: img.b64, purpose, language, ...(context.trim() ? { context } : {}) });
        }}
      >
        <ImagePicker id="desc-file" label="Choose an image" value={img} onChange={setImg} sample="product" maxSide={1600} />
        <div className="inline-fields">
          <MiniField id="desc-purpose" label="For" value={purpose} onChange={setPurpose} options={[["general", "General"], ["alt_text", "Alt text"], ["product_listing", "Product listing"], ["social_caption", "Social caption"]]} />
          <MiniField id="desc-lang" label="Language" value={language} onChange={setLanguage} />
          <MiniField id="desc-ctx" label="Context" value={context} onChange={setContext} placeholder="optional, e.g. brand name" />
        </div>
        <AiNote />
        <RunRow busy={loading} disabled={!img} action="Describe image" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <p>
            <strong>{data.caption}</strong>
          </p>
          <p className="small">
            Alt text: <q>{data.alt_text}</q> <CopyButton text={data.alt_text} label="Copy alt text" />
          </p>
          <p className="small muted">{data.description}</p>
          <div className="stats">
            <Stat label="Brand safety" value={data.brand_safe ? "Safe" : "Review"} tone={data.brand_safe ? "good" : "bad"} />
            <Stat label="Setting" value={data.setting || "—"} />
            <Stat label="Mood" value={data.mood || "—"} />
          </div>
          {data.objects.length > 0 && <Table label="Objects" head={["Object", "Count", "Confidence"]} rows={data.objects.map((o) => [o.name, o.count, pct(o.confidence * 100)])} />}
          {data.text_in_image.length > 0 && <Insights items={data.text_in_image.map((t) => `Text: “${t}”`)} />}
          <p className="small">
            {data.tags.map((t) => (
              <span key={t}>
                <Pill tone="neutral">{t}</Pill>{" "}
              </span>
            ))}
          </p>
          {data.listing && (
            <div className="sub-result">
              <h3 className="small">{data.listing.title}</h3>
              <ul className="notes">
                {data.listing.bullets.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
              {Object.keys(data.listing.attributes).length > 0 && <Table label="Attributes" head={["Attribute", "Value"]} rows={Object.entries(data.listing.attributes)} />}
            </div>
          )}
          {data.social_caption && <p className="small">{data.social_caption}</p>}
          {data.safety_concerns.length > 0 && <Insights items={data.safety_concerns} />}
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ receipts
interface ReceiptResult {
  document_type: string;
  vendor: string;
  document_number: string;
  date: string;
  currency: string;
  line_items: { description: string; quantity: number | null; unit_price: number | null; amount: number }[];
  subtotal: number | null;
  tax_total: number;
  tip: number | null;
  total: number | null;
  payment_method: string;
  category: string;
  checks: Finding[];
  reconciled: boolean;
  confidence: number;
  csv_row: string;
}

function ReceiptCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [cur, setCur] = useState("");
  const { data, error, loading, run } = useTool<ReceiptResult>("receipt_scanner");
  const amt = (n: number | null) => (n == null ? "—" : n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  return (
    <Card title="Receipt & invoice scanner" subtitle="Turns a photo of a receipt or invoice into bookkeeping data, checks the arithmetic, suggests an expense category and gives a CSV row.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img) void run({ image_b64: img.b64, ...(cur.trim() ? { default_currency: cur.trim() } : {}) });
        }}
      >
        <ImagePicker id="rcpt-file" label="Choose a receipt photo" value={img} onChange={setImg} sample="receipt" maxSide={2000} />
        <div className="inline-fields">
          <MiniField id="rcpt-cur" label="Default currency" value={cur} onChange={setCur} placeholder="e.g. USD" />
        </div>
        <AiNote />
        <RunRow busy={loading} disabled={!img} action="Scan receipt" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Vendor" value={data.vendor || "—"} />
            <Stat label="Total" value={`${amt(data.total)} ${data.currency}`} tone={data.reconciled ? "good" : "warn"} />
            <Stat label="Date" value={data.date || "—"} />
            <Stat label="Category" value={data.category} />
          </div>
          {data.line_items.length > 0 && (
            <Table
              label="Line items"
              head={["Item", "Qty", "Unit", "Amount"]}
              rows={[...data.line_items.map((i) => [i.description, i.quantity == null ? "—" : fmt(i.quantity, 2), amt(i.unit_price), amt(i.amount)]), ["Subtotal", "", "", amt(data.subtotal)], ["Tax", "", "", amt(data.tax_total)], ...(data.tip ? [["Tip", "", "", amt(data.tip)]] : [])]}
            />
          )}
          <Findings findings={data.checks} />
          <div className="form-actions">
            <CopyButton text={data.csv_row} label="Copy CSV row" />
            <span className="small muted">date, vendor, category, currency, number, subtotal, tax, total</span>
          </div>
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ inspection
interface InspectionResult {
  verdict: string;
  pass_rate_pct: number;
  items: { criterion: string; status: string; evidence: string; confidence: number }[];
  summary: string;
  other_issues: string[];
}

function InspectionCard() {
  const [img, setImg] = useState<ImagePayload | null>(null);
  const [criteria, setCriteria] = useState("Every shelf is fully stocked with no gaps\nProducts face forward with labels visible\nNo items on the floor or blocking the aisle\nPrice tags are present under each product");
  const [context, setContext] = useState("Supermarket shelf, aisle 4");
  const [strict, setStrict] = useState("normal");
  const { data, error, loading, run } = useTool<InspectionResult>("visual_inspection");
  return (
    <Card title="Visual inspection" subtitle="Check a photo against your own checklist: quality control, PPE and safety, shelf and planogram compliance, packaging or site condition.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (img)
            void run({
              image_b64: img.b64,
              criteria: criteria.split("\n").map((s) => s.trim()).filter(Boolean),
              strictness: strict,
              ...(context.trim() ? { context } : {}),
            });
        }}
      >
        <ImagePicker id="insp2-file" label="Choose a photo" value={img} onChange={setImg} sample="shelf" maxSide={2000} />
        <label className="small" htmlFor="insp2-criteria">
          Checklist (one item per line)
        </label>
        <textarea id="insp2-criteria" rows={4} value={criteria} onChange={(e) => setCriteria(e.target.value)} />
        <div className="inline-fields">
          <MiniField id="insp2-ctx" label="Scene" value={context} onChange={setContext} />
          <MiniField id="insp2-strict" label="Strictness" value={strict} onChange={setStrict} options={[["lenient", "Lenient"], ["normal", "Normal"], ["strict", "Strict (unclear fails)"]]} />
        </div>
        <AiNote />
        <RunRow busy={loading} disabled={!img || !criteria.trim()} action="Inspect" />
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Verdict" value={data.verdict} tone={data.verdict === "pass" ? "good" : data.verdict === "fail" ? "bad" : "warn"} />
            <Stat label="Items passed" value={pct(data.pass_rate_pct)} />
          </div>
          <Table label="Checklist results" head={["Requirement", "Result", "Evidence", "Confidence"]} rows={data.items.map((i) => [i.criterion, <Pill tone={i.status === "pass" ? "good" : i.status === "fail" ? "bad" : "warn"}>{i.status}</Pill>, i.evidence, pct(i.confidence * 100)])} />
          {data.summary && <p className="small muted">{data.summary}</p>}
          <Insights items={data.other_issues} />
        </div>
      )}
    </Card>
  );
}

export function VisionView() {
  return (
    <section className="finance" aria-label="Vision lab">
      <header className="page-head">
        <h1>Vision lab</h1>
        <p className="muted">
          Inspect photos, audit product images for marketplaces, check brand colours, crop for every channel, find duplicates, score ad creatives and design
          accessible palettes, all measured locally. The three AI cards read images with the vision model: descriptions and alt text, receipts and
          checklists. Every card has a sample image.
        </p>
      </header>
      <div className="card-grid">
        <InspectorCard />
        <ProductCard />
        <BrandCard />
        <CropCard />
        <DuplicateCard />
        <CreativeCard />
        <PaletteCard />
        <DescribeCard />
        <ReceiptCard />
        <InspectionCard />
      </div>
    </section>
  );
}

