"""Music creation and analysis tools.

| tool                  | technique                                                            |
|-----------------------|----------------------------------------------------------------------|
| audio_analyzer        | ITU-R BS.1770 K-weighted loudness (integrated, short-term, LRA),     |
|                       | 4x-oversampled true peak, spectral-flux tempo with a log-normal      |
|                       | prior, Krumhansl-Kessler key, Camelot code, stereo correlation,      |
|                       | spectral balance, energy sections, streaming-platform playback gain  |
| midi_composer         | roman-numeral progressions, voice-led chord inversions, genre bass   |
|                       | and drum grooves, motif-based melody, Standard MIDI File writer      |
| harmonic_mix_planner  | Camelot-wheel key distance + tempo + energy-arc cost, nearest-       |
|                       | neighbour from every start and 2-opt improvement                     |
| lyric_analyzer        | sections, syllables, rhyme scheme, hooks, explicit words, readability|

Everything is deterministic numpy / stdlib. audio_analyzer is UI-only: its input is a WAV
file the browser decodes and downsamples, which the language model cannot supply.
"""

from __future__ import annotations

import asyncio
import base64
import math
import random
import re
import struct
from collections import Counter
from dataclasses import dataclass
from typing import Literal

import numpy as np
from pydantic import Field, field_validator, model_validator

from app.media import LoadedAudio, load_wav
from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput


def _r(x: float, n: int = 2) -> float:
    return round(float(x), n)


# ============================================================================ key helpers
PITCH = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
_KEY_RE = re.compile(r"^\s*([A-Ga-g])\s*([#b♯♭]?)\s*(m|min|minor|maj|major|M)?\s*$")
_CAMELOT_RE = re.compile(r"^\s*(1[0-2]|[1-9])\s*([ABab])\s*$")


def pitch_class(note: str) -> int:
    m = re.fullmatch(r"\s*([A-Ga-g])\s*([#b♯♭]?)\s*", note)
    if not m:
        raise ValueError(f"not a note name: {note!r}")
    pc = PITCH[m.group(1).upper()]
    return (pc + (1 if m.group(2) in "#♯" and m.group(2) else -1 if m.group(2) else 0)) % 12


def camelot(pc: int, minor: bool) -> str:
    major_pc = (pc + 3) % 12 if minor else pc
    return f"{(7 * major_pc % 12 + 7) % 12 + 1}{'A' if minor else 'B'}"


def parse_key(text: str) -> tuple[int, bool]:
    """'Am', 'A minor', 'F#', 'Dbmaj', '8A' → (pitch class, is_minor)."""
    c = _CAMELOT_RE.match(text)
    if c:
        num, minor = int(c.group(1)), c.group(2).upper() == "A"
        major_pc = next(p for p in range(12) if camelot(p, False) == f"{num}B")
        return ((major_pc - 3) % 12 if minor else major_pc), minor
    m = _KEY_RE.match(text)
    if not m:
        raise ValueError(f"unrecognised key {text!r} (try 'Am', 'F# major' or '8A')")
    pc = pitch_class(m.group(1) + (m.group(2) or ""))
    q = m.group(3) or ""
    return pc, q in ("m", "min", "minor")


def key_name(pc: int, minor: bool) -> str:
    return f"{MINOR_NAMES[pc]} minor" if minor else f"{MAJOR_NAMES[pc]} major"


# ============================================================================ audio analyzer
PLATFORMS: list[tuple[str, float, float, bool]] = [
    # name, reference loudness LUFS, true-peak ceiling dBTP, turns quiet tracks up
    ("Spotify", -14.0, -1.0, True),
    ("Apple Music", -16.0, -1.0, True),
    ("YouTube", -14.0, -1.0, False),
    ("Amazon Music", -14.0, -2.0, False),
    ("Tidal", -14.0, -1.0, False),
    ("Deezer", -15.0, -1.0, True),
]
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


class AudioInput(ToolInput):
    audio_wav_b64: str = Field(min_length=100, max_length=16 * 1024 * 1024,
                               description="PCM WAV audio, base64. The app decodes any format "
                                           "and sends mono or stereo WAV.")
    filename: str = Field(default="", max_length=200, description="Original file name.")
    source_peak_dbfs: float | None = Field(default=None, ge=-120, le=24,
                                           description="Sample peak of the original, "
                                                       "full-rate file, dBFS (the browser "
                                                       "measures it before downsampling).")
    source_clipped_samples: int | None = Field(default=None, ge=0, le=10**10,
                                               description="Samples at full scale in the "
                                                           "original file.")
    source_duration_s: float | None = Field(default=None, gt=0, le=36_000,
                                            description="Length of the original file, s.")
    analysed_offset_s: float = Field(default=0, ge=0, le=36_000,
                                     description="Where the analysed excerpt starts in the "
                                                 "original, s.")


class PlatformGain(ToolOutput):
    platform: str
    reference_lufs: float
    gain_db: float
    effect: str


class EnergySection(ToolOutput):
    start_s: float
    end_s: float
    level: Literal["quiet", "medium", "full"]
    avg_lufs: float


class AudioOutput(ToolOutput):
    filename: str
    duration_s: float
    analysed_s: float
    sample_rate: int
    channels: int
    integrated_lufs: float | None
    short_term_max_lufs: float | None
    momentary_max_lufs: float | None
    loudness_range_lu: float | None
    true_peak_dbtp: float
    plr_db: float | None
    clipped_samples: int | None
    tempo_bpm: float | None
    tempo_alternatives: list[float]
    tempo_confidence: float
    key: str | None
    camelot: str | None
    key_confidence: float
    key_alternatives: list[str]
    stereo_correlation: float | None
    stereo_width_pct: float | None
    spectral_balance_pct: dict[str, float]
    energy_curve: list[list[float]]
    sections: list[EnergySection]
    platforms: list[PlatformGain]
    insights: list[str]


class AudioAnalyzerTool(Tool[AudioInput, AudioOutput]):
    name = "audio_analyzer"
    description = ("Analyse a song or mix: BS.1770 loudness (integrated LUFS, short-term, "
                   "loudness range), true peak, tempo (BPM), musical key with Camelot code, "
                   "stereo width and mono compatibility, spectral balance, energy sections, "
                   "and how loud each streaming platform will play it.")
    input_model = AudioInput
    output_model = AudioOutput
    category = "music"
    exposure = "ui"  # takes an audio file; the model cannot supply one
    timeout_s = 45.0

    async def run(self, args: AudioInput, ctx: ToolContext) -> AudioOutput:
        audio = load_wav(args.audio_wav_b64, max_seconds=900)
        return await asyncio.to_thread(analyze_audio, audio, args)


def _biquad_power(b: list[float], a: list[float], freqs: np.ndarray, fs: int) -> np.ndarray:
    z = np.exp(-1j * 2 * np.pi * freqs / fs)
    num = b[0] + b[1] * z + b[2] * z * z
    den = a[0] + a[1] * z + a[2] * z * z
    return np.asarray(np.abs(num / den) ** 2)


