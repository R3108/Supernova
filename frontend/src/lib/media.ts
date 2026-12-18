// Browser-side media preparation for the Music studio and Vision lab tools.
// Media travels to the server as base64 inside the tool's JSON body (capped server-side at
// 12 MB), so images are downsized and audio is decoded to a compact WAV here first.

export interface ImagePayload {
  name: string;
  b64: string;
  /** Object URL / data URL for previews. */
  url: string;
  width: number;
  height: number;
  /** True when the browser re-encoded the image (metadata such as EXIF is then gone). */
  resized: boolean;
}

export interface AudioPayload {
  name: string;
  b64: string;
  durationS: number;
  analysedS: number;
  offsetS: number;
  peakDbfs: number;
  clipped: number;
}

const ORIGINAL_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];

export function bytesToBase64(bytes: Uint8Array): string {
  let s = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) s += String.fromCharCode(...bytes.subarray(i, i + chunk));
  return btoa(s);
}

export function base64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

const dataUrlB64 = (url: string) => url.slice(url.indexOf(",") + 1);

function loadImg(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("This file is not an image the browser can open."));
    img.src = url;
  });
}

/**
 * Prepare an image file. Files up to `keepOriginalBytes` in a common format are sent as-is
 * (so EXIF can be inspected); larger ones are redrawn at most `maxSide` px as JPEG.
 */
export async function imageFromFile(file: File, maxSide = 2048, keepOriginalBytes = 0): Promise<ImagePayload> {
  const url = URL.createObjectURL(file);
  const img = await loadImg(url);
  const { naturalWidth: w, naturalHeight: h } = img;
  if (file.size <= keepOriginalBytes && ORIGINAL_TYPES.includes(file.type)) {
    const buf = new Uint8Array(await file.arrayBuffer());
    return { name: file.name, b64: bytesToBase64(buf), url, width: w, height: h, resized: false };
  }
  return { ...redraw(img, maxSide, file.type === "image/png" ? "image/png" : "image/jpeg"), name: file.name, url };
}

