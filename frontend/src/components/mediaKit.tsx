import { useState, type ReactNode } from "react";
import { audioFromFile, imageFromFile, sampleImage, sampleSong, type AudioPayload, type ImagePayload, type SampleKind } from "../lib/media";

// Shared bits for the Music studio and Vision lab tabs: file pickers with sample media, an
// image preview that can draw boxes over the picture, swatches and a sparkline.

export function ImagePicker({
  id,
  label,
  value,
  onChange,
  sample,
  sampleVariant = 0,
  maxSide = 2048,
  keepOriginalBytes = 0,
  note,
}: {
  id: string;
  label: string;
  value: ImagePayload | null;
  onChange: (v: ImagePayload | null) => void;
  sample: SampleKind;
  sampleVariant?: number;
  maxSide?: number;
  keepOriginalBytes?: number;
  note?: string;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="media-picker">
      <div className="media-row">
        <label className="btn" htmlFor={id}>
          {busy ? "Reading…" : label}
        </label>
        <input
          id={id}
          className="sr-only"
          type="file"
          accept="image/*"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setBusy(true);
            setError(null);
            try {
              onChange(await imageFromFile(f, maxSide, keepOriginalBytes));
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not read the image.");
            } finally {
              setBusy(false);
            }
          }}
        />
        <button
          type="button"
          className="link-btn"
          onClick={() => {
            try {
              setError(null);
              onChange(sampleImage(sample, sampleVariant));
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not draw the sample.");
            }
          }}
        >
          Use a sample image
        </button>
      </div>
      {value && (
        <p className="small muted">
          {value.name} · {value.width}×{value.height}px{value.resized ? " · resized in the browser" : ""}
        </p>
      )}
      {note && <p className="small muted">{note}</p>}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function AudioPicker({ id, value, onChange }: { id: string; value: AudioPayload | null; onChange: (v: AudioPayload | null) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="media-picker">
      <div className="media-row">
        <label className="btn" htmlFor={id}>
          {busy ? "Decoding…" : "Choose a track"}
        </label>
        <input
          id={id}
          className="sr-only"
          type="file"
          accept="audio/*,.wav,.mp3,.m4a,.flac,.ogg,.aac"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setBusy(true);
            setError(null);
            try {
              onChange(await audioFromFile(f));
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not decode the audio.");
            } finally {
              setBusy(false);
            }
          }}
        />
        <button type="button" className="link-btn" onClick={() => onChange(sampleSong())}>
          Use the demo loop
        </button>
      </div>
      {value && (
        <p className="small muted">
          {value.name} · {fmtTime(value.durationS)}
          {value.analysedS < value.durationS - 0.5 ? ` · analysing ${fmtTime(value.offsetS)}–${fmtTime(value.offsetS + value.analysedS)}` : ""}
        </p>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export const fmtTime = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
  label?: string;
  tone?: "good" | "warn" | "bad" | "neutral";
}

/** The image with boxes (in the pixels the server measured: `srcWidth` × `srcHeight`). */
export function ImageOverlay({ src, srcWidth, srcHeight, boxes = [], point, alt }: { src: string; srcWidth: number; srcHeight: number; boxes?: Box[]; point?: [number, number]; alt: string }) {
  return (
    <figure className="overlay-frame" style={{ aspectRatio: `${srcWidth} / ${srcHeight}` }}>
      <img src={src} alt={alt} />
      {boxes.map((b, i) => (
        <span
          key={i}
          className={`overlay-box t-${b.tone ?? "neutral"}`}
          style={{ left: `${(b.x / srcWidth) * 100}%`, top: `${(b.y / srcHeight) * 100}%`, width: `${(b.width / srcWidth) * 100}%`, height: `${(b.height / srcHeight) * 100}%` }}
        >
          {b.label && <span className="overlay-label">{b.label}</span>}
        </span>
      ))}
      {point && <span className="overlay-point" style={{ left: `${point[0] * 100}%`, top: `${point[1] * 100}%` }} aria-hidden="true" />}
    </figure>
  );
}

export function Swatches({ items, label }: { items: { hex: string; caption?: ReactNode }[]; label: string }) {
  return (
    <ul className="swatches" aria-label={label}>
      {items.map((s, i) => (
        <li key={`${s.hex}-${i}`}>
          <span className="swatch" style={{ background: s.hex }} aria-hidden="true" />
          <span className="small">
            <code>{s.hex}</code>
            {s.caption != null && <> · {s.caption}</>}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** A simple line chart of (x, y) points with the y range labelled. */
/** A line chart; `minRange` keeps small wobbles from filling the whole height. */
export function Sparkline({ points, label, unit = "", minRange = 0 }: { points: number[][]; label: string; unit?: string; minRange?: number }) {
  if (points.length < 2) return null;
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const [y0, y1] = [Math.min(...ys), Math.max(...ys)];
  const pad = Math.max(0, minRange - (y1 - y0)) / 2;
  const [lo, hi] = [y0 - pad, y1 + pad];
  const W = 600;
  const H = 120;
  const sx = (x: number) => ((x - x0) / Math.max(1e-9, x1 - x0)) * W;
  const sy = (y: number) => H - 8 - ((y - lo) / Math.max(1e-9, hi - lo)) * (H - 16);
  const d = points.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(" ");
  return (
    <figure className="sparkline">
      <figcaption className="small muted">
        {label}: {y0.toFixed(1)} to {y1.toFixed(1)}
        {unit}
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}, from ${y0.toFixed(1)} to ${y1.toFixed(1)}${unit}`} preserveAspectRatio="none">
        <path d={d} fill="none" stroke="var(--accent)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      </svg>
    </figure>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        });
      }}
    >
      {done ? "Copied" : label}
    </button>
  );
}