def k_weighting_power(freqs: np.ndarray, fs: int) -> np.ndarray:
    """|H(f)|^2 of the BS.1770 K-weighting (shelf + RLB high-pass) at any sample rate."""
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / fs)
    vh = 10 ** (g / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf_b = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0,
               (vh - vb * k / q + k * k) / a0]
    shelf_a = [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / fs)
    a0 = 1 + k / q + k * k
    hp_b = [1.0, -2.0, 1.0]
    hp_a = [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    power: np.ndarray = (_biquad_power(shelf_b, shelf_a, freqs, fs)
                         * _biquad_power(hp_b, hp_a, freqs, fs))
    return power


def _lufs(power: np.ndarray | float) -> np.ndarray:
    return np.asarray(-0.691 + 10 * np.log10(np.maximum(power, 1e-12)))


@dataclass
class Loudness:
    integrated: float | None
    momentary_max: float | None
    short_max: float | None
    lra: float | None
    short_series: np.ndarray  # short-term (3 s) loudness every 100 ms, LUFS


def loudness(x: np.ndarray, fs: int) -> Loudness:
    """BS.1770-4 integrated loudness, max momentary/short-term and EBU R128 LRA.

    K-weighting is applied per 100 ms sub-block in the frequency domain (energy only needs
    |H|^2), which matches the time-domain filter to well under 0.1 LU on music."""
    ch, n = x.shape
    sub = round(0.1 * fs)
    nsub = n // sub
    if nsub < 4:
        return Loudness(None, None, None, None, np.array([]))
    freqs = np.fft.rfftfreq(sub, 1 / fs)
    weights = np.full(len(freqs), 2.0)
    weights[0] = 1.0
    if sub % 2 == 0:
        weights[-1] = 1.0
    h2 = k_weighting_power(freqs, fs) * weights
    z = np.zeros(nsub)
    for c in range(ch):  # channel weights are 1.0 for L, R and mono
        blocks = x[c, : nsub * sub].reshape(nsub, sub)
        spec = np.fft.rfft(blocks, axis=1)
        z += (np.abs(spec) ** 2 * h2).sum(axis=1) / sub ** 2
    cs = np.concatenate([[0.0], np.cumsum(z)])
    gating = (cs[4:] - cs[:-4]) / 4  # 400 ms blocks, 75 % overlap
    lj = _lufs(gating)
    abs_gated = gating[lj > -70]
    integrated = None
    if abs_gated.size:
        rel = _lufs(abs_gated.mean()) - 10
        final = abs_gated[_lufs(abs_gated) > rel]
        if final.size:
            integrated = float(_lufs(final.mean()))
    short_series = _lufs((cs[30:] - cs[:-30]) / 30) if nsub >= 30 else np.array([])
    lra = None
    if short_series.size:
        st_pow = 10 ** ((short_series + 0.691) / 10)
        st = st_pow[short_series > -70]
        if st.size:
            rel = _lufs(st.mean()) - 20
            kept = np.sort(_lufs(st)[_lufs(st) > rel])
            if kept.size >= 2:
                lra = float(np.percentile(kept, 95) - np.percentile(kept, 10))
    return Loudness(integrated=integrated, momentary_max=float(lj.max()),
                    short_max=float(short_series.max()) if short_series.size else None,
                    lra=lra, short_series=short_series)


def true_peak(x: np.ndarray) -> float:
    """4x-oversampled peak (FFT interpolation in overlapping chunks), linear."""
    peak = float(np.abs(x).max())
    chunk, pad = 16384, 64
    for c in range(x.shape[0]):
        sig = x[c]
        for start in range(0, sig.size, chunk):
            lo, hi = max(0, start - pad), min(sig.size, start + chunk + pad)
            seg = sig[lo:hi]
            if seg.size < 8:
                continue
            up = np.fft.irfft(np.fft.rfft(seg), n=seg.size * 4) * 4
            core = up[(start - lo) * 4: (start - lo + min(chunk, sig.size - start)) * 4]
            if core.size:
                peak = max(peak, float(np.abs(core).max()))
    return peak


def _frames(sig: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    if sig.size < n_fft:
        sig = np.pad(sig, (0, n_fft - sig.size))
    return np.lib.stride_tricks.sliding_window_view(sig, n_fft)[::hop]


def onset_envelope(mono: np.ndarray, fs: int) -> tuple[np.ndarray, float]:
    n_fft, hop = 1024, max(1, fs // 100)
    win = np.hanning(n_fft).astype(np.float32)
    frames = _frames(mono, n_fft, hop)
    top = min(n_fft // 2 + 1, int(8000 / (fs / n_fft)) + 1)
    out = np.zeros(len(frames), dtype=np.float32)
    prev = None
    for start in range(0, len(frames), 2048):
        mag = np.abs(np.fft.rfft(frames[start:start + 2048] * win, axis=1))[:, :top]
        logm = np.log1p(1000 * mag)
        seq = logm if prev is None else np.vstack([prev[None, :], logm])
        flux = np.maximum(0, np.diff(seq, axis=0)).sum(axis=1)
        if prev is None:
            flux = np.concatenate([[0.0], flux])
        out[start:start + len(flux)] = flux
        prev = logm[-1]
    width = max(1, round(fs / hop * 0.5))
    local = np.convolve(out, np.ones(width) / width, mode="same")
    env = np.maximum(0, out - local)
    return env, fs / hop


def estimate_tempo(env: np.ndarray, fps: float) -> tuple[float | None, list[float], float]:
    if env.size < fps * 4 or not env.any():
        return None, [], 0.0
    e = env - env.mean()
    n = 1 << int(np.ceil(np.log2(2 * e.size)))
    spec = np.fft.rfft(e, n)
    ac = np.fft.irfft(np.abs(spec) ** 2, n)[: e.size]
    ac /= ac[0] if ac[0] > 0 else 1.0

    def at(lag: float) -> float:
        i = int(lag)
        if i + 1 >= ac.size:
            return 0.0
        return float(ac[i] + (ac[i + 1] - ac[i]) * (lag - i))

    bpms = np.arange(60.0, 200.01, 0.1)
    raw = np.array([at(60 * fps / b) + 0.5 * at(120 * fps / b) + 0.25 * at(240 * fps / b)
                    for b in bpms])
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.9) ** 2)
    score = np.maximum(raw, 0) * prior
    best = int(np.argmax(score))
    if score[best] <= 0:
        return None, [], 0.0
    bpm = float(bpms[best])
    conf = float(np.clip((score[best] - np.median(score)) / (score[best] + 1e-9), 0, 1))
    alts: list[float] = []
    for cand in (bpm / 2, bpm * 2, bpm * 2 / 3, bpm * 3 / 2):
        if 50 <= cand <= 220 and all(abs(cand - a) > 2 for a in alts):
            alts.append(round(cand, 1))
    return round(bpm, 1), alts[:3], round(conf, 2)


def estimate_key(mono: np.ndarray, fs: int) -> tuple[str | None, str | None, float, list[str],
                                                     np.ndarray, np.ndarray]:
    n_fft = 8192 if fs >= 16000 else 4096
    hop = n_fft // 2
    frames = _frames(mono, n_fft, hop)
    win = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, 1 / fs)
    power_sum = np.zeros(len(freqs))
    chroma = np.zeros(12)
    band = (freqs >= 55) & (freqs <= min(4200, fs / 2 - 1))
    pcs = (np.round(12 * np.log2(freqs[band] / 440.0) + 69).astype(int)) % 12
    for start in range(0, len(frames), 256):
        mag = np.abs(np.fft.rfft(frames[start:start + 256] * win, axis=1))
        power_sum += (mag ** 2).sum(axis=0)
        frame_energy = np.sqrt(mag[:, band])
        chroma += np.bincount(pcs, weights=frame_energy.sum(axis=0), minlength=12)
    if not chroma.any():
        return None, None, 0.0, [], chroma, (freqs, power_sum)  # type: ignore[return-value]
    scores = []
    for tonic in range(12):
        for minor, prof in ((False, KK_MAJOR), (True, KK_MINOR)):
            r = float(np.corrcoef(chroma, np.roll(prof, tonic))[0, 1])
            scores.append((r, tonic, minor))
    scores.sort(reverse=True)
    best = scores[0]
    conf = float(np.clip((best[0] - scores[1][0]) * 5, 0, 1))
    alts = [key_name(t, m) for _, t, m in scores[1:3]]
    return (key_name(best[1], best[2]), camelot(best[1], best[2]), round(conf, 2), alts,
            chroma, (freqs, power_sum))  # type: ignore[return-value]


def analyze_audio(audio: LoadedAudio, a: AudioInput) -> AudioOutput:
    x, fs = audio.samples.astype(np.float64), audio.rate
    mono = audio.mono()
    loud = loudness(x, fs)
    integrated = loud.integrated
    tp_lin = true_peak(x)
    tp = 20 * math.log10(max(tp_lin, 1e-9))
    if a.source_peak_dbfs is not None:
        tp = max(tp, a.source_peak_dbfs)
    clipped = a.source_clipped_samples
    if clipped is None:
        clipped = int((np.abs(x) >= 0.9999).sum())

    env, fps = onset_envelope(mono, fs)
    bpm, alts, tconf = estimate_tempo(env, fps)
    key, cam, kconf, kalts, _chroma, spectrum = estimate_key(mono, fs)
    freqs, power = spectrum

    bands = {"sub (<60 Hz)": (20, 60), "bass (60-250)": (60, 250),
             "low mids (250-2k)": (250, 2000), "high mids (2k-6k)": (2000, 6000),
             "highs (6k+)": (6000, fs / 2)}
    tot = float(power[(freqs >= 20)].sum()) or 1.0
    balance = {k: _r(100 * float(power[(freqs >= lo) & (freqs < hi)].sum()) / tot, 1)
               for k, (lo, hi) in bands.items()}

    corr = width = None
    if audio.channels == 2:
        left, right = x[0], x[1]
        den = math.sqrt(float((left ** 2).sum()) * float((right ** 2).sum()))
        corr = _r(float((left * right).sum()) / den, 2) if den > 0 else None
        mid, side = (left + right) / 2, (left - right) / 2
        mrms = math.sqrt(float((mid ** 2).mean()))
        width = _r(100 * math.sqrt(float((side ** 2).mean())) / mrms, 1) if mrms > 0 else None

    st = loud.short_series
    curve: list[list[float]] = []
    sections: list[EnergySection] = []
    if st.size:
        per_s = st[::10]
        step = max(1, math.ceil(per_s.size / 120))
        curve = [[_r(a.analysed_offset_s + 1.5 + i, 1), _r(max(v, -70.0), 1)]
                 for i, v in enumerate(per_s) if i % step == 0]
        ref = integrated if integrated is not None else float(np.median(per_s))
        smooth = np.convolve(per_s, np.ones(4) / 4, mode="same")
        labels = ["quiet" if v < ref - 5 else "full" if v > ref - 1.5 else "medium"
                  for v in smooth]
        runs: list[list[int | str]] = []
        for i, lab in enumerate(labels):
            if runs and runs[-1][0] == lab:
                runs[-1][2] = i
            else:
                runs.append([lab, i, i])
        merged: list[list[int | str]] = []
        for run in runs:  # absorb sections shorter than 6 s into the previous one
            if merged and int(run[2]) - int(run[1]) + 1 < 6:
                merged[-1][2] = run[2]
            else:
                merged.append(run)
        for lvl, s0, s1 in merged:
            seg = per_s[int(s0): int(s1) + 1]
            sections.append(EnergySection(
                start_s=_r(a.analysed_offset_s + int(s0), 1),
                end_s=_r(a.analysed_offset_s + int(s1) + 3, 1),
                level=str(lvl),
                avg_lufs=_r(float(_lufs(float(np.mean(10 ** ((seg + 0.691) / 10))))), 1)))

    platforms: list[PlatformGain] = []
    if integrated is not None:
        for name, ref, ceiling, boosts in PLATFORMS:
            diff = ref - integrated
            if diff < -0.05:
                gain, effect = diff, f"turned down {abs(diff):.1f} dB"
            elif diff > 0.05 and boosts:
                gain = min(diff, max(0.0, ceiling - tp))
                effect = (f"turned up {gain:.1f} dB" if gain > 0.05 else
                          "not turned up (no peak headroom)")
                if gain < diff - 0.05:
                    effect += f"; plays {diff - gain:.1f} dB quieter than reference"
            elif diff > 0.05:
                gain, effect = 0.0, f"plays {diff:.1f} dB quieter than reference"
            else:
                gain, effect = 0.0, "plays as mastered"
            platforms.append(PlatformGain(platform=name, reference_lufs=ref,
                                          gain_db=_r(gain, 1), effect=effect))

    plr = _r(tp - integrated, 1) if integrated is not None else None
    lra = loud.lra
    tips: list[str] = []
    if integrated is None:
        tips.append("The audio is silent or too quiet to measure (below -70 LUFS).")
    else:
        if integrated > -9:
            tips.append(f"Very loud master ({integrated:.1f} LUFS): Spotify and YouTube turn it "
                        f"down about {integrated + 14:.0f} dB, so the extra limiting buys no "
                        "loudness, only less punch. Around -10 to -12 LUFS keeps more impact.")
        elif integrated < -18:
            tips.append(f"Quiet master ({integrated:.1f} LUFS): it plays quieter than most "
                        "tracks on platforms that do not turn audio up.")
        if tp > -1.0:
            tips.append(f"True peak {tp:.1f} dBTP: lossy encoding (AAC, Ogg) can clip. Set the "
                        "limiter ceiling to -1 dBTP (-2 for Amazon).")
        if plr is not None and plr < 7:
            tips.append(f"Peak-to-loudness ratio {plr:.1f} dB: heavily limited; transients "
                        "are flattened.")
    if lra is not None and lra < 3:
        tips.append(f"Loudness range {lra:.1f} LU: very little movement between sections.")
    if clipped and clipped > 10:
        tips.append(f"{clipped:,} samples hit full scale: likely clipping in the master.")
    if corr is not None and corr < 0:
        tips.append(f"Stereo correlation {corr:+.2f}: parts cancel in mono (phones, club "
                    "systems, smart speakers). Check wide synths and stereo wideners.")
    if balance.get("sub (<60 Hz)", 0) > 35:
        tips.append("Over a third of the energy is sub-bass: it may sound thin on small "
                    "speakers and eats headroom.")
    if bpm and key:
        tips.append(f"Tag the release with {bpm:g} BPM and {key} ({cam}) for DJ and "
                    "sync-library search.")
    if tconf < 0.25 and bpm:
        tips.append("Tempo confidence is low (rubato or sparse percussion): confirm the BPM "
                    "by ear.")
    return AudioOutput(
        filename=a.filename, duration_s=_r(a.source_duration_s or audio.duration_s, 1),
        analysed_s=_r(audio.duration_s, 1), sample_rate=fs, channels=audio.channels,
        integrated_lufs=_r(integrated, 1) if integrated is not None else None,
        short_term_max_lufs=_r(loud.short_max, 1) if loud.short_max is not None else None,
        momentary_max_lufs=_r(loud.momentary_max, 1) if loud.momentary_max is not None
        else None,
        loudness_range_lu=_r(lra, 1) if lra is not None else None,
        true_peak_dbtp=_r(tp, 1), plr_db=plr, clipped_samples=clipped,
        tempo_bpm=bpm, tempo_alternatives=alts, tempo_confidence=tconf,
        key=key, camelot=cam, key_confidence=kconf, key_alternatives=kalts,
        stereo_correlation=corr, stereo_width_pct=width, spectral_balance_pct=balance,
        energy_curve=curve, sections=sections, platforms=platforms, insights=tips)


# ============================================================================ midi composer
GENRES = Literal["pop", "edm", "hiphop", "lofi", "rock", "jazz", "rnb", "cinematic"]
MOODS = Literal["uplifting", "melancholic", "dark", "dreamy", "energetic", "chill"]

PROGRESSIONS: dict[str, dict[str, list[list[str]]]] = {
    "pop": {"uplifting": [["I", "V", "vi", "IV"], ["I", "IV", "vi", "V"]],
            "melancholic": [["vi", "IV", "I", "V"], ["I", "iii", "vi", "IV"]],
            "dark": [["i", "bVI", "bIII", "bVII"]], "dreamy": [["Imaj7", "IVmaj7"]],
            "energetic": [["I", "V", "vi", "IV"]], "chill": [["Imaj7", "vi7", "IVmaj7", "V"]]},
    "edm": {"uplifting": [["vi", "IV", "I", "V"], ["IV", "V", "vi", "I"]],
            "dark": [["i", "bVI", "bVII", "i"], ["i", "bVII", "bVI", "v"]],
            "energetic": [["vi", "IV", "I", "V"]], "melancholic": [["vi", "IV", "I", "iii"]],
            "dreamy": [["IVmaj7", "V", "iii7", "vi7"]], "chill": [["vi7", "IVmaj7", "I", "V"]]},
    "hiphop": {"dark": [["i", "bVI", "bVII", "i"], ["i", "iv", "bVI", "v"]],
               "melancholic": [["i", "bVI", "bIII", "bVII"]], "chill": [["ii7", "V7", "Imaj7"]],
               "uplifting": [["IVmaj7", "iii7", "vi7", "V"]], "energetic": [["i", "bVII", "bVI",
                                                                            "bVII"]],
               "dreamy": [["Imaj7", "iii7", "IVmaj7", "iv"]]},
    "lofi": {"chill": [["Imaj7", "vi7", "ii7", "V7"], ["ii9", "V9", "Imaj7", "vi7"]],
             "melancholic": [["vi7", "ii7", "V7", "Imaj7"]], "dreamy": [["IVmaj7", "iii7",
                                                                        "ii7", "Imaj7"]],
             "uplifting": [["Imaj7", "IVmaj7"]], "dark": [["i7", "iv7", "bVImaj7", "v7"]],
             "energetic": [["ii7", "V7", "Imaj7", "IVmaj7"]]},
    "rock": {"energetic": [["I", "bVII", "IV", "I"], ["I", "IV", "V", "IV"]],
             "uplifting": [["I", "V", "IV", "I"]], "dark": [["i", "bVII", "bVI", "bVII"]],
             "melancholic": [["vi", "IV", "I", "V"]], "chill": [["I", "IV"]],
             "dreamy": [["Iadd9", "IVadd9"]]},
    "jazz": {"chill": [["ii7", "V7", "Imaj7", "vi7"]], "uplifting": [["Imaj7", "vi7", "ii7",
                                                                      "V7"]],
             "melancholic": [["iiø", "V7", "i7", "i7"]], "dark": [["i7", "iv7", "bVII7",
                                                                   "bIIImaj7"]],
             "dreamy": [["Imaj7", "bIIImaj7", "bVImaj7", "bIImaj7"]],
             "energetic": [["iii7", "VI7", "ii7", "V7"]]},
    "rnb": {"chill": [["Imaj7", "iii7", "vi7", "IVmaj7"]], "dreamy": [["IVmaj7", "iii7",
                                                                       "vi7", "Imaj7"]],
            "melancholic": [["vi9", "ii9", "V7", "Imaj7"]], "uplifting": [["IVmaj7", "V7",
                                                                          "iii7", "vi7"]],
            "dark": [["i9", "iv9", "bVImaj7", "V7"]], "energetic": [["ii7", "V7", "iii7",
                                                                     "vi7"]]},
    "cinematic": {"dark": [["i", "bVI", "bIII", "bVII"], ["i", "bII", "i", "bVI"]],
                  "uplifting": [["I", "V", "vi", "IV"], ["IV", "I", "V", "vi"]],
                  "melancholic": [["vi", "IV", "I", "V"]], "dreamy": [["Isus2", "IVmaj7",
                                                                       "vi7", "V"]],
                  "energetic": [["i", "bVII", "bVI", "V"]], "chill": [["Imaj7", "IVmaj7"]]},
}
# Minor-key progressions (roman numerals relative to the tonic's major scale).
MINOR_BANK: dict[str, list[list[str]]] = {
    "pop": [["i", "bVI", "bIII", "bVII"], ["i", "iv", "bVI", "bVII"]],
    "edm": [["i", "bVI", "bIII", "bVII"], ["i", "bVII", "bVI", "bVII"]],
    "hiphop": [["i", "bVI", "bVII", "i"], ["i", "iv", "bVI", "v"]],
    "lofi": [["i9", "iv9", "bVIImaj7", "bIIImaj7"], ["i7", "iv7", "v7", "i7"]],
    "rock": [["i", "bVII", "bVI", "bVII"], ["i", "bIII", "bVII", "iv"]],
    "jazz": [["iiø", "V7", "i7", "i7"], ["i7", "iv7", "bVII7", "bIIImaj7"]],
    "rnb": [["i9", "iv9", "bVImaj7", "V7"], ["i7", "bIIImaj7", "iv7", "v7"]],
    "cinematic": [["i", "bVI", "bIII", "bVII"], ["i", "bII", "i", "bVI"]],
}
_MINOR_TONIC = re.compile(r"^i(7|9)?$")


def minor_key_progression(prog: list[str]) -> bool:
    """A progression is in a minor key when it contains a minor tonic chord (i, i7, i9)."""
    return any(_MINOR_TONIC.match(t) for t in prog)


GROOVES = {  # 16-step grids: kick, snare, closed hat, swing amount
    "pop": ("x.......x.......", "....x.......x...", "x.x.x.x.x.x.x.x.", 0.0),
    "edm": ("x...x...x...x...", "....x.......x...", "..x...x...x...x.", 0.0),
    "hiphop": ("x......x..x.....", "....x.......x...", "x.x.x.x.x.x.x.xx", 0.1),
    "lofi": ("x......x..x.....", "....x.......x...", "x.x.x.x.x.x.x.x.", 0.22),
    "rock": ("x.......x.x.....", "....x.......x...", "x.x.x.x.x.x.x.x.", 0.0),
    "jazz": ("x.........x.....", "............x...", "x..xx..xx..xx..x", 0.33),
    "rnb": ("x.....x...x.....", "....x.......x...", "xxx.xxx.xxx.xxx.", 0.12),
    "cinematic": ("x.......x.......", "................", "................", 0.0),
}
PROGRAMS = {  # chords, bass, melody (General MIDI)
    "pop": (0, 33, 80), "edm": (90, 38, 81), "hiphop": (4, 38, 0), "lofi": (4, 32, 11),
    "rock": (29, 34, 30), "jazz": (0, 32, 65), "rnb": (4, 33, 4), "cinematic": (48, 43, 73),
}
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10],
          "dorian": [0, 2, 3, 5, 7, 9, 10], "mixolydian": [0, 2, 4, 5, 7, 9, 10],
          "lydian": [0, 2, 4, 6, 7, 9, 11], "phrygian": [0, 1, 3, 5, 7, 8, 10]}