function redraw(img: HTMLImageElement | HTMLCanvasElement, maxSide: number, type: string) {
  const w0 = img instanceof HTMLImageElement ? img.naturalWidth : img.width;
  const h0 = img instanceof HTMLImageElement ? img.naturalHeight : img.height;
  const scale = Math.min(1, maxSide / Math.max(w0, h0));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(w0 * scale));
  canvas.height = Math.max(1, Math.round(h0 * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas is not available in this browser.");
  if (type === "image/jpeg") {
    ctx.fillStyle = "#fff"; // transparent PNGs become white, like product cut-outs
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const url = canvas.toDataURL(type, 0.9);
  return { b64: dataUrlB64(url), width: canvas.width, height: canvas.height, resized: true };
}

/** Sample images drawn on a canvas, so every card can run without an upload. */
export type SampleKind = "product" | "photo" | "ad" | "receipt" | "shelf";

export function sampleImage(kind: SampleKind, variant = 0): ImagePayload {
  const sizes: Record<SampleKind, [number, number]> = {
    product: [1200, 1200],
    photo: [1600, 1067],
    ad: [1080, 1350],
    receipt: [600, 900],
    shelf: [1400, 900],
  };
  const [w, h] = sizes[kind];
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const g = c.getContext("2d");
  if (!g) throw new Error("Canvas is not available in this browser.");
  if (kind === "product") {
    g.fillStyle = variant ? "#f1efe9" : "#ffffff";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "rgba(0,0,0,0.08)";
    g.beginPath();
    g.ellipse(600, 1010, 330, 40, 0, 0, Math.PI * 2);
    g.fill();
    const grad = g.createLinearGradient(330, 0, 870, 0);
    grad.addColorStop(0, "#1565c0");
    grad.addColorStop(1, "#1e88e5");
    g.fillStyle = grad;
    g.beginPath();
    g.roundRect(330, 260, 540, 740, 60);
    g.fill();
    g.fillStyle = "#ffffff";
    g.fillRect(390, 520, 420, 160);
    g.fillStyle = "#ff7043";
    g.font = "bold 72px system-ui, sans-serif";
    g.fillText("AURA", 470, 625);
    g.fillStyle = "#0d47a1";
    g.fillRect(500, 200, 200, 80);
  } else if (kind === "photo") {
    const sky = g.createLinearGradient(0, 0, 0, h);
    sky.addColorStop(0, "#ffb74d");
    sky.addColorStop(0.55, "#ff8a65");
    sky.addColorStop(0.56, "#37474f");
    sky.addColorStop(1, "#263238");
    g.fillStyle = sky;
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#fff3e0";
    g.beginPath();
    g.arc(1080, 430, 120, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#1b2a30";
    for (let i = 0; i < 9; i++) g.fillRect(80 + i * 160, 380 + (i % 3) * 40, 110, 300);
  } else if (kind === "ad") {
    g.fillStyle = variant ? "#7b1fa2" : "#fff8e1";
    g.fillRect(0, 0, w, h);
    g.fillStyle = variant ? "#ffeb3b" : "#e53935";
    g.beginPath();
    g.arc(variant ? 300 : 540, variant ? 900 : 760, variant ? 380 : 300, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = variant ? "#ffffff" : "#212121";
    g.font = "bold 96px system-ui, sans-serif";
    g.fillText(variant ? "MEGA SALE!!!" : "Fresh drop", 90, 230);
    if (variant) for (let i = 0; i < 40; i++) g.fillRect((i * 97) % w, (i * 173) % h, 60, 14);
  } else if (kind === "receipt") {
    g.fillStyle = "#fafafa";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#212121";
    g.font = "bold 34px monospace";
    g.fillText("BLUE BOTTLE CAFE", 120, 80);
    g.font = "24px monospace";
    const lines = ["2026-12-14  #A-1042", "", "2 x Latte        7.00", "1 x Croissant    4.50", "1 x Water        2.00", "", "Subtotal        13.50", "Tax 8%           1.08", "Tip              2.00", "TOTAL USD       16.58", "", "VISA ****4421"];
    lines.forEach((l, i) => g.fillText(l, 90, 170 + i * 48));
  } else {
    g.fillStyle = "#eceff1";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#8d6e63";
    for (const y of [280, 580, 880]) g.fillRect(0, y, w, 22);
    const colours = ["#e53935", "#1e88e5", "#43a047", "#fdd835"];
    for (let shelf = 0; shelf < 3; shelf++)
      for (let i = 0; i < 12; i++) {
        if (shelf === 1 && (i === 5 || i === 6)) continue; // gap: out of stock
        g.fillStyle = colours[(i + shelf) % 4];
        g.fillRect(40 + i * 112, 60 + shelf * 300, 90, 215);
      }
  }
  const url = c.toDataURL("image/png");
  return { name: `sample-${kind}${variant ? `-${variant}` : ""}.png`, b64: dataUrlB64(url), url, width: w, height: h, resized: true };
}

// ------------------------------------------------------------------ audio
/** 16-bit PCM WAV from per-channel float samples. */
export function encodeWav(channels: Float32Array[], rate: number): Uint8Array {
  const n = channels[0]?.length ?? 0;
  const ch = channels.length;
  const out = new Uint8Array(44 + n * ch * 2);
  const v = new DataView(out.buffer);
  const str = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + n * ch * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, ch, true);
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * ch * 2, true);
  v.setUint16(32, ch * 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, n * ch * 2, true);
  let o = 44;
  for (let i = 0; i < n; i++)
    for (let c = 0; c < ch; c++) {
      const s = Math.max(-1, Math.min(1, channels[c][i]));
      v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      o += 2;
    }
  return out;
}

/**
 * Decode any audio the browser can play, then send `maxSeconds` (from 30 s in, for long
 * tracks, to skip intros) as 16 kHz WAV. Peak and clipping are measured on the full file.
 */
export async function audioFromFile(file: File, maxSeconds = 120, rate = 16000): Promise<AudioPayload> {
  const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  if (!Ctx || typeof OfflineAudioContext === "undefined") throw new Error("This browser cannot decode audio.");
  const ctx = new Ctx();
  let buffer: AudioBuffer;
  try {
    buffer = await ctx.decodeAudioData(await file.arrayBuffer());
  } catch {
    throw new Error("This file is not audio the browser can decode (try WAV, MP3, M4A or OGG).");
  } finally {
    void ctx.close();
  }
  let peak = 0;
  let clipped = 0;
  for (let c = 0; c < buffer.numberOfChannels; c++) {
    const d = buffer.getChannelData(c);
    for (let i = 0; i < d.length; i++) {
      const a = Math.abs(d[i]);
      if (a > peak) peak = a;
      if (a >= 0.9999) clipped++;
    }
  }
  const offset = buffer.duration > maxSeconds ? Math.min(30, buffer.duration - maxSeconds) : 0;
  const length = Math.min(buffer.duration - offset, maxSeconds);
  const channels = Math.min(2, buffer.numberOfChannels);
  const off = new OfflineAudioContext(channels, Math.ceil(length * rate), rate);
  const src = off.createBufferSource();
  src.buffer = buffer;
  src.connect(off.destination);
  src.start(0, offset, length);
  const rendered = await off.startRendering();
  const data = Array.from({ length: channels }, (_, c) => rendered.getChannelData(c));
  return {
    name: file.name,
    b64: bytesToBase64(encodeWav(data, rate)),
    durationS: buffer.duration,
    analysedS: length,
    offsetS: offset,
    peakDbfs: peak > 0 ? 20 * Math.log10(peak) : -120,
    clipped,
  };
}

/** A synthetic 16-second demo loop: A minor (Am-Dm-E-Am) at 124 BPM with a kick drum. */
export function sampleSong(seconds = 16, bpm = 124, rate = 16000): AudioPayload {
  const n = Math.round(seconds * rate);
  const left = new Float32Array(n);
  const right = new Float32Array(n);
  const bar = (4 * 60) / bpm;
  const chords = [
    [57, 60, 64, 45],
    [62, 65, 69, 50],
    [64, 68, 71, 52],
    [57, 60, 64, 45],
  ];
  const hz = (m: number) => 440 * 2 ** ((m - 69) / 12);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const notes = chords[Math.floor(t / bar) % 4];
    let s = 0;
    for (const m of notes) s += 0.07 * Math.sin(2 * Math.PI * hz(m) * t);
    const beatT = t % (60 / bpm);
    if (beatT < 0.12) s += 0.6 * Math.sin(2 * Math.PI * (50 + 80 * Math.exp(-beatT * 30)) * beatT) * Math.exp(-beatT * 25);
    left[i] = s;
    right[i] = s * 0.92;
  }
  let peak = 0;
  for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(left[i]));
  return {
    name: "demo-loop-a-minor-124bpm.wav",
    b64: bytesToBase64(encodeWav([left, right], rate)),
    durationS: seconds,
    analysedS: seconds,
    offsetS: 0,
    peakDbfs: 20 * Math.log10(peak),
    clipped: 0,
  };
}

// ------------------------------------------------------------------ downloads
export function downloadBytes(data: Uint8Array | string, mime: string, filename: string) {
  const blob = new Blob([typeof data === "string" ? data : (data as BlobPart)], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Crop a region of an image (original pixel coordinates) and download it as PNG/JPEG. */
export async function downloadCrop(src: string, box: { x: number; y: number; width: number; height: number }, sourceWidth: number, filename: string, maxSide = 2160) {
  const img = await loadImg(src);
  const scale = Math.min(1, maxSide / Math.max(box.width, box.height));
  const c = document.createElement("canvas");
  c.width = Math.round(box.width * scale);
  c.height = Math.round(box.height * scale);
  const g = c.getContext("2d");
  if (!g) return;
  // The box is in the pixels the server saw; the preview may be the larger original.
  const k = img.naturalWidth / sourceWidth;
  g.drawImage(img, box.x * k, box.y * k, box.width * k, box.height * k, 0, 0, c.width, c.height);
  const url = c.toDataURL("image/jpeg", 0.92);
  downloadBytes(base64ToBytes(dataUrlB64(url)), "image/jpeg", filename);
}