ROMAN = {"i": 0, "ii": 2, "iii": 4, "iv": 5, "v": 7, "vi": 9, "vii": 11}
_ROMAN_RE = re.compile(r"^(b|#)?(vii|iii|vi|iv|ii|v|i|VII|III|VI|IV|II|V|I)"
                       r"(maj7|maj9|m7|m9|7|9|6|ø|°|dim|\+|sus2|sus4|add9)?$")


class Chord(ToolOutput):
    roman: str
    name: str
    notes: list[str]
    midi: list[int]


def parse_roman(token: str, tonic: int) -> tuple[str, list[int], int]:
    """Roman numeral (relative to the tonic's major scale; flats explicit) → (name,
    intervals from root, root pitch class)."""
    m = _ROMAN_RE.match(token.strip())
    if not m:
        raise ValueError(f"unrecognised chord {token!r} (use e.g. I, vi7, bVII, Imaj7, iiø)")
    acc, numeral, suffix = m.group(1) or "", m.group(2), m.group(3) or ""
    root = (tonic + ROMAN[numeral.lower()] + (-1 if acc == "b" else 1 if acc == "#" else 0)
            ) % 12
    upper = numeral.isupper()
    if suffix in ("ø",):
        iv, label = [0, 3, 6, 10], "m7b5"
    elif suffix in ("°", "dim"):
        iv, label = [0, 3, 6], "dim"
    elif suffix == "+":
        iv, label = [0, 4, 8], "aug"
    elif suffix == "sus2":
        iv, label = [0, 2, 7], "sus2"
    elif suffix == "sus4":
        iv, label = [0, 5, 7], "sus4"
    else:
        third = 4 if upper else 3
        iv, label = [0, third, 7], "" if upper else "m"
        if suffix == "maj7":
            iv, label = [*iv, 11], label + "maj7"
        elif suffix == "maj9":
            iv, label = [*iv, 11, 14], label + "maj9"
        elif suffix in ("7", "m7"):
            iv, label = [*iv, 10], label + "7"
        elif suffix in ("9", "m9"):
            iv, label = [*iv, 10, 14], label + "9"
        elif suffix == "6":
            iv, label = [*iv, 9], label + "6"
        elif suffix == "add9":
            iv, label = [*iv, 14], label + "add9"
    return f"{MAJOR_NAMES[root]}{label}", iv, root


def note_name(midi: int) -> str:
    return f"{MAJOR_NAMES[midi % 12]}{midi // 12 - 1}"


class ComposerInput(ToolInput):
    key: str = Field(min_length=1, max_length=12, description="Tonic note, e.g. C, F#, Bb.")
    mode: Literal["major", "minor", "dorian", "mixolydian", "lydian", "phrygian"] = Field(
        default="major", description="Scale used for melody and bass passing notes.")
    genre: GENRES = Field(default="pop", description="Style of groove, voicing and sounds.")
    mood: MOODS = Field(default="uplifting", description="Picks the chord progression.")
    bpm: float = Field(default=110, ge=40, le=220, description="Tempo, beats per minute.")
    bars: int = Field(default=8, ge=2, le=64, description="Length in 4/4 bars.")
    progression: list[str] = Field(default_factory=list, max_length=16,
                                   description="Optional roman numerals relative to the "
                                               "tonic's major scale, one chord per bar "
                                               "(flats explicit: i, bVI, bIII, bVII).")
    parts: list[Literal["chords", "bass", "melody", "drums"]] = Field(
        default_factory=lambda: ["chords", "bass", "melody", "drums"],  # type: ignore[arg-type]
        min_length=1,
        description="Tracks to write.")
    seed: int = Field(default=7, ge=0, le=2**31, description="Change for a different take.")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        pitch_class(v)
        return v

    @model_validator(mode="after")
    def _prog(self) -> ComposerInput:
        tonic = pitch_class(self.key)
        for t in self.progression:
            parse_roman(t, tonic)
        return self


class TrackSummary(ToolOutput):
    name: str
    channel: int
    program: int
    notes: int


class ComposerOutput(ToolOutput):
    title: str
    key: str
    camelot: str
    bpm: float
    bars: int
    duration_s: float
    progression: list[Chord]
    tracks: list[TrackSummary]
    midi_file_b64: str | None
    midi_bytes: int
    insights: list[str]


class MidiComposerTool(Tool[ComposerInput, ComposerOutput]):
    name = "midi_composer"
    description = ("Compose an original idea as a multi-track MIDI file: a genre- and "
                   "mood-appropriate chord progression (or your roman numerals) with voice-led "
                   "voicings, a bassline, a motif-based melody and a drum groove at any key "
                   "and tempo. Import the .mid into any DAW. The file itself is returned to "
                   "the app; in chat you get the chords and structure.")
    input_model = ComposerInput
    output_model = ComposerOutput
    category = "music"

    async def run(self, args: ComposerInput, ctx: ToolContext) -> ComposerOutput:
        out = compose(args)
        if ctx.caller == "agent":  # keep base64 out of the model's context
            out.midi_file_b64 = None
            out.insights.append("Open the Music studio tab to download the .mid file.")
        return out


TPQ = 480


def _vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _track(events: list[tuple[int, bytes]], name: str) -> bytes:
    """events: (absolute tick, raw event bytes). Note-offs sort before note-ons at a tick."""
    body = b"\x00\xff\x03" + _vlq(len(name.encode())) + name.encode()
    last = 0
    # At one tick: meta, program and note-off events first, then note-ons.
    for tick, data in sorted(events, key=lambda e: (e[0], 1 if (e[1][0] & 0xF0) == 0x90
                                                    else 0)):
        body += _vlq(tick - last) + data
        last = tick
    body += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + body


def _note(events: list[tuple[int, bytes]], ch: int, pitch: int, start: int, dur: int,
          vel: int) -> None:
    pitch = max(0, min(127, pitch))
    events.append((start, bytes([0x90 | ch, pitch, max(1, min(127, vel))])))
    events.append((start + max(1, dur), bytes([0x80 | ch, pitch, 0])))


def _voicings(root: int, iv: list[int]) -> list[list[int]]:
    """All inversions of the chord with every note within MIDI 50..76."""
    pcs = [(root + i) % 12 for i in iv]
    out = []
    for rot in range(len(pcs)):
        order = pcs[rot:] + pcs[:rot]
        for base in range(48, 66):
            if base % 12 != order[0]:
                continue
            v, cur = [base], base
            for pc in order[1:]:
                cur = cur + ((pc - cur) % 12 or 12)
                v.append(cur)
            if v[0] >= 50 and v[-1] <= 76:
                out.append(v)
    return out or [[48 + (root + i) % 12 + (12 if i >= 12 else 0) for i in iv]]


def compose(a: ComposerInput) -> ComposerOutput:
    rng = random.Random(a.seed)  # noqa: S311 - reproducible music, not security
    tonic = pitch_class(a.key)
    minor_like = a.mode in ("minor", "dorian", "phrygian")
    if a.progression:
        prog = list(a.progression)
    else:
        # Keep the chords in the requested key quality: a minor mode never gets a major-key
        # progression (and vice versa), falling back to the genre's own minor/major bank.
        bank = PROGRESSIONS[a.genre].get(a.mood) or PROGRESSIONS[a.genre]["uplifting"]
        fits = [p for p in bank if minor_key_progression(p) == minor_like]
        if not fits:
            fits = MINOR_BANK[a.genre] if minor_like else [
                p for moods in PROGRESSIONS[a.genre].values() for p in moods
                if not minor_key_progression(p)]
        prog = list(rng.choice(fits))
    chords: list[Chord] = []
    parsed = []
    for t in prog:
        name, iv, root = parse_roman(t, tonic)
        parsed.append((t, name, iv, root))
    scale = [(tonic + s) % 12 for s in SCALES[a.mode]]
    bar = TPQ * 4
    swing = GROOVES[a.genre][3]
    prog_chords, bass_ev, mel_ev, drum_ev = [], [], [], []  # type: ignore[var-annotated]
    prev: list[int] | None = None
    voiced: list[list[int]] = []
    for i in range(a.bars):
        _, _, iv, root = parsed[i % len(parsed)]
        cands = _voicings(root, iv)
        if prev is None:
            v = min(cands, key=lambda c: abs(sum(c) / len(c) - 62))
        else:
            p = prev
            v = min(cands, key=lambda c: sum(min(abs(n - q) for q in p) for n in c)
                    + abs(sum(c) / len(c) - 62) * 0.3)
        voiced.append(v)
        prev = v
    for idx, (t, name, _iv, _root) in enumerate(parsed):
        first = voiced[idx] if idx < a.bars else []
        chords.append(Chord(roman=t, name=name, notes=[note_name(n) for n in first],
                            midi=first))

    def sw(step: int) -> int:  # 16th step → tick with swing on off-beat 8ths
        tick = step * TPQ // 4
        if swing and step % 4 == 2:
            tick += int(TPQ // 4 * swing * 2)
        return tick

    for i in range(a.bars):
        start = i * bar
        v = voiced[i]
        _, _, iv, root = parsed[i % len(parsed)]
        # chords
        if a.genre in ("edm",):
            for s in (2, 6, 10, 14):
                for n in v:
                    _note(prog_chords, 0, n, start + sw(s), TPQ // 2, 78 + rng.randint(-6, 6))
        elif a.genre in ("rock",):
            for s in range(0, 16, 2):
                for n in v[:3]:
                    _note(prog_chords, 0, n, start + sw(s), TPQ // 2 - 20, 84 + rng.randint(-8,
                                                                                            6))
        elif a.genre in ("jazz", "lofi", "rnb", "hiphop"):
            hits = [(0, 6), (6, 4), (10, 6)] if a.genre == "jazz" else [(0, 14)]
            for s, length in hits:
                for k, n in enumerate(v):
                    _note(prog_chords, 0, n, start + sw(s) + k * 12, length * TPQ // 4,
                          66 + rng.randint(-8, 6))
        else:
            for n in v:
                _note(prog_chords, 0, n, start, bar - 30, 72 + rng.randint(-5, 5))
        # bass
        broot = 36 + (root - 36) % 12
        nxt_root = parsed[(i + 1) % len(parsed)][3]
        if a.genre == "jazz":
            walk = [broot, broot + iv[1], broot + 7]
            approach = 36 + (nxt_root - 36) % 12
            walk.append(approach + (1 if rng.random() < 0.5 else -1))
            for b, n in enumerate(walk):
                _note(bass_ev, 1, n, start + b * TPQ, TPQ - 20, 88)
        elif a.genre == "edm":
            for s in (2, 6, 10, 14):
                _note(bass_ev, 1, broot, start + sw(s), TPQ // 2 - 10, 100)
        elif a.genre in ("hiphop", "lofi", "rnb"):
            for s, length in ((0, 6), (7, 2), (10, 4)):
                n = broot if s != 10 else broot + (7 if rng.random() < 0.5 else 12)
                _note(bass_ev, 1, n, start + sw(s), length * TPQ // 4, 96)
        elif a.genre == "cinematic":
            _note(bass_ev, 1, broot, start, bar - 20, 80)
        else:
            for s in range(0, 16, 2):
                _note(bass_ev, 1, broot, start + sw(s), TPQ // 2 - 15, 92 + rng.randint(-6, 4))
        # drums
        kick, snare, hat, _ = GROOVES[a.genre]
        for s in range(16):
            tick = start + sw(s)
            if kick[s] == "x":
                _note(drum_ev, 9, 36, tick, 60, 110 if s % 4 == 0 else 95)
            if snare[s] == "x":
                _note(drum_ev, 9, 38 if a.genre != "lofi" else 37, tick, 60, 104)
            if hat[s] == "x":
                _note(drum_ev, 9, 42, tick, 40, 70 + (12 if s % 4 == 0 else rng.randint(-10, 4)))
        if a.genre == "cinematic" and i % 2 == 1:
            _note(drum_ev, 9, 49, start, TPQ, 90)
        elif i % 4 == 3 and a.genre != "jazz":
            for s in (12, 13, 14, 15):
                _note(drum_ev, 9, 45 + (15 - s), start + sw(s), 50, 80 + s)

    # melody: a 2-bar motif (rhythm + scale-degree contour) reused across the form, with
    # strong beats snapped to chord tones of the bar it lands on.
    rhythms = [[0, 2, 4, 6, 10, 12], [0, 3, 6, 8, 12], [0, 4, 6, 8, 11, 14],
               [2, 4, 6, 10], [0, 1, 2, 4, 8, 12]]
    motif = [rng.choice(rhythms), rng.choice(rhythms)]
    contour = [rng.choice([-2, -1, -1, 0, 1, 1, 2]) for _ in range(16)]
    mel_pool = sorted(n for n in range(60, 85) if n % 12 in scale)
    cur = min(mel_pool, key=lambda n: abs(n - 67))
    for i in range(a.bars):
        start = i * bar
        phrase_end = i % 4 == 3
        steps = motif[i % 2] if not phrase_end else [0, 4, 8]
        chord_pcs = {n % 12 for n in voiced[i]}
        for j, s in enumerate(steps):
            strong = s % 4 == 0
            idx = mel_pool.index(cur) + contour[(j + i * 3) % 16]
            idx = max(0, min(len(mel_pool) - 1, idx))
            cand = mel_pool[idx]
            if strong:
                tones = [n for n in mel_pool if n % 12 in chord_pcs]
                cand = min(tones, key=lambda n: abs(n - cand))
            if phrase_end and j == len(steps) - 1:
                tones = [n for n in mel_pool if n % 12 == voiced[i][0] % 12 or n % 12 == tonic]
                cand = min(tones, key=lambda n: abs(n - cand))
            cur = cand
            nxt = steps[j + 1] if j + 1 < len(steps) else 16
            dur = (nxt - s) * TPQ // 4 - 20 if not phrase_end or j < len(steps) - 1 \
                else bar - s * TPQ // 4 - 40
            _note(mel_ev, 2, cur, start + sw(s), max(60, dur),
                  92 + (8 if strong else 0) + rng.randint(-6, 6))

    programs = PROGRAMS[a.genre]
    usec = round(60_000_000 / a.bpm)
    mi = (-1 if minor_like else 0)
    sf = _key_signature(tonic, minor_like)
    meta = [(0, b"\xff\x51\x03" + usec.to_bytes(3, "big")),
            (0, b"\xff\x58\x04\x04\x02\x18\x08"),
            (0, b"\xff\x59\x02" + struct.pack("bB", sf, 1 if mi else 0))]
    tracks = [_track(meta, "Tempo")]
    summary: list[TrackSummary] = []
    for part, ch, prog_no, evs in (("chords", 0, programs[0], prog_chords),
                                   ("bass", 1, programs[1], bass_ev),
                                   ("melody", 2, programs[2], mel_ev),
                                   ("drums", 9, 0, drum_ev)):
        if part not in a.parts:
            continue
        evs = list(evs)
        if ch != 9:
            evs.append((0, bytes([0xC0 | ch, prog_no])))
        tracks.append(_track(evs, part.capitalize()))
        summary.append(TrackSummary(name=part, channel=ch + 1, program=prog_no,
                                    notes=sum(1 for _, e in evs if (e[0] & 0xF0) == 0x90)))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), TPQ)
    midi = header + b"".join(tracks)
    mode_label = "minor" if a.mode == "minor" else a.mode
    key_label = f"{(MINOR_NAMES if minor_like else MAJOR_NAMES)[tonic]} {mode_label}"
    duration = a.bars * 4 * 60 / a.bpm
    tips = [f"{' - '.join(c.roman for c in chords)} in {key_label}: "
            f"{' - '.join(c.name for c in chords)}."]
    if a.genre in ("lofi", "jazz") and swing:
        tips.append(f"Swing {int(swing * 100)}% on off-beat eighths; quantise off in your "
                    "DAW to keep the feel.")
    tips.append(f"{a.bars} bars at {a.bpm:g} BPM = {duration:.0f} s. Loop it, or ask for a "
                "different seed for a new melody over the same chords.")
    title = f"{a.genre.capitalize()} {a.mood} idea in {key_label}"
    return ComposerOutput(
        title=title, key=key_label, camelot=camelot(tonic, minor_like), bpm=a.bpm,
        bars=a.bars, duration_s=_r(duration, 1), progression=chords, tracks=summary,
        midi_file_b64=base64.b64encode(midi).decode("ascii"), midi_bytes=len(midi),
        insights=tips)


def _key_signature(tonic: int, minor: bool) -> int:
    major_pc = (tonic + 3) % 12 if minor else tonic
    sharps = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 5: -1, 10: -2, 3: -3, 8: -4, 1: -5}
    return sharps[major_pc]


# ============================================================================ harmonic mixing
class MixTrack(ToolInput):
    title: str = Field(min_length=1, max_length=120, description="Track title.")
    bpm: float = Field(ge=40, le=220, description="Tempo, BPM.")
    key: str = Field(min_length=1, max_length=16, description="Key: 'Am', 'F# major' or "
                                                              "Camelot '8A'.")
    energy: int = Field(default=5, ge=1, le=10, description="Energy 1 (ambient) - 10 (peak).")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class MixInput(ToolInput):
    tracks: list[MixTrack] = Field(min_length=2, max_length=80, description="Tracks to "
                                                                            "order.")
    energy_arc: Literal["build", "peak_middle", "wave", "free"] = Field(
        default="build", description="Energy shape across the set.")
    start_with: str | None = Field(default=None, max_length=120,
                                   description="Optional title of the opening track.")
    max_tempo_change_pct: float = Field(default=6, ge=1, le=20,
                                        description="Largest comfortable pitch/tempo "
                                                    "adjustment between tracks, %.")

    @model_validator(mode="after")
    def _start(self) -> MixInput:
        if self.start_with and self.start_with.lower() not in {t.title.lower()
                                                               for t in self.tracks}:
            raise ValueError("start_with must match a track title")
        return self


class Transition(ToolOutput):
    position: int
    title: str
    bpm: float
    camelot: str
    energy: int
    key_move: str
    tempo_change_pct: float
    score: int


class MixOutput(ToolOutput):
    order: list[Transition]
    average_score: float
    harmonic_pct: float
    clashes: int
    insights: list[str]


class HarmonicMixPlannerTool(Tool[MixInput, MixOutput]):
    name = "harmonic_mix_planner"
    description = ("Order a DJ set or playlist for smooth transitions: Camelot-wheel key "
                   "compatibility (same key, adjacent, relative, energy boost), tempo jumps "
                   "including half/double time, and an energy arc (build, peak in the middle, "
                   "waves). Returns the running order with a score for every mix.")
    input_model = MixInput
    output_model = MixOutput
    category = "music"

    async def run(self, args: MixInput, ctx: ToolContext) -> MixOutput:
        return plan_mix(args)


def _cam(key: str) -> tuple[int, str]:
    pc, minor = parse_key(key)
    c = camelot(pc, minor)
    return int(c[:-1]), c[-1]


def key_move(a: tuple[int, str], b: tuple[int, str]) -> tuple[str, float]:
    """Camelot relation and its cost (0 best)."""
    d = (b[0] - a[0]) % 12
    if a == b:
        return "same key", 0.0
    if a[1] == b[1] and d in (1, 11):
        return ("+1 (up a fifth)" if d == 1 else "-1 (down a fifth)"), 1.0
    if a[0] == b[0]:
        return "relative major/minor", 1.0
    if a[1] == b[1] and d in (2, 10):
        return ("+2 (energy boost)" if d == 2 else "-2"), 2.5
    if a[1] == b[1] and d == 7:
        return "+7 (semitone lift)", 2.5
    if a[1] != b[1] and d in (1, 11):
        return "diagonal", 3.0
    return "clash", 6.0


def tempo_change(a: float, b: float) -> float:
    """Signed % change to beat-match b to a, allowing half/double time."""
    best = min((b * f for f in (0.5, 1.0, 2.0)), key=lambda x: abs(x - a))
    return (best - a) / a * 100


def plan_mix(a: MixInput) -> MixOutput:
    n = len(a.tracks)
    cams = [_cam(t.key) for t in a.tracks]

    def target_energy(pos: int) -> float:
        x = pos / max(1, n - 1)
        if a.energy_arc == "build":
            return 3 + 6 * x
        if a.energy_arc == "peak_middle":
            return 3 + 7 * (1 - abs(2 * x - 1))
        if a.energy_arc == "wave":
            return 5.5 + 3 * math.sin(x * 3 * math.pi)
        return 5.5

    def _edge(i: int, j: int) -> float:
        _, kc = key_move(cams[i], cams[j])
        tc = abs(tempo_change(a.tracks[i].bpm, a.tracks[j].bpm))
        tcost = tc / a.max_tempo_change_pct * 2 + (6 if tc > a.max_tempo_change_pct else 0)
        return kc + tcost

    cost_m = [[_edge(i, j) if i != j else 0.0 for j in range(n)] for i in range(n)]
    targets = [target_energy(p) for p in range(n)]
    shaped = a.energy_arc != "free"

    def edge(i: int, j: int) -> float:
        return cost_m[i][j]

    def total(order: list[int]) -> float:
        c = sum(cost_m[order[k]][order[k + 1]] for k in range(n - 1))
        if shaped:
            c += 0.6 * sum(abs(a.tracks[i].energy - targets[p]) for p, i in enumerate(order))
        return c

    starts: list[int] = list(range(n))
    if a.start_with:
        starts = [next(i for i, t in enumerate(a.tracks)
                       if t.title.lower() == a.start_with.lower())]
    elif n > 20:  # bound the search: open on the tracks closest to the arc's first energy
        starts = sorted(range(n), key=lambda i: abs(a.tracks[i].energy - targets[0]))[:6]
    best: list[int] | None = None
    best_cost = math.inf
    for s in starts:
        order, left = [s], set(range(n)) - {s}
        while left:
            pos = len(order)
            nxt = min(left, key=lambda j: edge(order[-1], j) + (
                0.6 * abs(a.tracks[j].energy - targets[pos]) if shaped else 0))
            order.append(nxt)
            left.remove(nxt)
        improved = True
        cost = total(order)
        lo = 1 if a.start_with else 0
        passes = 0 if n > 45 else 25
        while improved and passes:  # 2-opt on the open path
            passes -= 1
            improved = False
            for i in range(lo, n - 1):
                for j in range(i + 1, n):
                    cand = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                    cc = total(cand)
                    if cc < cost - 1e-9:
                        order, cost, improved = cand, cc, True
        if cost < best_cost:
            best, best_cost = order, cost
    assert best is not None
    out: list[Transition] = []
    harmonic = clashes = 0
    for p, i in enumerate(best):
        t = a.tracks[i]
        if p == 0:
            move, tc, score = "opener", 0.0, 100
        else:
            prev = best[p - 1]
            move, kc = key_move(cams[prev], cams[i])
            tc = tempo_change(a.tracks[prev].bpm, t.bpm)
            score = int(max(0, 100 - kc * 12 - abs(tc) * 4
                            - (20 if abs(tc) > a.max_tempo_change_pct else 0)))
            harmonic += kc <= 1.0
            clashes += move == "clash"
        out.append(Transition(position=p + 1, title=t.title, bpm=t.bpm,
                              camelot=f"{cams[i][0]}{cams[i][1]}", energy=t.energy,
                              key_move=move, tempo_change_pct=_r(tc, 1), score=score))
    avg = sum(o.score for o in out[1:]) / max(1, n - 1)
    tips = [f"{harmonic} of {n - 1} transitions are harmonic (same, adjacent or relative "
            f"key)."]
    if clashes:
        tips.append(f"{clashes} key clash(es) remain: use a short cut, an acapella or an "
                    "effects break there instead of a long blend.")
    big = [o for o in out[1:] if abs(o.tempo_change_pct) > a.max_tempo_change_pct]
    if big:
        tips.append(f"{len(big)} tempo jump(s) above {a.max_tempo_change_pct:g}%: "
                    + ", ".join(o.title for o in big[:4])
                    + ". Bring them in on a breakdown or with a loop.")
    if any(abs(o.tempo_change_pct) > 3 for o in out[1:]):
        tips.append("Above about 3% the pitch shift is audible: use master tempo / key "
                    "lock.")
    return MixOutput(order=out, average_score=_r(avg, 1),
                     harmonic_pct=_r(100 * harmonic / max(1, n - 1), 1), clashes=clashes,
                     insights=tips)


# ============================================================================ lyric analyzer
EXPLICIT = {"fuck", "fucking", "fucked", "motherfucker", "shit", "bitch", "bitches", "cunt",
            "dick", "pussy", "nigga", "niggas", "whore", "slut", "asshole", "bastard", "cock",
            "faggot", "twat", "wank", "bullshit", "goddamn"}
POSITIVE = {"love", "light", "happy", "free", "shine", "dream", "smile", "alive", "gold",
            "heaven", "dance", "sun", "hope", "together", "forever", "beautiful", "high",
            "glow", "joy", "fly", "home", "kiss", "warm", "sweet", "best", "win", "yes"}
NEGATIVE = {"cry", "pain", "lonely", "dark", "lost", "broken", "tears", "hate", "die", "dead",
            "cold", "alone", "goodbye", "hurt", "fear", "sad", "empty", "fall", "fire",
            "bleed", "rain", "never", "gone", "regret", "sorry", "wrong", "scars", "ghost"}
_SECTION_RE = re.compile(r"^\s*[\[(]\s*([a-zA-Z][\w\s\-/0-9]*)\s*[\])]\s*:?\s*$")
_WORD_RE = re.compile(r"[a-zA-Z']+")


def syllables(word: str) -> int:
    w = word.lower().strip("'")
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]+", w)))


_LONG = {"a": "ay", "e": "ee", "i": "igh", "o": "oh", "u": "oo"}
_FOLD = {"ai": "ay", "ay": "ay", "ei": "ay", "ee": "ee", "ea": "ee", "ie": "ee", "oo": "oo",
         "ew": "oo", "ue": "oo", "oa": "oh", "oe": "oh"}


def rhyme_key(word: str) -> str:
    """Spelling-based rhyme ending: vowel sound + coda, with common sound-alikes folded
    together (night/kite, rhyme/time, moon/tune, planes/trains, baby/me, grey/stay)."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return ""
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]  # plurals rhyme with their singular
    if re.fullmatch(r"[^aeiou]+(y|ie)", w):
        w = re.sub(r"(y|ie)$", "igh", w)  # sky, my, die rhyme with high
    w = re.sub(r"ight$", "ite", w)
    w = re.sub(r"ck$", "k", w)
    w = re.sub(r"eigh$", "ay", w)
    if w.endswith("ey") and not re.search(r"[aeiou]", w[:-2]):
        w = w[:-2] + "ay"  # grey, they, prey rhyme with stay (honey, money do not)
    w = re.sub(r"(?<=[^aeiouy])(y|ie|ey)$", "ee", w)
    if len(w) > 1:
        w = w[0] + w[1:].replace("y", "i")
    silent = len(w) > 3 and w.endswith("e") and w[-2] not in "aeiou"
    core = w[:-1] if silent else w
    m = re.search(r"([aeiou]+)([^aeiou]*)$", core)
    if not m:
        return core[-2:]
    nucleus, coda = m.group(1), m.group(2)
    if len(nucleus) == 1 and (silent or (not coda and len(core) <= 3)):
        nucleus = _LONG[nucleus]  # magic e (tune, name) or open syllable (me, go)
    elif len(nucleus) >= 2:
        nucleus = _FOLD.get(nucleus[-2:], nucleus)
    return nucleus + coda


class LyricInput(ToolInput):
    lyrics: str = Field(min_length=10, max_length=20_000,
                        description="Song lyrics. Blank lines or [Verse]/[Chorus] labels "
                                    "separate sections.")
    title: str = Field(default="", max_length=120, description="Working title, optional.")


class LyricSection(ToolOutput):
    label: str
    lines: int
    rhyme_scheme: str
    avg_syllables: float
    syllable_spread: float


class LyricOutput(ToolOutput):
    title: str
    lines: int
    words: int
    unique_words: int
    lexical_diversity_pct: float
    repetition_pct: float
    reading_grade: float
    sections: list[LyricSection]
    hooks: list[str]
    title_candidates: list[str]
    explicit_words: list[str]
    clean_version_needed: bool
    sentiment: float
    point_of_view: dict[str, int]
    insights: list[str]


class LyricAnalyzerTool(Tool[LyricInput, LyricOutput]):
    name = "lyric_analyzer"
    description = ("Analyse song lyrics like a topline editor: section structure, rhyme "
                   "scheme per section, syllables per line and how even they are, hook and "
                   "title candidates (most repeated phrases), explicit words (radio/clean edit "
                   "check), vocabulary diversity, reading level, mood and point of view.")
    input_model = LyricInput
    output_model = LyricOutput
    category = "music"

    async def run(self, args: LyricInput, ctx: ToolContext) -> LyricOutput:
        return analyze_lyrics(args)


def analyze_lyrics(a: LyricInput) -> LyricOutput:
    raw_lines = a.lyrics.replace("\r\n", "\n").split("\n")
    sections: list[tuple[str, list[str]]] = []
    label: str | None = None
    cur: list[str] = []
    auto = 0
    for line in raw_lines:
        m = _SECTION_RE.match(line)
        if m:
            if cur:
                sections.append((label or f"Section {auto + 1}", cur))
                auto += 1
            label, cur = m.group(1).strip().title(), []
        elif not line.strip():
            if cur:
                sections.append((label or f"Section {auto + 1}", cur))
                auto += 1
                label, cur = None, []
        else:
            cur.append(line.strip())
    if cur:
        sections.append((label or f"Section {auto + 1}", cur))
    lines = [ln for _, ls in sections for ln in ls]
    if not lines:
        raise ToolError("No lyric lines found.", code="invalid_arguments")
    words = [w.lower().strip("'") for ln in lines for w in _WORD_RE.findall(ln)]
    words = [w for w in words if w]
    uniq = set(words)
    out_secs: list[LyricSection] = []
    for lab, ls in sections:
        keys: dict[str, str] = {}
        scheme = ""
        for ln in ls:
            ws = _WORD_RE.findall(ln)
            k = rhyme_key(ws[-1]) if ws else ""
            if k and k not in keys:
                # slant rhyme: same vowel nucleus counts as the same letter
                vowel = re.match(r"[aeiou]+", k)
                match = next((v for kk, v in keys.items() if vowel and
                              kk.startswith(vowel.group(0)) and len(kk) <= len(k) + 1), None)
                keys[k] = match or chr(ord("A") + len(set(keys.values())) % 26)
            scheme += keys.get(k, "X")
        syl = [sum(syllables(w) for w in _WORD_RE.findall(ln)) for ln in ls]
        mean = sum(syl) / len(syl)
        spread = (sum((s - mean) ** 2 for s in syl) / len(syl)) ** 0.5
        out_secs.append(LyricSection(label=lab, lines=len(ls), rhyme_scheme=scheme,
                                     avg_syllables=_r(mean, 1), syllable_spread=_r(spread, 1)))
    norm = [re.sub(r"[^a-z' ]", "", ln.lower()).strip() for ln in lines]
    line_counts = Counter(n for n in norm if n)
    repeated_lines = sum(c for c in line_counts.values() if c > 1)
    grams: Counter[str] = Counter()
    for ln in norm:
        ws = ln.split()
        for size in (3, 4, 5):
            for i in range(len(ws) - size + 1):
                grams[" ".join(ws[i:i + size])] += 1
    hooks = [ln for ln, c in line_counts.most_common(5) if c >= 2][:3]
    for g, c in grams.most_common(30):
        if c >= 3 and not any(g in h for h in hooks) and len(hooks) < 5:
            hooks.append(g)
    titles = []
    for g, c in grams.most_common(60):
        if c >= 2 and 2 <= len(g.split()) <= 4 and g.split()[0] not in {"and", "the", "i",
                                                                         "a", "to", "but"}:
            t = g.title()
            if t not in titles:
                titles.append(t)
        if len(titles) >= 3:
            break
    explicit = sorted({w for w in words if w in EXPLICIT})
    pos = sum(w in POSITIVE for w in words)
    neg = sum(w in NEGATIVE for w in words)
    sentiment = _r((pos - neg) / max(1, pos + neg), 2)
    pov = {"first person (I/me/my)": sum(w in {"i", "me", "my", "mine", "i'm", "i'll",
                                               "i've"} for w in words),
           "we/us": sum(w in {"we", "us", "our", "we're"} for w in words),
           "you": sum(w in {"you", "your", "you're", "yours", "ya"} for w in words),
           "he/she/they": sum(w in {"he", "she", "they", "him", "her", "them"}
                              for w in words)}
    total_syl = sum(syllables(w) for w in words)
    grade = 0.39 * (len(words) / len(lines)) + 11.8 * (total_syl / max(1, len(words))) - 15.59
    tips: list[str] = []
    if explicit:
        tips.append(f"Explicit words found ({', '.join(explicit[:6])}): mark the release "
                    "explicit and prepare a clean edit for radio and sync.")
    if not hooks:
        tips.append("No line repeats: most hits repeat the hook 4+ times. Consider a "
                    "recurring title line in the chorus.")
    uneven = [s for s in out_secs if s.syllable_spread > 3 and s.lines >= 3]
    if uneven:
        tips.append("Uneven line lengths in " + ", ".join(s.label for s in uneven[:3])
                    + ": the melody will have to cram or stretch syllables.")
    loose = [s for s in out_secs if s.lines >= 4 and len(set(s.rhyme_scheme)) == s.lines]
    if loose:
        tips.append("No rhymes in " + ", ".join(s.label for s in loose[:3])
                    + " (free verse): fine for a bridge, weaker for a chorus.")
    div = 100 * len(uniq) / max(1, len(words))
    if div < 30:
        tips.append(f"Low vocabulary diversity ({div:.0f}%): very repetitive, good for hooks, "
                    "check the verses tell a story.")
    return LyricOutput(
        title=a.title or (titles[0] if titles else (hooks[0].title() if hooks else "")),
        lines=len(lines), words=len(words), unique_words=len(uniq),
        lexical_diversity_pct=_r(div, 1),
        repetition_pct=_r(100 * repeated_lines / len(lines), 1),
        reading_grade=_r(max(0.0, grade), 1), sections=out_secs, hooks=hooks,
        title_candidates=titles, explicit_words=explicit, clean_version_needed=bool(explicit),
        sentiment=sentiment, point_of_view=pov, insights=tips)
